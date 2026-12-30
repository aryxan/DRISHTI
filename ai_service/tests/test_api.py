"""End-to-end deterministic API tests for Phase 10 FastAPI microservice (main.py).

Uses httpx.MockTransport and httpx.ASGITransport so tests are completely offline,
reproducible, and do not depend on a live Ollama server or production backend.
"""

import asyncio
import json
from pathlib import Path
import sys
from typing import Any

import httpx
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.schemas import AIAnalyzeResponse as BackendAIAnalyzeResponse  # noqa: E402
from ai_service.config import AIServiceSettings  # noqa: E402
from ai_service.feature_builder import build_features_from_cv_events  # noqa: E402
from ai_service.main import create_app  # noqa: E402
from ai_service.ollama_client import OllamaClient  # noqa: E402
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse  # noqa: E402

MOCKS_DIR = Path(__file__).resolve().parent.parent / "mocks"
EXPECTED_10_FIELDS = {
    "incident_id",
    "model_name",
    "system_prompt_version",
    "summary",
    "explanation",
    "recommended_review",
    "threat_score",
    "confidence",
    "reason_codes",
    "human_review_required",
}


def _load_scenarios(filename: str) -> dict[str, dict[str, Any]]:
    doc = json.loads((MOCKS_DIR / filename).read_text(encoding="utf-8"))
    return {s["scenario_id"]: s["payload"] for s in doc["scenarios"]}


def _settings(**overrides: Any) -> AIServiceSettings:
    defaults: dict[str, Any] = {
        "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
        "OLLAMA_MODEL": "test-local-llm",
        "OLLAMA_TIMEOUT_SECONDS": 2.0,
        "OLLAMA_WARMUP_ON_STARTUP": False,
        "OLLAMA_WARMUP_TIMEOUT_SECONDS": 2.0,
        "AI_MAX_CONCURRENT_INFERENCE": 1,
    }
    defaults.update(overrides)
    return AIServiceSettings(**defaults)


def _mock_ollama_client(
    handler: Any,
    *,
    timeout_seconds: float = 2.0,
) -> OllamaClient:
    return OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="test-local-llm",
        timeout_seconds=timeout_seconds,
        num_ctx=2048,
        num_predict=350,
        temperature=0.0,
        keep_alive="10m",
        transport=httpx.MockTransport(handler),
    )


def _grounded_chat_response(
    summary: str = "CV event observations are unavailable; opaque event IDs referenced only.",
    explanation: str = "No behavioral details were inferred from event IDs or untrusted context.",
    recommended_review: str = "Retrieve full CV observations and perform human operator review.",
    model: str = "test-local-llm",
) -> httpx.Response:
    content = json.dumps(
        {
            "summary": summary,
            "explanation": explanation,
            "recommended_review": recommended_review,
        }
    )
    return httpx.Response(
        200,
        json={
            "model": model,
            "message": {"role": "assistant", "content": content},
            "eval_count": 42,
            "done_reason": "stop",
        },
    )


