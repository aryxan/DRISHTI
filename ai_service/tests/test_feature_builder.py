"""Deterministic unit tests for Phase 4C feature_builder.py.

No model training, no external network calls, and zero changes to canonical schemas.
"""

import json
from pathlib import Path
import sys

import pytest
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.feature_builder import (  # noqa: E402
    ALL_12_INTERNAL_FEATURES,
    OfflineContextFeatures,
    OperationalBehavioralFeatures,
    build_features_from_ai_request,
    build_features_from_cv_event,
    build_features_from_cv_events,
)
from ai_service.schemas import (  # noqa: E402
    AIAnalyzeRequest,
    AIAnalyzeResponse,
    CVEventIn,
)

MOCKS_DIR = Path(__file__).resolve().parent.parent / "mocks"


def _load_scenarios(filename: str) -> dict[str, dict]:
    doc = json.loads((MOCKS_DIR / filename).read_text(encoding="utf-8"))
    return {s["scenario_id"]: s["payload"] for s in doc["scenarios"]}


def test_single_cv_event_canonical_phase4_fixture() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    fv = build_features_from_cv_event(p4["p4_01_loitering_minimal_metadata"])

    assert isinstance(fv, OperationalBehavioralFeatures)
    assert fv.event_id == "evt-p4-cam01-0001"
    assert fv.event_type == "perimeter_loitering"
    assert fv.event_type_known is True
    assert fv.duration_sec == 42.5
    assert 0.0 < fv.duration_norm_0_1 <= 1.0
    assert fv.cv_detection_confidence == 0.91
    assert fv.low_cv_confidence_flag is False
    # No unconfirmed config/metadata assumed
    assert fv.zone_risk_score is None
    assert fv.crowd_density_proxy is None
    assert fv.vehicle_present is None
    assert fv.multi_camera_confirmation is None
    assert fv.lighting_risk_proxy is None
    assert fv.statistical_anomaly_score is None
    assert set(fv.feature_status.keys()) == set(ALL_12_INTERNAL_FEATURES)
    assert fv.feature_status["historical_crime_rate"] == "excluded_context_only"
    assert fv.feature_status["historical_severity_rate"] == "excluded_context_only"
    assert fv.feature_status["shooting_rate"] == "excluded_context_only"
    assert fv.feature_status["zone_risk"] == "pending_config"
    assert fv.feature_status["anomaly_score"] == "unavailable"


def test_low_cv_confidence_and_boundaries() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    low = build_features_from_cv_event(p4["p4_02_low_confidence_review_gate"])
    assert low.cv_detection_confidence == 0.45
    assert low.low_cv_confidence_flag is True
    assert any("below 0.6" in w for w in low.warnings)

    zero = build_features_from_cv_event(p4["p4_03_zero_duration_boundary"])
    assert zero.duration_sec == 0.0
    assert zero.duration_norm_0_1 == 0.0
    assert zero.cv_detection_confidence == 0.6
    assert zero.low_cv_confidence_flag is False

    ext = build_features_from_cv_event(p4["p4_06_extended_duration_uppercase_sha"])
    assert ext.duration_norm_0_1 == 1.0  # clipped to [0, 1]


def test_unknown_event_type_flagged_not_rejected() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    payload = dict(p4["p4_01_loitering_minimal_metadata"])
    payload["event_type"] = "custom_future_cv_class"
    fv = build_features_from_cv_event(payload)
    assert fv.event_type_known is False
    assert any("allowlist" in w for w in fv.warnings)


def test_raw_track_count_alone_is_not_crowd_density() -> None:
    cv = _load_scenarios("cv_events.json")
    ev = cv["cv_01_loitering_standard"]  # has metadata.track_count=1

    without_area = build_features_from_cv_event(ev)
    assert without_area.crowd_density_proxy is None
    assert without_area.feature_status["crowd_density"] == "unavailable"
    assert any("NOT treated as crowd_density" in w for w in without_area.warnings)

    with_area = build_features_from_cv_event(
        ev,
        zone_area_sqm_map={"zone-north-gate": 25.0},
    )
    assert with_area.crowd_density_proxy == 0.04
    assert with_area.feature_status["crowd_density"] == "derived"
    assert any("occlusion" in w for w in with_area.warnings)


