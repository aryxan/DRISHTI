"""Phase 22A/22B unit tests: location resolver (all 5 modes), deadline-aware queue skip,
semaphore recovery, vehicle_accident synthetic-only status, and production weight lock.
"""

from __future__ import annotations

import asyncio
import json

import httpx

from ai_service.config import AIServiceSettings
from ai_service.location_resolver import resolve_verified_location
from ai_service.main import create_app
from ai_service.ollama_client import OllamaClient
from ai_service.prompts.v1_4 import FUTURE_EMERGENCY_SYNTHETIC_EVENTS, get_capability_status
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY


def _base_req(cam: str | None = "cam-1", zone: str | None = "zone-a", ctx: dict | None = None, meta: dict | None = None) -> AIAnalyzeRequest:
    d: dict = {
        "incident_id": "inc-loc-test",
        "event_ids": ["evt-loc-1"],
        "osint_context": [],
        "camera_context": ctx or {},
        "requested_output": [],
    }
    if cam and zone:
        d.update({
            "event_id": "evt-loc-1", "camera_id": cam, "zone_id": zone,
            "event_type": "perimeter_loitering", "timestamp": "2026-12-30T19:00:00Z",
            "duration_sec": 15.0, "confidence": 0.90,
            "evidence_uri": "local://synthetic/loc", "evidence_sha256": "a" * 64,
            "metadata": meta or {},
        })
    return AIAnalyzeRequest.model_validate(d)


def test_location_complete_partial_missing_invalid_conflicting() -> None:
    loc_map = {
        "cam-1": {
            "camera_name": "Gate North",
            "zone_id": "zone-a",
            "zone_name": "Entry Apron",
            "facility_name": "Demo Site",
            "street_address": "10 Sample St",
            "locality": "Sector 1",
            "nearby_landmark": "Bus Bay",
            "latitude": 28.6139,
            "longitude": 77.2090,
        },
        "cam-p": {"camera_name": "Lobby Cam", "zone_id": "zone-a", "facility_name": "Demo Site"},
        "cam-bad": {"camera_name": "Bad Cam", "zone_id": "zone-a", "latitude": 120.0, "longitude": True},
    }
    # Complete + distinct FOV position
    r_full = resolve_verified_location(_base_req("cam-1", "zone-a", meta={"fov_position": "east curb"}), camera_location_map=loc_map)
    assert r_full["location_status"] == "verified_full"
    assert r_full["incident_position_in_fov"] == "east curb"
    assert "Gate North (cam-1)" in r_full["camera_installed_location"]
    assert r_full["latitude"] == 28.6139

    # Partial (no coords)
    r_part = resolve_verified_location(_base_req("cam-p", "zone-a"), camera_location_map=loc_map)
    assert r_part["location_status"] == "verified_partial"
    assert "latitude" not in r_part
    assert "not reported" in r_part["incident_position_in_fov"]

    # Missing
    r_miss = resolve_verified_location(_base_req(None, None), camera_location_map=loc_map)
    assert r_miss["location_status"] == "missing"
    assert r_miss["camera_installed_location"] == "unavailable"

    # Invalid coordinates (out of range & bool)
    r_bad = resolve_verified_location(_base_req("cam-bad", "zone-a"), camera_location_map=loc_map)
    assert r_bad["location_status"] == "partial_invalid"
    assert "latitude" not in r_bad
    assert "longitude" not in r_bad
    assert set(r_bad["invalid_location_fields"]) == {"latitude", "longitude"}

    # Conflicting camera_id / zone_id across payload vs camera_context
    r_conf = resolve_verified_location(
        _base_req("cam-1", "zone-a", ctx={"camera_id": "cam-999", "zone_id": "zone-OTHER"}),
        camera_location_map=loc_map,
    )
    assert r_conf["location_status"] == "conflicting"
    assert len(r_conf["location_conflicts"]) == 2


def test_vehicle_accident_registered_as_future_synthetic_only() -> None:
    assert "vehicle_accident" in FUTURE_EMERGENCY_SYNTHETIC_EVENTS
    assert get_capability_status("vehicle_accident", observations_available=True, event_type_known=False) == "future_emergency_synthetic_only_no_detector"
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"


