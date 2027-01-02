"""Phase 12D regression tests: prompt v1.1 deduplication, bounded deadline/queue, and narrative consistency."""

import asyncio
import json
from pathlib import Path
import sys
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.config import AIServiceSettings  # noqa: E402
from ai_service.feature_builder import build_features_from_ai_request  # noqa: E402
from ai_service.main import create_app  # noqa: E402
from ai_service.ollama_client import OllamaClient  # noqa: E402
from ai_service.osint_wrapper import wrap_osint_context  # noqa: E402
from ai_service.prompt_builder import build_grounded_prompt  # noqa: E402
from ai_service.schemas import AIAnalyzeRequest  # noqa: E402
from ai_service.threat_engine import score_feature_bundle  # noqa: E402
from ai_service.validator import validate_narrative_grounding  # noqa: E402

ARYAN_INTRUSION = {
    "incident_id": "inc-intrusion-001",
    "event_ids": ["evt-cam-mobile-01-0001"],
    "osint_context": [],
    "camera_context": {
        "event_id": "evt-cam-mobile-01-0001",
        "camera_id": "CAM-MOBILE-01",
        "zone_id": "ZONE-ENTRY-A",
        "event_type": "intrusion",
        "timestamp": "2026-12-25T10:00:00Z",
        "duration_sec": 18.5,
        "confidence": 0.93,
        "evidence_uri": "s3://drishti-evidence/CAM-MOBILE-01/evt-cam-mobile-01-0001.mp4",
        "evidence_sha256": "b" * 64,
        "metadata": {"track_count": 2, "zone_tier": "restricted"},
    },
    "requested_output": [],
    "event_id": "evt-cam-mobile-01-0001",
    "camera_id": "CAM-MOBILE-01",
    "zone_id": "ZONE-ENTRY-A",
    "event_type": "intrusion",
    "timestamp": "2026-12-25T10:00:00Z",
    "duration_sec": 18.5,
    "confidence": 0.93,
    "evidence_uri": "s3://drishti-evidence/CAM-MOBILE-01/evt-cam-mobile-01-0001.mp4",
    "evidence_sha256": "b" * 64,
    "metadata": {"track_count": 2, "zone_tier": "restricted"},
}


def test_v1_1_prompt_deduplicates_payload_and_preserves_osint_fencing() -> None:
    payload = dict(
        ARYAN_INTRUSION,
        osint_context=[
            {
                "source_id": "osint-1",
                "source_name": "Advisory",
                "retrieved_at": "2026-12-25T09:45:00Z",
                "reliability": 0.8,
                "summary": "Scheduled maintenance near ENTRY-A.",
            }
        ],
    )
    req = AIAnalyzeRequest.model_validate(payload)
    fb = build_features_from_ai_request(req)
    sr = score_feature_bundle(fb)
    obs = [e.to_dict() for e in fb.events]
    sc = {
        "policy_version": sr.policy_version,
        "threat_score": sr.threat_score,
        "analysis_confidence": sr.analysis_confidence,
        "analysis_completeness_score": sr.analysis_completeness_score,
        "cv_detection_confidence": sr.cv_detection_confidence,
        "reason_codes": list(sr.reason_codes),
        "human_review_required": sr.human_review_required,
        "missing_features": list(sr.missing_features),
    }
    p10 = build_grounded_prompt(
        req, prompt_version="v1.0", cv_observations_available=True, cv_observations=obs, scoring_summary=sc
    )
    p11 = build_grounded_prompt(
        req, prompt_version="v1.1", cv_observations_available=True, cv_observations=obs, scoring_summary=sc
    )

    assert len(p11.system_prompt) < len(p10.system_prompt)
    assert len(p11.user_prompt) < len(p10.user_prompt) * 0.6
    # Unnecessary/duplicate fields excluded from v1.1 prompt
    assert "s3://drishti-evidence" not in p11.user_prompt
    assert "b" * 64 not in p11.user_prompt
    assert "zone_tier" not in p11.user_prompt
    # Essential behavioral facts & untrusted OSINT fence preserved
    assert "CAM-MOBILE-01" in p11.user_prompt
    assert "18.5" in p11.user_prompt
    assert "<untrusted_osint_context" in p11.user_prompt
    assert "Scheduled maintenance near ENTRY-A." in p11.user_prompt