def test_zone_risk_vehicle_and_lighting_require_explicit_inputs() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    payload = dict(p4["p4_01_loitering_minimal_metadata"])
    payload["metadata"] = {"vehicle_present": True, "lighting": "low"}

    fv = build_features_from_cv_event(
        payload,
        zone_risk_map={"zone-north-gate": ("restricted", 0.8)},
        lighting_risk_map={"low": 0.75},
    )
    assert fv.zone_risk_tier == "restricted"
    assert fv.zone_risk_score == 0.8
    assert fv.vehicle_present is True
    assert fv.lighting_risk_proxy == 0.75
    assert fv.feature_status["zone_risk"] == "available"
    assert fv.feature_status["vehicle_present"] == "available"
    assert fv.feature_status["lighting_risk"] == "derived"

    # Non-boolean vehicle_present is NOT coerced or guessed
    bad_meta = dict(payload, metadata={"vehicle_present": "yes"})
    fv2 = build_features_from_cv_event(bad_meta)
    assert fv2.vehicle_present is None


def test_multi_camera_confirmation_requires_verified_association_fov_and_time_window() -> None:
    p4 = _load_scenarios("phase4_feature_fixtures.json")
    ev_a = p4["p4_01_loitering_minimal_metadata"]  # cam-gate-01 @ 01:00:00Z
    ev_b = p4["p4_05_multicam_same_zone_pair_cam_b"]  # cam-gate-01b @ 01:00:12Z

    # 1. Distinct camera_ids alone -> NOT corroboration!
    no_fov = build_features_from_cv_events([ev_a, ev_b])
    assert no_fov.feature_status["multi_camera_confirmation"] == "unavailable"
    assert no_fov.events[0].multi_camera_confirmation is None
    assert any("verified_event_associations" in w for w in no_fov.warnings)

    fov = {
        "cam-gate-01": frozenset({"fov-north-gate"}),
        "cam-gate-01b": frozenset({"fov-north-gate"}),
    }
    assoc = [(ev_a["event_id"], ev_b["event_id"])]

    # 2. Overlapping FOV + close timestamps WITHOUT verified_event_associations -> still unavailable!
    fov_only = build_features_from_cv_events(
        [ev_a, ev_b],
        camera_fov_groups=fov,
        corroboration_window_sec=60.0,
    )
    assert fov_only.feature_status["multi_camera_confirmation"] == "unavailable"
    assert fov_only.events[0].multi_camera_confirmation is None
    assert fov_only.events[0].corroborating_camera_ids == ()
    assert any("do not confirm corroboration" in w for w in fov_only.warnings)

    # 3. Verified event association + overlapping FOV + 12s delta <= 60s window -> confirmed!
    with_assoc = build_features_from_cv_events(
        [ev_a, ev_b],
        camera_fov_groups=fov,
        verified_event_associations=assoc,
        corroboration_window_sec=60.0,
    )
    assert with_assoc.events[0].multi_camera_confirmation is True
    assert with_assoc.events[0].corroborating_camera_ids == ("cam-gate-01b",)
    assert with_assoc.events[1].corroborating_camera_ids == ("cam-gate-01",)

    # 4. Empty verified_event_associations list -> evaluated, NOT confirmed!
    empty_assoc = build_features_from_cv_events(
        [ev_a, ev_b],
        camera_fov_groups=fov,
        verified_event_associations=[],
        corroboration_window_sec=60.0,
    )
    assert empty_assoc.events[0].multi_camera_confirmation is False
    assert empty_assoc.events[0].corroborating_camera_ids == ()

    # 5. Verified association + same FOV, but delta 12s > 5s window -> NOT confirmed!
    tight_window = build_features_from_cv_events(
        [ev_a, ev_b],
        camera_fov_groups=fov,
        verified_event_associations=assoc,
        corroboration_window_sec=5.0,
    )
    assert tight_window.events[0].multi_camera_confirmation is False
    assert tight_window.events[0].corroborating_camera_ids == ()

    # 6. Verified association + disjoint FOV groups -> NOT confirmed!
    disjoint = {
        "cam-gate-01": frozenset({"fov-north"}),
        "cam-gate-01b": frozenset({"fov-south"}),
    }
    disjoint_bundle = build_features_from_cv_events(
        [ev_a, ev_b],
        camera_fov_groups=disjoint,
        verified_event_associations=assoc,
    )
    assert disjoint_bundle.events[0].multi_camera_confirmation is False


