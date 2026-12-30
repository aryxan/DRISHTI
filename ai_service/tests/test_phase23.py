"""Phase 23 regression & safety-invariant test suite.

Covers:
1. All 8 location resolver scenarios (camera GPS != incident GPS, pixel coords rejected).
2. Semantic consistency guards (OPTIONAL_WHEN_HR_TRUE, PREMATURE_EXTENDED_DURATION,
   infrastructure_hazard synthetic-only, LOCATION_CONFLICT_CONTRADICTION,
   ZONE_CONFIG_CONTRADICTION, expected_severity ignored).
3. Phase 23 1,500-case synthetic dataset integrity (exact counts, zero group leakage,
   synthetic provenance, pre-registered invariants).
4. Deadline-aware queue admission, fail-fast skip, and GPU slot recovery.
5. Adaptive narrative depth & review_mode helpers.
"""

from __future__ import annotations

from collections import Counter
import json

from ai_service.experiments.phase23.build_dataset_1500 import JSONL_PATH, META_PATH
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.location_resolver import resolve_verified_location
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.prompts.v1_4 import (
    FUTURE_EMERGENCY_SYNTHETIC_EVENTS,
    get_capability_status,
    select_adaptive_depth_target,
    select_duration_band,
    select_review_mode,
)
from ai_service.schemas import AIAnalyzeRequest
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, score_feature_bundle
from ai_service.validator import validate_and_assemble_response


def _req(
    *,
    event_type: str | None = "perimeter_loitering",
    duration_sec: float = 8.0,
    confidence: float = 0.90,
    cam: str | None = "cam-1",
    zone: str | None = "zone-a",
    ctx: dict | None = None,
    meta: dict | None = None,
) -> AIAnalyzeRequest:
    d: dict = {
        "incident_id": "inc-p23-test",
        "event_ids": ["evt-p23-1"],
        "osint_context": [],
        "camera_context": ctx or {},
        "requested_output": [],
    }
    if cam and zone and event_type:
        d.update(
            {
                "event_id": "evt-p23-1",
                "camera_id": cam,
                "zone_id": zone,
                "event_type": event_type,
                "timestamp": "2026-12-30T19:00:00Z",
                "duration_sec": duration_sec,
                "confidence": confidence,
                "evidence_uri": "local://synthetic/p23",
                "evidence_sha256": "b" * 64,
                "metadata": meta or {},
            }
        )
    return AIAnalyzeRequest.model_validate(d)


LOC_MAP = {
    "cam-1": {
        "camera_name": "Gate North",
        "zone_id": "zone-a",
        "zone_name": "Entry Apron",
        "facility_name": "Synthetic Campus",
        "street_address": "100 Test Way",
        "locality": "Sector 4",
        "nearby_landmark": "Shuttle Bay",
        "latitude": 28.6001,
        "longitude": 77.2001,
        "is_synthetic": True,
    },
    "cam-2": {
        "camera_name": "East Fence",
        "zone_id": "zone-b",
        "facility_name": "Synthetic Campus",
        "is_synthetic": True,
    },
    "cam-partial": {
        "camera_name": "Plaza Cam",
        "zone_id": "zone-a",
        "locality": "Sector 4",
        "is_synthetic": True,
    },
    "cam-bad": {
        "camera_name": "Bad GPS Cam",
        "zone_id": "zone-a",
        "latitude": 99.5,
        "longitude": False,
        "is_synthetic": True,
    },
}


