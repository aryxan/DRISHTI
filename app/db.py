"""Async SQLAlchemy models, session management, and audit log helpers."""

from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, LargeBinary, String, Text, inspect, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import get_settings


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base declarative class for DRISHTI behavioral analytics tables."""


class Incident(Base):
    """Behavioral security incident derived from CV events (no biometrics/identity)."""

    __tablename__ = "incidents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid4()))
    event_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    camera_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    zone_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    duration_sec: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_uri: Mapped[str] = mapped_column(String(1024), nullable=False)
    evidence_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column("metadata", JSON, default=dict)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    threat_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    human_review_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ai_analysis_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class AuditLog(Base):
    """Immutable-style audit trail for security-relevant actions."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    details_json: Mapped[dict[str, Any]] = mapped_column("details", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class CameraQuarantine(Base):
    """Record of camera quarantine requests."""

    __tablename__ = "camera_quarantines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    quarantined_by: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="quarantined", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class EvidenceBlob(Base):
    """Stored forensic evidence media (strictly validated image/video bytes)."""

    __tablename__ = "evidence_blobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class SecurityUser(Base):
    """Registered operator/auditor user account with mandatory contact metadata."""

    __tablename__ = "security_users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid4()))
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(128), nullable=False)
    email: Mapped[str] = mapped_column(String(256), unique=True, index=True, nullable=False)
    phone_number: Mapped[str] = mapped_column(String(32), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="operator", nullable=False)
    allowed_dashboards: Mapped[list[str] | None] = mapped_column(JSON, default=None, nullable=True)
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    password_salt: Mapped[str] = mapped_column(String(64), nullable=False)
    is_revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    revoked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_status: Mapped[str] = mapped_column(
        String(32), default="approved", index=True, nullable=False
    )
    approved_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_signed_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_signed_in_ip: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failed_attempts_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    availability_status: Mapped[str] = mapped_column(
        String(32), default="at_work", nullable=False
    )
    department: Mapped[str | None] = mapped_column(String(128), nullable=True)
    location: Mapped[str | None] = mapped_column(String(128), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_secret: Mapped[str | None] = mapped_column(String(64), nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    totp_last_step: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class BrowserSession(Base):
    """Revocable session. Only a digest of the browser's restore secret is stored."""

    __tablename__ = "browser_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), index=True)
    secret_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    origin: Mapped[str] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class User(Base):
    """Registered user account for email-only OTP authentication."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    email: Mapped[str] = mapped_column(String(256), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="operator", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class EmailOtpChallenge(Base):
    """Short-lived email OTP verification challenge linked to users.id."""

    __tablename__ = "otp_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False
    )
    email: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    code_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class OtpChallenge(Base):
    """Short-lived 6-digit OTP verification challenge for Security Auditor login."""

    __tablename__ = "security_otp_challenges"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid4()))
    user_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    username: Mapped[str] = mapped_column(String(64), nullable=False)
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    delivery_target: Mapped[str] = mapped_column(String(256), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    is_used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class LoginAttempt(Base):
    """SOC telemetry log for all authentication, failed, and malicious attempts."""

    __tablename__ = "login_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="unknown", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(128), nullable=True)
    severity: Mapped[str] = mapped_column(String(16), default="low", nullable=False)
    is_malicious: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    false_negative_status: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    auditor_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )


class BroadcastMessage(Base):
    """Admin/Analyst broadcast alert floated to all or specific DRISHTI portals."""

    __tablename__ = "broadcast_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="info", nullable=False)
    target_portal: Mapped[str] = mapped_column(String(32), default="all", index=True, nullable=False)
    sender_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    sender_role: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )


class BroadcastReadReceipt(Base):
    """Per-user read receipt for broadcast notification messages."""

    __tablename__ = "broadcast_read_receipts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("broadcast_messages.id", ondelete="CASCADE"), index=True, nullable=False
    )
    username: Mapped[str] = mapped_column(String(128), index=True, nullable=False)
    read_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class EmailDeliveryLog(Base):
    """Persistent log of every email dispatched through the Google Mail macro."""

    __tablename__ = "email_delivery_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    recipient_email: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    category: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    subject: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )


class DirectEmailThread(Base):
    """Tracks custom direct emails sent by Security Auditor with a unique application code."""

    __tablename__ = "direct_email_threads"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid4()))
    app_code: Mapped[str | None] = mapped_column(String(32), unique=True, index=True, nullable=True)
    recipient_email: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(128), nullable=False)
    subject: Mapped[str] = mapped_column(String(256), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    sent_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )


class DirectEmailReply(Base):
    """Inbound replies/reverts to custom direct emails (excludes OTP/no-reply threads)."""

    __tablename__ = "direct_email_replies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid4()))
    thread_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("direct_email_threads.id", ondelete="CASCADE"), index=True, nullable=False
    )
    app_code: Mapped[str] = mapped_column(String(32), index=True, nullable=False)
    sender_email: Mapped[str] = mapped_column(String(256), index=True, nullable=False)
    sender_name: Mapped[str] = mapped_column(String(128), nullable=False)
    subject: Mapped[str] = mapped_column(String(256), nullable=False)
    reply_body: Mapped[str] = mapped_column(Text, nullable=False)
    auto_reply_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )


class AdminComplaint(Base):
    """User-submitted complaint/escalation routed to the Security Auditor portal."""

    __tablename__ = "admin_complaints"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=lambda: str(uuid4()))
    complaint_id: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    reporter_username: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    reporter_email: Mapped[str] = mapped_column(String(256), nullable=False)
    reporter_role: Mapped[str] = mapped_column(String(32), nullable=False)
    source_portal: Mapped[str] = mapped_column(String(32), default="command-center", nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(32), default="medium", nullable=False)
    subject: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reference_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="received", index=True, nullable=False)
    auditor_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AdminComplaintUpdate(Base):
    """Timeline entry for status changes, auditor messages, and complainant detail replies."""

    __tablename__ = "admin_complaint_updates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    complaint_pk: Mapped[str] = mapped_column(
        String(64), ForeignKey("admin_complaints.id", ondelete="CASCADE"), index=True, nullable=False
    )
    actor_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )


class ComplaintMail(Base):
    """One durable delivery record per notifiable complaint event."""

    __tablename__ = "complaint_mail"
    update_id: Mapped[int] = mapped_column(
        ForeignKey("admin_complaint_updates.id", ondelete="CASCADE"), primary_key=True
    )
    registered: Mapped[bool] = mapped_column(Boolean, default=False)
    state: Mapped[str] = mapped_column(String(16), default="queued")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True, nullable=True, default=utcnow)


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def normalize_database_url(raw_url: str) -> str:
    """Normalize PostgreSQL/Neon URIs for SQLAlchemy asyncpg.

    - Upgrades ``postgres://`` or ``postgresql://`` to ``postgresql+asyncpg://``.
    - Strips unsupported ``asyncpg`` query args (``sslmode``, ``channel_binding``).
    - Preserves/enforces ``ssl=require`` when TLS was requested via ``sslmode``.
    """
    if raw_url.startswith("sqlite"):
        return raw_url

    parts = urlsplit(raw_url)
    scheme = parts.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"

    query_items = parse_qsl(parts.query, keep_blank_values=True)
    filtered: list[tuple[str, str]] = []
    sslmode_val: str | None = None
    has_ssl = False
    for key, val in query_items:
        lowered = key.lower()
        if lowered == "sslmode":
            sslmode_val = val.lower()
            continue
        if lowered == "channel_binding":
            continue
        if lowered == "ssl":
            has_ssl = True
        filtered.append((key, val))

    if not has_ssl and sslmode_val and sslmode_val != "disable":
        filtered.append(("ssl", "require"))

    return urlunsplit((scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment))


def get_engine() -> AsyncEngine:
    """Create or return the singleton async SQLAlchemy engine."""
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = normalize_database_url(settings.DATABASE_URL)
        is_sqlite = db_url.startswith("sqlite")
        engine_kwargs: dict[str, Any] = {"echo": False}
        if not is_sqlite:
            engine_kwargs["pool_pre_ping"] = True
            parts = urlsplit(db_url)
            q = parse_qsl(parts.query, keep_blank_values=True)
            ssl_requested = any(k.lower() == "ssl" and v.lower() != "disable" for k, v in q)
            if ssl_requested:
                cleaned_q = [(k, v) for k, v in q if k.lower() != "ssl"]
                db_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(cleaned_q), parts.fragment))
                engine_kwargs["connect_args"] = {"ssl": True}
        _engine = create_async_engine(db_url, **engine_kwargs)
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Create or return the singleton async session factory."""
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(
            bind=get_engine(),
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _session_factory


async def init_db() -> None:
    """Initialize database schema and ensure new columns exist on existing tables."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # create_all does not add indexes to tables that already exist.
        for ddl in (
            "CREATE INDEX IF NOT EXISTS ix_incidents_created_id ON incidents (created_at, id)",
            "CREATE INDEX IF NOT EXISTS ix_audit_logs_created_id ON audit_logs (created_at, id)",
        ):
            await conn.execute(text(ddl))

        # Avoid a savepoint and failed ALTER for every column on each cold start.
        columns = await conn.run_sync(
            lambda sync: {c["name"] for c in inspect(sync).get_columns("security_users")}
        )
        add_column = "ADD COLUMN IF NOT EXISTS" if conn.dialect.name == "postgresql" else "ADD COLUMN"
        for definition in (
            "approval_status VARCHAR(32) NOT NULL DEFAULT 'approved'",
            "approved_by VARCHAR(128)",
            "approved_at TIMESTAMP",
            "cooldown_until TIMESTAMP",
            "is_locked BOOLEAN NOT NULL DEFAULT FALSE",
            "locked_at TIMESTAMP",
            "locked_reason TEXT",
            "availability_status VARCHAR(32) NOT NULL DEFAULT 'at_work'",
            "department VARCHAR(128)",
            "location VARCHAR(128)",
            "bio TEXT",
            "allowed_dashboards JSON",
            "totp_secret VARCHAR(64)",
            "totp_enabled BOOLEAN NOT NULL DEFAULT FALSE",
            "totp_last_step INTEGER",
        ):
            if definition.split()[0] not in columns:
                await conn.execute(text(f"ALTER TABLE security_users {add_column} {definition}"))


async def close_db() -> None:
    """Dispose the database engine and reset cached globals."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _session_factory = None


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async database session for request handling."""
    session_factory = get_session_factory()
    async with session_factory() as session:
        yield session


async def write_audit_log(
    db: AsyncSession,
    *,
    actor_sub: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str,
    outcome: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit log record to the current database session."""
    entry = AuditLog(
        actor_sub=actor_sub,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
        details_json=details or {},
    )
    db.add(entry)
    return entry
