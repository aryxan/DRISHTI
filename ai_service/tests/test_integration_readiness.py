"""Phase 11B automated integration-readiness regression tests (offline & deterministic)."""

import ast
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


def _load(filename: str) -> dict[str, dict[str, Any]]:
    doc = json.loads((MOCKS_DIR / filename).read_text(encoding="utf-8"))
    return {s["scenario_id"]: s["payload"] for s in doc["scenarios"]}


def _settings(**overrides: Any) -> AIServiceSettings:
    defaults: dict[str, Any] = {
        "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
        "OLLAMA_MODEL": "test-local-llm",
        "OLLAMA_TIMEOUT_SECONDS": 2.0,
        "OLLAMA_WARMUP_ON_STARTUP": False,
        "AI_MAX_CONCURRENT_INFERENCE": 1,
    }
    defaults.update(overrides)
    return AIServiceSettings(**defaults)


def _mock_client(handler: Any) -> OllamaClient:
    return OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="test-local-llm",
        timeout_seconds=2.0,
        transport=httpx.MockTransport(handler),
    )


def _ok_resp(
    summary: str = "Validated incident analysis summary.",
    explanation: str = "Deterministic scoring completed under provisional policy.",
    recommended_review: str = "Verify camera feed and apply operator judgment.",
) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "model": "test-local-llm",
            "message": {
                "role": "assistant",
                "content": json.dumps(
                    {
                        "summary": summary,
                        "explanation": explanation,
                        "recommended_review": recommended_review,
                    }
                ),
            },
            "done_reason": "stop",
        },
    )


def test_normal_high_priority_duplicate_and_unknown_event_workflows() -> None:
    p4 = _load("phase4_feature_fixtures.json")
    cv = _load("cv_events.json")

    # 1. Normal scenario (< 70, conf=0.91 >= 0.6, known event_type) -> human_review=False
    normal_ev = p4["p4_01_loitering_minimal_metadata"]
    # 2. High-priority scenario (>= 70 with verified multi-cam association) -> 90.0, human_review=True
    hp_a = dict(p4["p4_03_zero_duration_boundary"], duration_sec=120.0, confidence=0.95)
    hp_b = dict(hp_a, event_id="evt-hp-b", camera_id="cam-east-03b")
    # 3. Duplicate replay scenario -> deduplicated, no score inflation, no fake multi-cam
    dup_a = cv["cv_01_loitering_standard"]
    dup_b = cv["cv_08_duplicate_event_id_replay"]
    # 4. Unknown event_type -> conservative non-zero score, human_review=True
    unk_ev = dict(normal_ev, event_id="evt-unk-1", event_type="unseen_behavior_phase11b")

    cases = [
        (
            "normal",
            lambda req: build_features_from_cv_events(
                [normal_ev],
                incident_id=req.incident_id,
                zone_risk_map={"zone-north-gate": ("perimeter", 0.6)},
            ),
            False,
            lambda d: 0.0 < d["threat_score"] < 70.0 and "ZONE_LOITERING" in d["reason_codes"],
        ),
        (
            "high_priority",
            lambda req: build_features_from_cv_events(
                [hp_a, hp_b],
                incident_id=req.incident_id,
                zone_risk_map={"zone-east-restricted": ("restricted", 1.0)},
                camera_fov_groups={
                    "cam-east-03": frozenset({"fov-east"}),
                    "cam-east-03b": frozenset({"fov-east"}),
                },
                verified_event_associations=[(hp_a["event_id"], hp_b["event_id"])],
            ),
            True,
            lambda d: d["threat_score"] == 90.0 and "HIGH_REVIEW_PRIORITY" in d["reason_codes"],
        ),
        (
            "duplicate",
            lambda req: build_features_from_cv_events(
                [dup_a, dup_b],
                incident_id=req.incident_id,
                zone_risk_map={"zone-north-gate": ("perimeter", 0.6)},
            ),
            False,
            lambda d: "DUPLICATE_EVENT_ID_DEDUPED" in d["reason_codes"]
            and "MULTI_CAM_CORROBORATED" not in d["reason_codes"],
        ),
        (
            "unknown_type",
            lambda req: build_features_from_cv_events(
                [unk_ev],
                incident_id=req.incident_id,
                zone_risk_map={"zone-north-gate": ("perimeter", 0.6)},
            ),
            True,
            lambda d: d["threat_score"] > 0.0 and "UNKNOWN_EVENT_TYPE" in d["reason_codes"],
        ),
    ]

    async def _run() -> None:
        for name, builder, expected_hr, check_fn in cases:
            app = create_app(
                settings=_settings(),
                ollama_client=_mock_client(lambda req: _ok_resp()),
                feature_builder_fn=builder,
            )
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://testserver",
            ) as client:
                resp = await client.post(
                    "/analyze",
                    json={"incident_id": f"inc-11b-{name}", "event_ids": ["evt-ref-1"]},
                )
                assert resp.status_code == 200, f"{name}: {resp.text}"
                data = resp.json()
                assert set(data.keys()) == EXPECTED_10_FIELDS
                assert data["human_review_required"] is expected_hr, name
                assert check_fn(data), f"{name}: {data}"
                # Cross-validate against backend schema
                BackendAIAnalyzeResponse.model_validate(data)

    asyncio.run(_run())


