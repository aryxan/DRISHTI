"""Deterministic unit tests for Phase 5 explainable weighted threat_engine.py."""

import json
from pathlib import Path
import sys

import pytest
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.feature_builder import (  # noqa: E402
    build_features_from_ai_request,
    build_features_from_cv_events,
)
from ai_service.ollama_client import LLMNarrativeOutput  # noqa: E402
from ai_service.schemas import AIAnalyzeResponse  # noqa: E402
from ai_service.threat_engine import (  # noqa: E402
    DEFAULT_PROVISIONAL_POLICY,
    ScoringPolicy,
    combine_score_with_llm_narrative,
    score_feature_bundle,
    score_invalid_analysis,
)

MOCKS_DIR = Path(__file__).resolve().parent.parent / "mocks"


def _load_scenarios(filename: str) -> dict[str, dict]:
    doc = json.loads((MOCKS_DIR / filename).read_text(encoding="utf-8"))
    return {s["scenario_id"]: s["payload"] for s in doc["scenarios"]}


def test_policy_weights_must_sum_to_100() -> None:
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"
    with pytest.raises(ValueError, match="sum to 100.0"):
        ScoringPolicy(weight_event_type=50.0)


def test_deterministic_scoring_and_exact_contribution_sum() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    bundle = build_features_from_cv_events(
        [p4["p4_01_loitering_minimal_metadata"]],
        zone_risk_map={"zone-north-gate": ("perimeter", 0.6)},
    )
    r1 = score_feature_bundle(bundle)
    r2 = score_feature_bundle(bundle)

    assert r1.to_dict() == r2.to_dict()
    assert 0.0 <= r1.threat_score <= 100.0
    assert r1.is_calibrated_probability is False
    expected_sum = round(sum(c.weighted_points for c in r1.contributions), 2)
    assert r1.threat_score == expected_sum
    assert "ZONE_LOITERING" in r1.reason_codes
    assert "ZONE_SENSITIVITY_APPLIED" in r1.reason_codes
    # Distinct analysis_completeness_score vs cv_detection_confidence vs analysis_confidence
    assert 0.0 <= r1.analysis_completeness_score <= 1.0
    assert r1.analysis_completeness_score == 0.75  # event_type(30)+duration(25)+zone_risk(20) = 75/100
    assert r1.cv_detection_confidence == 0.91
    assert r1.analysis_confidence == 0.91
    assert r1.analysis_completeness_score != r1.cv_detection_confidence
    assert r1.human_review_required is False  # score < 70, conf=0.91 >= 0.6, known type


def test_score_boundaries_and_high_risk_human_review_trigger() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    ev_a = dict(p4["p4_03_zero_duration_boundary"])  # zone_breach, duration=0.0, conf=0.6
    # High-score case: zone_breach (30) + extended duration 120s (25) + high zone (20) + multi-cam (15) = 90.0
    ev_a["duration_sec"] = 120.0
    ev_a["confidence"] = 0.95
    ev_b = dict(ev_a, event_id="evt-corrob-b", camera_id="cam-east-03b")

    # Without verified_event_associations, overlapping FOV alone does NOT add multi-cam points (75.0 != 90.0)
    unassoc_bundle = build_features_from_cv_events(
        [ev_a, ev_b],
        zone_risk_map={"zone-east-restricted": ("restricted", 1.0)},
        camera_fov_groups={
            "cam-east-03": frozenset({"fov-east"}),
            "cam-east-03b": frozenset({"fov-east"}),
        },
    )
    unassoc_res = score_feature_bundle(unassoc_bundle)
    assert unassoc_res.threat_score == 75.0
    assert "MULTI_CAM_CORROBORATED" not in unassoc_res.reason_codes
    assert unassoc_res.analysis_completeness_score == 0.75

    # With explicit verified_event_associations, multi-cam adds +15.0 -> 90.0
    bundle = build_features_from_cv_events(
        [ev_a, ev_b],
        zone_risk_map={"zone-east-restricted": ("restricted", 1.0)},
        camera_fov_groups={
            "cam-east-03": frozenset({"fov-east"}),
            "cam-east-03b": frozenset({"fov-east"}),
        },
        verified_event_associations=[(ev_a["event_id"], ev_b["event_id"])],
    )
    res = score_feature_bundle(bundle)
    assert res.threat_score == 90.0
    assert res.analysis_completeness_score == 0.90
    assert res.human_review_required is True
    assert "HIGH_REVIEW_PRIORITY" in res.reason_codes
    assert "MULTI_CAM_CORROBORATED" in res.reason_codes
    assert "score_at_or_above_high_risk_threshold" in res.human_review_triggers

    # Upper clamp at 100.0 with lighting + density maxed
    ev_max = dict(ev_a, metadata={"track_count": 20, "lighting": "dark"})
    ev_max_b = dict(ev_max, event_id="evt-corrob-max-b", camera_id="cam-east-03b")
    max_bundle = build_features_from_cv_events(
        [ev_max, ev_max_b],
        zone_risk_map={"zone-east-restricted": ("restricted", 1.0)},
        zone_area_sqm_map={"zone-east-restricted": 5.0},
        lighting_risk_map={"dark": 1.0},
        camera_fov_groups={
            "cam-east-03": frozenset({"fov-east"}),
            "cam-east-03b": frozenset({"fov-east"}),
        },
        verified_event_associations=[(ev_max["event_id"], ev_max_b["event_id"])],
    )
    max_res = score_feature_bundle(max_bundle)
    assert max_res.threat_score == 100.0
    assert max_res.analysis_completeness_score == 1.0
    assert max_res.human_review_required is True