def test_deterministic_scoring_recognizes_aryan_intrusion_payload() -> None:
    req = AIAnalyzeRequest.model_validate(ARYAN_INTRUSION)
    fb = build_features_from_ai_request(req)
    sr = score_feature_bundle(fb)
    assert sr.threat_score == 33.85
    assert sr.analysis_confidence == 0.837
    assert sr.cv_detection_confidence == 0.93
    assert sr.human_review_required is True
    assert "ZONE_BREACH" in sr.reason_codes
    assert "UNKNOWN_EVENT_TYPE" not in sr.reason_codes
    assert "ZONE_CONFIG_MISSING" in sr.reason_codes


def test_review_flag_contradiction_and_observed_no_activity_guards() -> None:
    # 1. human_review_required=False contradicted by prose claiming mandatory review
    zb = dict(ARYAN_INTRUSION, event_type="perimeter_loitering", duration_sec=45.0, confidence=0.91)
    zb["camera_context"] = dict(ARYAN_INTRUSION["camera_context"], event_type="perimeter_loitering", duration_sec=45.0, confidence=0.91)
    req_zb = AIAnalyzeRequest.model_validate(zb)
    sr_zb = score_feature_bundle(build_features_from_ai_request(req_zb))
    assert sr_zb.human_review_required is False

    bad = {
        "summary": "Perimeter loitering detected for 45s.",
        "explanation": "The incident is flagged for human review due to missing fields.",
        "recommended_review": "Review logs.",
    }
    res_bad = validate_narrative_grounding(bad, req_zb, sr_zb, wrap_osint_context([]), observations_available=True)
    assert res_bad.is_grounded is False
    assert "REVIEW_FLAG_CONTRADICTION" in res_bad.violations

    soft_ok = {
        "summary": "Perimeter loitering detected for 45s.",
        "explanation": "Zone configuration is missing; corroboration is unavailable.",
        "recommended_review": "Recommended that human reviewers verify camera logs.",
    }
    res_ok = validate_narrative_grounding(soft_ok, req_zb, sr_zb, wrap_osint_context([]), observations_available=True)
    assert res_ok.is_grounded is True

    # 2. "observed no activity" rejected when observations_available=False
    req_min = AIAnalyzeRequest(incident_id="inc-min", event_ids=["evt-weapon-99"])
    sr_min = score_feature_bundle(build_features_from_ai_request(req_min))
    no_act = {
        "summary": "Camera observed no activity; CV observations unavailable.",
        "explanation": "Missing observations.",
        "recommended_review": "Check logs.",
    }
    r_na = validate_narrative_grounding(no_act, req_min, sr_min, wrap_osint_context([]), observations_available=False)
    assert r_na.is_grounded is False
    assert "FALSE_NO_CAMERA_CAPTURE" in r_na.violations


def test_bounded_queue_and_service_deadline_preserve_deterministic_score() -> None:
    async def slow_handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.5)
        return httpx.Response(
            200,
            json={
                "model": "test-local-llm",
                "message": {
                    "content": json.dumps(
                        {
                            "summary": "Zone breach detected.",
                            "explanation": "Deterministic scoring applied.",
                            "recommended_review": "Verify feed.",
                        }
                    )
                },
                "done_reason": "stop",
            },
        )

    settings = AIServiceSettings(
        OLLAMA_BASE_URL="http://127.0.0.1:11434",
        OLLAMA_MODEL="test-local-llm",
        OLLAMA_TIMEOUT_SECONDS=4.0,
        OLLAMA_WARMUP_ON_STARTUP=False,
        AI_SYSTEM_PROMPT_VERSION="v1.1",
        AI_SCORING_POLICY_VERSION="provisional-v0.2",
        AI_MAX_CONCURRENT_INFERENCE=1,
        AI_REQUEST_DEADLINE_SECONDS=0.65,
        AI_MAX_QUEUE_DEPTH=1,
    )
    client = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="test-local-llm",
        timeout_seconds=4.0,
        transport=httpx.MockTransport(slow_handler),
    )
    app = create_app(settings=settings, ollama_client=client)

    async def _run() -> None:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as c:
            tasks = [
                c.post("/analyze", json=dict(ARYAN_INTRUSION, incident_id=f"inc-q-{i}"))
                for i in range(4)
            ]
            resps = await asyncio.gather(*tasks)
            bodies = [r.json() for r in resps]
            assert all(r.status_code == 200 for r in resps)
            # Every request preserves exact deterministic score & confidence
            assert all(b["threat_score"] == 33.85 for b in bodies)
            assert all(b["confidence"] == 0.837 for b in bodies)
            assert all(b["human_review_required"] is True for b in bodies)
            # At least 2 requests shed/timed out via bounded queue/deadline
            assert sum(1 for b in bodies if "AI_SERVICE_TIMEOUT" in b["reason_codes"]) >= 2

    asyncio.run(_run())