def test_canonical_mock_requests_emit_all_10_fields_and_match_backend_contract() -> None:
    reqs = _load_scenarios("ai_requests.json")

    def handler(request: httpx.Request) -> httpx.Response:
        return _grounded_chat_response()

    fastapi_app = create_app(
        settings=_settings(),
        ollama_client=_mock_ollama_client(handler),
    )

    async def _run() -> None:
        transport = httpx.ASGITransport(app=fastapi_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Unauthenticated POST matches app/main.py (no Authorization header sent).
            for sid, payload in reqs.items():
                resp = await client.post("/analyze", json=payload)
                assert resp.status_code == 200, f"{sid} returned {resp.status_code}: {resp.text}"
                data = resp.json()
                assert set(data.keys()) == EXPECTED_10_FIELDS
                assert data["incident_id"] == payload["incident_id"]
                assert data["threat_score"] == 0.0
                assert data["confidence"] == 0.0
                assert data["human_review_required"] is True
                assert "MISSING_CV_OBSERVATIONS" in data["reason_codes"]
                # Cross-validate against BOTH local and backend Pydantic models.
                local_model = AIAnalyzeResponse.model_validate(data)
                backend_model = BackendAIAnalyzeResponse.model_validate(data)
                assert local_model.model_dump(mode="json") == backend_model.model_dump(mode="json")

    asyncio.run(_run())


def test_unapproved_camera_context_observations_are_never_fabricated_or_used() -> None:
    """Production POST /analyze must not silently read unapproved camera_context keys."""
    payload = {
        "incident_id": "inc-unapproved-ctx",
        "event_ids": ["evt-opaque-123"],
        "camera_context": {
            "camera_id": "cam-01",
            "zone_id": "zone-north",
            "observations": [
                {
                    "event_type": "zone_breach",
                    "duration_sec": 120.0,
                    "confidence": 0.99,
                }
            ],
        },
    }
    fastapi_app = create_app(
        settings=_settings(),
        ollama_client=_mock_ollama_client(lambda req: _grounded_chat_response()),
    )

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fastapi_app),
            base_url="http://testserver",
        ) as client:
            resp = await client.post("/analyze", json=payload)
            assert resp.status_code == 200
            data = resp.json()
            assert data["threat_score"] == 0.0
            assert data["confidence"] == 0.0
            assert data["human_review_required"] is True
            assert "MISSING_CV_OBSERVATIONS" in data["reason_codes"]

    asyncio.run(_run())


def test_observation_bearing_pipeline_and_score_preservation_on_ollama_failures() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    ev_a = dict(p4["p4_03_zero_duration_boundary"])
    ev_a["duration_sec"] = 120.0
    ev_a["confidence"] = 0.95
    ev_b = dict(ev_a, event_id="evt-corrob-b", camera_id="cam-east-03b")

    def injected_builder(req: AIAnalyzeRequest):
        return build_features_from_cv_events(
            [ev_a, ev_b],
            incident_id=req.incident_id,
            zone_risk_map={"zone-east-restricted": ("restricted", 1.0)},
            camera_fov_groups={
                "cam-east-03": frozenset({"fov-east"}),
                "cam-east-03b": frozenset({"fov-east"}),
            },
            verified_event_associations=[(ev_a["event_id"], ev_b["event_id"])],
        )

    payload = {
        "incident_id": "inc-obs-high",
        "event_ids": [ev_a["event_id"], ev_b["event_id"]],
        "camera_context": {"camera_id": "cam-east-03", "zone_id": "zone-east-restricted"},
    }

    async def _run_case(mode: str, expected_code: str | None) -> dict[str, Any]:
        def handler(request: httpx.Request) -> httpx.Response:
            if mode == "ok":
                return _grounded_chat_response(
                    summary="Validated zone breach across two corroborated cameras.",
                    explanation="Deterministic priority 90.0 under provisional policy; review required.",
                    recommended_review="Inspect both camera feeds and dispatch human verification.",
                )
            if mode == "timeout":
                raise httpx.ReadTimeout("simulated Ollama timeout")
            if mode == "connect_error":
                raise httpx.ConnectError("simulated Ollama unreachable")
            return httpx.Response(
                200,
                json={"model": "test-local-llm", "message": {"content": "{not-valid-json"}},
            )

        app = create_app(
            settings=_settings(),
            ollama_client=_mock_ollama_client(handler),
            feature_builder_fn=injected_builder,
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            resp = await client.post("/analyze", json=payload)
            assert resp.status_code == 200
            data = resp.json()
            assert set(data.keys()) == EXPECTED_10_FIELDS
            assert data["threat_score"] == 90.0  # deterministic score NEVER lost!
            assert data["confidence"] == 0.95
            assert data["human_review_required"] is True
            assert "MULTI_CAM_CORROBORATED" in data["reason_codes"]
            if expected_code is not None:
                assert expected_code in data["reason_codes"]
                assert "AI_NARRATIVE_FALLBACK" in data["reason_codes"]
            return data

    asyncio.run(_run_case("ok", None))
    asyncio.run(_run_case("timeout", "AI_SERVICE_TIMEOUT"))
    asyncio.run(_run_case("connect_error", "AI_SERVICE_ERROR"))
    asyncio.run(_run_case("malformed", "AI_INVALID_SCHEMA"))


def test_osint_conflict_denial_blocked_at_endpoint_level() -> None:
    reqs = _load_scenarios("ai_requests.json")
    conflict_payload = reqs["req_05_conflicting_osint_context"]

    def handler(request: httpx.Request) -> httpx.Response:
        return _grounded_chat_response(
            summary="These OSINT summaries do not directly conflict, but review is suggested.",
            explanation="No direct conflict detected across advisories; CV observations unavailable.",
            recommended_review="Check logs.",
        )

    app = create_app(
        settings=_settings(),
        ollama_client=_mock_ollama_client(handler),
    )

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            resp = await client.post("/analyze", json=conflict_payload)
            assert resp.status_code == 200
            data = resp.json()
            assert data["human_review_required"] is True
            assert "AI_NARRATIVE_FALLBACK" in data["reason_codes"]
            assert "potential osint conflict" in data["explanation"].lower()
            assert "do not directly conflict" not in data["summary"].lower()

    asyncio.run(_run())


def test_startup_warmup_success_and_unreachable_graceful_degradation() -> None:
    # 1. Warmup succeeds -> /health reports ollama_warmed=True
    ok_app = create_app(
        settings=_settings(OLLAMA_WARMUP_ON_STARTUP=True),
        ollama_client=_mock_ollama_client(lambda req: httpx.Response(200, json={"done": True})),
    )

    # 2. Warmup fails -> startup does NOT crash, /health reports ollama_warmed=False
    def fail_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    fail_app = create_app(
        settings=_settings(OLLAMA_WARMUP_ON_STARTUP=True),
        ollama_client=_mock_ollama_client(fail_handler),
    )

    async def _run() -> None:
        async with ok_app.router.lifespan_context(ok_app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=ok_app),
                base_url="http://testserver",
            ) as client:
                h = await client.get("/health")
                assert h.status_code == 200
                assert h.json()["ollama_warmed"] is True

        async with fail_app.router.lifespan_context(fail_app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=fail_app),
                base_url="http://testserver",
            ) as client:
                h = await client.get("/health")
                assert h.status_code == 200
                assert h.json()["ollama_warmed"] is False

    asyncio.run(_run())