def test_missing_observations_force_human_review_and_never_mean_safe() -> None:
    reqs = _load_scenarios("ai_requests.json")
    bundle = build_features_from_ai_request(reqs["req_01_single_event_with_osint"])
    res = score_feature_bundle(bundle)

    assert res.threat_score == 0.0
    assert res.analysis_confidence == 0.0
    assert res.analysis_completeness_score == 0.0
    assert res.cv_detection_confidence is None
    assert res.human_review_required is True
    assert res.reason_codes == ("MISSING_CV_OBSERVATIONS",)
    assert any("NOT confirmed safety" in w for w in res.warnings)


def test_low_cv_confidence_and_unknown_event_type_force_review() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    low_bundle = build_features_from_cv_events([p4["p4_02_low_confidence_review_gate"]])
    low_res = score_feature_bundle(low_bundle)
    assert low_res.cv_detection_confidence == 0.45
    assert low_res.analysis_confidence < 0.45  # completeness penalty applied
    assert low_res.human_review_required is True
    assert "LOW_CV_CONFIDENCE" in low_res.reason_codes
    assert "ZONE_CONFIG_MISSING" in low_res.reason_codes

    unk = dict(p4["p4_01_loitering_minimal_metadata"], event_type="unseen_behavior_xyz")
    unk_res = score_feature_bundle(build_features_from_cv_events([unk]))
    assert unk_res.human_review_required is True
    assert "UNKNOWN_EVENT_TYPE" in unk_res.reason_codes
    assert unk_res.threat_score > 0.0  # conservative non-zero baseline


def test_duplicate_event_ids_deduplicated_before_scoring() -> None:
    cv = _load_scenarios("cv_events.json")
    orig = cv["cv_01_loitering_standard"]
    replay = cv["cv_08_duplicate_event_id_replay"]
    bundle = build_features_from_cv_events([orig, replay])
    res = score_feature_bundle(bundle)

    assert res.deduplicated_event_count == 1
    assert res.duplicate_event_ids == (orig["event_id"],)
    assert "DUPLICATE_EVENT_ID_DEDUPED" in res.reason_codes
    assert "MULTI_CAM_CORROBORATED" not in res.reason_codes


def test_llm_narrative_cannot_override_score_or_human_review() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    res = score_feature_bundle(build_features_from_cv_events([p4["p4_02_low_confidence_review_gate"]]))
    assert res.human_review_required is True

    narrative = LLMNarrativeOutput(
        summary="Test summary.",
        explanation="Test explanation.",
        recommended_review="Review camera feed.",
    )
    combined = combine_score_with_llm_narrative(
        res,
        narrative,
        incident_id="inc-test-001",
        model_name="qwen2.5:3b",
        system_prompt_version="v1.0",
    )
    validated = AIAnalyzeResponse.model_validate(combined)
    assert validated.threat_score == res.threat_score
    assert validated.confidence == res.analysis_confidence
    assert validated.human_review_required is True
    assert validated.reason_codes == list(res.reason_codes)

    # Confirm invalid narrative injection fails validation
    with pytest.raises(ValidationError):
        LLMNarrativeOutput(
            summary="s", explanation="e", recommended_review="r", threat_score=0.0  # type: ignore[call-arg]
        )


def test_invalid_analysis_safe_fallback_and_no_historical_features_in_contributions() -> None:
    inv = score_invalid_analysis("AI_INVALID_SCHEMA")
    assert inv.threat_score == 0.0
    assert inv.analysis_confidence == 0.0
    assert inv.analysis_completeness_score == 0.0
    assert inv.human_review_required is True
    assert inv.reason_codes == ("AI_INVALID_SCHEMA",)

    p4 = _load_scenarios("phase4_feature_fixtures.json")
    res = score_feature_bundle(build_features_from_cv_events([p4["p4_01_loitering_minimal_metadata"]]))
    contrib_names = {c.feature for c in res.contributions}
    assert contrib_names.isdisjoint(
        {"historical_crime_rate", "historical_severity_rate", "shooting_rate", "susp_race", "vic_sex"}
    )
