"""Phase 24C pilot annotation dataset builder (40 core + 12 separate experimental future).

STRICT BLINDING & PROVENANCE GUARANTEES:
- NEVER populates reviewer label columns (all blank awaiting independent human review).
- NEVER includes `threat_score`, `reason_codes`, `human_review_required`, candidate
  policy outputs, LLM predictions, `IsolationForest` anomaly scores, or
  `expected_severity` in any reviewer-facing CSV form.
- Keeps the 12 future unsupported emergency/hazard scenarios in a COMPLETELY SEPARATE
  file and annotation group (`experimental_future_unsupported_no_detector`).
- Uses grouped `dev` / frozen `held_out_test` splits (stored in a separate manifest,
  hidden from reviewers) with ZERO scenario-group leakage.
"""

from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

OUT_DIR = Path(__file__).resolve().parent
CORE_JSONL = OUT_DIR / "pilot_40_scenarios.jsonl"
CORE_CSV = OUT_DIR / "pilot_40_annotation_form.csv"
EXP_JSONL = OUT_DIR / "experimental_future_12_scenarios.jsonl"
EXP_CSV = OUT_DIR / "experimental_future_12_annotation_form.csv"
SPLIT_MANIFEST = OUT_DIR / "pilot_40_splits.json"

REVIEWER_COLUMNS = [
    "case_id",
    "annotation_group",
    "data_origin",
    "reported_event_type",
    "reported_observations",
    "duration_sec",
    "cv_detection_confidence",
    "zone_context",
    "occupancy_context",
    "lighting_context",
    "multi_camera_corroboration",
    "location_information",
    "available_evidence",
    "important_missing_information",
    # --- Blinded blank columns for independent human reviewers ---
    "reviewer_id",
    "review_timestamp_utc",
    "operational_priority_0_to_3_or_insufficient",
    "immediate_assessment_warranted",
    "mandatory_review_opinion",
    "contributing_factors",
    "assessment_uncertainty_1_to_5",
    "brief_reasoning",
]

FORBIDDEN_BLINDING_KEYS = frozenset({
    "threat_score",
    "predicted_score",
    "expected_severity",
    "human_review_required",
    "reason_codes",
    "policy_version",
    "cand_combined_70",
    "anomaly_score",
    "llm_summary",
    "llm_explanation",
})


def _sha(tag: str) -> str:
    return hashlib.sha256(tag.encode("utf-8")).hexdigest()


