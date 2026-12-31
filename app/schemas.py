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


class EventEvidenceSignedUrlResponse(BaseModel):
    """Signed evidence playback metadata for an ingested event."""

    event_id: str
    evidence_available: bool
    evidence_url: str | None = None
    expires_in: int = 0


UserRoleLiteral = Literal["admin", "operator", "analyst", "viewer"]
DashboardPortalLiteral = Literal["command-center", "security-auditor", "ai-portal"]
VALID_DASHBOARD_PORTALS: tuple[str, ...] = ("command-center", "security-auditor", "ai-portal")


def normalize_allowed_dashboards(
    dashboards: list[str] | None,
    role: str,
) -> list[str]:
    """Normalize dashboard rights with sensible role-based defaults when empty."""
    cleaned: list[str] = []
    if dashboards:
        for item in dashboards:
            val = str(item).strip().lower()
            if val in VALID_DASHBOARD_PORTALS and val not in cleaned:
                cleaned.append(val)
    if not cleaned:
        return ["security-auditor"] if role == "admin" else ["command-center"]
    return cleaned
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\+?[0-9\-\s()]{7,20}$")
_USERNAME_RE = re.compile(r"^[a-zA-Z0-9._-]{3,64}$")


class AuthLoginRequest(BaseModel):
    """Step-1 credentials login request."""

    model_config = ConfigDict(extra="ignore")

    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)
    delivery_target: str | None = Field(default=None, max_length=256)
    trusted_device_token: str | None = Field(default=None, max_length=2048)


class AuthVerifyOtpRequest(BaseModel):
    """Step-2 OTP verification request."""

    model_config = ConfigDict(extra="ignore")

    challenge_id: str = Field(..., min_length=1, max_length=64)
    otp_code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    remember_device: bool = False


class AuthResendOtpRequest(BaseModel):
    """Request to regenerate and resend a 6-digit OTP for an active challenge."""

    model_config = ConfigDict(extra="forbid")

    challenge_id: str = Field(..., min_length=1, max_length=64)


class AuthForgotPasswordRequest(BaseModel):
    """Request to send a password-reset OTP to the user's registered email."""

    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(..., min_length=3, max_length=256)


class AuthResetPasswordRequest(BaseModel):
    """Verify password-reset OTP and set a new password."""

    model_config = ConfigDict(extra="forbid")

    challenge_id: str = Field(..., min_length=1, max_length=64)
    otp_code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    new_password: str = Field(..., min_length=6, max_length=128)


