"""Structured audit of the 12 original DRISHTI internal research features (Phase 4B)."""

import json
from pathlib import Path
from typing import Any

FEATURE_COVERAGE: list[dict[str, Any]] = [
    {
        "feature": "event_type",
        "classification": "DIRECT (MEVA/ActEV acted activities; future CVEventIn) | UNAVAILABLE (SDU/Euro Sq/Edinburgh/MOT17)",
        "actual_source": "CVEventIn.event_type (provisional); MEVA *.activities.yml (37 acted classes)",
        "raw_columns": ["event_type", "act2"],
        "preprocessing": "Canonical allowlist mapping once CV team freezes taxonomy",
        "units": "categorical string",
        "missing_value_handling": "Mark unknown_event_type and require human review",
        "offline_availability": "meva_annotations_acquired_and_synthetic_mocks",
        "runtime_availability": "blocked_on_diamond_and_aryan",
        "validity_and_limitations": "Trajectory annotations are NOT automatically verified security-event labels; CV taxonomy pending.",
        "permitted_use": "Core behavioral classification input",
    },
    {
        "feature": "duration_sec",
        "classification": "DIRECT (future CVEventIn) | DERIVED (SDU/Euro Sq/Edinburgh/MEVA span)",
        "actual_source": "CVEventIn.duration_sec; SDU (time + transient occupant_id); Euro Sq (frame_index/fps + tracker_id); MEVA (tsr0 span)",
        "raw_columns": ["duration_sec", "time", "frame_index", "tsr0"],
        "preprocessing": "Validate >= 0.0; compute elapsed seconds per anonymous session",
        "units": "seconds",
        "missing_value_handling": "Explicit missing flag; do not fabricate 0.0",
        "offline_availability": "sdu_acquired_edinburgh_acquiring_meva_acquired",
        "runtime_availability": "blocked_on_aryan_delivery",
        "validity_and_limitations": "Not currently forwarded inside AIAnalyzeRequest.",
        "permitted_use": "Core objective behavioral review feature",
    },
    {
        "feature": "detection_confidence",
        "classification": "DIRECT (uncalibrated model score)",
        "actual_source": "CVEventIn.confidence; European Squares v1.1 trajectory confidence (YOLOv10)",
        "raw_columns": ["confidence"],
        "preprocessing": "Validate [0, 1]; apply low-confidence human review gate (< 0.6)",
        "units": "unitless model score [0, 1]",
        "missing_value_handling": "Force human_review_required=True if missing",
        "offline_availability": "synthetic_mocks_and_euro_squares_schema_verified",
        "runtime_availability": "blocked_on_aryan_delivery",
        "validity_and_limitations": "Uncalibrated YOLO score; NOT calibrated threat probability.",
        "permitted_use": "Data-quality & mandatory review uncertainty gate",
    },
    {
        "feature": "zone_risk",
        "classification": "UNAVAILABLE (real site) | PROXY (NariSafe offline only)",
        "actual_source": "Analyst-configured facility zone table (zone_id); NariSafe proxy offline only",
        "raw_columns": ["zone_id"],
        "preprocessing": "Analyst-defined tier lookup (no unrelated city crime rates)",
        "units": "categorical tier / normalized [0, 1]",
        "missing_value_handling": "Explicit unknown/default review tier (never assumed safe)",
        "offline_availability": "proxy_only",
        "runtime_availability": "configurable_pending_zone_map",
        "validity_and_limitations": "Cannot substitute NYC/India city crime scores for unrelated facility zones.",
        "permitted_use": "Operational review priority context",
    },
    {
        "feature": "crowd_density",
        "classification": "PROXY (SDU 105 m2, Euro Sq polygon area, NYC flow counts) | UNAVAILABLE (runtime w/o area)",
        "actual_source": "SDU (105 m2 space); Euro Sq stats (area m2); NYC ct66-47at flow counts; future CV metadata",
        "raw_columns": ["counts", "nr_people", "area", "x", "y"],
        "preprocessing": "Normalize by area only with documented occlusion/FOV caveats (raw track_count != density)",
        "units": "persons/m^2 (proxy) / count per interval (NYC offline)",
        "missing_value_handling": "Keep null if area calibration unavailable",
        "offline_availability": "sdu_and_nyc_counts_acquired",
        "runtime_availability": "unavailable_missing_zone_area",
        "validity_and_limitations": "Calibrated area alone does NOT establish exact crowd density (overlap, occlusion, blind spots).",
        "permitted_use": "Contextual occupancy/load only — never individual dangerousness",
    },
    {
        "feature": "vehicle_present",
        "classification": "DIRECT (LTDv2 COCO classes, MEVA) | UNAVAILABLE (MOT17/SDU/Euro Sq)",
        "actual_source": "LTDv2 Valid.json (Person, Bicycle, Motorcycle, Vehicle); MEVA; future CV metadata",
        "raw_columns": ["category_id", "metadata"],
        "preprocessing": "Binary indicator",
        "units": "boolean",
        "missing_value_handling": "Unknown/null if detector does not emit vehicle classes",
        "offline_availability": "ltdv2_valid_acquired",
        "runtime_availability": "blocked_on_cv_pipeline",
        "validity_and_limitations": "Diamond's YOLO11n baseline tracks person class ID 0 only; never infer dangerousness from vehicles.",
        "permitted_use": "Weak contextual flag only",
    },
    {
        "feature": "multi_camera_confirmation",
        "classification": "DERIVED (requires FOV overlap + time sync + association)",
        "actual_source": "SDU (3 synced cams); MEVA multi-cam annotations; future backend correlation",
        "raw_columns": ["event_id", "camera_id", "timestamp", "zone_id"],
        "preprocessing": "Require verified overlapping FOV, clock sync, and cross-view association",
        "units": "boolean / corroborating camera count",
        "missing_value_handling": "False/unconfirmed when single camera or missing timestamps",
        "offline_availability": "sdu_and_meva_acquired",
        "runtime_availability": "not_implemented_in_backend",
        "validity_and_limitations": "Synchronized cameras alone do NOT establish verified event corroboration.",
        "permitted_use": "Corroboration signal reducing single-sensor false positives",
    },
    {
        "feature": "anomaly_score",
        "classification": "DERIVED (statistical outlier only — NOT threat probability)",
        "actual_source": "Future optional Isolation Forest on NYC ct66-47at / SDU / Edinburgh baselines",
        "raw_columns": ["counts", "duration_sec"],
        "preprocessing": "Robust scaling / time-bucket normalization fit on baseline window only",
        "units": "outlier score (unitless)",
        "missing_value_handling": "Omit when insufficient baseline data",
        "offline_availability": "prepared_nyc_counts_and_sdu_baselines",
        "runtime_availability": "deferred_no_real_baseline",
        "validity_and_limitations": "Statistical anomaly scores are NOT threat probabilities or criminal-intent indicators.",
        "permitted_use": "Auxiliary statistical outlier flag for analyst review",
    },
    {
        "feature": "historical_crime_rate",
        "classification": "CONTEXT_ONLY (offline) | UNSUITABLE (live site)",
        "actual_source": "NYPD Complaint qgea-i56i (2024, non-demographic); NariSafe women_crime_rate_2023",
        "raw_columns": ["cmplnt_num", "women_crime_rate_2023"],
        "preprocessing": "Aggregate by precinct/borough/month (susp_*/vic_* excluded at query layer)",
        "units": "incidents per area/period or per 100k",
        "missing_value_handling": "Flag unmapped precincts",
        "offline_availability": "acquired_independent_benchmark",
        "runtime_availability": "not_applicable_wrong_geography",
        "validity_and_limitations": "Historical NYC/India stats must NOT be attached to unrelated live cameras or individuals.",
        "permitted_use": "Independent historical macro research only",
    },
    {
        "feature": "historical_severity_rate",
        "classification": "CONTEXT_ONLY (offline) | UNSUITABLE (live site)",
        "actual_source": "NYPD Complaint law_cat_cd (2024); NariSafe complaint_severity",
        "raw_columns": ["law_cat_cd", "complaint_severity"],
        "preprocessing": "Share of felony/misdemeanor/violation by precinct/borough",
        "units": "proportion [0, 1] / ordinal proxy",
        "missing_value_handling": "Separate unknown category",
        "offline_availability": "acquired_independent_benchmark",
        "runtime_availability": "not_applicable_wrong_geography",
        "validity_and_limitations": "Macro aggregate; never reflects individual intent.",
        "permitted_use": "Independent historical macro research only",
    },
    {
        "feature": "shooting_rate",
        "classification": "CONTEXT_ONLY (offline) | UNSUITABLE (live site)",
        "actual_source": "NYPD Shootings active incident table 5ucz-vwe8 (2006-Present)",
        "raw_columns": ["incident_key", "occur_date", "precinct", "boro"],
        "preprocessing": "Count aggregation by year/borough/precinct (no offender/victim tables)",
        "units": "incidents per period/area",
        "missing_value_handling": "Exclude null coordinates from spatial summaries only",
        "offline_availability": "acquired_independent_benchmark",
        "runtime_availability": "not_applicable_wrong_geography",
        "validity_and_limitations": "Replaces archived 833y-fsy8; unrelated to non-NYC cameras.",
        "permitted_use": "Independent historical macro research only",
    },
    {
        "feature": "lighting_risk",
        "classification": "PROXY (LTDv2 weather/time, NariSafe lighting_score) | CONTEXT_ONLY (NYC 311)",
        "actual_source": "LTDv2 Valid.json weather meta; NYC 311 erm2-nwe9 (2025); NariSafe lighting_score",
        "raw_columns": ["date_captured", "meta", "complaint_type", "descriptor", "lighting_score"],
        "preprocessing": "Preserve availability indicator; do NOT treat 311 tickets as lux readings",
        "units": "ticket count / proxy score / weather metadata",
        "missing_value_handling": "Explicit lighting_data_available flag",
        "offline_availability": "acquired_proxy_and_context_only",
        "runtime_availability": "partial_time_of_day_or_cv_meta",
        "validity_and_limitations": "311 tickets are complaint reports, NOT direct illuminance measurements.",
        "permitted_use": "Contextual visibility/low-confidence review factor only",
    },
]


def write_feature_coverage_report(out_path: Path) -> dict[str, Any]:
    report = {
        "schema_version": "2.0-phase4b-final",
        "note": (
            "Internal research feature audit ONLY — zero fields added to canonical "
            "AIAnalyzeRequest/AIAnalyzeResponse. Unrelated datasets remain strictly separate."
        ),
        "feature_count": len(FEATURE_COVERAGE),
        "features": FEATURE_COVERAGE,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[1] / "reports" / "feature_coverage.json"
    write_feature_coverage_report(target)
    print(f"Wrote {target}")