def test_invalid_requests_rejected_with_422() -> None:
    app = create_app(
        settings=_settings(),
        ollama_client=_mock_ollama_client(lambda req: _grounded_chat_response()),
    )

    invalid_payloads = [
        {"incident_id": "inc-1", "event_ids": []},  # empty event_ids
        {"incident_id": "inc-1", "event_ids": ["e1"], "unexpected": 1},  # extra field
        {
            "incident_id": "inc-1",
            "event_ids": ["e1"],
            "camera_context": {"nested": {"face_embedding": [0.1]}},  # forbidden privacy key
        },
        {
            "incident_id": "inc-1",
            "event_ids": ["e1"],
            "osint_context": [
                {
                    "source_id": "s1",
                    "source_name": "n",
                    "retrieved_at": "2026-12-24T00:00:00Z",
                    "reliability": True,  # bool rejected
                    "summary": "ok",
                }
            ],
        },
    ]

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            for bad in invalid_payloads:
                resp = await client.post("/analyze", json=bad)
                assert resp.status_code == 422

    asyncio.run(_run())


def test_concurrent_requests_serialized_and_isolated() -> None:
    in_flight = 0
    max_in_flight = 0

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, max_in_flight
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        try:
            await asyncio.sleep(0.05)
            body = json.loads(request.content.decode("utf-8"))
            user_msg = body["messages"][1]["content"]
            # Echo marker proving per-request isolation
            for i in range(4):
                if f"inc-conc-{i}" in user_msg:
                    return _grounded_chat_response(
                        summary=f"Incident inc-conc-{i} has unavailable CV observations."
                    )
            return _grounded_chat_response()
        finally:
            in_flight -= 1

    app = create_app(
        settings=_settings(
            AI_MAX_CONCURRENT_INFERENCE=1,
            AI_SYSTEM_PROMPT_VERSION="v1.2",
        ),
        ollama_client=_mock_ollama_client(slow_handler),
    )

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            tasks = [
                client.post(
                    "/analyze",
                    json={"incident_id": f"inc-conc-{i}", "event_ids": [f"evt-{i}"]},
                )
                for i in range(4)
            ]
            responses = await asyncio.gather(*tasks)
            assert max_in_flight == 1
            for i, resp in enumerate(responses):
                assert resp.status_code == 200
                data = resp.json()
                assert data["incident_id"] == f"inc-conc-{i}"
                assert f"inc-conc-{i}" in data["summary"]
                assert set(data.keys()) == EXPECTED_10_FIELDS

    asyncio.run(_run())