@pytest.mark.parametrize(
    ("threat_score", "confidence", "expected_hr"),
    [
        (69.99, 0.60, False),
        (70.00, 0.99, True),
        (10.00, 0.59, True),
        (0.00, 0.00, True),
    ],
)
def test_response_score_and_confidence_boundaries(
    threat_score: float,
    confidence: float,
    expected_hr: bool,
) -> None:
    payload = {
        "incident_id": "inc-bnd",
        "model_name": "qwen2.5:3b",
        "system_prompt_version": "v1.0",
        "summary": "Boundary test summary.",
        "explanation": "Boundary test explanation.",
        "recommended_review": "Review.",
        "threat_score": threat_score,
        "confidence": confidence,
        "reason_codes": [],
        "human_review_required": False,
    }
    ai_r = AIAnalyzeResponse.model_validate(payload)
    be_r = BackendAIAnalyzeResponse.model_validate(payload)
    assert ai_r.human_review_required is expected_hr
    assert be_r.human_review_required is expected_hr


def test_invalid_osint_payloads_rejected_with_422() -> None:
    app = create_app(
        settings=_settings(),
        ollama_client=_mock_client(lambda req: _ok_resp()),
    )
    bad_osint_items = [
        {"source_id": "s1", "source_name": "n", "retrieved_at": "2026-12-24T00:00:00Z", "reliability": 0.5},  # missing summary
        {"source_id": "s1", "source_name": "n", "retrieved_at": "not-a-date", "reliability": 0.5, "summary": "x"},
        {"source_id": "s1", "source_name": "n", "retrieved_at": "2026-12-24T00:00:00Z", "reliability": False, "summary": "x"},
        {"source_id": "s1", "source_name": "n", "retrieved_at": "2026-12-24T00:00:00Z", "reliability": 1.2, "summary": "x"},
        {"source_id": "s1", "source_name": "n", "retrieved_at": "2026-12-24T00:00:00Z", "reliability": 0.5, "summary": "x", "extra": 1},
    ]

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            for item in bad_osint_items:
                resp = await client.post(
                    "/analyze",
                    json={"incident_id": "inc-bad-osint", "event_ids": ["e1"], "osint_context": [item]},
                )
                assert resp.status_code == 422, f"Expected 422 for {item}, got {resp.status_code}"

    asyncio.run(_run())


def test_offline_ml_models_strictly_isolated_from_runtime_service() -> None:
    ai_dir = REPO_ROOT / "ai_service"
    forbidden = {"xgboost", "sklearn", "shap", "pandas", "numpy", "pyarrow", "matplotlib", "scipy", "sqlalchemy"}
    for py in sorted(ai_dir.glob("*.py")):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden, f"{py.name} imports {alias.name}"
                    assert "experiments" not in alias.name, f"{py.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden, f"{py.name} imports {node.module}"
                assert "experiments" not in node.module, f"{py.name} imports {node.module}"