class SecurityUserOut(BaseModel):
    """Serialized registered user profile for Security Auditor & session state."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    full_name: str
    email: str
    phone_number: str
    role: str
    allowed_dashboards: list[str] = Field(default_factory=list)

    @field_validator("allowed_dashboards", mode="before")
    @classmethod
    def _coerce_none_dashboards(cls, value: Any) -> list[str]:
        if value is None:
            return []
        return list(value) if isinstance(value, (list, tuple)) else []
    is_revoked: bool
    revoked_at: datetime | None = None
    revoked_by: str | None = None
    revoked_reason: str | None = None
    approval_status: str = "approved"
    approved_by: str | None = None
    approved_at: datetime | None = None
    last_signed_in_at: datetime | None = None
    last_signed_in_ip: str | None = None
    failed_attempts_count: int
    cooldown_until: datetime | None = None
    is_locked: bool = False
    locked_at: datetime | None = None
    locked_reason: str | None = None
    availability_status: str = "at_work"
    department: str | None = None
    location: str | None = None
    bio: str | None = None
    totp_enabled: bool = False
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def _ensure_allowed_dashboards(self) -> "SecurityUserOut":
        self.allowed_dashboards = normalize_allowed_dashboards(
            self.allowed_dashboards,
            self.role,
        )
        return self


SignupPortalRole = Literal["operator", "analyst"]


class AuthSignupRequest(BaseModel):
    """Public signup request creating a pending user for Security Auditor approval."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(..., min_length=2, max_length=128)
    email: str = Field(..., min_length=5, max_length=256)
    phone_number: str | None = Field(default=None, max_length=32)
    password: str = Field(..., min_length=6, max_length=128)
    role: SignupPortalRole = "operator"
    username: str | None = Field(default=None, min_length=3, max_length=64)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("A valid email address is required.")
        return cleaned

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not _PHONE_RE.match(cleaned):
            raise ValueError("A valid phone number (7-20 digits) is required.")
        return cleaned

    @field_validator("username")
    @classmethod
    def validate_optional_username(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip().lower()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError("Username must be 3-64 chars using letters, digits, ., _, or -.")
        return cleaned


class AuthSignupResponse(BaseModel):
    """Response confirming signup OTP was sent and account is queued for approval."""

    status: Literal["pending_approval"] = "pending_approval"
    message: str
    challenge_id: str
    delivery_target: str
    dev_otp: str | None = None
    user: SecurityUserOut


class SecurityUserApproveRequest(BaseModel):
    """Optional role & dashboard override when Security Auditor approves a pending signup."""

    model_config = ConfigDict(extra="forbid")

    role: UserRoleLiteral | None = None
    allowed_dashboards: list[DashboardPortalLiteral] | None = None


class UserProfileUpdateRequest(BaseModel):
    """Self-service profile & availability status update (all fields optional)."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=2, max_length=128)
    phone_number: str | None = Field(default=None, max_length=32)
    department: str | None = Field(default=None, max_length=128)
    location: str | None = Field(default=None, max_length=128)
    bio: str | None = Field(default=None, max_length=500)
    availability_status: Literal["at_work", "away", "holiday"] | None = None


class SecurityUserApprovalResponse(BaseModel):
    """Response after Security Auditor performs a status/security action on a user."""

    user: SecurityUserOut
    message: str = ""
    email_sent: bool
    email_error: str | None = None


class AuthVerifyOtpResponse(BaseModel):
    """Step-2 response issuing a signed Bearer JWT and verified user profile."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime
    user: SecurityUserOut
    session_id: str | None = None
    trusted_device_token: str | None = None


class AuthLoginResponse(BaseModel):
    """Step-1 response issuing a 6-digit OTP challenge or direct trusted-device JWT."""

    status: Literal["otp_required", "authenticated"]
    challenge_id: str | None = None
    username: str
    role: UserRoleLiteral
    delivery_target: str | None = None
    expires_in_sec: int = 300
    dev_otp: str | None = None
    auth_method: Literal["email_otp", "totp"] = "email_otp"
    fallback_available: bool = False
    access_token: str | None = None
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime | None = None
    user: SecurityUserOut | None = None
    session_id: str | None = None
    trusted_device_token: str | None = None


class SecurityUserCreate(BaseModel):
    """Create a new user in the database with mandatory name, email, and phone."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=64)
    full_name: str = Field(..., min_length=2, max_length=128)
    email: str = Field(..., min_length=5, max_length=256)
    phone_number: str = Field(..., min_length=7, max_length=32)
    password: str = Field(..., min_length=6, max_length=128)
    role: UserRoleLiteral = "operator"
    allowed_dashboards: list[DashboardPortalLiteral] | None = None

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError("Username must be 3-64 chars using letters, digits, ., _, or -.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("A valid mandatory email address is required.")
        return cleaned

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        cleaned = value.strip()
        if not _PHONE_RE.match(cleaned):
            raise ValueError("A valid mandatory phone number (7-20 digits) is required.")
        return cleaned


class SecurityUserCredentialsUpdate(BaseModel):
    """Update credentials or mandatory profile fields for an existing database user."""

    model_config = ConfigDict(extra="forbid")

    challenge_id: str | None = Field(default=None, max_length=64)
    otp_code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    full_name: str | None = Field(default=None, min_length=2, max_length=128)
    email: str | None = Field(default=None, min_length=5, max_length=256)
    phone_number: str | None = Field(default=None, min_length=7, max_length=32)
    role: UserRoleLiteral | None = None
    allowed_dashboards: list[DashboardPortalLiteral] | None = None
    password: str | None = Field(default=None, min_length=6, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_optional_email(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Email must be a valid email address.")
        return cleaned

    @field_validator("phone_number")
    @classmethod
    def validate_optional_phone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not _PHONE_RE.match(cleaned):
            raise ValueError("Phone number must be 7-20 valid phone characters.")
        return cleaned


class SecurityUserRevokeRequest(BaseModel):
    """Request to revoke a user's access."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(..., min_length=3, max_length=512)


class LoginAttemptOut(BaseModel):
    """Serialized authentication attempt for SOC monitoring and false-negative review."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    user_id: str | None = None
    ip_address: str
    user_agent: str
    stage: str
    outcome: str
    failure_reason: str | None = None
    severity: str
    is_malicious: bool
    false_negative_status: str
    auditor_notes: str | None = None
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime


class LoginAttemptReviewRequest(BaseModel):
    """SOC Auditor verdict on a login attempt (false-negative or malicious review)."""

    model_config = ConfigDict(extra="forbid")

    false_negative_status: Literal[
        "none", "suspected", "confirmed_fn", "confirmed_malicious", "benign"
    ]
    is_malicious: bool | None = None
    auditor_notes: str | None = Field(default=None, max_length=1000)


class SecurityAuditSummaryOut(BaseModel):
    """High-level SOC posture metrics for the Security Auditor dashboard."""

    total_users: int
    active_users: int
    revoked_users: int
    total_attempts: int
    failed_attempts: int
    malicious_attempts: int
    suspected_false_negatives: int
    confirmed_false_negatives: int


class AuditLogOut(BaseModel):
    """Serialized immutable audit log entry."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_sub: str
    actor_role: str
    action: str
    resource_type: str
    resource_id: str
    outcome: str
    details_json: dict[str, Any]
    created_at: datetime


BroadcastPortalLiteral = Literal["all", "command-center", "ai-portal", "security-auditor"]
BroadcastSeverityLiteral = Literal["info", "warning", "critical"]


class BroadcastMessageCreate(BaseModel):
    """Create and float a broadcast message to all or a specific portal."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=2, max_length=160)
    body: str = Field(..., min_length=2, max_length=2000)
    severity: BroadcastSeverityLiteral = "info"
    target_portal: BroadcastPortalLiteral = "all"


class BroadcastMessageOut(BaseModel):
    """Serialized broadcast message with per-user read status."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    severity: str
    target_portal: str
    sender_sub: str
    sender_role: str
    created_at: datetime
    is_read: bool = False


class BroadcastFeedOut(BaseModel):
    """Notification bell feed containing visible messages and unread count."""

    unread_count: int
    messages: list[BroadcastMessageOut]


class TotpSetupResponse(BaseModel):
    """TOTP authenticator provisioning secret and QR code data URL."""

    secret: str
    otpauth_uri: str
    qr_data_url: str


class TotpCodeRequest(BaseModel):
    """6-digit TOTP code submission for enrollment confirmation."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")


class SecurityEmailDispatchRequest(BaseModel):
    """Request for Security Auditor direct email dispatch via webhook macro."""

    model_config = ConfigDict(extra="forbid")

    recipient_mode: Literal["all", "user"]
    user_id: str | None = Field(default=None, max_length=64)
    subject: str = Field(..., min_length=2, max_length=160)
    message: str = Field(..., min_length=2, max_length=4000)
    severity: Literal["info", "warning", "critical"] = "info"


class SecurityEmailDispatchResponse(BaseModel):
    """Delivery summary for Security Auditor email dispatch."""

    total_targets: int
    sent_count: int
    failed_count: int
    recipients: list[str]
    app_codes: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class DirectEmailReplyWebhookRequest(BaseModel):
    """Inbound reply payload forwarded by the Google Mail macro."""

    model_config = ConfigDict(extra="ignore")

    secret: str | None = None
    sender_email: str = Field(..., min_length=3, max_length=256)
    sender_name: str | None = Field(default=None, max_length=128)
    subject: str = Field(..., min_length=1, max_length=256)
    body: str = Field(..., min_length=1, max_length=8000)


class DirectEmailReplyWebhookResponse(BaseModel):
    """Result of processing an inbound email reply."""

    accepted: bool
    reason: str
    app_code: str | None = None
    auto_reply_sent: bool = False


class DirectEmailReplyOut(BaseModel):
    """Serialized reply to a custom direct email shown in Security Auditor."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    thread_id: str
    app_code: str
    sender_email: str
    sender_name: str
    subject: str
    reply_body: str
    auto_reply_sent: bool
    received_at: datetime


ComplaintStatusLiteral = Literal["received", "under_progress", "details_requested", "resolved"]
ComplaintSeverityLiteral = Literal["low", "medium", "high", "critical"]


class AdminComplaintCreateRequest(BaseModel):
    """Payload to lodge a new complaint to the Security Auditor."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_portal: str = Field(default="command-center", min_length=2, max_length=32)
    category: str = Field(..., min_length=2, max_length=64)
    severity: ComplaintSeverityLiteral = "medium"
    subject: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=5, max_length=4000)
    reference_id: str | None = Field(default=None, max_length=128)


class AdminComplaintStatusUpdateRequest(BaseModel):
    """Security Auditor status transition with optional message."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    expected_updated_at: datetime | None = None
    status: ComplaintStatusLiteral
    message: str | None = Field(default=None, max_length=2000)


class AdminComplaintReplyRequest(BaseModel):
    """Complainant reply when Security Auditor requests additional details."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    message: str = Field(..., min_length=2, max_length=2000)


class AdminComplaintUpdateOut(BaseModel):
    """Serialized timeline update entry for a complaint."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_sub: str
    actor_role: str
    status: str
    email_status: str | None = None
    message: str
    created_at: datetime


class AdminComplaintOut(BaseModel):
    """Serialized complaint ticket with timeline history."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    complaint_id: str
    reporter_username: str
    reporter_email: str
    reporter_role: str
    source_portal: str
    category: str
    severity: str
    subject: str
    description: str
    reference_id: str | None = None
    status: str
    auditor_note: str | None = None
    updated_by: str | None = None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None = None
    updates: list[AdminComplaintUpdateOut] = Field(default_factory=list)


class MyComplaintsSummaryOut(BaseModel):
    """User's complaint list plus active 3-complaint quota state."""

    active_count: int
    max_active: int = 3
    remaining_slots: int
    complaints: list[AdminComplaintOut]


class SecurityEmailUsageOut(BaseModel):
    """Daily Google Mail macro usage counter out of the 100/day quota."""

    daily_limit: int = 100
    used_today: int
    remaining_today: int
    breakdown: dict[str, int] = Field(default_factory=dict)


class ComplaintRowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    complaint_id: str
    subject: str
    updated_at: datetime
    status: str
    severity: str


class ComplaintPageOut(BaseModel):
    rows: list[ComplaintRowOut]
    detail: AdminComplaintOut | None
    total: int
    matches: int
    offset: int
    counts: dict[str, int]
    max_active: int | None
