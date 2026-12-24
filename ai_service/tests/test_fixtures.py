"""Validation tests for Phase 3 synthetic fixtures and real-data import rules."""

import json
from pathlib import Path
import sys
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.schemas import (  # noqa: E402
    AIAnalyzeRequest,
    AIAnalyzeResponse,
    CVEventIn,
    OSINTContextItem,
)

MOCKS_DIR = Path(__file__).resolve().parent.parent / "mocks"

SCHEMA_MAP: dict[str, type[BaseModel]] = {
    "CVEventIn": CVEventIn,
    "OSINTContextItem": OSINTContextItem,
    "AIAnalyzeRequest": AIAnalyzeRequest,
    "AIAnalyzeResponse": AIAnalyzeResponse,
}

PROVENANCE_KEYS = {
    "synthetic",
    "provenance",
    "scenario_id",
    "description",
    "event_type_status",
    "conflicts_with",
    "security_test",
    "is_duplicate_replay_of",
    "threat_score",
    "ground_truth_threat_score",
}


def _load_json(filename: str) -> dict[str, Any]:
    return json.loads((MOCKS_DIR / filename).read_text(encoding="utf-8"))


def validate_real_cv_import(records: list[dict[str, Any]]) -> list[CVEventIn]:
    """Validate an authorized list of real CVEventIn JSON objects.

    Raises ValueError on non-list/non-dict input or Pydantic ValidationError on
    incomplete, incompatible, extra-field, or privacy-violating records.
    """
    if not isinstance(records, list) or len(records) == 0:
        raise ValueError("Real CV import must be a non-empty JSON list of CVEventIn objects.")
    validated: list[CVEventIn] = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"Record at index {index} must be a JSON object.")
        validated.append(CVEventIn.model_validate(record))
    return validated


# ---------------------------------------------------------------------------
# Valid synthetic fixtures pass canonical schemas & keep provenance external
# ---------------------------------------------------------------------------


def test_fixture_counts_and_envelope_labels() -> None:
    cv_doc = _load_json("cv_events.json")
    osint_doc = _load_json("osint_context.json")
    req_doc = _load_json("ai_requests.json")
    inv_doc = _load_json("invalid_cases.json")

    assert cv_doc["synthetic"] is True
    assert osint_doc["synthetic"] is True
    assert req_doc["synthetic"] is True
    assert inv_doc["synthetic"] is True

    assert len(cv_doc["scenarios"]) == 8
    assert len(osint_doc["scenarios"]) == 5
    assert len(req_doc["scenarios"]) == 6
    assert len(inv_doc["scenarios"]) == 11
    total = (
        len(cv_doc["scenarios"])
        + len(osint_doc["scenarios"])
        + len(req_doc["scenarios"])
        + len(inv_doc["scenarios"])
    )
    assert total == 30


def test_all_valid_cv_events_pass_schema() -> None:
    doc = _load_json("cv_events.json")
    allowed_fields = set(CVEventIn.model_fields.keys())

    for scenario in doc["scenarios"]:
        assert scenario["synthetic"] is True
        assert scenario["provenance"]
        payload = scenario["payload"]
        assert set(payload.keys()).issubset(allowed_fields)
        assert set(payload.keys()).isdisjoint(PROVENANCE_KEYS)
        parsed = CVEventIn.model_validate(payload)
        assert parsed.evidence_sha256 == parsed.evidence_sha256.lower()

    # Check missing optional metadata defaults cleanly (cv_06)
    cv_06 = next(
        s for s in doc["scenarios"] if s["scenario_id"] == "cv_06_crowd_clustering_missing_metadata"
    )
    assert "metadata" not in cv_06["payload"]
    assert CVEventIn.model_validate(cv_06["payload"]).metadata == {}

    # Check uppercase SHA-256 normalization (cv_07)
    cv_07 = next(
        s
        for s in doc["scenarios"]
        if s["scenario_id"] == "cv_07_boundary_duration_confidence_uppercase_sha"
    )
    assert cv_07["payload"]["evidence_sha256"].isupper()
    assert CVEventIn.model_validate(cv_07["payload"]).evidence_sha256.islower()


def test_all_valid_osint_items_pass_schema() -> None:
    doc = _load_json("osint_context.json")
    allowed_fields = set(OSINTContextItem.model_fields.keys())
    has_numeric = False
    has_string = False

    for scenario in doc["scenarios"]:
        assert scenario["synthetic"] is True
        payload = scenario["payload"]
        assert set(payload.keys()) == allowed_fields
        assert set(payload.keys()).isdisjoint(PROVENANCE_KEYS)
        parsed = OSINTContextItem.model_validate(payload)
        if isinstance(parsed.reliability, (int, float)):
            has_numeric = True
        elif isinstance(parsed.reliability, str):
            has_string = True

    assert has_numeric and has_string


