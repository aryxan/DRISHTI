"""Unit tests for canonical Pydantic v2 schemas, privacy guards, and config."""

import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.config import AIServiceSettings, get_settings  # noqa: E402
from ai_service.schemas import (  # noqa: E402
    AIAnalyzeRequest,
    AIAnalyzeResponse,
    CVEventIn,
    FORBIDDEN_PRIVACY_KEYS,
    OSINTContextItem,
    validate_response_for_request,
)


def _valid_osint_item(**overrides):
    data = {
        "source_id": "osint-01",
        "source_name": "Regional Advisory Feed",
        "retrieved_at": "2026-12-24T00:45:00Z",
        "reliability": 0.85,
        "summary": "Scheduled maintenance near North Gate.",
    }
    data.update(overrides)
    return data


def _valid_ai_request(**overrides):
    data = {
        "incident_id": "3f9a1c2e-8b4d-4c1a-9f11-1234567890ab",
        "event_ids": ["evt-cam01-20261224-0001"],
        "osint_context": [_valid_osint_item()],
        "camera_context": {"camera_id": "cam-gate-01", "zone_id": "zone-north-gate"},
        "requested_output": ["summary", "threat_score", "reason_codes"],
    }
    data.update(overrides)
    return data


def _valid_ai_response(**overrides):
    data = {
        "incident_id": "3f9a1c2e-8b4d-4c1a-9f11-1234567890ab",
        "model_name": "drishti-behavioral-llm",
        "system_prompt_version": "v1.0",
        "summary": "Single individual loitering near north gate perimeter for 42.5s.",
        "explanation": "Duration exceeds 30s zone threshold; no corroborating OSINT threat.",
        "recommended_review": "Verify perimeter camera feed and guard patrol log.",
        "threat_score": 55.0,
        "confidence": 0.86,
        "reason_codes": ["ZONE_LOITERING", "PERIMETER_PROXIMITY"],
        "human_review_required": False,
    }
    data.update(overrides)
    return data


def _valid_cv_event(**overrides):
    data = {
        "event_id": "evt-cam01-20261224-0001",
        "camera_id": "cam-gate-01",
        "event_type": "perimeter_loitering",
        "timestamp": "2026-12-24T01:00:00Z",
        "zone_id": "zone-north-gate",
        "duration_sec": 42.5,
        "confidence": 0.91,
        "evidence_uri": "s3://drishti-evidence/cam-gate-01/evt-0001.mp4",
        "evidence_sha256": "a" * 64,
        "metadata": {"track_count": 1, "posture": "standing"},
    }
    data.update(overrides)
    return data


EXPECTED_RESPONSE_KEYS = {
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


# ---------------------------------------------------------------------------
# Valid payloads & optional defaults
# ---------------------------------------------------------------------------


def test_valid_ai_request_and_response() -> None:
    req = AIAnalyzeRequest.model_validate(_valid_ai_request())
    resp = AIAnalyzeResponse.model_validate(_valid_ai_response())
    assert req.incident_id == resp.incident_id
    assert len(req.osint_context) == 1
    assert resp.threat_score == 55.0
    assert resp.human_review_required is False


def test_ai_request_optional_field_defaults() -> None:
    req = AIAnalyzeRequest.model_validate(
        {"incident_id": "inc-minimal", "event_ids": ["evt-1"]}
    )
    assert req.osint_context == []
    assert req.camera_context == {}
    assert req.requested_output == []


def test_cv_event_optional_metadata_default() -> None:
    payload = _valid_cv_event()
    payload.pop("metadata")
    event = CVEventIn.model_validate(payload)
    assert event.metadata == {}


def test_ai_response_reason_codes_default_and_full_serialization() -> None:
    payload = _valid_ai_response()
    payload.pop("reason_codes")
    resp = AIAnalyzeResponse.model_validate(payload)
    assert resp.reason_codes == []
    dumped = resp.model_dump(mode="json")
    assert set(dumped.keys()) == EXPECTED_RESPONSE_KEYS
    assert len(dumped) == 10


# ---------------------------------------------------------------------------
# Required fields, extra fields, empty event_ids, invalid types
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["incident_id", "event_ids"])
def test_ai_request_missing_required_fields(field: str) -> None:
    payload = _valid_ai_request()
    payload.pop(field)
    with pytest.raises(ValidationError):
        AIAnalyzeRequest.model_validate(payload)


@pytest.mark.parametrize(
    "field",
    [
        "incident_id",
        "model_name",
        "system_prompt_version",
        "summary",
        "explanation",
        "recommended_review",
        "threat_score",
        "confidence",
        "human_review_required",
    ],
)
def test_ai_response_missing_required_fields(field: str) -> None:
    payload = _valid_ai_response()
    payload.pop(field)
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(payload)


@pytest.mark.parametrize(
    "field",
    ["source_id", "source_name", "retrieved_at", "reliability", "summary"],
)
def test_osint_missing_required_fields(field: str) -> None:
    payload = _valid_osint_item()
    payload.pop(field)
    with pytest.raises(ValidationError):
        OSINTContextItem.model_validate(payload)