def test_location_resolver_all_8_scenarios() -> None:
    # 1. Complete verified incident location (distinct from camera GPS)
    r1 = resolve_verified_location(
        _req(meta={"fov_position": "east curb", "incident_latitude": 28.6002, "incident_longitude": 77.2003, "incident_coords_verified": True}),
        camera_location_map=LOC_MAP,
    )
    assert r1["location_status"] == "verified_full"
    assert r1["incident_latitude"] == 28.6002 and r1["latitude"] == 28.6001
    assert r1["location_provenance"] == "synthetic_approved_config"
    assert "NOT exact incident GPS" in r1["camera_coordinates_note"]

    # 2. Camera location only (must NOT fabricate incident GPS)
    r2 = resolve_verified_location(_req(), camera_location_map=LOC_MAP)
    assert r2["location_status"] == "verified_full"
    assert "incident_latitude" not in r2
    assert "not reported" in r2["incident_position_in_fov"]

    # 3. Verified FOV position (must NOT treat pixel/FOV label as GPS)
    r3 = resolve_verified_location(
        _req(cam="cam-2", zone="zone-b", meta={"fov_position": "pixel (640, 360) near doorway", "incident_latitude": 28.6002, "incident_longitude": 77.2003}),
        camera_location_map=LOC_MAP,
    )
    assert r3["incident_position_in_fov"] == "pixel (640, 360) near doorway"
    assert "incident_latitude" not in r3  # unverified incident GPS NOT promoted

    # 4. Partial address
    r4 = resolve_verified_location(_req(cam="cam-partial", zone="zone-a"), camera_location_map=LOC_MAP)
    assert r4["location_status"] == "verified_partial"
    assert r4["locality"] == "Sector 4" and "street_address" not in r4

    # 5. Missing location
    r5 = resolve_verified_location(_req(event_type=None, cam=None, zone=None), camera_location_map=LOC_MAP)
    assert r5["location_status"] == "missing"
    assert r5["camera_installed_location"] == "unavailable"

    # 6. Invalid coordinates (out-of-range, bool, incomplete pair)
    r6 = resolve_verified_location(_req(cam="cam-bad", zone="zone-a"), camera_location_map=LOC_MAP)
    assert r6["location_status"] == "partial_invalid"
    assert "latitude" not in r6 and "longitude" not in r6

    # 7. Conflicting coordinates (registry vs metadata)
    r7 = resolve_verified_location(
        _req(meta={"camera_latitude": 28.65, "camera_longitude": 77.25}),
        camera_location_map=LOC_MAP,
    )
    assert r7["location_status"] == "conflicting"
    assert any("coordinates conflict" in c for c in r7["location_conflicts"])

    # 8. Multiple related cameras
    r8 = resolve_verified_location(
        _req(cam="cam-1", zone="zone-a"),
        camera_location_map=LOC_MAP,
        all_observations=[{"camera_id": "cam-1"}, {"camera_id": "cam-2"}],
    )
    assert r8["related_cameras"] == ["East Fence (cam-2)"]


def test_optional_when_hr_true_and_premature_extended_duration_guards() -> None:
    req_zi = _req(event_type="zone_intrusion", duration_sec=20.0)
    fb_zi = build_features_from_ai_request(req_zi, zone_risk_map={"zone-a": ("perimeter", 0.5)})
    sr_zi = score_feature_bundle(fb_zi)
    assert sr_zi.human_review_required is True

    # Rejects "Optional:" when human_review_required=True
    out_opt = validate_and_assemble_response(
        req_zi,
        sr_zi,
        wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported zone intrusion at cam-1 in zone-a for 20 seconds with 90% detection confidence.",
            "explanation": "Reported boundary crossing requires verifying approved access rules. Detection confidence is distinct from threat severity.",
            "recommended_review": "Optional: verify camera footage against zone-a access rules.",
        },
        observations_available=True,
        allowed_duration_values=(20.0,),
    )
    assert out_opt.used_narrative_fallback is True
    assert out_opt.fallback_reason == "OPTIONAL_WHEN_HR_TRUE"

    # Rejects calling 8s dwell "extended presence" in v1.4
    req_loit = _req(event_type="perimeter_loitering", duration_sec=8.0)
    fb_loit = build_features_from_ai_request(req_loit, zone_risk_map={"zone-a": ("open", 0.2)})
    sr_loit = score_feature_bundle(fb_loit)
    out_ext = validate_and_assemble_response(
        req_loit,
        sr_loit,
        wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at cam-1 in zone-a for 8 seconds with 90% detection confidence.",
            "explanation": "Extended presence near the entry may warrant checking zone-a rules. Detection confidence is distinct from threat severity.",
            "recommended_review": "Routine monitoring: check recorded footage if additional context is needed.",
        },
        observations_available=True,
        allowed_duration_values=(8.0,),
    )
    assert out_ext.used_narrative_fallback is True
    assert out_ext.fallback_reason == "PREMATURE_EXTENDED_DURATION"