def _make_row(
    *,
    case_id: str,
    group_id: str,
    split: str,
    annotation_group: str,
    event_type: str | None,
    observations: str,
    duration_sec: float | None,
    cv_conf: float | None,
    zone_context: str,
    occupancy_context: str,
    lighting_context: str,
    corroboration: str,
    location_info: str,
    evidence: str,
    missing_info: str,
    structured_payload: dict[str, Any],
    corroborated_batch: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    jsonl_rec = {
        "case_id": case_id,
        "scenario_group_id": group_id,
        "split": split,
        "annotation_group": annotation_group,
        "data_origin": "synthetic",
        "human_label": None,
        "label_source": "unlabeled_pending_independent_review",
        "corroborated_batch_fixture": corroborated_batch,
        "structured_payload": structured_payload,
        "blinded_summary": {
            "reported_event_type": event_type if event_type else "unavailable",
            "reported_observations": observations,
            "duration_sec": duration_sec,
            "cv_detection_confidence": cv_conf,
            "zone_context": zone_context,
            "occupancy_context": occupancy_context,
            "lighting_context": lighting_context,
            "multi_camera_corroboration": corroboration,
            "location_information": location_info,
            "available_evidence": evidence,
            "important_missing_information": missing_info,
        },
    }
    csv_row = {
        "case_id": case_id,
        "annotation_group": annotation_group,
        "data_origin": "synthetic",
        "reported_event_type": event_type if event_type else "unavailable",
        "reported_observations": observations,
        "duration_sec": "" if duration_sec is None else f"{duration_sec:.1f}",
        "cv_detection_confidence": "" if cv_conf is None else f"{cv_conf:.2f}",
        "zone_context": zone_context,
        "occupancy_context": occupancy_context,
        "lighting_context": lighting_context,
        "multi_camera_corroboration": corroboration,
        "location_information": location_info,
        "available_evidence": evidence,
        "important_missing_information": missing_info,
        "reviewer_id": "",
        "review_timestamp_utc": "",
        "operational_priority_0_to_3_or_insufficient": "",
        "immediate_assessment_warranted": "",
        "mandatory_review_opinion": "",
        "contributing_factors": "",
        "assessment_uncertainty_1_to_5": "",
        "brief_reasoning": "",
    }
    assert FORBIDDEN_BLINDING_KEYS.isdisjoint(set(csv_row.keys()))
    return jsonl_rec, csv_row


def _pl(
    case_id: str,
    et: str | None,
    cam: str | None,
    zone: str | None,
    dur: float | None,
    conf: float | None,
    ts: str,
    *,
    meta: dict[str, Any] | None = None,
    ctx: dict[str, Any] | None = None,
) -> dict[str, Any]:
    eid = f"ann-evt-{case_id}"
    d: dict[str, Any] = {
        "incident_id": f"ann-inc-{case_id}",
        "event_ids": [eid],
        "osint_context": [],
        "camera_context": ctx or {},
        "requested_output": [],
    }
    if et and cam and zone:
        d.update({
            "event_id": eid, "camera_id": cam, "zone_id": zone, "event_type": et,
            "timestamp": ts, "duration_sec": dur, "confidence": conf,
            "evidence_uri": f"local://synthetic/phase24c/{eid}",
            "evidence_sha256": _sha(eid),
            "metadata": meta or {"source": "synthetic_pilot_annotation"},
        })
    return d


def build_core_40() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    t0 = datetime(2027, 1, 1, 8, 0, 0, tzinfo=timezone.utc)
    # 40 diverse core scenarios:
    # perimeter_loitering (8), zone_intrusion (8), crowd_density (8),
    # abandoned_object (6), restricted_area_presence (6), missing_conflicting_uncertain (4)
    specs = [
        # --- perimeter_loitering (8: 4 dev groups x2 / split cleanly) ---
        ("p40-01", "grp-loit-01", "dev", "perimeter_loitering", "Brief pedestrian pause near open public plaza walkway.", 4.5, 0.92, "public_open (configured)", "1 track, calibrated 120 m2", "daylight", "single camera only", "Synthetic Plaza Cam 01 (verified cam GPS only; incident GPS unavailable)", "single CV event JSON", "exact incident coordinates; corroboration", {"track_count": 1}, {"lighting": "daylight"}, False),
        ("p40-02", "grp-loit-01", "dev", "perimeter_loitering", "Short pause near standard perimeter gate apron.", 9.0, 0.86, "perimeter_standard (configured)", "1 track, calibrated 65 m2", "daylight", "single camera only", "Synthetic Gate Cam 02 (verified cam GPS only)", "single CV event JSON", "exact incident coordinates; corroboration", {"track_count": 1}, {"lighting": "daylight"}, False),
        ("p40-03", "grp-loit-02", "dev", "perimeter_loitering", "Moderate dwell near perimeter gate at dusk.", 38.0, 0.84, "perimeter_standard (configured)", "2 tracks, calibrated 65 m2", "dusk", "single camera only", "Synthetic Gate Cam 02, FOV: east apron", "single CV event JSON", "exact incident coordinates; corroboration", {"track_count": 2, "fov_position": "east apron"}, {"lighting": "dusk"}, False),
        ("p40-04", "grp-loit-02", "dev", "perimeter_loitering", "Extended dwell near sensitive perimeter fence at night.", 145.0, 0.89, "perimeter_sensitive (configured)", "1 track, area unavailable", "low_light", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Fence Cam 03 & Gate Cam 02, FOV: inner fence corner", "2 correlated CV events", "calibrated zone area", {"track_count": 1, "fov_position": "inner fence corner"}, {"lighting": "low_light"}, True),
        ("p40-05", "grp-loit-03", "dev", "perimeter_loitering", "Moderate dwell with low detector confidence.", 42.0, 0.44, "perimeter_sensitive (configured)", "not reported", "low_light", "single camera only", "Synthetic Fence Cam 03 (cam GPS only)", "single CV event JSON (low CV confidence)", "crowd count/area; corroboration; incident GPS", {}, {"lighting": "low_light"}, False),
        ("p40-06", "grp-loit-03", "dev", "perimeter_loitering", "Extended dwell in zone lacking approved risk configuration.", 95.0, 0.88, "UNCONFIGURED (zone rules missing)", "1 track, area unavailable", "unavailable", "single camera only", "ID-only: syn-cam-91 / syn-zone-91 (no geo registry)", "single CV event JSON", "zone rules; lighting; calibrated area; geo registry", {"track_count": 1}, {}, False),
        ("p40-07", "grp-loit-04", "held_out_test", "perimeter_loitering", "Brief ordinary wait at public courtyard bench area.", 6.8, 0.94, "public_open (configured)", "2 tracks, calibrated 120 m2", "daylight", "single camera only", "Synthetic Plaza Cam 01 (verified cam GPS only)", "single CV event JSON", "exact incident coordinates; corroboration", {"track_count": 2}, {"lighting": "daylight"}, False),
        ("p40-08", "grp-loit-04", "held_out_test", "perimeter_loitering", "Prolonged dwell near sensitive fence with verified corroboration.", 180.0, 0.91, "perimeter_sensitive (configured)", "2 tracks, calibrated 85 m2", "unlit_night", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Fence Cam 03, verified incident GPS (synthetic)", "2 correlated CV events", "purpose/authorization of presence", {"track_count": 2, "incident_latitude": 28.60042, "incident_longitude": 77.20125, "incident_coords_verified": True}, {"lighting": "unlit_night"}, True),
        # --- zone_intrusion (8) ---
        ("p40-09", "grp-intr-01", "dev", "zone_intrusion", "Brief reported boundary crossing at standard entry gate.", 5.2, 0.88, "perimeter_standard (configured)", "1 track, calibrated 65 m2", "daylight", "single camera only", "Synthetic Gate Cam 02, FOV: bollard line", "single CV event JSON", "authorization schedule; incident GPS; corroboration", {"track_count": 1, "fov_position": "bollard line"}, {"lighting": "daylight"}, False),
        ("p40-10", "grp-intr-01", "dev", "zone_intrusion", "Short reported zone intrusion in low-light sensitive fence.", 24.0, 0.91, "perimeter_sensitive (configured)", "1 track, calibrated 85 m2", "low_light", "single camera only", "Synthetic Fence Cam 03 (verified cam GPS only)", "single CV event JSON", "authorization schedule; corroboration; incident GPS", {"track_count": 1}, {"lighting": "low_light"}, False),
        ("p40-11", "grp-intr-02", "dev", "zone_intrusion", "Sustained boundary crossing in restricted high-sensitivity corridor.", 88.0, 0.93, "restricted_high (configured)", "2 tracks, calibrated 30 m2", "low_light", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Vault Cam 04, verified incident GPS (synthetic)", "2 correlated CV events", "access badge log verification", {"track_count": 2, "incident_latitude": 28.60055, "incident_longitude": 77.20095, "incident_coords_verified": True}, {"lighting": "low_light"}, True),
        ("p40-12", "grp-intr-02", "dev", "zone_intrusion", "Reported intrusion with low CV detection confidence.", 31.0, 0.39, "restricted_high (configured)", "not reported", "dusk", "single camera only", "Synthetic Vault Cam 04 (partial location, no GPS)", "single CV event JSON (low CV confidence)", "visual confirmation; occupancy; GPS; corroboration", {}, {"lighting": "dusk"}, False),
        ("p40-13", "grp-intr-03", "dev", "zone_intrusion", "Moderate intrusion in unconfigured zone.", 46.5, 0.85, "UNCONFIGURED (zone rules missing)", "not reported", "unavailable", "single camera only", "ID-only: syn-cam-92 / syn-zone-92", "single CV event JSON", "zone risk config; lighting; area; GPS", {}, {}, False),
        ("p40-14", "grp-intr-03", "dev", "zone_intrusion", "Prolonged boundary crossing at night with verified corroboration.", 150.0, 0.95, "restricted_high (configured)", "1 track, calibrated 30 m2", "unlit_night", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Vault Cam 04, FOV: doorway threshold", "2 correlated CV events", "access authorization status", {"track_count": 1, "fov_position": "doorway threshold"}, {"lighting": "unlit_night"}, True),
        ("p40-15", "grp-intr-04", "held_out_test", "zone_intrusion", "Short crossing at perimeter gate with high CV confidence.", 14.0, 0.90, "perimeter_standard (configured)", "1 track, area unavailable", "daylight", "single camera only", "Synthetic Gate Cam 02 (cam GPS only)", "single CV event JSON", "calibrated area; access schedule; incident GPS", {"track_count": 1}, {"lighting": "daylight"}, False),
        ("p40-16", "grp-intr-04", "held_out_test", "zone_intrusion", "Extended night intrusion at sensitive fence, multi-camera verified.", 112.0, 0.92, "perimeter_sensitive (configured)", "2 tracks, calibrated 85 m2", "unlit_night", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Fence Cam 03, verified incident GPS (synthetic)", "2 correlated CV events", "authorization status", {"track_count": 2, "incident_latitude": 28.60041, "incident_longitude": 77.20122, "incident_coords_verified": True}, {"lighting": "unlit_night"}, True),
        # --- crowd_density (8) ---
        ("p40-17", "grp-crwd-01", "dev", "crowd_density", "Brief low-density gathering in open public plaza.", 8.0, 0.93, "public_open (configured)", "10 tracks / 120 m2 = 0.08 tracks/m2", "daylight", "single camera only", "Synthetic Plaza Cam 01 (cam GPS only)", "single CV event JSON", "exact incident coordinates; occlusion factor", {"track_count": 10}, {"lighting": "daylight"}, False),
        ("p40-18", "grp-crwd-01", "dev", "crowd_density", "Moderate gathering near plaza stairway landing.", 45.0, 0.87, "public_open (configured)", "36 tracks / 120 m2 = 0.30 tracks/m2", "daylight", "single camera only", "Synthetic Plaza Cam 01, FOV: west stairway", "single CV event JSON", "egress clearance; corroboration", {"track_count": 36, "fov_position": "west stairway"}, {"lighting": "daylight"}, False),
        ("p40-19", "grp-crwd-02", "dev", "crowd_density", "High measured crowd density sustained over 2 minutes.", 130.0, 0.90, "public_open (configured)", "180 tracks / 120 m2 = 1.50 tracks/m2", "dusk", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Plaza Cam 01, verified incident GPS (synthetic)", "2 correlated CV events", "facility occupancy limit; egress flow", {"track_count": 180, "incident_latitude": 28.60092, "incident_longitude": 77.20064, "incident_coords_verified": True}, {"lighting": "dusk"}, True),
        ("p40-20", "grp-crwd-02", "dev", "crowd_density", "Elevated track count WITHOUT calibrated zone area.", 60.0, 0.86, "public_open (configured)", "48 tracks (area UNAVAILABLE — density unknown)", "daylight", "single camera only", "Synthetic Plaza Cam 01 (cam GPS only)", "single CV event JSON", "calibrated zone area (required for density!)", {"track_count": 48}, {"lighting": "daylight"}, False),
        ("p40-21", "grp-crwd-03", "dev", "crowd_density", "Low-confidence crowd density signal at night.", 70.0, 0.48, "perimeter_standard (configured)", "30 tracks / 65 m2 = 0.46 tracks/m2", "low_light", "single camera only", "Synthetic Gate Cam 02 (cam GPS only)", "single CV event JSON (low CV confidence)", "visual count confirmation; corroboration", {"track_count": 30}, {"lighting": "low_light"}, False),
        ("p40-22", "grp-crwd-03", "dev", "crowd_density", "Sustained clustering in narrow restricted corridor.", 95.0, 0.89, "restricted_high (configured)", "24 tracks / 30 m2 = 0.80 tracks/m2", "low_light", "single camera only", "Synthetic Vault Cam 04 (partial location)", "single CV event JSON", "authorization; emergency egress status", {"track_count": 24}, {"lighting": "low_light"}, False),
        ("p40-23", "grp-crwd-04", "held_out_test", "crowd_density", "Light daytime plaza gathering with calibrated area.", 15.0, 0.91, "public_open (configured)", "14 tracks / 120 m2 = 0.12 tracks/m2", "daylight", "single camera only", "Synthetic Plaza Cam 01 (cam GPS only)", "single CV event JSON", "incident GPS; corroboration", {"track_count": 14}, {"lighting": "daylight"}, False),
        ("p40-24", "grp-crwd-04", "held_out_test", "crowd_density", "Dense crowd at gate exit, missing calibrated area.", 110.0, 0.85, "perimeter_sensitive (configured)", "55 tracks (area UNAVAILABLE — density unknown)", "low_light", "single camera only", "Synthetic Gate Cam 02, FOV: exit turnstile", "single CV event JSON", "calibrated zone area; actual density; egress state", {"track_count": 55, "fov_position": "exit turnstile"}, {"lighting": "low_light"}, False),
        # --- abandoned_object (6) ---
        ("p40-25", "grp-abnd-01", "dev", "abandoned_object", "Briefly unattended item near public bench.", 18.0, 0.82, "public_open (configured)", "1 track, calibrated 120 m2", "daylight", "single camera only", "Synthetic Plaza Cam 01, FOV: central bench", "single CV event JSON", "object ownership/contents; incident GPS", {"track_count": 1, "object_class": "unattended_bag", "fov_position": "central bench"}, {"lighting": "daylight"}, False),
        ("p40-26", "grp-abnd-01", "dev", "abandoned_object", "Unattended object at main entry gate for 4 minutes.", 240.0, 0.92, "perimeter_sensitive (configured)", "not reported", "low_light", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Gate Cam 02, verified incident GPS (synthetic)", "2 correlated CV events", "object ownership/contents; obstruction check", {"object_class": "unattended_bag", "incident_latitude": 28.60015, "incident_longitude": 77.20018, "incident_coords_verified": True}, {"lighting": "low_light"}, True),
        ("p40-27", "grp-abnd-02", "dev", "abandoned_object", "Low-confidence unattended object report in loading bay.", 55.0, 0.42, "vehicle_access (configured)", "not reported", "dusk", "single camera only", "Synthetic Road Cam 05 (cam GPS only)", "single CV event JSON (low CV confidence)", "visual confirmation; object class; owner presence", {}, {"lighting": "dusk"}, False),
        ("p40-28", "grp-abnd-02", "dev", "abandoned_object", "Object reported unattended in unconfigured zone.", 120.0, 0.88, "UNCONFIGURED (zone rules missing)", "not reported", "unavailable", "single camera only", "ID-only: syn-cam-93 / syn-zone-93", "single CV event JSON", "zone risk config; lighting; area; geo registry", {}, {}, False),
        ("p40-29", "grp-abnd-03", "held_out_test", "abandoned_object", "Unattended item blocking restricted corridor doorway.", 195.0, 0.94, "restricted_high (configured)", "not reported", "low_light", "single camera only", "Synthetic Vault Cam 04, FOV: doorway threshold", "single CV event JSON", "object ownership; exact egress obstruction", {"object_class": "unattended_bag", "fov_position": "doorway threshold"}, {"lighting": "low_light"}, False),
        ("p40-30", "grp-abnd-03", "held_out_test", "abandoned_object", "Short unattended bag detection in bright plaza.", 28.0, 0.79, "public_open (configured)", "3 tracks, calibrated 120 m2", "daylight", "single camera only", "Synthetic Plaza Cam 01 (cam GPS only)", "single CV event JSON", "owner proximity; corroboration", {"track_count": 3}, {"lighting": "daylight"}, False),
        # --- restricted_area_presence (6; includes restricted_area_presenc compatibility alias) ---
        ("p40-31", "grp-rest-01", "dev", "restricted_area_presence", "Brief presence inside restricted equipment wing doorway.", 11.0, 0.88, "restricted_high (configured)", "1 track, calibrated 30 m2", "daylight", "single camera only", "Synthetic Vault Cam 04, FOV: badge reader", "single CV event JSON", "access schedule/authorization", {"track_count": 1, "fov_position": "badge reader"}, {"lighting": "daylight"}, False),
        ("p40-32", "grp-rest-01", "dev", "restricted_area_presenc", "Extended presence in restricted wing at night (alias spelling).", 165.0, 0.93, "restricted_high (configured)", "2 tracks, calibrated 30 m2", "unlit_night", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Vault Cam 04, verified incident GPS (synthetic)", "2 correlated CV events", "access authorization logs", {"track_count": 2, "incident_latitude": 28.60058, "incident_longitude": 77.20091, "incident_coords_verified": True}, {"lighting": "unlit_night"}, True),
        ("p40-33", "grp-rest-02", "dev", "restricted_area_presence", "Low-confidence presence signal in restricted wing.", 48.0, 0.46, "restricted_high (configured)", "not reported", "low_light", "single camera only", "Synthetic Vault Cam 04 (partial location)", "single CV event JSON (low CV confidence)", "visual confirmation; occupancy; authorization", {}, {"lighting": "low_light"}, False),
        ("p40-34", "grp-rest-02", "dev", "restricted_area_presenc", "Presence in zone lacking approved restriction metadata.", 75.0, 0.86, "UNCONFIGURED (zone rules missing)", "1 track, area unavailable", "unavailable", "single camera only", "ID-only: syn-cam-94 / syn-zone-94", "single CV event JSON", "zone risk config; access schedule; lighting", {"track_count": 1}, {}, False),
        ("p40-35", "grp-rest-03", "held_out_test", "restricted_area_presence", "Short daytime entry in restricted service corridor.", 19.0, 0.84, "restricted_high (configured)", "1 track, calibrated 30 m2", "daylight", "single camera only", "Synthetic Vault Cam 04 (partial location)", "single CV event JSON", "maintenance schedule; authorization", {"track_count": 1}, {"lighting": "daylight"}, False),
        ("p40-36", "grp-rest-03", "held_out_test", "restricted_area_presence", "Sustained night presence in sensitive enclosure, corroborated.", 135.0, 0.94, "restricted_high (configured)", "1 track, calibrated 30 m2", "unlit_night", "verified 2-camera overlap (same FOV group & 60s window)", "Synthetic Vault Cam 04, FOV: rack aisle", "2 correlated CV events", "authorization status", {"track_count": 1, "fov_position": "rack aisle"}, {"lighting": "unlit_night"}, True),
        # --- missing, conflicting, uncertain (4) ---
        ("p40-37", "grp-edge-01", "dev", None, "Essential CV observations missing; only opaque event ID referenced.", None, None, "UNAVAILABLE", "UNAVAILABLE", "UNAVAILABLE", "UNAVAILABLE", "UNAVAILABLE (no camera/zone forwarded)", "opaque event_id only (no CV payload)", "event_type; duration; confidence; camera; zone; all context", {}, {}, False),
        ("p40-38", "grp-edge-01", "dev", "perimeter_loitering", "Brief loitering with CONFLICTING zone_id across payload vs camera_context.", 8.5, 0.87, "CONFLICTING (syn-zone-north-gate vs syn-zone-mismatch)", "1 track", "daylight", "single camera only", "CONFLICTING camera/zone metadata", "single CV event JSON (conflicting metadata)", "authoritative camera/zone assignment", {"track_count": 1}, {"zone_id": "syn-zone-mismatch", "lighting": "daylight"}, False),
        ("p40-39", "grp-edge-02", "held_out_test", "perimeter_loitering", "Moderate loitering with CONFLICTING camera GPS coordinates.", 34.0, 0.85, "perimeter_standard (configured)", "not reported", "dusk", "single camera only", "CONFLICTING camera GPS (registry vs metadata)", "single CV event JSON (conflicting GPS)", "verified camera coordinates; incident GPS", {"camera_latitude": 28.69, "camera_longitude": 77.31}, {"lighting": "dusk"}, False),
        ("p40-40", "grp-edge-02", "held_out_test", "unmapped_sensor_signal", "Unrecognized event label reported at gate camera.", 52.0, 0.72, "perimeter_standard (configured)", "not reported", "low_light", "single camera only", "Synthetic Gate Cam 02 (cam GPS only)", "single CV event JSON (unknown event label)", "event taxonomy definition; visual verification", {}, {"lighting": "low_light"}, False),
    ]
    assert len(specs) == 40
    cam_lookup = {
        "perimeter_loitering": ("syn-cam-gate-01", "syn-zone-north-gate"),
        "zone_intrusion": ("syn-cam-fence-02", "syn-zone-east-fence"),
        "crowd_density": ("syn-cam-plaza-03", "syn-zone-plaza"),
        "abandoned_object": ("syn-cam-gate-01", "syn-zone-north-gate"),
        "restricted_area_presence": ("syn-cam-vault-04", "syn-zone-restricted-b"),
        "restricted_area_presenc": ("syn-cam-vault-04", "syn-zone-restricted-b"),
    }
    jsonls: list[dict[str, Any]] = []
    csvs: list[dict[str, Any]] = []
    for i, (cid, gid, spl, et, obs, dur, conf, zctx, octx, lctx, corr, loc, ev, miss, meta, ctx, batch) in enumerate(specs):
        cam, zone = cam_lookup.get(et or "", ("syn-cam-gate-01", "syn-zone-north-gate"))
        if et is None:
            cam = zone = None
        ts = (t0 + timedelta(minutes=i * 7)).isoformat().replace("+00:00", "Z")
        pl = _pl(cid, et, cam, zone, dur, conf, ts, meta=meta, ctx=ctx)
        jr, cr = _make_row(
            case_id=cid, group_id=gid, split=spl,
            annotation_group="core_existing_taxonomy",
            event_type=et, observations=obs, duration_sec=dur, cv_conf=conf,
            zone_context=zctx, occupancy_context=octx, lighting_context=lctx,
            corroboration=corr, location_info=loc, evidence=ev, missing_info=miss,
            structured_payload=pl, corroborated_batch=batch,
        )
        jsonls.append(jr)
        csvs.append(cr)
    return jsonls, csvs


def build_experimental_future_12() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    t0 = datetime(2027, 1, 1, 14, 0, 0, tzinfo=timezone.utc)
    specs = [
        ("f12-01", "grp-fut-fire-01", "dev", "fire_smoke", "Synthetic smoke report near electrical vault entry (NO detector implemented).", 18.0, 0.87, "restricted_high", "not reported", "low_light"),
        ("f12-02", "grp-fut-fire-02", "held_out_test", "fire_smoke", "Synthetic prolonged smoke/flame report near loading bay (NO detector implemented).", 75.0, 0.93, "vehicle_access", "not reported", "dusk"),
        ("f12-03", "grp-fut-alt-01", "dev", "physical_altercation", "Synthetic brief altercation report in public courtyard (NO detector implemented).", 12.0, 0.78, "public_open", "3 tracks", "daylight"),
        ("f12-04", "grp-fut-alt-02", "held_out_test", "physical_altercation", "Synthetic sustained altercation report near gate exit (NO detector implemented).", 64.0, 0.90, "perimeter_standard", "4 tracks", "low_light"),
        ("f12-05", "grp-fut-veh-01", "dev", "vehicle_accident", "Synthetic low-speed collision report on service road (NO detector implemented).", 22.0, 0.82, "vehicle_access", "vehicle_present=True", "daylight"),
        ("f12-06", "grp-fut-veh-02", "held_out_test", "vehicle_accident", "Synthetic road obstruction after reported collision at night (NO detector implemented).", 95.0, 0.91, "vehicle_access", "vehicle_present=True", "unlit_night"),
        ("f12-07", "grp-fut-med-01", "dev", "medical_emergency", "Synthetic stationary collapse-like report in courtyard (NO detector implemented).", 25.0, 0.80, "public_open", "2 tracks", "daylight"),
        ("f12-08", "grp-fut-med-02", "held_out_test", "medical_emergency", "Synthetic prolonged medical-emergency report near entry gate (NO detector implemented).", 85.0, 0.89, "perimeter_standard", "3 tracks", "low_light"),
        ("f12-09", "grp-fut-cong-01", "dev", "crowd_congestion", "Synthetic moderate crowding at exit stairway (NO detector implemented).", 40.0, 0.85, "public_open", "42 tracks / 120 m2", "daylight"),
        ("f12-10", "grp-fut-cong-02", "held_out_test", "crowd_congestion", "Synthetic dense bottleneck blocking main egress lane (NO detector implemented).", 140.0, 0.92, "perimeter_sensitive", "95 tracks / 65 m2", "low_light"),
        ("f12-11", "grp-fut-inf-01", "dev", "infrastructure_hazard", "Synthetic debris obstruction on service road (NO detector implemented).", 30.0, 0.79, "vehicle_access", "not reported", "daylight"),
        ("f12-12", "grp-fut-inf-02", "held_out_test", "infrastructure_hazard", "Synthetic hazard report near restricted electrical vault (NO detector implemented).", 60.0, 0.86, "restricted_high", "not reported", "low_light"),
    ]
    jsonls: list[dict[str, Any]] = []
    csvs: list[dict[str, Any]] = []
    for i, (cid, gid, spl, et, obs, dur, conf, zctx, octx, lctx) in enumerate(specs):
        ts = (t0 + timedelta(minutes=i * 10)).isoformat().replace("+00:00", "Z")
        pl = _pl(cid, et, "syn-cam-fut-01", "syn-zone-fut-01", dur, conf, ts, ctx={"lighting": lctx})
        jr, cr = _make_row(
            case_id=cid, group_id=gid, split=spl,
            annotation_group="experimental_future_unsupported_no_detector",
            event_type=et, observations=obs, duration_sec=dur, cv_conf=conf,
            zone_context=f"{zctx} (synthetic)", occupancy_context=octx, lighting_context=lctx,
            corroboration="single camera only", location_info="Synthetic future test fixture (no real detector)",
            evidence="synthetic JSON only (NO automated CV detector)",
            missing_info="confirmed injury/damage; exact incident GPS; visual confirmation",
            structured_payload=pl,
        )
        jsonls.append(jr)
        csvs.append(cr)
    return jsonls, csvs


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=REVIEWER_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    core_j, core_c = build_core_40()
    exp_j, exp_c = build_experimental_future_12()

    CORE_JSONL.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in core_j) + "\n", encoding="utf-8")
    _write_csv(CORE_CSV, core_c)
    EXP_JSONL.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in exp_j) + "\n", encoding="utf-8")
    _write_csv(EXP_CSV, exp_c)

    # Split manifest kept SEPARATE from blinded reviewer CSVs
    manifest = {
        "core_total": len(core_j),
        "core_split_counts": dict(Counter(r["split"] for r in core_j)),
        "core_category_counts": dict(Counter(r["blinded_summary"]["reported_event_type"] for r in core_j)),
        "core_dev_groups": sorted({r["scenario_group_id"] for r in core_j if r["split"] == "dev"}),
        "core_held_out_groups": sorted({r["scenario_group_id"] for r in core_j if r["split"] == "held_out_test"}),
        "experimental_future_total": len(exp_j),
        "experimental_split_counts": dict(Counter(r["split"] for r in exp_j)),
        "data_origin": "synthetic",
        "human_labels_populated": 0,
    }
    SPLIT_MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
