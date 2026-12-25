"""Canonical Pydantic v2 schemas and privacy/validation guards for /ai_service.

Mirrors the locked backend contract in ``app/schemas.py`` and
``contracts/openapi.json`` with the following intentionally stricter safeguards:
1. Recursive, case-insensitive forbidden privacy-key scanning across nested
   dicts, lists, tuples, and sets in ``camera_context`` and ``metadata``
   (the backend checks top-level keys only).
2. Explicit rejection of ``bool`` values for ``OSINTContextItem.reliability``
   before Pydantic coercion, plus rejection of non-finite floats (NaN / Inf).
3. ``validate_response_for_request`` helper to enforce ``incident_id`` parity
   between an originating request and its response without adding extra fields.
"""

from datetime import datetime
import math
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

HIGH_RISK_THREAT_THRESHOLD: float = 70.0
LOW_CONFIDENCE_THRESHOLD: float = 0.6

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")

# Exact forbidden key list from app/schemas.py and README.md.
FORBIDDEN_PRIVACY_KEYS: frozenset[str] = frozenset(
    {
        "face_embedding",
        "face_id",
        "facial_recognition",
        "biometric",
        "biometrics",
        "aadhaar",
        "aadhaar_number",
        "watchlist_match",
        "raw_frame",
        "raw_video",
        "frame_base64",
    }
)


def _collect_forbidden_keys(value: Any, path: str = "") -> list[str]:
    """Recursively collect forbidden privacy keys (case-insensitive) with paths."""
    violations: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            key_str = str(key)
            current_path = f"{path}.{key_str}" if path else key_str
            if isinstance(key, str) and key.lower() in FORBIDDEN_PRIVACY_KEYS:
                violations.append(current_path)
            violations.extend(_collect_forbidden_keys(item, current_path))
    elif isinstance(value, (list, tuple, set)):
        for index, item in enumerate(value):
            item_path = f"{path}[{index}]" if path else f"[{index}]"
            violations.extend(_collect_forbidden_keys(item, item_path))
    return violations


def check_no_forbidden_privacy_keys(payload: dict[str, Any]) -> None:
    """Reject biometric, identity, Aadhaar, watchlist, or raw-frame fields.

    Intentionally stricter than the backend's top-level check: inspects nested
    mappings and sequences recursively and case-insensitively.
    """
    violations = sorted(set(_collect_forbidden_keys(payload)))
    if violations:
        raise ValueError(
            f"Privacy policy violation: forbidden fields {violations} are not permitted."
        )


def _validate_numeric_reliability(value: int | float) -> None:
    """Ensure a numeric reliability value is finite and within [0.0, 1.0]."""
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError("Numeric reliability must be a finite number.")
    if not (0.0 <= numeric <= 1.0):
        raise ValueError("Numeric reliability must be between 0.0 and 1.0.")


class CVEventIn(BaseModel):
    """Reference and testing schema mirroring backend CVEventIn.

    NOTE: These fields are NOT currently forwarded inside AIAnalyzeRequest by
    the central backend. Do not assume CVEventIn observations are available on
    POST /analyze until the backend delivery mechanism is agreed upon.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(..., min_length=1, max_length=128)
    camera_id: str = Field(..., min_length=1, max_length=128)
    event_type: str = Field(..., min_length=1, max_length=128)
    timestamp: datetime
    zone_id: str = Field(..., min_length=1, max_length=128)
    duration_sec: float = Field(..., ge=0.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    evidence_uri: str = Field(..., min_length=1, max_length=1024)
    evidence_sha256: str = Field(..., min_length=64, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("evidence_sha256")
    @classmethod
    def validate_sha256(cls, value: str) -> str:
        """Require a 64-character hexadecimal SHA-256 digest and lowercase it."""
        if not _SHA256_RE.match(value):
            raise ValueError("evidence_sha256 must be a valid 64-character hex SHA-256 digest.")
        return value.lower()

    @field_validator("metadata")
    @classmethod
    def validate_metadata_privacy(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Recursively reject forbidden privacy keys in event metadata."""
        check_no_forbidden_privacy_keys(value)
        return value