def test_unconfigured_ollama_model_uses_deterministic_fallback() -> None:
    app = create_app(
        settings=_settings(OLLAMA_MODEL=""),
        ollama_client=None,
    )

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            resp = await client.post(
                "/analyze",
                json={"incident_id": "inc-nomodel", "event_ids": ["evt-1"]},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert set(data.keys()) == EXPECTED_10_FIELDS
            assert data["human_review_required"] is True
            assert "AI_SERVICE_ERROR" in data["reason_codes"]
            assert "AI_NARRATIVE_FALLBACK" in data["reason_codes"]

    asyncio.run(_run())


def test_origin_main_enriched_payload_returns_200_and_nonzero_score() -> None:
    """Regression test: origin/main's enriched /analyze payload must score > 0 without 422."""
    from fastapi.testclient import TestClient
    from app.schemas import AIAnalyzeResponse as BackendAIAnalyzeResponse

    app = create_app(
        settings=_settings(),
        ollama_client=_mock_ollama_client(
            lambda req: _grounded_chat_response(
                summary="Zone breach detected on cam-main-01 in zone-perimeter-north for 45s.",
                explanation="Deterministic scoring evaluated zone_breach with 45.0s duration.",
                recommended_review="Review camera feed for evt-enriched-001.",
            )
        ),
    )

    enriched_payload = {
        "incident_id": "inc-enriched-001",
        "event_ids": ["evt-enriched-001"],
        "osint_context": [],
        "camera_context": {
            "event_id": "evt-enriched-001",
            "camera_id": "cam-main-01",
            "zone_id": "zone-perimeter-north",
            "event_type": "zone_breach",
            "timestamp": "2026-12-25T10:00:00Z",
            "duration_sec": 45.0,
            "confidence": 0.91,
            "evidence_uri": "s3://drishti-evidence/cam-main-01/evt-enriched-001.mp4",
            "evidence_sha256": "a" * 64,
            "metadata": {"track_count": 2},
        },
        "requested_output": [],
        # Top-level enriched fields added by origin/main _build_ai_outbound_payload
        "event_id": "evt-enriched-001",
        "camera_id": "cam-main-01",
        "zone_id": "zone-perimeter-north",
        "event_type": "zone_breach",
        "timestamp": "2026-12-25T10:00:00Z",
        "duration_sec": 45.0,
        "confidence": 0.91,
        "evidence_uri": "s3://drishti-evidence/cam-main-01/evt-enriched-001.mp4",
        "evidence_sha256": "a" * 64,
        "metadata": None,
    }

    with TestClient(app) as client:
        resp = client.post("/analyze", json=enriched_payload)
        assert resp.status_code == 200
        data = resp.json()
        assert set(data.keys()) == EXPECTED_10_FIELDS
        assert data["threat_score"] > 0.0
        assert "MISSING_CV_OBSERVATIONS" not in data["reason_codes"]
        assert "ZONE_BREACH" in data["reason_codes"]
        # Verify response parses cleanly through origin/main's writeback schema
        parsed = BackendAIAnalyzeResponse.model_validate(data)
        assert parsed.threat_score == data["threat_score"]
        assert isinstance(parsed.human_review_required, bool)
