"""Unit tests for Phase 4B research pipeline guards (no network or raw datasets needed)."""

from pathlib import Path
import sys

import pytest

pd = pytest.importorskip("pandas")

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.experiments.acquisition.manifest import (  # noqa: E402
    assert_no_demographic_columns,
    record_dataset_entry,
    sha256_file,
)
from ai_service.experiments.evaluation.feature_coverage import FEATURE_COVERAGE  # noqa: E402
from ai_service.experiments.preprocessing.audit_and_prepare import (  # noqa: E402
    assign_grouped_splits,
    assign_temporal_split,
    validate_sensor_join,
)
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse  # noqa: E402


def test_sha256_and_manifest_roundtrip(tmp_path: Path) -> None:
    sample = tmp_path / "sample.txt"
    sample.write_bytes(b"drishti-phase4b")
    digest = sha256_file(sample)
    assert len(digest) == 64
    assert digest == sha256_file(sample)

    manifest_path = tmp_path / "manifest.json"
    entry = record_dataset_entry(
        manifest_path,
        dataset_key="unit_test",
        dataset_name="Unit Test Dataset",
        official_source_url="https://example.org/data",
        query_or_download_url="https://example.org/data.csv",
        dataset_version="v1",
        license_name="MIT",
        query_filters={"year": 2025},
        selected_columns=["id", "timestamp", "counts"],
        time_coverage="2025",
        record_count=10,
        file_path=sample,
        preprocessing_version="phase4b-v1.0",
        known_limitations=["test only"],
    )
    assert entry["sha256"] == digest
    assert entry["file_size_bytes"] == len(b"drishti-phase4b")


def test_demographic_columns_strictly_rejected() -> None:
    for bad in ("susp_race", "VIC_SEX", "perp_age_group", "susp_age_group"):
        with pytest.raises(ValueError, match="Privacy policy violation"):
            assert_no_demographic_columns(["cmplnt_num", bad], "test_ds")


def test_grouped_split_has_zero_city_overlap() -> None:
    cities = pd.Series(["A", "A", "B", "C", "D", "E", "F", "G", "H", "I", "J"])
    splits = assign_grouped_splits(cities, train_frac=0.7, val_frac=0.15, seed=42)
    assert set(splits.unique()) == {"train", "val", "test"}
    train_c = set(cities[splits == "train"])
    val_c = set(cities[splits == "val"])
    test_c = set(cities[splits == "test"])
    assert len(train_c & val_c) == 0
    assert len(train_c & test_c) == 0
    assert len(val_c & test_c) == 0


def test_temporal_split_enforces_purge_gap() -> None:
    ts = pd.Series(
        [
            "2026-03-31T23:00:00",
            "2026-04-03T12:00:00",
            "2026-04-08T00:00:00",
        ]
    )
    split = assign_temporal_split(
        ts,
        baseline_end=pd.Timestamp("2026-04-01T00:00:00"),
        eval_start=pd.Timestamp("2026-04-08T00:00:00"),
    )
    assert list(split) == ["baseline_train", "gap_or_excluded", "temporal_eval"]

    with pytest.raises(ValueError, match="strictly earlier"):
        assign_temporal_split(
            ts,
            baseline_end=pd.Timestamp("2026-04-08T00:00:00"),
            eval_start=pd.Timestamp("2026-04-01T00:00:00"),
        )


def test_sensor_join_validation_detects_unmatched_and_duplicates() -> None:
    sensors = pd.DataFrame({"id": ["S1", "S2", "S3"]})
    counts_ids = pd.Series(["S1", "S2", "S_MISSING"])
    res = validate_sensor_join(counts_ids, sensors)
    assert res["meta_id_is_unique"] is True
    assert res["matched_sensors"] == 2
    assert res["unmatched_in_counts"] == ["S_MISSING"]
    assert res["sensors_without_counts_count"] == 1


def test_phase4_feature_fixtures_strictly_canonical() -> None:
    import json
    from ai_service.schemas import CVEventIn

    fp = Path(__file__).resolve().parent.parent / "mocks" / "phase4_feature_fixtures.json"
    doc = json.loads(fp.read_text(encoding="utf-8"))
    assert doc["synthetic"] is True
    assert len(doc["scenarios"]) == 6
    allowed = set(CVEventIn.model_fields.keys())
    for s in doc["scenarios"]:
        assert s["synthetic"] is True
        assert set(s["payload"].keys()).issubset(allowed)
        ev = CVEventIn.model_validate(s["payload"])
        assert ev.evidence_sha256 == ev.evidence_sha256.lower()
        assert ev.metadata == {}


def test_feature_coverage_lists_all_12_original_features_without_api_drift() -> None:
    expected_features = {
        "zone_risk",
        "duration_sec",
        "crowd_density",
        "multi_camera_confirmation",
        "vehicle_present",
        "detection_confidence",
        "anomaly_score",
        "historical_crime_rate",
        "historical_severity_rate",
        "shooting_rate",
        "lighting_risk",
        "event_type",
    }
    assert {f["feature"] for f in FEATURE_COVERAGE} == expected_features
    # Confirm runtime API schemas accept the 5 base fields + 10 optional enriched CV fields
    # from origin/main (commit 9cc6a27), and were NOT polluted with offline research features.
    assert set(AIAnalyzeRequest.model_fields.keys()) == {
        "incident_id",
        "event_ids",
        "osint_context",
        "camera_context",
        "requested_output",
        "event_id",
        "camera_id",
        "zone_id",
        "event_type",
        "timestamp",
        "duration_sec",
        "confidence",
        "evidence_uri",
        "evidence_sha256",
        "metadata",
    }
    offline_only_features = {
        "zone_risk",
        "crowd_density",
        "multi_camera_confirmation",
        "vehicle_present",
        "anomaly_score",
        "historical_crime_rate",
        "historical_severity_rate",
        "shooting_rate",
        "lighting_risk",
    }
    assert set(AIAnalyzeRequest.model_fields.keys()).isdisjoint(offline_only_features)
    assert set(AIAnalyzeResponse.model_fields.keys()) == {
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