def test_extra_top_level_fields_forbidden() -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeRequest.model_validate(_valid_ai_request(event_type="perimeter_loitering"))
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(_valid_ai_response(extra_field="nope"))
    with pytest.raises(ValidationError):
        OSINTContextItem.model_validate(_valid_osint_item(url="https://example.com"))
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(_valid_cv_event(extra_field=123))


def test_empty_event_ids_rejected() -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeRequest.model_validate(_valid_ai_request(event_ids=[]))


def test_invalid_field_types_rejected() -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeRequest.model_validate(_valid_ai_request(event_ids="evt-1"))
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(_valid_ai_response(threat_score="high"))
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(_valid_ai_response(confidence="not-a-float"))
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(_valid_ai_response(reason_codes="ZONE_LOITERING"))
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(_valid_cv_event(duration_sec="long"))


# ---------------------------------------------------------------------------
# String length & numerical range boundaries
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("model", "factory", "field", "max_len"),
    [
        (AIAnalyzeRequest, _valid_ai_request, "incident_id", 128),
        (AIAnalyzeResponse, _valid_ai_response, "incident_id", 128),
        (AIAnalyzeResponse, _valid_ai_response, "model_name", 128),
        (AIAnalyzeResponse, _valid_ai_response, "system_prompt_version", 64),
        (OSINTContextItem, _valid_osint_item, "source_id", 128),
        (OSINTContextItem, _valid_osint_item, "source_name", 256),
        (OSINTContextItem, _valid_osint_item, "summary", 4000),
        (CVEventIn, _valid_cv_event, "event_id", 128),
        (CVEventIn, _valid_cv_event, "camera_id", 128),
        (CVEventIn, _valid_cv_event, "event_type", 128),
        (CVEventIn, _valid_cv_event, "zone_id", 128),
        (CVEventIn, _valid_cv_event, "evidence_uri", 1024),
    ],
)
def test_string_length_constraints(model, factory, field: str, max_len: int) -> None:
    model.model_validate(factory(**{field: "x" * max_len}))
    with pytest.raises(ValidationError):
        model.model_validate(factory(**{field: ""}))
    with pytest.raises(ValidationError):
        model.model_validate(factory(**{field: "x" * (max_len + 1)}))


@pytest.mark.parametrize("field", ["summary", "explanation", "recommended_review"])
def test_ai_response_non_empty_text_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(_valid_ai_response(**{field: ""}))


@pytest.mark.parametrize("score", [0.0, 69.99, 70.0, 100.0])
def test_threat_score_valid_boundaries(score: float) -> None:
    resp = AIAnalyzeResponse.model_validate(_valid_ai_response(threat_score=score))
    assert resp.threat_score == score


@pytest.mark.parametrize("score", [-0.01, 100.01])
def test_threat_score_out_of_range(score: float) -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(_valid_ai_response(threat_score=score))


@pytest.mark.parametrize("conf", [0.0, 0.59, 0.6, 1.0])
def test_confidence_valid_boundaries(conf: float) -> None:
    resp = AIAnalyzeResponse.model_validate(_valid_ai_response(confidence=conf))
    assert resp.confidence == conf
    cv = CVEventIn.model_validate(_valid_cv_event(confidence=conf))
    assert cv.confidence == conf


@pytest.mark.parametrize("conf", [-0.01, 1.01])
def test_confidence_out_of_range(conf: float) -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeResponse.model_validate(_valid_ai_response(confidence=conf))
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(_valid_cv_event(confidence=conf))


def test_negative_event_duration_rejected() -> None:
    assert CVEventIn.model_validate(_valid_cv_event(duration_sec=0.0)).duration_sec == 0.0
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(_valid_cv_event(duration_sec=-0.1))


# ---------------------------------------------------------------------------
# OSINT reliability & datetime validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", [0.0, 0.5, 1.0, 0, 1, "high", "B2", "medium"])
def test_osint_reliability_numeric_and_string_valid(value) -> None:
    item = OSINTContextItem.model_validate(_valid_osint_item(reliability=value))
    assert item.reliability == value


@pytest.mark.parametrize("value", [True, False])
def test_osint_reliability_boolean_rejected(value: bool) -> None:
    with pytest.raises(ValidationError):
        OSINTContextItem.model_validate(_valid_osint_item(reliability=value))


@pytest.mark.parametrize(
    "value",
    [-0.01, 1.01, -1, 2, float("nan"), float("inf"), float("-inf")],
)
def test_osint_reliability_numeric_out_of_range_rejected(value) -> None:
    with pytest.raises(ValidationError):
        OSINTContextItem.model_validate(_valid_osint_item(reliability=value))