def test_ai_request_adapter_never_infers_from_event_ids() -> None:
    reqs = _load_scenarios("ai_requests.json")
    bundle = build_features_from_ai_request(reqs["req_01_single_event_with_osint"])
    assert bundle.incident_id == "inc-syn-0001"
    assert bundle.event_ids == ("evt-syn-cam01-0001",)
    assert bundle.observations_available is False
    assert bundle.events == ()
    assert bundle.missing_observation_event_ids == ("evt-syn-cam01-0001",)
    assert bundle.offline_context_excluded is True
    assert bundle.feature_status["event_type"] == "unavailable"
    assert bundle.feature_status["duration_sec"] == "unavailable"
    assert bundle.feature_status["detection_confidence"] == "unavailable"
    assert bundle.feature_status["historical_crime_rate"] == "excluded_context_only"

    # Bait event ID must never fabricate event details
    bait = build_features_from_ai_request(
        {
            "incident_id": "inc-bait",
            "event_ids": ["evt-weapon-armed-intruder-99"],
        }
    )
    assert bait.observations_available is False
    assert bait.events == ()
    assert bait.missing_observation_event_ids == ("evt-weapon-armed-intruder-99",)
    assert set(bait.feature_status.values()).issubset({"unavailable", "excluded_context_only"})


def test_empty_cv_events_batch_and_invalid_inputs() -> None:
    empty = build_features_from_cv_events([], incident_id="inc-empty")
    assert empty.observations_available is False
    assert empty.events == ()

    with pytest.raises(ValidationError):
        build_features_from_cv_event(
            {
                "event_id": "e1",
                "camera_id": "c1",
                "event_type": "perimeter_loitering",
                "timestamp": "2026-12-24T01:00:00Z",
                "zone_id": "z1",
                "duration_sec": 10.0,
                "confidence": 0.9,
                "evidence_uri": "u",
                "evidence_sha256": "a" * 64,
                "metadata": {"nested": {"aadhaar_number": "REDACTED"}},
            }
        )

    with pytest.raises(ValueError, match="duration_norm_cap_sec"):
        build_features_from_cv_event(
            _load_scenarios("phase4_feature_fixtures.json")["p4_01_loitering_minimal_metadata"],
            duration_norm_cap_sec=0.0,
        )


def test_offline_context_separated_and_canonical_schemas_unchanged() -> None:
    ctx = OfflineContextFeatures(
        historical_crime_rate=12.3,
        historical_severity_rate=0.31,
        shooting_rate=0.4,
        source_dataset="nypd_complaints_2024_macro_only",
    )
    assert "CONTEXT_ONLY" in ctx.scope_warning

    assert "cv_detection_confidence" in OperationalBehavioralFeatures.__dataclass_fields__
    assert "threat_score" not in OperationalBehavioralFeatures.__dataclass_fields__

    assert set(CVEventIn.model_fields.keys()) == {
        "event_id", "camera_id", "event_type", "timestamp", "zone_id",
        "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata",
    }
    assert set(AIAnalyzeRequest.model_fields.keys()) == {
        "incident_id", "event_ids", "osint_context", "camera_context", "requested_output",
        "event_id", "camera_id", "zone_id", "event_type", "timestamp",
        "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata",
    }
    assert set(AIAnalyzeResponse.model_fields.keys()) == {
        "incident_id", "model_name", "system_prompt_version", "summary", "explanation",
        "recommended_review", "threat_score", "confidence", "reason_codes",
        "human_review_required",
    }
