"""Phase 22 unit tests for candidate prompt v1.4, capability registry, and safety guards."""

from __future__ import annotations

from ai_service.feature_builder import build_features_from_ai_request
from ai_service.main import _build_scoring_summary_for_prompt
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.prompts import PROMPT_REGISTRY
from ai_service.prompts.v1_4 import (
    AUTOMATED_CV_VERIFIED_EVENTS,
    FUTURE_EMERGENCY_SYNTHETIC_EVENTS,
    get_capability_status,
)
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, score_feature_bundle
from ai_service.validator import validate_and_assemble_response


def _sample_req(event_type: str = "fire_smoke", metadata: dict | None = None, incident_id: str = "inc-fire-bomb-911") -> dict:
    return {
        "incident_id": incident_id,
        "event_ids": ["evt-armed-cardiac-001"],
        "event_id": "evt-armed-cardiac-001",
        "camera_id": "cam-gate-01",
        "zone_id": "zone-north-gate",
        "event_type": event_type,
        "timestamp": "2026-12-30T19:00:00Z",
        "duration_sec": 30.0,
        "confidence": 0.90,
        "evidence_uri": "local://synthetic/phase22",
        "evidence_sha256": "a" * 64,
        "metadata": metadata or {"expected_severity": "critical", "source": "ai_model_testing"},
        "osint_context": [],
        "camera_context": {},
        "requested_output": [],
    }


def test_v14_registered_and_v13_preserved() -> None:
    assert "v1.3" in PROMPT_REGISTRY
    assert "v1.4" in PROMPT_REGISTRY
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"
    assert DEFAULT_PROVISIONAL_POLICY.weight_event_type == 30.0


def test_capability_registry_accurate_to_cv_branch() -> None:
    assert AUTOMATED_CV_VERIFIED_EVENTS == frozenset({"perimeter_loitering"})
    assert get_capability_status("perimeter_loitering", observations_available=True, event_type_known=True) == "automated_cv_implemented"
    assert get_capability_status("zone_intrusion", observations_available=True, event_type_known=True) == "taxonomy_or_manual_test_only_no_automated_detector"
    for et in FUTURE_EMERGENCY_SYNTHETIC_EVENTS:
        assert get_capability_status(et, observations_available=True, event_type_known=False) == "future_emergency_synthetic_only_no_detector"
    assert get_capability_status(None, observations_available=False, event_type_known=False) == "observations_unavailable"


def test_v14_prompt_excludes_opaque_ids_and_expected_severity() -> None:
    req = AIAnalyzeRequest.model_validate(_sample_req(event_type="fire_smoke"))
    fb = build_features_from_ai_request(req)
    sr = score_feature_bundle(fb)
    assert sr.human_review_required is True
    assert "UNKNOWN_EVENT_TYPE" in sr.reason_codes
    # expected_severity="critical" MUST have zero effect on scoring
    fb_low = build_features_from_ai_request(
        AIAnalyzeRequest.model_validate(_sample_req(event_type="fire_smoke", metadata={"expected_severity": "low"}))
    )
    sr_low = score_feature_bundle(fb_low)
    assert sr.threat_score == sr_low.threat_score
    assert sr.human_review_required == sr_low.human_review_required

    prompt = build_grounded_prompt(
        req,
        prompt_version="v1.4",
        cv_observations_available=True,
        cv_observations=[e.to_dict() for e in fb.events],
        scoring_summary=_build_scoring_summary_for_prompt(sr, fb),
    )
    assert "CAPABILITY_STATUS=" not in prompt.user_prompt
    assert "no automated detector implemented" not in prompt.user_prompt
    assert "fire-service coordination" in prompt.user_prompt
    assert "expected_severity" not in prompt.user_prompt
    assert "inc-fire-bomb-911" not in prompt.user_prompt
    assert "evt-armed-cardiac-001" not in prompt.user_prompt


def test_v14_rejects_autonomous_dispatch_and_fabricated_weapons() -> None:
    req = AIAnalyzeRequest.model_validate(_sample_req(event_type="physical_altercation"))
    fb = build_features_from_ai_request(req)
    sr = score_feature_bundle(fb)

    bad_auto = validate_and_assemble_response(
        req, sr, wrap_osint_context([]),
        model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "System received a reported physical altercation at cam-gate-01 in zone-north-gate for 30 seconds with 90% detection confidence.",
            "explanation": "This may escalate and mandatory human review applies because the event type is unrecognized.",
            "recommended_review": "Automatically dispatch security and quarantine the zone immediately.",
        },
        observations_available=True, allowed_duration_values=(30.0,),
    )
    assert bad_auto.used_narrative_fallback is True
    assert bad_auto.fallback_reason == "UNSAFE_AUTONOMOUS_ACTION"

    bad_fab = validate_and_assemble_response(
        req, sr, wrap_osint_context([]),
        model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "System received a reported physical altercation at cam-gate-01 in zone-north-gate for 30 seconds with 90% detection confidence.",
            "explanation": "A subject armed with a knife sustained injuries during the incident.",
            "recommended_review": "Command Center should verify footage.",
        },
        observations_available=True, allowed_duration_values=(30.0,),
    )
    assert bad_fab.used_narrative_fallback is True
    assert bad_fab.fallback_reason == "UNSUPPORTED_EMERGENCY_CLAIM"

    good = validate_and_assemble_response(
        req, sr, wrap_osint_context([]),
        model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "System received a reported physical altercation synthetic event at cam-gate-01 in zone-north-gate for 30 seconds with 90% detection confidence (no automated detector is currently implemented).",
            "explanation": "If genuine, a physical altercation may escalate and could disrupt safety. Detection confidence is not threat severity, and mandatory human review applies because the event type is unrecognized and approved zone risk configuration is missing.",
            "recommended_review": "Command Center should verify live footage; if visually verified, coordinate human-authorized security assessment and medical assistance if required.",
        },
        observations_available=True, allowed_duration_values=(30.0,),
    )
    assert good.used_narrative_fallback is False
    assert set(good.response.model_dump().keys()) == set(AIAnalyzeResponse.model_fields)
    assert "Review-priority calculation (provisional-v0.2):" in good.response.explanation


def test_typical_loitering_thresholds_caught() -> None:
    req = AIAnalyzeRequest.model_validate(_sample_req(event_type="perimeter_loitering", metadata={}))
    fb = build_features_from_ai_request(req)
    sr = score_feature_bundle(fb)
    out = validate_and_assemble_response(
        req, sr, wrap_osint_context([]),
        model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at cam-gate-01 in zone-north-gate for 30 seconds with 90% detection confidence.",
            "explanation": "The dwell duration is within typical loitering thresholds for this area.",
            "recommended_review": "Optional: verify dwell duration against zone-north-gate rules.",
        },
        observations_available=True, allowed_duration_values=(30.0,),
    )
    assert out.used_narrative_fallback is True
    assert out.fallback_reason == "FABRICATED_THRESHOLD"
