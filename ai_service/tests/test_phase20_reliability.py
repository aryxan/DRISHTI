"""Unit tests for Phase 20 structured fact-sheet prompt (v1.3) and bounded retry."""

import asyncio
import json

import httpx

from ai_service.config import AIServiceSettings
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.main import _build_scoring_summary_for_prompt, create_app
from ai_service.ollama_client import OllamaClient
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.prompts.v1_3 import EVENT_TEMPLATES, select_event_template
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import score_feature_bundle
from app.schemas import AIAnalyzeResponse as BackendResponse


def _req(
    incident_id: str = "inc-weapon-bait-999",
    event_id: str = "evt-armed-bait-888",
    event_type: str = "zone_intrusion",
    duration_sec: float = 45.0,
    confidence: float = 0.93,
    track_count: int | None = 2,
    event_ids: list[str] | None = None,
) -> dict:
    return {
        "incident_id": incident_id,
        "event_ids": event_ids if event_ids is not None else [event_id],
        "event_id": event_id,
        "camera_id": "cam-gate-01",
        "zone_id": "zone-north-gate",
        "event_type": event_type,
        "timestamp": "2026-12-30T11:20:00Z",
        "duration_sec": duration_sec,
        "confidence": confidence,
        "evidence_uri": "local://synthetic/p20",
        "evidence_sha256": "b" * 64,
        "metadata": {"track_count": track_count} if track_count is not None else {},
        "osint_context": [],
        "camera_context": {},
        "requested_output": [],
    }


def test_v13_fact_sheet_sections_and_opaque_ids_excluded() -> None:
    raw = _req()
    req = AIAnalyzeRequest.model_validate(raw)
    fb = build_features_from_ai_request(
        req,
        zone_risk_map={"zone-north-gate": ("controlled", 0.6)},
        zone_area_sqm_map={"zone-north-gate": 10.0},
    )
    sr = score_feature_bundle(fb)
    prompt = build_grounded_prompt(
        req,
        prompt_version="v1.3",
        cv_observations_available=True,
        cv_observations=[e.to_dict() for e in fb.events],
        scoring_summary=_build_scoring_summary_for_prompt(sr, fb),
    )
    for section in (
        "VERIFIED_CV_OBSERVATIONS=",
        "CALCULATED_FACTORS=",
        "UNKNOWN_OR_UNAVAILABLE=",
        "UNTRUSTED_OSINT_CONTEXT=",
        "EVENT_GUIDE:",
    ):
        assert section in prompt.user_prompt
    # Opaque IDs and raw evidence/hashes must NEVER appear in the LLM prompt.
    assert "inc-weapon-bait-999" not in prompt.user_prompt
    assert "evt-armed-bait-888" not in prompt.user_prompt
    assert "local://synthetic/p20" not in prompt.user_prompt
    assert "b" * 64 not in prompt.user_prompt
    assert '"calibrated_area_status":"AVAILABLE"' in prompt.user_prompt
    assert '"crowd_density_proxy_tracks_per_sqm":0.2' in prompt.user_prompt


def test_v13_all_five_event_templates_and_fallbacks() -> None:
    for et in (
        "perimeter_loitering",
        "zone_intrusion",
        "crowd_density",
        "abandoned_object",
        "restricted_area_presenc",
        "restricted_area_presence",
        "zone_breach",
        "intrusion",
    ):
        guide = select_event_template(et, observations_available=True, event_type_known=True)
        assert guide == EVENT_TEMPLATES[et]
    assert select_event_template(None, observations_available=False) == EVENT_TEMPLATES["missing_observations"]
    assert select_event_template("weird_new_label", observations_available=True, event_type_known=False) == EVENT_TEMPLATES["unknown_event"]