class OSINTContextItem(BaseModel):
    """Structured OSINT context item forwarded to the AI service."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1, max_length=128)
    source_name: str = Field(..., min_length=1, max_length=256)
    retrieved_at: datetime
    reliability: float | str
    summary: str = Field(..., min_length=1, max_length=4000)

    @field_validator("reliability", mode="before")
    @classmethod
    def reject_bool_and_check_raw_number(cls, value: Any) -> Any:
        """Reject booleans before coercion and validate raw numeric bounds."""
        if isinstance(value, bool):
            raise ValueError("Boolean values are not permitted for reliability.")
        if isinstance(value, (int, float)):
            _validate_numeric_reliability(value)
        return value

    @field_validator("reliability", mode="after")
    @classmethod
    def validate_parsed_reliability(cls, value: float | str) -> float | str:
        """Validate numeric reliability after Pydantic parsing/coercion."""
        if isinstance(value, (int, float)):
            _validate_numeric_reliability(value)
        return value


class AIAnalyzeRequest(BaseModel):
    """Request payload received from backend at POST /analyze.

    Accepts both the base 5-field contract and the optional top-level enriched
    incident fields forwarded by ``origin/main``'s ``_build_ai_outbound_payload``,
    while keeping ``extra="forbid"`` for unknown keys.
    """

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(..., min_length=1, max_length=128)
    event_ids: list[str] = Field(..., min_length=1)
    osint_context: list[OSINTContextItem] = Field(default_factory=list)
    camera_context: dict[str, Any] = Field(default_factory=dict)
    requested_output: list[str] = Field(default_factory=list)

    # Optional top-level enriched incident fields forwarded by origin/main
    event_id: str | None = Field(default=None, min_length=1, max_length=128)
    camera_id: str | None = Field(default=None, min_length=1, max_length=128)
    zone_id: str | None = Field(default=None, min_length=1, max_length=128)
    event_type: str | None = Field(default=None, min_length=1, max_length=128)
    timestamp: datetime | None = None
    duration_sec: float | None = Field(default=None, ge=0.0)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    evidence_uri: str | None = Field(default=None, min_length=1, max_length=1024)
    evidence_sha256: str | None = Field(default=None, min_length=64, max_length=64)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("evidence_sha256")
    @classmethod
    def validate_sha256(cls, value: str | None) -> str | None:
        """Require a valid 64-character hex SHA-256 digest when provided."""
        if value is None:
            return None
        if not _SHA256_RE.match(value):
            raise ValueError("evidence_sha256 must be a valid 64-character hex SHA-256 digest.")
        return value.lower()

    @field_validator("metadata", mode="before")
    @classmethod
    def coerce_null_metadata(cls, value: Any) -> Any:
        """Coerce omitted/null metadata to an empty dict before validation."""
        return {} if value is None else value

    @field_validator("metadata")
    @classmethod
    def validate_metadata_privacy(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Recursively reject forbidden privacy keys in enriched metadata."""
        check_no_forbidden_privacy_keys(value)
        return value

    @field_validator("camera_context")
    @classmethod
    def validate_camera_context_privacy(cls, value: dict[str, Any]) -> dict[str, Any]:
        """Recursively reject forbidden privacy keys in camera context."""
        check_no_forbidden_privacy_keys(value)
        return value


class AIAnalyzeResponse(BaseModel):
    """Strictly validated AI analysis response matching backend contract."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(..., min_length=1, max_length=128)
    model_name: str = Field(..., min_length=1, max_length=128)
    system_prompt_version: str = Field(..., min_length=1, max_length=64)
    summary: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    recommended_review: str = Field(..., min_length=1)
    threat_score: float = Field(..., ge=0.0, le=100.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    # Preserved as optional with default_factory=list to match backend schema;
    # serialization via model_dump() always includes all ten fields.
    reason_codes: list[str] = Field(default_factory=list)
    human_review_required: bool

    @model_validator(mode="after")
    def enforce_human_review_policy(self) -> "AIAnalyzeResponse":
        """Force human review when threat_score >= 70.0 or confidence < 0.6.

        Preserves an existing human_review_required=True flag and never resets
        it to False.
        """
        if (
            self.threat_score >= HIGH_RISK_THREAT_THRESHOLD
            or self.confidence < LOW_CONFIDENCE_THRESHOLD
        ):
            self.human_review_required = True
        return self


def validate_response_for_request(
    request: AIAnalyzeRequest,
    response: AIAnalyzeResponse,
) -> AIAnalyzeResponse:
    """Ensure the response preserves the originating request's incident_id."""
    if response.incident_id != request.incident_id:
        raise ValueError(
            f"Incident ID mismatch: expected '{request.incident_id}', "
            f"got '{response.incident_id}'."
        )
    return response