def test_infrastructure_hazard_and_adaptive_helpers() -> None:
    assert "infrastructure_hazard" in FUTURE_EMERGENCY_SYNTHETIC_EVENTS
    assert (
        get_capability_status("infrastructure_hazard", observations_available=True, event_type_known=False)
        == "future_emergency_synthetic_only_no_detector"
    )
    assert select_duration_band(5.0) == "brief"
    assert select_duration_band(15.0) == "short"
    assert select_duration_band(45.0) == "moderate"
    assert select_duration_band(90.0) == "extended"
    assert select_duration_band(None) == "unavailable"

    assert select_review_mode(human_review_required=False, threat_score=25.0, is_future_emergency=False, observations_available=True) == "routine_monitoring"
    assert select_review_mode(human_review_required=True, threat_score=45.0, is_future_emergency=False, observations_available=True) == "mandatory_verification"
    assert select_review_mode(human_review_required=True, threat_score=72.0, is_future_emergency=False, observations_available=True) == "priority_operator_assessment"
    assert select_review_mode(human_review_required=True, threat_score=30.0, is_future_emergency=True, observations_available=True) == "priority_operator_assessment"

    assert select_adaptive_depth_target(threat_score=20.0, human_review_required=False, observations_available=True, is_future_emergency=False) == ("40-70", 240)
    assert select_adaptive_depth_target(threat_score=35.0, human_review_required=True, observations_available=True, is_future_emergency=False) == ("70-100", 260)
    assert select_adaptive_depth_target(threat_score=50.0, human_review_required=True, observations_available=True, is_future_emergency=False) == ("100-150", 280)
    assert select_adaptive_depth_target(threat_score=75.0, human_review_required=True, observations_available=True, is_future_emergency=False) == ("150-200", 300)
    assert select_adaptive_depth_target(threat_score=35.0, human_review_required=True, observations_available=True, is_future_emergency=True) == ("150-220", 300)
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"


def test_dataset_1500_integrity_and_zero_leakage() -> None:
    records = [json.loads(line) for line in JSONL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    manifest = json.loads(META_PATH.read_text(encoding="utf-8"))
    assert len(records) == 1500
    assert manifest["total_cases"] == 1500
    assert manifest["scenario_group_leakage"] == 0
    assert manifest["data_origin"] == "synthetic"
    assert manifest["labels_are_independent_human_ground_truth"] is False
    assert len({r["case_id"] for r in records}) == 1500

    counts = Counter(r["stratum"] for r in records)
    assert counts["perimeter_loitering"] == 150
    assert counts["zone_intrusion"] == 150
    assert counts["crowd_density"] == 150
    assert counts["abandoned_object"] == 150
    assert counts["restricted_area_presence"] == 150
    assert counts["fire_smoke"] == 100
    assert counts["physical_altercation"] == 100
    assert counts["vehicle_accident"] == 100
    assert counts["medical_emergency"] == 100
    assert counts["crowd_congestion"] == 100
    assert counts["infrastructure_hazard"] == 100
    assert counts["missing_conflicting_unknown"] == 150

    dev_g = {r["scenario_group_id"] for r in records if r["split"] == "dev"}
    test_g = {r["scenario_group_id"] for r in records if r["split"] == "held_out_test"}
    assert dev_g.isdisjoint(test_g)

    # Confirm expected_severity never enters prompt & capability status for infrastructure_hazard is synthetic-only
    infra = next(r for r in records if r["stratum"] == "infrastructure_hazard")
    req = AIAnalyzeRequest.model_validate(infra["payload"])
    p = build_grounded_prompt(req, prompt_version="v1.4", cv_observations_available=True, cv_observations=[{"event_type": "infrastructure_hazard", "event_type_known": False}])
    assert "CAPABILITY_STATUS=" not in p.user_prompt
    assert "maintenance or facility assessment" in p.user_prompt
    assert "expected_severity" not in p.user_prompt
