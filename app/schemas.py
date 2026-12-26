"""Pydantic v2 schemas and privacy/validation guards for DRISHTI."""

from datetime import datetime
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Role = Literal["admin", "operator", "analyst", "viewer", "system"]
VALID_ROLES: tuple[Role, ...] = ("admin", "operator", "analyst", "viewer", "system")

_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_FORBIDDEN_PRIVACY_KEYS = frozenset(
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


def _check_no_forbidden_privacy_keys(payload: dict[str, Any]) -> None:
    """Reject biometric, identity, Aadhaar, or raw-frame fields."""
    lowered = {k.lower() for k in payload.keys()}
    overlap = lowered & _FORBIDDEN_PRIVACY_KEYS
    if overlap:
        raise ValueError(
            f"Privacy policy violation: forbidden fields {sorted(overlap)} are not permitted."
        )


class CVEventIn(BaseModel):
    """Behavioral CV event ingested from edge/vision pipeline."""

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
        if not _SHA256_RE.match(value):
            raise ValueError("evidence_sha256 must be a valid 64-character hex SHA-256 digest.")
        return value.lower()

    @field_validator("metadata")
    @classmethod
    def validate_metadata_privacy(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_no_forbidden_privacy_keys(value)
        return value


class CVEventIngestResponse(BaseModel):
    """Response returned after ingesting a CV event."""

    status: Literal["created", "duplicate"]
    incident_id: str
    event_id: str
    evidence_sha256: str
    human_review_required: bool


class OSINTContextItem(BaseModel):
    """Structured OSINT context item forwarded to the AI service."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(..., min_length=1, max_length=128)
    source_name: str = Field(..., min_length=1, max_length=256)
    retrieved_at: datetime
    reliability: float | str
    summary: str = Field(..., min_length=1, max_length=4000)

    @field_validator("reliability")
    @classmethod
    def validate_reliability(cls, value: float | str) -> float | str:
        if isinstance(value, (int, float)) and not (0.0 <= float(value) <= 1.0):
            raise ValueError("Numeric reliability must be between 0.0 and 1.0.")
        return value


class AIAnalyzeRequest(BaseModel):
    """Locked request payload forwarded to AI_SERVICE_URL/analyze."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(..., min_length=1, max_length=128)
    event_ids: list[str] = Field(..., min_length=1)
    osint_context: list[OSINTContextItem] = Field(default_factory=list)
    camera_context: dict[str, Any] = Field(default_factory=dict)
    requested_output: list[str] = Field(default_factory=list)

    @field_validator("camera_context")
    @classmethod
    def validate_camera_context_privacy(cls, value: dict[str, Any]) -> dict[str, Any]:
        _check_no_forbidden_privacy_keys(value)
        return value


class AIAnalyzeResponse(BaseModel):
    """Strictly validated AI analysis response."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(..., min_length=1, max_length=128)
    model_name: str = Field(..., min_length=1, max_length=128)
    system_prompt_version: str = Field(..., min_length=1, max_length=64)
    summary: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    recommended_review: str = Field(..., min_length=1)
    threat_score: float = Field(..., ge=0.0, le=100.0)
    confidence: float = Field(..., ge=0.0, le=1.0)
    reason_codes: list[str] = Field(default_factory=list)
    human_review_required: bool

    @model_validator(mode="after")
    def enforce_human_review_policy(self) -> "AIAnalyzeResponse":
        """Force human review for high/critical risk or low confidence."""
        if self.threat_score >= 70.0 or self.confidence < 0.6:
            self.human_review_required = True
        return self


class IncidentOut(BaseModel):
    """Serialized incident record returned by GET /api/v1/incidents."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    event_id: str
    camera_id: str
    event_type: str
    timestamp: datetime
    zone_id: str
    duration_sec: float
    confidence: float
    evidence_uri: str
    evidence_sha256: str
    metadata: dict[str, Any]
    status: str
    threat_score: float | None
    human_review_required: bool
    ai_analysis_json: dict[str, Any] | None = None
    created_at: datetime


class CameraQuarantineRequest(BaseModel):
    """Request to quarantine a camera via stubbed network isolation hook."""

    model_config = ConfigDict(extra="forbid")

    camera_id: str = Field(..., min_length=1, max_length=128)
    reason: str = Field(..., min_length=1, max_length=512)


class CameraQuarantineResponse(BaseModel):
    """Response confirming camera quarantine and audit recording."""

    status: Literal["quarantined"]
    camera_id: str
    reason: str
    quarantined_by: str
    network_hook_status: str
    timestamp: datetime


class EventAcknowledgeRequest(BaseModel):
    """Optional request body for acknowledging an event/incident."""

    model_config = ConfigDict(extra="ignore")

    acknowledged_by: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=512)


class EventAcknowledgeResponse(BaseModel):
    """Response confirming event/incident acknowledgment."""

    status: Literal["acknowledged"]
    incident_id: str
    event_id: str
    acknowledged_by: str
    acknowledged_at: datetime
    notes: str | None = None


class IncidentStatusUpdateRequest(BaseModel):
    """Request body for updating an incident's workflow status."""

    model_config = ConfigDict(extra="ignore")

    status: Literal["open", "acknowledged", "investigating", "resolved", "review"]
    notes: str | None = Field(default=None, max_length=512)


class IncidentStatusUpdateResponse(BaseModel):
    """Response confirming incident status update."""

    status: Literal["open", "acknowledged", "investigating", "resolved", "review"]
    incident_id: str
    event_id: str
    updated_by: str
    updated_at: datetime
    notes: str | None = None


class EvidenceUploadResponse(BaseModel):
    """Response confirming validated forensic evidence media upload."""

    status: Literal["uploaded"]
    incident_id: str
    event_id: str
    evidence_uri: str
    evidence_sha256: str
    content_type: str
    size_bytes: int