def test_deadline_aware_queue_fail_fast_and_slot_recovery() -> None:
    async def run() -> None:
        calls = {"n": 0}

        async def slow_ollama(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            await asyncio.sleep(0.35)
            return httpx.Response(
                200,
                json={
                    "model": "qwen3:4b",
                    "done_reason": "stop",
                    "message": {
                        "content": json.dumps({
                            "summary": "CV module reported perimeter loitering at cam-1 in zone-a for 15 seconds with 90% detection confidence.",
                            "explanation": "Brief dwell may reflect ordinary waiting or movement. Detection confidence is not threat severity, and approved zone rules are unavailable.",
                            "recommended_review": "Optional: verify dwell duration against zone-a rules.",
                        })
                    },
                },
            )

        cfg = AIServiceSettings(
            _env_file=None,
            OLLAMA_MODEL="qwen3:4b",
            AI_SYSTEM_PROMPT_VERSION="v1.4",
            OLLAMA_WARMUP_ON_STARTUP=False,
            AI_MAX_CONCURRENT_INFERENCE=1,
            AI_MAX_QUEUE_DEPTH=1,
            AI_REQUEST_DEADLINE_SECONDS=0.90,
            AI_MIN_INFERENCE_BUDGET_SECONDS=0.45,
        )
        client = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3:4b", transport=httpx.MockTransport(slow_ollama))
        app = create_app(settings=cfg, ollama_client=client)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            pl = _base_req("cam-1", "zone-a").model_dump(mode="json")
            resps = await asyncio.gather(*[api.post("/analyze", json={**pl, "incident_id": f"inc-q-{i}"}) for i in range(4)])
            for r in resps:
                assert r.status_code == 200
                AIAnalyzeResponse.model_validate(r.json())
            # Queue-saturated/fail-fast requests returned safe fallback without crashing
            fbs = sum(1 for r in resps if "AI_NARRATIVE_FALLBACK" in r.json()["reason_codes"])
            assert fbs >= 2
            # GPU slot recovered immediately afterwards
            rec = await api.post("/analyze", json={**pl, "incident_id": "inc-after"})
            assert rec.status_code == 200
            assert "AI_NARRATIVE_FALLBACK" not in rec.json()["reason_codes"]

    asyncio.run(run())


def test_v14_deterministic_footer_and_contradiction_guards() -> None:
    from ai_service.feature_builder import build_features_from_ai_request
    from ai_service.osint_wrapper import wrap_osint_context
    from ai_service.prompt_builder import build_grounded_prompt
    from ai_service.threat_engine import score_feature_bundle
    from ai_service.validator import validate_and_assemble_response

    loc_map = {"cam-1": {"camera_name": "Gate North", "zone_id": "zone-a", "facility_name": "Demo Site"}}
    req_conf = _base_req("cam-1", "zone-a", ctx={"camera_id": "cam-999", "zone_id": "zone-OTHER"})
    fb = build_features_from_ai_request(req_conf, zone_risk_map={"zone-a": ("open", 0.2)})
    sr = score_feature_bundle(fb)
    vloc = resolve_verified_location(req_conf, camera_location_map=loc_map)

    # Prompt must NOT prime 4B model with 'vehicle_present'
    prompt = build_grounded_prompt(
        req_conf, prompt_version="v1.4",
        cv_observations_available=True, cv_observations=[e.to_dict() for e in fb.events],
        verified_location=vloc,
    )
    assert "vehicle_present" not in prompt.user_prompt
    assert "vehicle" not in prompt.system_prompt.lower()

    # Rejects location conflict contradiction
    bad_loc = validate_and_assemble_response(
        req_conf, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at cam-1 in zone-a for 15 seconds with 90% detection confidence (no conflicting location data).",
            "explanation": "Brief dwell may reflect ordinary movement or waiting.",
            "recommended_review": "Optional: verify dwell duration against zone-a rules.",
        },
        observations_available=True, allowed_duration_values=(15.0,), verified_location=vloc,
    )
    assert bad_loc.used_narrative_fallback is True
    assert bad_loc.fallback_reason == "LOCATION_CONFLICT_CONTRADICTION"

    # Rejects claiming zone config is missing when zone_risk IS configured
    bad_zone = validate_and_assemble_response(
        req_conf, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at cam-1 in zone-a for 15 seconds with 90% detection confidence.",
            "explanation": "Zone risk configuration is missing for this observation.",
            "recommended_review": "Optional: verify dwell duration against zone-a rules.",
        },
        observations_available=True, allowed_duration_values=(15.0,), verified_location=vloc,
    )
    assert bad_zone.used_narrative_fallback is True
    assert bad_zone.fallback_reason == "ZONE_CONFIG_CONTRADICTION"

    # Valid output receives deterministic authoritative footer
    good = validate_and_assemble_response(
        req_conf, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at Gate North in zone-a for 15 seconds with 90% detection confidence.",
            "explanation": "Brief dwell near an entry may reflect ordinary movement or waiting. Detection confidence is distinct from threat severity.",
            "recommended_review": "Optional: verify dwell duration against zone-a rules.",
        },
        observations_available=True, allowed_duration_values=(15.0,), verified_location=vloc,
    )
    assert good.used_narrative_fallback is False
    assert "Location status: CONFLICTING" in good.response.explanation
    assert "Zone configuration: configured (open)." in good.response.explanation
    assert "Review mode: Routine monitoring / optional follow-up" in good.response.explanation
    assert "Review-priority calculation (provisional-v0.2):" in good.response.explanation