@pytest.mark.parametrize("value", ["0.85", "-0.1", "1.5", "high"])
def test_osint_reliability_strings_preserved_as_str(value: str) -> None:
    """In Pydantic v2 smart union mode (float | str), strings remain un-coerced str.

    Matches canonical backend app/schemas.py behavior; semantic interpretation
    of string reliability values is deferred to Phase 6 (osint_wrapper.py).
    """
    item = OSINTContextItem.model_validate(_valid_osint_item(reliability=value))
    assert isinstance(item.reliability, str)
    assert item.reliability == value


@pytest.mark.parametrize("bad_dt", ["not-a-date", "2026-13-45T99:00:00Z", ""])
def test_invalid_datetime_rejected(bad_dt: str) -> None:
    with pytest.raises(ValidationError):
        OSINTContextItem.model_validate(_valid_osint_item(retrieved_at=bad_dt))
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(_valid_cv_event(timestamp=bad_dt))


# ---------------------------------------------------------------------------
# SHA-256 validation & normalization
# ---------------------------------------------------------------------------


def test_sha256_uppercase_normalized_to_lowercase() -> None:
    upper = "A" * 32 + "F" * 32
    event = CVEventIn.model_validate(_valid_cv_event(evidence_sha256=upper))
    assert event.evidence_sha256 == upper.lower()


@pytest.mark.parametrize(
    "bad_sha",
    [
        "a" * 63,  # too short
        "a" * 65,  # too long
        "g" * 64,  # non-hex character
        "a" * 63 + " ",  # trailing space
    ],
)
def test_invalid_sha256_rejected(bad_sha: str) -> None:
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(_valid_cv_event(evidence_sha256=bad_sha))


# ---------------------------------------------------------------------------
# Privacy forbidden-key guards (top-level, case-insensitive, nested)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", sorted(FORBIDDEN_PRIVACY_KEYS))
def test_forbidden_privacy_keys_rejected_top_level(key: str) -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeRequest.model_validate(_valid_ai_request(camera_context={key: "blocked"}))
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(_valid_cv_event(metadata={key: "blocked"}))


def test_forbidden_privacy_keys_case_insensitive() -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeRequest.model_validate(
            _valid_ai_request(camera_context={"Aadhaar_Number": "0000-0000-0000"})
        )
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(
            _valid_cv_event(metadata={"RAW_FRAME": "base64data"})
        )


def test_forbidden_privacy_keys_nested_structures() -> None:
    with pytest.raises(ValidationError):
        AIAnalyzeRequest.model_validate(
            _valid_ai_request(
                camera_context={
                    "observations": [
                        {"metadata": {"face_embedding": [0.1, 0.2]}},
                    ]
                }
            )
        )
    with pytest.raises(ValidationError):
        CVEventIn.model_validate(
            _valid_cv_event(
                metadata={
                    "details": {"nested": [{"Watchlist_Match": True}]},
                }
            )
        )


# ---------------------------------------------------------------------------
# Human-review safeguards & incident_id consistency helper
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("threat_score", "confidence", "input_flag", "expected_flag"),
    [
        (69.9, 0.6, False, False),   # just below threat threshold, at conf threshold
        (70.0, 0.9, False, True),    # at threat threshold -> forced True
        (85.0, 0.95, False, True),   # above threat threshold -> forced True
        (20.0, 0.59, False, True),   # below conf threshold -> forced True
        (20.0, 0.6, False, False),   # at conf threshold -> stays False
        (10.0, 0.95, True, True),    # existing True flag MUST be preserved
    ],
)
def test_human_review_threshold_and_flag_preservation(
    threat_score: float,
    confidence: float,
    input_flag: bool,
    expected_flag: bool,
) -> None:
    resp = AIAnalyzeResponse.model_validate(
        _valid_ai_response(
            threat_score=threat_score,
            confidence=confidence,
            human_review_required=input_flag,
        )
    )
    assert resp.human_review_required is expected_flag


def test_validate_response_for_request_incident_id_parity() -> None:
    req = AIAnalyzeRequest.model_validate(_valid_ai_request())
    matching_resp = AIAnalyzeResponse.model_validate(_valid_ai_response())
    assert validate_response_for_request(req, matching_resp) is matching_resp

    mismatched_resp = AIAnalyzeResponse.model_validate(
        _valid_ai_response(incident_id="different-incident-id")
    )
    with pytest.raises(ValueError, match="Incident ID mismatch"):
        validate_response_for_request(req, mismatched_resp)


# ---------------------------------------------------------------------------
# Settings / configuration sanity
# ---------------------------------------------------------------------------


def test_config_defaults_and_deferred_ollama_model() -> None:
    get_settings.cache_clear()
    settings = AIServiceSettings(_env_file=None)
    assert settings.AI_SERVICE_HOST == "127.0.0.1"
    assert settings.AI_SERVICE_PORT == 8001
    assert settings.HIGH_RISK_THREAT_THRESHOLD == 70.0
    assert settings.LOW_CONFIDENCE_THRESHOLD == 0.6
    assert settings.OLLAMA_MODEL == ""