def test_all_valid_ai_requests_pass_schema_and_no_cv_leakage() -> None:
    doc = _load_json("ai_requests.json")
    allowed_fields = set(AIAnalyzeRequest.model_fields.keys())
    disallowed_cv_fields = {"event_type", "duration_sec", "confidence", "evidence_uri", "evidence_sha256"}

    for scenario in doc["scenarios"]:
        assert scenario["synthetic"] is True
        payload = scenario["payload"]
        assert set(payload.keys()).issubset(allowed_fields)
        assert set(payload.keys()).isdisjoint(disallowed_cv_fields)
        assert set(payload.keys()).isdisjoint(PROVENANCE_KEYS)
        AIAnalyzeRequest.model_validate(payload)

    # Verify minimal request omits all optional fields
    req_02 = next(
        s for s in doc["scenarios"] if s["scenario_id"] == "req_02_minimal_required_fields_only"
    )
    parsed_min = AIAnalyzeRequest.model_validate(req_02["payload"])
    assert parsed_min.osint_context == []
    assert parsed_min.camera_context == {}
    assert parsed_min.requested_output == []


# ---------------------------------------------------------------------------
# Event reference consistency & duplicate replay pair
# ---------------------------------------------------------------------------


def test_ai_request_event_ids_reference_known_cv_events() -> None:
    cv_doc = _load_json("cv_events.json")
    req_doc = _load_json("ai_requests.json")
    known_event_ids = {s["payload"]["event_id"] for s in cv_doc["scenarios"]}

    for scenario in req_doc["scenarios"]:
        for event_id in scenario["payload"]["event_ids"]:
            assert event_id in known_event_ids, (
                f"{scenario['scenario_id']} references unknown event_id '{event_id}'"
            )


def test_duplicate_event_id_replay_scenario() -> None:
    cv_doc = _load_json("cv_events.json")
    by_id = {s["scenario_id"]: s for s in cv_doc["scenarios"]}
    original = by_id["cv_01_loitering_standard"]
    replay = by_id["cv_08_duplicate_event_id_replay"]
    assert replay["is_duplicate_replay_of"] == "cv_01_loitering_standard"
    assert replay["payload"]["event_id"] == original["payload"]["event_id"]


# ---------------------------------------------------------------------------
# Invalid cases fail strictly for their documented reasons
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "scenario",
    _load_json("invalid_cases.json")["scenarios"],
    ids=lambda s: s["scenario_id"],
)
def test_invalid_fixtures_rejected(scenario: dict[str, Any]) -> None:
    model_cls = SCHEMA_MAP[scenario["target_schema"]]
    with pytest.raises(ValidationError) as exc_info:
        model_cls.model_validate(scenario["payload"])

    err_text = str(exc_info.value).lower()
    category = scenario["expected_error_category"]
    if category == "privacy_violation" or category == "privacy_violation_nested":
        assert "privacy policy violation" in err_text
    elif category == "sha256_format":
        assert "evidence_sha256" in err_text and ("sha-256" in err_text or "64 characters" in err_text)
    elif category == "invalid_reliability_bool":
        assert "boolean" in err_text
    elif category == "extra_field_forbidden":
        assert "extra" in err_text
    elif category == "missing_required_field":
        assert "missing" in err_text or "field required" in err_text
    elif category == "min_length_violation":
        assert "at least 1 item" in err_text or "too_short" in err_text


# ---------------------------------------------------------------------------
# Real-data import validation rejects incomplete/incompatible payloads
# ---------------------------------------------------------------------------


def test_real_data_import_accepts_valid_canonical_batch() -> None:
    cv_doc = _load_json("cv_events.json")
    sample_valid = [cv_doc["scenarios"][0]["payload"]]
    parsed = validate_real_cv_import(sample_valid)
    assert len(parsed) == 1
    assert parsed[0].event_id == "evt-syn-cam01-0001"


def test_real_data_import_rejects_empty_or_non_dict() -> None:
    with pytest.raises(ValueError, match="non-empty"):
        validate_real_cv_import([])
    with pytest.raises(ValueError, match="must be a JSON object"):
        validate_real_cv_import(["not-a-dict"])  # type: ignore[list-item]


def test_real_data_import_rejects_envelope_keys_and_incomplete_records() -> None:
    cv_doc = _load_json("cv_events.json")
    valid_payload = dict(cv_doc["scenarios"][0]["payload"])

    # Envelope / provenance key mistakenly mixed into canonical payload
    with_synthetic = dict(valid_payload)
    with_synthetic["synthetic"] = False
    with pytest.raises(ValidationError):
        validate_real_cv_import([with_synthetic])

    # Incomplete record (missing evidence_sha256)
    incomplete = dict(valid_payload)
    incomplete.pop("evidence_sha256")
    with pytest.raises(ValidationError):
        validate_real_cv_import([incomplete])

    # Privacy violation inside nested metadata
    with_privacy = dict(valid_payload)
    with_privacy["metadata"] = {"nested": {"biometric": "blocked"}}
    with pytest.raises(ValidationError):
        validate_real_cv_import([with_privacy])


def test_phase3_documentation_files_exist() -> None:
    assert (MOCKS_DIR / "README.md").is_file()
    assert (MOCKS_DIR / "DATASET_COMPATIBILITY.md").is_file()