def test_v13_single_corrective_retry_rescues_grounded_output() -> None:
    async def run() -> None:
        calls = {"n": 0}
        seen_prompts: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            wire = json.loads(request.content)
            seen_prompts.append(wire["messages"][1]["content"])
            assert wire["think"] is False
            if calls["n"] == 1:
                content = {
                    "summary": "CV module confirmed zone intrusion for 45 seconds.",
                    "explanation": "The event type is confirmed in this zone.",
                    "recommended_review": "Check zone access rules and source camera footage.",
                }
            else:
                content = {
                    "summary": "CV module reported zone_intrusion at cam-gate-01 in zone-north-gate for 45 seconds with 93% detection confidence.",
                    "explanation": "Observed factors include the reported intrusion and measured duration; zone risk config and camera corroboration are unavailable.",
                    "recommended_review": "Check source camera footage against approved zone-boundary rules.",
                }
            return httpx.Response(
                200,
                json={"model": "qwen3:4b", "done_reason": "stop", "message": {"content": json.dumps(content)}},
            )

        cfg = AIServiceSettings(
            _env_file=None,
            OLLAMA_MODEL="qwen3:4b",
            AI_SYSTEM_PROMPT_VERSION="v1.3",
            OLLAMA_WARMUP_ON_STARTUP=False,
            AI_REQUEST_DEADLINE_SECONDS=6.0,
            AI_MIN_RETRY_BUDGET_SECONDS=1.0,
            AI_MAX_NARRATIVE_RETRIES=1,
        )
        client = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3:4b", transport=httpx.MockTransport(handler))
        app = create_app(settings=cfg, ollama_client=client)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            resp = await api.post("/analyze", json=_req())
        assert resp.status_code == 200
        assert calls["n"] == 2
        assert "CORRECTION_REQUIRED" in seen_prompts[1]
        data = resp.json()
        assert set(data.keys()) == set(AIAnalyzeResponse.model_fields)
        BackendResponse.model_validate(data)
        assert data["incident_id"] == "inc-weapon-bait-999"
        assert data["threat_score"] == 39.38
        assert data["human_review_required"] is True
        assert "AI_NARRATIVE_FALLBACK" not in data["reason_codes"]
        assert "Review-priority calculation (provisional-v0.2):" in data["explanation"]

    asyncio.run(run())


def test_v13_retry_capped_at_one_and_skipped_when_budget_low() -> None:
    async def run() -> None:
        calls = {"n": 0}

        def always_bad(request: httpx.Request) -> httpx.Response:
            calls["n"] += 1
            return httpx.Response(
                200,
                json={
                    "model": "qwen3:4b",
                    "done_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {
                                "summary": "Confirmed zone intrusion.",
                                "explanation": "The event type is confirmed.",
                                "recommended_review": "Verify the identity of the loiterer.",
                            }
                        )
                    },
                },
            )

        # Case 1: Sufficient budget -> at most 2 calls total (1 initial + 1 retry) then fallback.
        cfg_ok = AIServiceSettings(
            _env_file=None,
            OLLAMA_MODEL="qwen3:4b",
            AI_SYSTEM_PROMPT_VERSION="v1.3",
            OLLAMA_WARMUP_ON_STARTUP=False,
            AI_REQUEST_DEADLINE_SECONDS=6.0,
            AI_MIN_RETRY_BUDGET_SECONDS=0.5,
            AI_MAX_NARRATIVE_RETRIES=1,
        )
        client1 = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3:4b", transport=httpx.MockTransport(always_bad))
        app1 = create_app(settings=cfg_ok, ollama_client=client1)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app1), base_url="http://testserver") as api:
            r1 = await api.post("/analyze", json=_req())
        assert calls["n"] == 2
        assert "AI_NARRATIVE_FALLBACK" in r1.json()["reason_codes"]
        assert r1.json()["threat_score"] == 39.38
        assert r1.json()["human_review_required"] is True

        # Case 2: Insufficient retry budget -> skipped (exactly 1 call total).
        calls["n"] = 0
        cfg_tight = AIServiceSettings(
            _env_file=None,
            OLLAMA_MODEL="qwen3:4b",
            AI_SYSTEM_PROMPT_VERSION="v1.3",
            OLLAMA_WARMUP_ON_STARTUP=False,
            AI_REQUEST_DEADLINE_SECONDS=4.2,
            AI_MIN_RETRY_BUDGET_SECONDS=10.0,
            AI_MAX_NARRATIVE_RETRIES=1,
        )
        client2 = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3:4b", transport=httpx.MockTransport(always_bad))
        app2 = create_app(settings=cfg_tight, ollama_client=client2)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app2), base_url="http://testserver") as api:
            r2 = await api.post("/analyze", json=_req())
        assert calls["n"] == 1
        assert "AI_NARRATIVE_FALLBACK" in r2.json()["reason_codes"]

    asyncio.run(run())
