"""FastAPI entrypoint for DRISHTI (Team NetraVyuh) Backend & Security service."""

from contextlib import asynccontextmanager
import asyncio
import base64
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from time import monotonic, process_time
from pathlib import Path as FilePath
import hashlib
import html as html_lib
import io
import logging
import re
import secrets
from typing import Any
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4

from fastapi import BackgroundTasks, Body, Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx
import jwt
from jwt import InvalidTokenError
from pydantic import ValidationError
import pyotp
import qrcode
from sqlalchemy import case, delete, func, or_, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.auth_router import (
    format_portal_label,
    hash_user_password,
    router as email_auth_router,
    send_auditor_custom_email,
    send_auditor_password_change_otp_email,
    send_direct_email_auto_ack,
    send_otp_email,
    send_password_reset_otp_email,
    send_portal_access_assigned_email,
    send_security_status_email,
    send_signup_otp_email,
    send_webhook_email,
)
from app.config import Settings, get_settings
from app.complaint_mail import retry_worker, send_pending
from app.db import (
    ComplaintMail,
    AdminComplaint,
    AdminComplaintUpdate,
    AuditLog,
    BrowserSession,
    BroadcastMessage,
    BroadcastReadReceipt,
    CameraQuarantine,
    DirectEmailReply,
    DirectEmailThread,
    EmailDeliveryLog,
    EvidenceBlob,
    Incident,
    LoginAttempt,
    OtpChallenge,
    SecurityUser,
    User,
    close_db,
    get_db,
    get_engine,
    get_session_factory,
    init_db,
    utcnow,
    write_audit_log,
)
from app.schemas import (
    AIAnalyzeRequest,
    AIAnalyzeResponse,
    AdminComplaintCreateRequest,
    AdminComplaintOut,
    AdminComplaintReplyRequest,
    AdminComplaintStatusUpdateRequest,
    AdminComplaintUpdateOut,
    AuditLogOut,
    AuthForgotPasswordRequest,
    AuthLoginRequest,
    AuthLoginResponse,
    AuthResendOtpRequest,
    AuthResetPasswordRequest,
    AuthSignupRequest,
    AuthSignupResponse,
    AuthVerifyOtpRequest,
    AuthVerifyOtpResponse,
    BroadcastFeedOut,
    BroadcastMessageCreate,
    BroadcastMessageOut,
    CVEventIn,
    CVEventIngestResponse,
    CameraQuarantineRequest,
    CameraQuarantineResponse,
    DirectEmailReplyOut,
    DirectEmailReplyWebhookRequest,
    DirectEmailReplyWebhookResponse,
    EventAcknowledgeRequest,
    EventAcknowledgeResponse,
    EventEvidenceSignedUrlResponse,
    EvidenceUploadResponse,
    IncidentOut,
    IncidentStatusUpdateRequest,
    IncidentStatusUpdateResponse,
    LoginAttemptOut,
    LoginAttemptReviewRequest,
    MyComplaintsSummaryOut,
    ComplaintPageOut,
    ComplaintRowOut,
    SecurityAuditSummaryOut,
    SecurityEmailDispatchRequest,
    SecurityEmailDispatchResponse,
    SecurityEmailUsageOut,
    SecurityUserApprovalResponse,
    SecurityUserApproveRequest,
    SecurityUserCreate,
    SecurityUserCredentialsUpdate,
    SecurityUserOut,
    SecurityUserRevokeRequest,
    TotpCodeRequest,
    TotpSetupResponse,
    UserProfileUpdateRequest,
    normalize_allowed_dashboards,
)
from app.security import (
    AuthenticatedUser,
    SecurityHeadersMiddleware,
    validate_access,
    generate_otp_code,
    get_current_user,
    hash_otp,
    hash_password,
    mask_contact,
    mint_jwt_token,
    require_roles,
    verify_password,
)

logger = logging.getLogger("drishti.backend")


class AlertConnectionManager:
    """In-memory WebSocket hub for broadcasting live alerts and session revocations."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._connection_subjects: dict[WebSocket, str] = {}
        self._seq: int = 0

    async def connect(
        self,
        websocket: WebSocket,
        protocol: str | None = None,
        subject: str | None = None,
    ) -> None:
        await websocket.accept(subprotocol=protocol)
        self._connections.add(websocket)
        if subject:
            self._connection_subjects[websocket] = subject.strip().lower()

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)
        self._connection_subjects.pop(websocket, None)

    async def revoke_user(self, username: str, reason: str | None = None) -> None:
        """Immediately notify and close active WebSocket sessions for a revoked user."""
        target = username.strip().lower()
        matching = [
            ws for ws, subj in list(self._connection_subjects.items()) if subj == target
        ]
        if not matching:
            return
        notice = {
            "type": "session_revoked",
            "username": username,
            "reason": reason or "Account access has been revoked by a Security Auditor.",
            "server_time": datetime.now(timezone.utc).isoformat(),
        }
        for ws in matching:
            try:
                await ws.send_json(notice)
            except Exception:
                pass
            try:
                await ws.close(code=status.WS_1008_POLICY_VIOLATION)
            except Exception:
                pass
            self.disconnect(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        self._seq += 1
        envelope = dict(message)
        envelope.setdefault("seq", self._seq)
        envelope.setdefault("server_time", datetime.now(timezone.utc).isoformat())
        stale: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(envelope)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)


alert_manager = AlertConnectionManager()

MAX_FRAME_BYTES = 2 * 1024 * 1024
_optional_bearer = HTTPBearer(auto_error=False)


@dataclass
class CameraFrameEntry:
    """Latest in-memory JPEG/image frame for a live camera node."""

    camera_id: str
    data: bytes
    content_type: str
    evidence_sha256: str
    timestamp: datetime
    fps: float | None
    uploaded_by: str


frame_store: dict[str, CameraFrameEntry] = {}


def stub_network_quarantine_hook(camera_id: str, reason: str) -> str:
    """Stubbed network isolation hook for local development (no VLAN/mTLS yet)."""
    logger.warning(
        "STUB network quarantine hook invoked for camera_id=%s reason=%s",
        camera_id,
        reason,
    )
    return "stub_enforced"


def _build_ai_outbound_payload(
    *,
    incident: Incident | None,
    incident_id: str,
    event_ids: list[str],
    osint_context: list[dict[str, Any]],
    camera_context: dict[str, Any],
    requested_output: list[str],
) -> dict[str, Any]:
    """Build outbound AI analysis payload hydrated with full stored incident fields."""
    merged_camera_context: dict[str, Any] = {}
    if incident is not None:
        merged_camera_context.update(
            {
                "event_id": incident.event_id,
                "camera_id": incident.camera_id,
                "zone_id": incident.zone_id,
                "event_type": incident.event_type,
                "timestamp": incident.timestamp.isoformat(),
                "duration_sec": incident.duration_sec,
                "confidence": incident.confidence,
                "evidence_uri": incident.evidence_uri,
                "evidence_sha256": incident.evidence_sha256,
                "metadata": incident.metadata_json or {},
            }
        )
    merged_camera_context.update(camera_context)

    outbound: dict[str, Any] = {
        "incident_id": incident_id,
        "event_ids": event_ids,
        "osint_context": osint_context,
        "camera_context": merged_camera_context,
        "requested_output": requested_output,
    }
    if incident is not None:
        outbound.update(
            {
                "event_id": incident.event_id,
                "camera_id": incident.camera_id,
                "zone_id": incident.zone_id,
                "event_type": incident.event_type,
                "timestamp": incident.timestamp.isoformat(),
                "duration_sec": incident.duration_sec,
                "confidence": incident.confidence,
                "evidence_uri": incident.evidence_uri,
                "evidence_sha256": incident.evidence_sha256,
                "metadata": incident.metadata_json or {},
            }
        )
    return outbound


async def _run_ai_enrichment(
    *,
    db: AsyncSession,
    settings: Settings,
    actor_sub: str,
    actor_role: str,
    incident: Incident | None,
    incident_id: str,
    event_ids: list[str],
    osint_context: list[dict[str, Any]],
    camera_context: dict[str, Any],
    requested_output: list[str],
    persist_fallback_score: bool = True,
) -> AIAnalyzeResponse:
    """Call AI_SERVICE_URL/analyze with full incident details, persist, audit, and broadcast."""
    ai_service_url = (settings.AI_SERVICE_URL or "").strip().rstrip("/")
    ai_service_token = (settings.AI_SERVICE_TOKEN or "").strip()

    if not ai_service_url:
        logger.warning(
            "AI_SERVICE_URL is not configured; skipping AI enrichment for incident_id=%s",
            incident_id,
        )
        fallback = _build_ai_fallback(
            incident_id=incident_id,
            prompt_version=settings.AI_SYSTEM_PROMPT_VERSION,
            reason_code="AI_SERVICE_UNCONFIGURED",
            summary="AI_SERVICE_URL is not configured; skipped AI enrichment.",
            explanation="Set AI_SERVICE_URL to enable automated incident enrichment.",
        )
        await write_audit_log(
            db,
            actor_sub=actor_sub,
            actor_role=actor_role,
            action="ai_analyze",
            resource_type="incident",
            resource_id=incident_id,
            outcome="skipped",
            details={
                "reason": "AI_SERVICE_UNCONFIGURED",
                "threat_score": fallback.threat_score,
                "confidence": fallback.confidence,
                "human_review_required": fallback.human_review_required,
            },
        )
        await db.commit()
        return fallback

    target_url = f"{ai_service_url}/analyze"
    headers: dict[str, str] = {"ngrok-skip-browser-warning": "true"}
    if ai_service_token:
        headers["Authorization"] = f"Bearer {ai_service_token}"

    outbound_payload = _build_ai_outbound_payload(
        incident=incident,
        incident_id=incident_id,
        event_ids=event_ids,
        osint_context=osint_context,
        camera_context=camera_context,
        requested_output=requested_output,
    )
    ai_result: AIAnalyzeResponse
    outcome = "success"
    reason = "ok"

    try:
        async with httpx.AsyncClient(timeout=settings.AI_TIMEOUT_SECONDS) as client:
            resp = await client.post(target_url, json=outbound_payload, headers=headers)
            resp.raise_for_status()
            raw_json = resp.json()
        ai_result = AIAnalyzeResponse.model_validate(raw_json)
        if ai_result.threat_score >= settings.HIGH_RISK_THREAT_THRESHOLD:
            ai_result.human_review_required = True
        if ai_result.confidence < settings.LOW_CONFIDENCE_THRESHOLD:
            ai_result.human_review_required = True
    except httpx.TimeoutException:
        logger.warning(
            "AI enrichment timed out after %.2fs calling %s (incident_id=%s)",
            settings.AI_TIMEOUT_SECONDS,
            target_url,
            incident_id,
        )
        outcome = "fallback"
        reason = "AI_SERVICE_TIMEOUT"
        ai_result = _build_ai_fallback(
            incident_id=incident_id,
            prompt_version=settings.AI_SYSTEM_PROMPT_VERSION,
            reason_code=reason,
            summary="AI analysis timed out; fallback active.",
            explanation="The AI service did not respond within the configured timeout.",
        )
    except httpx.HTTPStatusError as exc:
        body_preview = exc.response.text[:500].replace("\n", " ")
        logger.error(
            "AI enrichment HTTP %s from %s (incident_id=%s): %s",
            exc.response.status_code,
            target_url,
            incident_id,
            body_preview,
        )
        outcome = "fallback"
        reason = "AI_SERVICE_ERROR"
        ai_result = _build_ai_fallback(
            incident_id=incident_id,
            prompt_version=settings.AI_SYSTEM_PROMPT_VERSION,
            reason_code=reason,
            summary="AI analysis returned an HTTP error; fallback active.",
            explanation=f"AI service returned HTTP {exc.response.status_code}.",
        )
    except (httpx.HTTPError, ValueError, ValidationError) as exc:
        logger.error(
            "AI enrichment failed (%s) calling %s (incident_id=%s): %s",
            type(exc).__name__,
            target_url,
            incident_id,
            str(exc)[:300],
        )
        outcome = "fallback"
        reason = "AI_INVALID_SCHEMA" if isinstance(exc, ValidationError) else "AI_SERVICE_ERROR"
        ai_result = _build_ai_fallback(
            incident_id=incident_id,
            prompt_version=settings.AI_SYSTEM_PROMPT_VERSION,
            reason_code=reason,
            summary="AI analysis unavailable or returned invalid schema; fallback active.",
            explanation=f"AI response validation/request failed ({type(exc).__name__}).",
        )

    if incident is not None and (outcome == "success" or persist_fallback_score):
        incident.threat_score = ai_result.threat_score
        incident.human_review_required = (
            incident.human_review_required or ai_result.human_review_required
        )
        incident.ai_analysis_json = ai_result.model_dump(mode="json")

    await write_audit_log(
        db,
        actor_sub=actor_sub,
        actor_role=actor_role,
        action="ai_analyze",
        resource_type="incident",
        resource_id=incident_id,
        outcome=outcome,
        details={
            "reason": reason,
            "threat_score": ai_result.threat_score,
            "confidence": ai_result.confidence,
            "human_review_required": ai_result.human_review_required,
        },
    )
    await db.commit()

    if incident is not None and (outcome == "success" or persist_fallback_score):
        await alert_manager.broadcast(
            {
                "type": "incident_updated",
                "id": incident.id,
                "incident_id": incident.id,
                "event_id": incident.event_id,
                "camera_id": incident.camera_id,
                "event_type": incident.event_type,
                "zone_id": incident.zone_id,
                "duration_sec": incident.duration_sec,
                "confidence": incident.confidence,
                "evidence_uri": incident.evidence_uri,
                "evidence_sha256": incident.evidence_sha256,
                "metadata": incident.metadata_json or {},
                "status": incident.status,
                "threat_score": incident.threat_score,
                "human_review_required": incident.human_review_required,
                "ai_analysis_json": incident.ai_analysis_json,
                "timestamp": incident.timestamp.isoformat(),
                "created_at": incident.created_at.isoformat(),
            }
        )

    return ai_result


def _build_ai_fallback(
    *,
    incident_id: str,
    prompt_version: str,
    reason_code: str,
    summary: str,
    explanation: str,
) -> AIAnalyzeResponse:
    """Return a safe fallback response requiring human review."""
    return AIAnalyzeResponse(
        incident_id=incident_id,
        model_name="fallback",
        system_prompt_version=prompt_version,
        summary=summary,
        explanation=explanation,
        recommended_review="Manual analyst review required due to AI service fallback.",
        threat_score=0.0,
        confidence=0.0,
        reason_codes=[reason_code],
        human_review_required=True,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize DB tables on startup and dispose resources on shutdown."""
    engine = get_engine()
    logger.info("DRISHTI backend starting with database dialect=%s", engine.dialect.name)
    await init_db()
    # Advertise optional dashboard reads on responses the browser already needs.
    optional = {"/api/v1/cameras", "/api/v1/security/cameras/quarantines", "/api/v1/audit-logs"}
    available = {route.path for route in app.routes if "GET" in (getattr(route, "methods", None) or ())}
    app.state.dashboard_reads = ",".join(sorted(optional & available)) or "none"
    worker = asyncio.create_task(retry_worker())
    try:
        yield
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await close_db()


app = FastAPI(
    title="DRISHTI Backend & Security API",
    version="0.1.0",
    lifespan=lifespan,
)
_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.cors_origins_list,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=[
        "X-Dashboard-Reads",
        "X-Camera-Id",
        "X-Evidence-Sha256",
        "X-Frame-Timestamp",
        "X-Frame-Fps",
    ],
)
app.add_middleware(SecurityHeadersMiddleware)
app.include_router(email_auth_router)


@app.get("/")
async def root() -> dict[str, str]:
    """Root metadata endpoint for platform health probes and browser visits."""
    return {
        "service": "drishti-backend",
        "status": "ok",
        "docs": "/docs",
        "health": "/health",
    }


@app.get("/health")
async def health() -> dict[str, str]:
    """Liveness check endpoint."""
    return {"status": "ok", "service": "drishti-backend"}


@app.post(
    "/api/v1/events/ingest",
    response_model=CVEventIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def ingest_event(
    event: CVEventIn,
    user: AuthenticatedUser = Depends(require_roles("system", "admin")),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CVEventIngestResponse:
    """Idempotently ingest a behavioral CV event, audit it, and broadcast over WS."""
    existing = await db.scalar(select(Incident).where(Incident.event_id == event.event_id))
    if existing is not None:
        await write_audit_log(
            db,
            actor_sub=user.sub,
            actor_role=user.role,
            action="event_ingest_duplicate",
            resource_type="incident",
            resource_id=existing.id,
            outcome="duplicate",
            details={"event_id": event.event_id, "camera_id": event.camera_id},
        )
        await db.commit()
        if existing.threat_score is None:
            await _run_ai_enrichment(
                db=db,
                settings=settings,
                actor_sub=user.sub,
                actor_role=user.role,
                incident=existing,
                incident_id=existing.id,
                event_ids=[existing.event_id],
                osint_context=[],
                camera_context={},
                requested_output=[],
                persist_fallback_score=False,
            )
        return CVEventIngestResponse(
            status="duplicate",
            incident_id=existing.id,
            event_id=existing.event_id,
            evidence_sha256=existing.evidence_sha256,
            human_review_required=existing.human_review_required,
        )

    human_review = event.confidence < settings.LOW_CONFIDENCE_THRESHOLD
    incident = Incident(
        event_id=event.event_id,
        camera_id=event.camera_id,
        event_type=event.event_type,
        timestamp=event.timestamp,
        zone_id=event.zone_id,
        duration_sec=event.duration_sec,
        confidence=event.confidence,
        evidence_uri=event.evidence_uri,
        evidence_sha256=event.evidence_sha256,
        metadata_json=event.metadata,
        human_review_required=human_review,
    )
    db.add(incident)
    await db.flush()

    await write_audit_log(
        db,
        actor_sub=user.sub,
        actor_role=user.role,
        action="event_ingest_created",
        resource_type="incident",
        resource_id=incident.id,
        outcome="success",
        details={
            "event_id": event.event_id,
            "camera_id": event.camera_id,
            "evidence_sha256": event.evidence_sha256,
        },
    )
    await db.commit()

    await alert_manager.broadcast(
        {
            "type": "incident_created",
            "id": incident.id,
            "incident_id": incident.id,
            "event_id": incident.event_id,
            "camera_id": incident.camera_id,
            "event_type": incident.event_type,
            "zone_id": incident.zone_id,
            "duration_sec": incident.duration_sec,
            "confidence": incident.confidence,
            "evidence_uri": incident.evidence_uri,
            "evidence_sha256": incident.evidence_sha256,
            "metadata": incident.metadata_json or {},
            "status": incident.status,
            "threat_score": incident.threat_score,
            "human_review_required": incident.human_review_required,
            "timestamp": incident.timestamp.isoformat(),
            "created_at": incident.created_at.isoformat(),
        }
    )

    await _run_ai_enrichment(
        db=db,
        settings=settings,
        actor_sub=user.sub,
        actor_role=user.role,
        incident=incident,
        incident_id=incident.id,
        event_ids=[incident.event_id],
        osint_context=[],
        camera_context={},
        requested_output=[],
        persist_fallback_score=False,
    )

    return CVEventIngestResponse(
        status="created",
        incident_id=incident.id,
        event_id=incident.event_id,
        evidence_sha256=incident.evidence_sha256,
        human_review_required=incident.human_review_required,
    )


@app.post("/api/v1/ai/analyze", response_model=AIAnalyzeResponse)
async def analyze_incident(
    payload: AIAnalyzeRequest,
    user: AuthenticatedUser = Depends(require_roles("admin", "operator", "analyst", "system")),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AIAnalyzeResponse:
    """Forward analysis request (hydrated with stored incident details) to AI_SERVICE_URL/analyze."""
    incident = await db.scalar(select(Incident).where(Incident.id == payload.incident_id))
    if incident is None and payload.event_ids:
        incident = await db.scalar(select(Incident).where(Incident.event_id == payload.event_ids[0]))

    dumped = payload.model_dump(mode="json")
    return await _run_ai_enrichment(
        db=db,
        settings=settings,
        actor_sub=user.sub,
        actor_role=user.role,
        incident=incident,
        incident_id=payload.incident_id,
        event_ids=payload.event_ids,
        osint_context=dumped.get("osint_context", []),
        camera_context=dumped.get("camera_context", {}),
        requested_output=dumped.get("requested_output", []),
        persist_fallback_score=True,
    )


@app.post("/api/v1/events/{event_id}/acknowledge", response_model=EventAcknowledgeResponse)
async def acknowledge_event(
    event_id: str,
    payload: EventAcknowledgeRequest | None = Body(default=None),
    user: AuthenticatedUser = Depends(require_roles("admin", "operator", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> EventAcknowledgeResponse:
    """Acknowledge an event/incident by event_id or incident id, audit, and broadcast."""
    incident = await db.scalar(
        select(Incident).where(or_(Incident.event_id == event_id, Incident.id == event_id))
    )
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event '{event_id}' not found.",
        )

    acknowledged_by = (
        payload.acknowledged_by.strip()
        if payload and payload.acknowledged_by and payload.acknowledged_by.strip()
        else user.sub
    )
    notes = payload.notes.strip() if payload and payload.notes and payload.notes.strip() else None
    ack_time = utcnow()

    incident.status = "acknowledged"
    await write_audit_log(
        db,
        actor_sub=user.sub,
        actor_role=user.role,
        action="event_acknowledge",
        resource_type="incident",
        resource_id=incident.id,
        outcome="success",
        details={
            "event_id": incident.event_id,
            "acknowledged_by": acknowledged_by,
            "acknowledged_at": ack_time.isoformat(),
            "notes": notes,
        },
    )
    await db.commit()

    await alert_manager.broadcast(
        {
            "type": "incident_updated",
            "id": incident.id,
            "incident_id": incident.id,
            "event_id": incident.event_id,
            "camera_id": incident.camera_id,
            "event_type": incident.event_type,
            "zone_id": incident.zone_id,
            "duration_sec": incident.duration_sec,
            "confidence": incident.confidence,
            "evidence_uri": incident.evidence_uri,
            "evidence_sha256": incident.evidence_sha256,
            "metadata": incident.metadata_json or {},
            "status": incident.status,
            "threat_score": incident.threat_score,
            "human_review_required": incident.human_review_required,
            "ai_analysis_json": incident.ai_analysis_json,
            "acknowledged_by": acknowledged_by,
            "acknowledged_at": ack_time.isoformat(),
            "timestamp": incident.timestamp.isoformat(),
            "created_at": incident.created_at.isoformat(),
        }
    )

    return EventAcknowledgeResponse(
        status="acknowledged",
        incident_id=incident.id,
        event_id=incident.event_id,
        acknowledged_by=acknowledged_by,
        acknowledged_at=ack_time,
        notes=notes,
    )


@app.post("/api/v1/incidents/{incident_id}/status", response_model=IncidentStatusUpdateResponse)
async def update_incident_status(
    incident_id: str,
    payload: IncidentStatusUpdateRequest,
    user: AuthenticatedUser = Depends(require_roles("admin", "operator", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> IncidentStatusUpdateResponse:
    """Update incident workflow status by incident id or event_id, audit, and broadcast."""
    incident = await db.scalar(
        select(Incident).where(or_(Incident.id == incident_id, Incident.event_id == incident_id))
    )
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Incident '{incident_id}' not found.",
        )

    previous_status = incident.status
    notes = payload.notes.strip() if payload.notes and payload.notes.strip() else None
    updated_at = utcnow()

    incident.status = payload.status
    await write_audit_log(
        db,
        actor_sub=user.sub,
        actor_role=user.role,
        action="incident_status_update",
        resource_type="incident",
        resource_id=incident.id,
        outcome="success",
        details={
            "event_id": incident.event_id,
            "previous_status": previous_status,
            "status": payload.status,
            "updated_by": user.sub,
            "updated_at": updated_at.isoformat(),
            "notes": notes,
        },
    )
    await db.commit()

    await alert_manager.broadcast(
        {
            "type": "incident_updated",
            "id": incident.id,
            "incident_id": incident.id,
            "event_id": incident.event_id,
            "camera_id": incident.camera_id,
            "event_type": incident.event_type,
            "zone_id": incident.zone_id,
            "duration_sec": incident.duration_sec,
            "confidence": incident.confidence,
            "evidence_uri": incident.evidence_uri,
            "evidence_sha256": incident.evidence_sha256,
            "metadata": incident.metadata_json or {},
            "status": incident.status,
            "threat_score": incident.threat_score,
            "human_review_required": incident.human_review_required,
            "ai_analysis_json": incident.ai_analysis_json,
            "updated_by": user.sub,
            "updated_at": updated_at.isoformat(),
            "timestamp": incident.timestamp.isoformat(),
            "created_at": incident.created_at.isoformat(),
        }
    )

    return IncidentStatusUpdateResponse(
        status=payload.status,
        incident_id=incident.id,
        event_id=incident.event_id,
        updated_by=user.sub,
        updated_at=updated_at,
        notes=notes,
    )


@app.get("/api/v1/incidents", response_model=list[IncidentOut])
async def list_incidents(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(require_roles("admin", "operator", "analyst", "viewer")),
    db: AsyncSession = Depends(get_db),
) -> list[IncidentOut]:
    """List behavioral incidents ordered by most recent first."""
    stmt = (
        select(Incident)
        .order_by(Incident.created_at.desc(), Incident.id.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.scalars(stmt)).all()
    return [
        IncidentOut(
            id=row.id,
            event_id=row.event_id,
            camera_id=row.camera_id,
            event_type=row.event_type,
            timestamp=row.timestamp,
            zone_id=row.zone_id,
            duration_sec=row.duration_sec,
            confidence=row.confidence,
            evidence_uri=row.evidence_uri,
            evidence_sha256=row.evidence_sha256,
            metadata=row.metadata_json or {},
            status=row.status,
            threat_score=row.threat_score,
            human_review_required=row.human_review_required,
            ai_analysis_json=row.ai_analysis_json,
            created_at=row.created_at,
        )
        for row in rows
    ]


_ALLOWED_EVIDENCE_EXTENSIONS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
}
_FORBIDDEN_EVIDENCE_SUFFIXES = {
    ".php",
    ".php3",
    ".php4",
    ".php5",
    ".phtml",
    ".phar",
    ".asp",
    ".aspx",
    ".jsp",
    ".sh",
    ".bash",
    ".py",
    ".pl",
    ".rb",
    ".js",
    ".mjs",
    ".html",
    ".htm",
    ".svg",
    ".exe",
    ".dll",
    ".bat",
    ".cmd",
}
_MAX_EVIDENCE_BYTES = 15 * 1024 * 1024


def _detect_media_magic(data: bytes) -> str | None:
    """Identify image/video MIME type strictly from file magic bytes."""
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video/mp4"
    if len(data) >= 4 and data[:4] == b"\x1a\x45\xdf\xa3":
        return "video/webm"
    return None


def _validate_evidence_media(
    filename: str | None,
    declared_content_type: str | None,
    data: bytes,
) -> str:
    """Strictly allow only verified JPEG/PNG/WebP/MP4/WebM; reject PHP and all other formats."""
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Empty evidence file.")
    if len(data) > _MAX_EVIDENCE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Evidence file exceeds {_MAX_EVIDENCE_BYTES // (1024 * 1024)} MB limit.",
        )

    head_lower = data[:4096].lower()
    if b"<?php" in head_lower or b"<?=" in head_lower or b"<script" in head_lower or b"<svg" in head_lower:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Forbidden script/markup payload detected in evidence upload.",
        )

    if filename:
        lower_parts = [f".{p.lower()}" for p in filename.split(".")[1:]]
        if any(part in _FORBIDDEN_EVIDENCE_SUFFIXES for part in lower_parts):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Forbidden file extension (PHP, scripts, markup, and executables are blocked).",
            )
        final_ext = lower_parts[-1] if lower_parts else ""
        if final_ext not in _ALLOWED_EVIDENCE_EXTENSIONS:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Unsupported evidence file extension. Allowed: .jpg, .jpeg, .png, .webp, .mp4, .webm.",
            )

    detected_mime = _detect_media_magic(data)
    if detected_mime is None:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="File signature does not match allowed image/video formats (JPEG, PNG, WebP, MP4, WebM).",
        )

    cleaned_ct = (declared_content_type or "").split(";")[0].strip().lower()
    if cleaned_ct and cleaned_ct != "application/octet-stream":
        if cleaned_ct not in set(_ALLOWED_EVIDENCE_EXTENSIONS.values()):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Unsupported Content-Type '{cleaned_ct}'.",
            )
        if cleaned_ct != detected_mime:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"Content-Type '{cleaned_ct}' does not match detected media signature '{detected_mime}'.",
            )

    return detected_mime


@app.post("/api/v1/events/{event_id}/evidence", response_model=EvidenceUploadResponse)
async def upload_event_evidence(
    event_id: str,
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(require_roles("system", "admin")),
    db: AsyncSession = Depends(get_db),
) -> EvidenceUploadResponse:
    """Upload strictly validated image/video evidence for an existing incident."""
    incident = await db.scalar(
        select(Incident).where(or_(Incident.event_id == event_id, Incident.id == event_id))
    )
    if incident is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event '{event_id}' not found.",
        )

    data = await file.read()
    canonical_mime = _validate_evidence_media(file.filename, file.content_type, data)
    sha256_hex = hashlib.sha256(data).hexdigest()

    existing_blob = await db.scalar(
        select(EvidenceBlob).where(EvidenceBlob.event_id == incident.event_id)
    )
    if existing_blob is None:
        db.add(
            EvidenceBlob(
                event_id=incident.event_id,
                content_type=canonical_mime,
                sha256=sha256_hex,
                size_bytes=len(data),
                data=data,
                uploaded_by=user.sub,
            )
        )
    else:
        existing_blob.content_type = canonical_mime
        existing_blob.sha256 = sha256_hex
        existing_blob.size_bytes = len(data)
        existing_blob.data = data
        existing_blob.uploaded_by = user.sub

    evidence_url = f"/api/v1/events/{incident.event_id}/evidence"
    incident.evidence_uri = evidence_url
    incident.evidence_sha256 = sha256_hex

    await write_audit_log(
        db,
        actor_sub=user.sub,
        actor_role=user.role,
        action="evidence_upload",
        resource_type="incident",
        resource_id=incident.id,
        outcome="success",
        details={
            "event_id": incident.event_id,
            "content_type": canonical_mime,
            "size_bytes": len(data),
            "sha256": sha256_hex,
        },
    )
    await db.commit()

    await alert_manager.broadcast(
        {
            "type": "incident_updated",
            "id": incident.id,
            "incident_id": incident.id,
            "event_id": incident.event_id,
            "camera_id": incident.camera_id,
            "event_type": incident.event_type,
            "zone_id": incident.zone_id,
            "duration_sec": incident.duration_sec,
            "confidence": incident.confidence,
            "evidence_uri": incident.evidence_uri,
            "evidence_sha256": incident.evidence_sha256,
            "metadata": incident.metadata_json or {},
            "status": incident.status,
            "threat_score": incident.threat_score,
            "human_review_required": incident.human_review_required,
            "ai_analysis_json": incident.ai_analysis_json,
            "timestamp": incident.timestamp.isoformat(),
            "created_at": incident.created_at.isoformat(),
        }
    )

    return EvidenceUploadResponse(
        status="uploaded",
        incident_id=incident.id,
        event_id=incident.event_id,
        evidence_uri=evidence_url,
        evidence_sha256=sha256_hex,
        content_type=canonical_mime,
        size_bytes=len(data),
    )


def _extract_supabase_object_path(
    evidence_uri: str | None,
    default_bucket: str,
    supabase_url: str = "",
) -> tuple[str, str] | None:
    """Resolve stored object keys or renew URLs for the configured evidence bucket."""
    raw = (evidence_uri or "").strip()
    bucket = default_bucket.strip() or "drishti-evidence"
    if not raw or raw.startswith("/api/"):
        return None
    if raw.startswith(("https://", "http://")):
        if not supabase_url or not raw.startswith(supabase_url.rstrip("/") + "/storage/v1/object/"):
            return None
        raw = urlsplit(raw).path
    if raw.startswith("/storage/v1/object/"):
        raw = raw.removeprefix("/storage/v1/object/").split("?", 1)[0]
        mode, _, rest = raw.partition("/")
        if mode in {"public", "sign", "authenticated"}:
            raw = rest
        raw = unquote(raw)
        if not raw.startswith(bucket + "/"):
            return None
    elif raw.startswith(("supabase://", "s3://")):
        raw = raw.split("://", 1)[1]
        if not raw.startswith(bucket + "/"):
            return None
    elif "://" in raw:
        return None
    path = raw.lstrip("/").removeprefix(bucket + "/").lstrip("/")
    if not path or "\\" in path or any(part in {".", ".."} for part in path.split("/")):
        return None
    return bucket, path


async def _create_supabase_signed_url(
    settings: Settings,
    bucket: str,
    object_path: str,
    expires_in: int = 300,
) -> str:
    """Generate a short-lived signed URL for a private Supabase Storage object."""
    supabase_url = settings.SUPABASE_URL.strip().rstrip("/")
    service_key = settings.SUPABASE_SERVICE_ROLE_KEY.strip()
    if not supabase_url or not service_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase storage credentials are not configured.",
        )

    encoded_path = quote(object_path.lstrip("/"), safe="/")
    endpoint = f"{supabase_url}/storage/v1/object/sign/{bucket}/{encoded_path}"

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            endpoint,
            headers={
                "apikey": service_key,
                "Authorization": f"Bearer {service_key}",
                "Content-Type": "application/json",
            },
            json={"expiresIn": expires_in},
        )

    if resp.status_code == 404 or (
        resp.status_code == 400 and ("not_found" in resp.text or "Object not found" in resp.text)
    ):
        raise HTTPException(status_code=404, detail="Evidence object not found in storage.")
    if resp.status_code >= 400:
        logger.warning("Supabase signed URL error %s: %s", resp.status_code, resp.text[:300])
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate signed evidence URL.",
        )

    data = resp.json()
    signed_path = data.get("signedURL") or data.get("signedUrl") or ""
    if not isinstance(signed_path, str) or not signed_path.strip():
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Supabase storage returned an empty signed URL.",
        )

    signed_path = signed_path.strip()
    if signed_path.startswith("http://") or signed_path.startswith("https://"):
        return signed_path
    if signed_path.startswith("/storage/v1/"):
        return f"{supabase_url}{signed_path}"
    if signed_path.startswith("/"):
        return f"{supabase_url}/storage/v1{signed_path}"
    return f"{supabase_url}/storage/v1/{signed_path}"


@app.get("/api/v1/events/{event_id}/evidence")
async def get_event_evidence(
    event_id: str,
    token: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Serve stored forensic evidence bytes or a short-lived Supabase signed URL."""
    raw_token = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else token
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user = await validate_access(raw_token, settings, db)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if user.role not in ("admin", "operator", "analyst", "viewer", "system"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{user.role}' is not authorized for this resource.",
        )

    blob = await db.scalar(select(EvidenceBlob).where(EvidenceBlob.event_id == event_id))
    if blob is not None:
        return Response(
            content=blob.data,
            media_type=blob.content_type,
            headers={
                "X-Content-Type-Options": "nosniff",
                "X-Evidence-Sha256": blob.sha256,
                "Content-Disposition": "inline",
            },
        )

    incident = await db.scalar(
        select(Incident).where(or_(Incident.event_id == event_id, Incident.id == event_id))
    )
    if incident is None:
        raise HTTPException(status_code=404, detail="No uploaded evidence media for this event.")

    uri = incident.evidence_uri.strip()
    # Public URLs can play directly. Never send API credentials to a media host.
    storage_prefix = settings.SUPABASE_URL.rstrip("/") + "/storage/v1/object/"
    if uri.startswith("https://") and (
        not uri.startswith(storage_prefix) or uri.startswith(storage_prefix + "public/")
    ):
        return JSONResponse(content=EventEvidenceSignedUrlResponse(
            event_id=incident.event_id, evidence_available=True, evidence_url=uri, expires_in=0
        ).model_dump())
    extracted = _extract_supabase_object_path(
        uri, settings.SUPABASE_EVIDENCE_BUCKET, settings.SUPABASE_URL,
    )
    if extracted is None:
        payload = EventEvidenceSignedUrlResponse(
            event_id=incident.event_id,
            evidence_available=False,
            evidence_url=None,
            expires_in=0,
        )
        return JSONResponse(content=payload.model_dump())

    bucket, object_path = extracted
    ttl = max(30, int(settings.SUPABASE_SIGNED_URL_TTL_SECONDS or 300))
    try:
        signed_url = await _create_supabase_signed_url(
            settings=settings,
            bucket=bucket,
            object_path=object_path,
            expires_in=ttl,
        )
    except HTTPException as exc:
        if exc.status_code == 404:
            payload = EventEvidenceSignedUrlResponse(
                event_id=incident.event_id,
                evidence_available=False,
                evidence_url=None,
                expires_in=0,
            )
            return JSONResponse(content=payload.model_dump())
        raise
    payload = EventEvidenceSignedUrlResponse(
        event_id=incident.event_id,
        evidence_available=True,
        evidence_url=signed_url,
        expires_in=ttl,
    )
    return JSONResponse(content=payload.model_dump())


@app.post("/api/v1/security/cameras/quarantine", response_model=CameraQuarantineResponse)
async def quarantine_camera(
    payload: CameraQuarantineRequest,
    user: AuthenticatedUser = Depends(require_roles("admin", "operator")),
    db: AsyncSession = Depends(get_db),
) -> CameraQuarantineResponse:
    """Quarantine a camera via stubbed network hook, audit, and broadcast over WS."""
    hook_status = stub_network_quarantine_hook(payload.camera_id, payload.reason)
    record = CameraQuarantine(
        camera_id=payload.camera_id,
        reason=payload.reason,
        quarantined_by=user.sub,
    )
    db.add(record)

    await write_audit_log(
        db,
        actor_sub=user.sub,
        actor_role=user.role,
        action="camera_quarantine",
        resource_type="camera",
        resource_id=payload.camera_id,
        outcome="success",
        details={"reason": payload.reason, "network_hook_status": hook_status},
    )
    await db.commit()

    now = utcnow()
    await alert_manager.broadcast(
        {
            "type": "camera_quarantined",
            "camera_id": payload.camera_id,
            "reason": payload.reason,
            "quarantined_by": user.sub,
            "network_hook_status": hook_status,
            "timestamp": now.isoformat(),
        }
    )

    return CameraQuarantineResponse(
        status="quarantined",
        camera_id=payload.camera_id,
        reason=payload.reason,
        quarantined_by=user.sub,
        network_hook_status=hook_status,
        timestamp=now,
    )


@app.post("/api/v1/cameras/{camera_id}/frame")
async def upload_camera_frame(
    camera_id: str,
    request: Request,
    timestamp: str | None = Query(default=None),
    evidence_sha256: str | None = Query(default=None),
    fps: float | None = Query(default=None, ge=0.0, le=120.0),
    user: AuthenticatedUser = Depends(require_roles("system", "admin", "operator")),
) -> dict[str, Any]:
    """Receive latest live camera frame (raw JPEG bytes or base64 JSON) and broadcast over WS."""
    content_type = (request.headers.get("content-type") or "image/jpeg").split(";")[0].strip().lower()
    frame_bytes: bytes = b""
    resolved_ts = utcnow()
    resolved_sha = evidence_sha256
    resolved_fps = fps
    media_type = "image/jpeg"

    if content_type == "application/json":
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON frame payload.") from exc

        raw_b64 = body.get("image_base64") or body.get("frame_base64") or body.get("image") or ""
        if not isinstance(raw_b64, str) or not raw_b64.strip():
            raise HTTPException(status_code=400, detail="Missing image_base64 in JSON payload.")

        b64_str = raw_b64.strip()
        if b64_str.startswith("data:") and "," in b64_str:
            header, b64_str = b64_str.split(",", 1)
            if "image/png" in header:
                media_type = "image/png"
            elif "image/webp" in header:
                media_type = "image/webp"

        try:
            frame_bytes = base64.b64decode(b64_str, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Malformed base64 image data.") from exc

        if isinstance(body.get("timestamp"), str):
            timestamp = body["timestamp"]
        if isinstance(body.get("evidence_sha256"), str):
            resolved_sha = body["evidence_sha256"]
        if isinstance(body.get("fps"), (int, float)):
            resolved_fps = float(body["fps"])
    else:
        frame_bytes = await request.body()
        if content_type in ("image/png", "image/webp", "image/jpeg"):
            media_type = content_type

    if not frame_bytes:
        raise HTTPException(status_code=400, detail="Empty frame payload.")
    if len(frame_bytes) > MAX_FRAME_BYTES:
        raise HTTPException(status_code=413, detail="Frame exceeds 2MB size limit.")

    if timestamp:
        try:
            resolved_ts = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            resolved_ts = utcnow()

    computed_sha = hashlib.sha256(frame_bytes).hexdigest()
    final_sha = (
        resolved_sha.strip().lower()
        if isinstance(resolved_sha, str) and len(resolved_sha.strip()) == 64
        else computed_sha
    )

    frame_store[camera_id] = CameraFrameEntry(
        camera_id=camera_id,
        data=frame_bytes,
        content_type=media_type,
        evidence_sha256=final_sha,
        timestamp=resolved_ts,
        fps=resolved_fps,
        uploaded_by=user.sub,
    )

    frame_url = f"/api/v1/cameras/{camera_id}/frame"
    await alert_manager.broadcast(
        {
            "type": "frame_update",
            "camera_id": camera_id,
            "timestamp": resolved_ts.isoformat(),
            "evidence_sha256": final_sha,
            "fps": resolved_fps,
            "frame_url": frame_url,
        }
    )

    return {
        "status": "accepted",
        "camera_id": camera_id,
        "evidence_sha256": final_sha,
        "bytes": len(frame_bytes),
        "timestamp": resolved_ts.isoformat(),
        "frame_url": frame_url,
    }


@app.get("/api/v1/cameras/{camera_id}/frame")
async def get_camera_frame(
    camera_id: str,
    db: AsyncSession = Depends(get_db),
    token: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Return the latest live frame bytes for a camera node."""
    raw_token = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else token
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user = await validate_access(raw_token, settings, db)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if user.role not in ("admin", "operator", "analyst", "viewer", "system"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{user.role}' is not authorized for this resource.",
        )

    entry = frame_store.get(camera_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="No live frame available for camera.")

    return Response(
        content=entry.data,
        media_type=entry.content_type,
        headers={
            "X-Camera-Id": camera_id,
            "X-Evidence-Sha256": entry.evidence_sha256,
            "X-Frame-Timestamp": entry.timestamp.isoformat(),
            "X-Frame-Fps": str(entry.fps) if entry.fps is not None else "",
        },
    )


def _extract_client_meta(request: Request) -> tuple[str, str]:
    """Extract client IP address and User-Agent header safely for SOC logging."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    ip_addr = forwarded or (request.client.host if request.client else "unknown")
    user_agent = request.headers.get("user-agent", "")[:512]
    return ip_addr[:64], user_agent


def _as_utc(dt: datetime) -> datetime:
    """Ensure a datetime retrieved from SQLite/Postgres is timezone-aware UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def _try_send_status_email(
    user: SecurityUser,
    *,
    subject: str,
    heading: str,
    body_text: str,
    accent_hex: str,
    settings: Settings,
) -> tuple[bool, str | None]:
    """Send a security status webhook email if configured, returning (sent, error)."""
    if not (settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET):
        return False, "Email webhook is not configured."
    try:
        await send_security_status_email(
            user.email,
            user.full_name,
            subject,
            heading,
            body_text,
            accent_hex,
            settings,
        )
        return True, None
    except HTTPException as exc:
        return False, str(exc.detail)


@app.get("/api/v1/auth/bootstrap-status")
async def auth_bootstrap_status(db: AsyncSession = Depends(get_db)) -> dict[str, bool]:
    """Return whether the user registry is empty and requires initial admin setup."""
    first_id = await db.scalar(select(SecurityUser.id).limit(1))
    return {"needs_bootstrap": first_id is None}


@app.post(
    "/api/v1/auth/bootstrap",
    response_model=SecurityUserOut,
    status_code=status.HTTP_201_CREATED,
)
async def auth_bootstrap_first_admin(
    payload: SecurityUserCreate,
    db: AsyncSession = Depends(get_db),
) -> SecurityUserOut:
    """One-time setup to register the first Security Auditor when the database is empty."""
    existing_count = int(await db.scalar(select(func.count()).select_from(SecurityUser)) or 0)
    if existing_count > 0:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System is already initialized. Sign in as an admin to add users.",
        )

    pw_hash, pw_salt = hash_password(payload.password)
    first_admin = SecurityUser(
        username=payload.username,
        full_name=payload.full_name.strip(),
        email=payload.email,
        phone_number=payload.phone_number,
        role="admin",
        password_hash=pw_hash,
        password_salt=pw_salt,
    )
    db.add(first_admin)
    await db.flush()
    await write_audit_log(
        db,
        actor_sub=first_admin.username,
        actor_role="admin",
        action="security.bootstrap_admin_created",
        resource_type="security_user",
        resource_id=first_admin.id,
        outcome="success",
        details={"username": first_admin.username, "email": first_admin.email},
    )
    await db.commit()
    await db.refresh(first_admin)
    return SecurityUserOut.model_validate(first_admin)


@app.post(
    "/api/v1/auth/signup",
    response_model=AuthSignupResponse,
    status_code=status.HTTP_201_CREATED,
)
async def auth_signup(
    payload: AuthSignupRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthSignupResponse:
    """Public signup: register a pending user and send a 6-digit email verification OTP."""
    desired_username = payload.username or payload.email
    existing = await db.scalar(
        select(SecurityUser).where(
            or_(SecurityUser.username == desired_username, SecurityUser.email == payload.email)
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that email or username already exists.",
        )

    pw_hash, pw_salt = hash_password(payload.password)
    pending_user = SecurityUser(
        username=desired_username,
        full_name=payload.full_name.strip(),
        email=payload.email,
        phone_number=payload.phone_number or "",
        role=payload.role,
        password_hash=pw_hash,
        password_salt=pw_salt,
        approval_status="pending",
    )
    db.add(pending_user)
    await db.flush()

    challenge_id = str(uuid4())
    otp_code = generate_otp_code()
    challenge = OtpChallenge(
        id=challenge_id,
        user_id=pending_user.id,
        username=pending_user.username,
        otp_hash=hash_otp(challenge_id, otp_code),
        delivery_target=f"signup:{pending_user.email}",
        expires_at=utcnow() + timedelta(minutes=5),
    )
    db.add(challenge)

    await write_audit_log(
        db,
        actor_sub=pending_user.username,
        actor_role=pending_user.role,
        action="auth.signup_requested",
        resource_type="security_user",
        resource_id=pending_user.id,
        outcome="pending",
        details={
            "full_name": pending_user.full_name,
            "email": pending_user.email,
            "role": pending_user.role,
        },
    )
    await db.commit()
    await db.refresh(pending_user)

    webhook_configured = bool(settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET)
    if webhook_configured or settings.ENVIRONMENT == "production":
        await send_signup_otp_email(pending_user.email, pending_user.full_name, otp_code, settings)

    return AuthSignupResponse(
        message="6-digit verification OTP sent to your email. Enter it to complete signup.",
        challenge_id=challenge.id,
        delivery_target=mask_contact(pending_user.email),
        dev_otp=None
        if webhook_configured
        else (otp_code if settings.ENVIRONMENT != "production" else None),
        user=SecurityUserOut.model_validate(pending_user),
    )


@app.post("/api/v1/auth/verify-signup-otp")
async def auth_verify_signup_otp(
    payload: AuthVerifyOtpRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Verify the 6-digit email OTP sent during signup."""
    challenge = await db.get(OtpChallenge, payload.challenge_id)
    if (
        challenge is None
        or challenge.is_used
        or not challenge.delivery_target.startswith("signup:")
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Signup OTP challenge is invalid or already used.",
        )

    user = await db.get(SecurityUser, challenge.user_id, with_for_update=True)
    if user is None or user.is_revoked:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is unavailable or revoked.",
        )

    if _as_utc(challenge.expires_at) < utcnow():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Signup OTP has expired. Request a new code.",
        )

    if challenge.attempts >= challenge.max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many invalid OTP attempts.",
        )

    if hash_otp(challenge.id, payload.otp_code) != challenge.otp_hash:
        challenge.attempts += 1
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid 6-digit signup OTP.",
        )

    challenge.is_used = True
    await write_audit_log(
        db,
        actor_sub=user.username,
        actor_role=user.role,
        action="auth.signup_email_verified",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"email": user.email},
    )
    await db.commit()
    return {
        "status": "email_verified_pending_approval",
        "message": "Email verified via OTP! Your signup is now queued for Security Auditor approval.",
    }


TRUSTED_DEVICE_TTL_DAYS = 3
TRUSTED_DEVICE_AUDIENCE = "drishti-trusted-device"


def _password_fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()[:16]


def mint_trusted_device_token(user: SecurityUser, settings: Settings, session: BrowserSession) -> str:
    """Issue a 3-day signed device trust token bound to user ID and password hash."""
    now = utcnow()
    payload = {
        "sub": user.id,
        "iss": settings.JWT_ISSUER,
        "aud": TRUSTED_DEVICE_AUDIENCE,
        "pw_fp": _password_fingerprint(user.password_hash),
        "iat": int(now.timestamp()),
        "exp": int(session.expires_at.timestamp()),
        "sid": session.id,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


async def trusted_session(token: str, user: SecurityUser, settings: Settings,
                          db: AsyncSession, request: Request) -> BrowserSession | None:
    try:
        decoded = jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM],
            issuer=settings.JWT_ISSUER, audience=TRUSTED_DEVICE_AUDIENCE,
            options={"require": ["exp", "sid", "iat", "sub"]},
        )
    except InvalidTokenError:
        return None
    if decoded["sub"] != user.id or decoded.get("pw_fp") != _password_fingerprint(user.password_hash):
        return None
    return await db.scalar(select(BrowserSession).where(
        BrowserSession.id == decoded["sid"], BrowserSession.user_id == user.id,
        BrowserSession.origin == request.headers.get("origin", ""),
        BrowserSession.expires_at > utcnow(), BrowserSession.secret_hash.is_not(None),
    ))


def set_restore_cookie(response: Response, session: BrowserSession | None, settings: Settings,
                       request: Request) -> None:
    secret = secrets.token_urlsafe(32) if session else ""
    if session:
        session.secret_hash = hashlib.sha256(secret.encode()).hexdigest()
    secure = settings.ENVIRONMENT == "production" or request.url.scheme == "https"
    response.set_cookie(
        "drishti_restore", secret, httponly=True, secure=secure,
        samesite="none" if secure else "strict", path="/api/v1/auth/session",
        max_age=max(0, int((_as_utc(session.expires_at) - utcnow()).total_seconds())) if session else 0,
    )
    if secure:
        # Support partitioned cookies for the separate frontend and API hosts.
        response.headers["set-cookie"] += "; Partitioned"


async def invalidate_sessions(db: AsyncSession, user: SecurityUser) -> None:
    await db.execute(delete(BrowserSession).where(BrowserSession.user_id == user.id))
    await db.execute(update(OtpChallenge).where(
        OtpChallenge.user_id == user.id, OtpChallenge.is_used.is_(False)
    ).values(is_used=True))


@app.post("/api/v1/auth/session", response_model=AuthVerifyOtpResponse)
async def restore_session(
    request: Request, session_id: str = Body(embed=True, max_length=64),
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings),
) -> AuthVerifyOtpResponse:
    """Exchange a browser-only secret for access without moving the OTP deadline."""
    secret = request.cookies.get("drishti_restore", "")
    if not secret:
        raise HTTPException(401, "Please sign in again.")
    row = (await db.execute(
        select(BrowserSession, SecurityUser)
        .join(SecurityUser, SecurityUser.id == BrowserSession.user_id)
        .options(defer(SecurityUser.password_hash), defer(SecurityUser.password_salt), defer(SecurityUser.totp_secret))
        .where(BrowserSession.id == session_id)
    )).one_or_none()
    if row is None:
        raise HTTPException(401, "Please sign in again.")
    session, user = row
    if (not session.secret_hash
            or session.origin != request.headers.get("origin", "")
            or _as_utc(session.expires_at) <= utcnow()
            or not secrets.compare_digest(session.secret_hash, hashlib.sha256(secret.encode()).hexdigest())):
        raise HTTPException(401, "Please sign in again.")
    if user.is_revoked or user.is_locked or user.approval_status != "approved":
        raise HTTPException(401, "Please sign in again.")
    token, expiry = mint_jwt_token(user.username, user.role, settings, session=session)
    return AuthVerifyOtpResponse(access_token=token, expires_at=expiry,
                                 session_id=session.id, user=SecurityUserOut.model_validate(user))


@app.post("/api/v1/auth/logout")
async def end_session(
    request: Request, response: Response, settings: Settings = Depends(get_settings),
    actor: AuthenticatedUser = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    if actor.sid:
        await db.execute(delete(BrowserSession).where(BrowserSession.id == actor.sid))
        await db.commit()
        set_restore_cookie(response, None, settings, request)
    return {"ok": True}


@app.post("/api/v1/auth/login", response_model=AuthLoginResponse)
async def auth_login(
    payload: AuthLoginRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthLoginResponse:
    """Step-1 login: verify username/email & password, then issue a 6-digit OTP challenge."""
    client_ip, user_agent = _extract_client_meta(request)
    ident = payload.username.strip().lower()
    user = await db.scalar(
        select(SecurityUser).where(
            or_(SecurityUser.username == ident, SecurityUser.email == ident)
        ).with_for_update()
    )

    if user is None:
        db.add(
            LoginAttempt(
                username=ident,
                user_id=None,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="credentials",
                outcome="failed",
                failure_reason="UNKNOWN_USER",
                severity="high",
                is_malicious=True,
                false_negative_status="suspected",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if user.approval_status == "pending":
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="credentials",
                outcome="blocked",
                failure_reason="PENDING_APPROVAL",
                severity="medium",
                is_malicious=False,
                false_negative_status="none",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is pending approval by the Security Auditor.",
        )

    if user.approval_status == "rejected":
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="credentials",
                outcome="blocked",
                failure_reason="REJECTED_ACCOUNT",
                severity="high",
                is_malicious=True,
                false_negative_status="confirmed_malicious",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account registration was rejected by the Security Auditor.",
        )

    if user.is_revoked:
        user.failed_attempts_count += 1
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="credentials",
                outcome="blocked",
                failure_reason="REVOKED_ACCOUNT",
                severity="critical",
                is_malicious=True,
                false_negative_status="confirmed_malicious",
            )
        )
        await write_audit_log(
            db,
            actor_sub=user.username,
            actor_role=user.role,
            action="auth.login_blocked",
            resource_type="security_user",
            resource_id=user.id,
            outcome="blocked",
            details={"ip": client_ip, "reason": "REVOKED_ACCOUNT"},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account access has been revoked by Security Auditor.",
        )

    if user.is_locked:
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="credentials",
                outcome="blocked",
                failure_reason="ACCOUNT_LOCKED",
                severity="critical",
                is_malicious=True,
                false_negative_status="confirmed_malicious",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is blocked. Contact the Security Auditor to unlock your account.",
        )

    if user.cooldown_until is not None:
        cd_until = _as_utc(user.cooldown_until)
        now = utcnow()
        if cd_until > now:
            remaining_min = max(1, int((cd_until - now).total_seconds() // 60) + 1)
            db.add(
                LoginAttempt(
                    username=user.username,
                    user_id=user.id,
                    ip_address=client_ip,
                    user_agent=user_agent,
                    stage="credentials",
                    outcome="blocked",
                    failure_reason="COOLDOWN_ACTIVE",
                    severity="high",
                    is_malicious=True,
                    false_negative_status="suspected",
                )
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Account is in a 15-minute cooldown after 5 failed attempts. "
                    f"Try again in {remaining_min} minute(s) or contact the Security Auditor."
                ),
            )
        if user.failed_attempts_count >= 5:
            await invalidate_sessions(db, user)
            user.is_locked = True
            user.locked_at = now
            user.locked_reason = "Blocked after 5 failed attempts and 15-minute cooldown"
            user.cooldown_until = None
            db.add(
                LoginAttempt(
                    username=user.username,
                    user_id=user.id,
                    ip_address=client_ip,
                    user_agent=user_agent,
                    stage="credentials",
                    outcome="blocked",
                    failure_reason="ACCOUNT_LOCKED",
                    severity="critical",
                    is_malicious=True,
                    false_negative_status="confirmed_malicious",
                )
            )
            await write_audit_log(
                db,
                actor_sub=user.username,
                actor_role=user.role,
                action="security.user_auto_blocked",
                resource_type="security_user",
                resource_id=user.id,
                outcome="blocked",
                details={"ip": client_ip, "reason": user.locked_reason},
            )
            await db.commit()
            await _try_send_status_email(
                user,
                subject="DRISHTI Security — Account Blocked",
                heading="Account Blocked",
                body_text=(
                    "Your DRISHTI account has been blocked following 5 failed login attempts "
                    "and the 15-minute cooldown period. Please contact the Security Auditor to "
                    "unlock your account."
                ),
                accent_hex="#b91c1c",
                settings=settings,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Account is blocked after repeated failed attempts. Contact the Security Auditor to unlock your account.",
            )

    if not verify_password(payload.password, user.password_hash, user.password_salt):
        user.failed_attempts_count += 1
        hit_cooldown = user.failed_attempts_count >= 5
        if hit_cooldown:
            user.cooldown_until = utcnow() + timedelta(minutes=15)
        is_brute = user.failed_attempts_count >= 3
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="credentials",
                outcome="failed",
                failure_reason="INVALID_PASSWORD",
                severity="critical" if hit_cooldown else ("high" if is_brute else "medium"),
                is_malicious=is_brute,
                false_negative_status="suspected" if is_brute else "none",
            )
        )
        await write_audit_log(
            db,
            actor_sub=user.username,
            actor_role=user.role,
            action="auth.cooldown_activated" if hit_cooldown else "auth.login_failed",
            resource_type="security_user",
            resource_id=user.id,
            outcome="denied",
            details={"ip": client_ip, "failed_attempts_count": user.failed_attempts_count},
        )
        await db.commit()
        if hit_cooldown:
            await _try_send_status_email(
                user,
                subject="DRISHTI Security — 15-Minute Login Cooldown Activated",
                heading="15-Minute Cooldown Activated",
                body_text=(
                    "5 consecutive failed login attempts were detected on your DRISHTI account. "
                    "A 15-minute login cooldown is now active. After the cooldown, your account "
                    "will be blocked until unlocked by the Security Auditor."
                ),
                accent_hex="#d97706",
                settings=settings,
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    "5 failed login attempts detected. Account is in a 15-minute cooldown. "
                    "Contact the Security Auditor if you need assistance."
                ),
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    session = await trusted_session(
        payload.trusted_device_token, user, settings, db, request
    ) if payload.trusted_device_token else None
    if session:
        set_restore_cookie(response, session, settings, request)
        user.last_signed_in_at = utcnow()
        user.last_signed_in_ip = client_ip
        user.failed_attempts_count = 0
        user.cooldown_until = None
        token, expires_at = mint_jwt_token(
            sub=user.username,
            role=user.role,  # type: ignore[arg-type]
            settings=settings, session=session,
        )
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="trusted_device",
                outcome="success",
                failure_reason=None,
                severity="low",
                is_malicious=False,
                false_negative_status="none",
            )
        )
        await write_audit_log(
            db,
            actor_sub=user.username,
            actor_role=user.role,
            action="auth.login_trusted_device",
            resource_type="security_user",
            resource_id=user.id,
            outcome="success",
            details={"ip": client_ip, "otp_skipped": True},
        )
        await db.commit()
        await db.refresh(user)
        return AuthLoginResponse(
            status="authenticated",
            username=user.username,
            role=user.role,  # type: ignore[arg-type]
            access_token=token,
            expires_at=expires_at,
            user=SecurityUserOut.model_validate(user),
            session_id=session.id,
            trusted_device_token=payload.trusted_device_token,
        )

    challenge_id = str(uuid4())
    if user.totp_enabled and user.totp_secret:
        challenge = OtpChallenge(
            id=challenge_id,
            user_id=user.id,
            username=user.username,
            otp_hash="totp",
            delivery_target=f"totp:{user.email}",
            expires_at=utcnow() + timedelta(minutes=5),
        )
        db.add(challenge)
        await db.commit()
        return AuthLoginResponse(
            status="otp_required",
            challenge_id=challenge.id,
            username=user.username,
            role=user.role,  # type: ignore[arg-type]
            delivery_target="Authenticator App (Google / Microsoft)",
            expires_in_sec=300,
            dev_otp=None,
            auth_method="totp",
            fallback_available=True,
        )

    otp_code = generate_otp_code()
    target = user.email
    challenge = OtpChallenge(
        id=challenge_id,
        user_id=user.id,
        username=user.username,
        otp_hash=hash_otp(challenge_id, otp_code),
        delivery_target=target,
        expires_at=utcnow() + timedelta(minutes=5),
    )
    db.add(challenge)
    await db.commit()

    webhook_configured = bool(settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET)
    if webhook_configured or settings.ENVIRONMENT == "production":
        await send_otp_email(user.email, otp_code, settings)

    return AuthLoginResponse(
        status="otp_required",
        challenge_id=challenge.id,
        username=user.username,
        role=user.role,  # type: ignore[arg-type]
        delivery_target=mask_contact(target),
        expires_in_sec=300,
        dev_otp=None if webhook_configured else (otp_code if settings.ENVIRONMENT != "production" else None),
    )


async def consume_challenge(db: AsyncSession, challenge: OtpChallenge) -> None:
    result = await db.execute(update(OtpChallenge).where(
        OtpChallenge.id == challenge.id, OtpChallenge.is_used.is_(False),
    ).values(is_used=True))
    if result.rowcount != 1:
        raise HTTPException(400, "OTP already consumed.")


@app.post("/api/v1/auth/resend-otp", response_model=AuthLoginResponse)
async def auth_resend_otp(
    payload: AuthResendOtpRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthLoginResponse:
    """Invalidate the previous challenge and issue a fresh 6-digit OTP."""
    old_challenge = await db.get(OtpChallenge, payload.challenge_id)
    if old_challenge is None or old_challenge.is_used:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP challenge is invalid or already completed.",
        )

    user = await db.get(SecurityUser, old_challenge.user_id, with_for_update=True)
    if user is None or user.is_revoked:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is unavailable or revoked.",
        )

    if old_challenge.delivery_target.startswith("auditor_pw:"):
        raise HTTPException(400, "Request another code from the Security Auditor.")
    await consume_challenge(db, old_challenge)
    new_id = str(uuid4())
    otp_code = generate_otp_code()
    is_totp_fallback = old_challenge.delivery_target.startswith("totp:")
    next_target = user.email if is_totp_fallback else old_challenge.delivery_target
    new_challenge = OtpChallenge(
        id=new_id,
        user_id=user.id,
        username=user.username,
        otp_hash=hash_otp(new_id, otp_code),
        delivery_target=next_target,
        expires_at=utcnow() + timedelta(minutes=5),
    )
    db.add(new_challenge)
    await db.commit()

    is_reset = old_challenge.delivery_target.startswith("reset:")
    is_signup = old_challenge.delivery_target.startswith("signup:")
    webhook_configured = bool(settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET)
    if webhook_configured or settings.ENVIRONMENT == "production":
        if is_reset:
            await send_password_reset_otp_email(user.email, user.full_name, otp_code, settings)
        elif is_signup:
            await send_signup_otp_email(user.email, user.full_name, otp_code, settings)
        else:
            await send_otp_email(user.email, otp_code, settings)

    return AuthLoginResponse(
        status="otp_required",
        challenge_id=new_challenge.id,
        username=user.username,
        role=user.role,  # type: ignore[arg-type]
        delivery_target=mask_contact(user.email),
        expires_in_sec=300,
        dev_otp=None if webhook_configured else (otp_code if settings.ENVIRONMENT != "production" else None),
    )


@app.post("/api/v1/auth/verify-otp", response_model=AuthVerifyOtpResponse)
async def auth_verify_otp(
    payload: AuthVerifyOtpRequest,
    response: Response,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthVerifyOtpResponse:
    """Step-2 login: verify 6-digit OTP, record last sign-in, and mint Bearer JWT."""
    client_ip, user_agent = _extract_client_meta(request)
    challenge = await db.get(OtpChallenge, payload.challenge_id)
    if challenge is None or challenge.is_used:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="OTP challenge is invalid or already used.",
        )

    user = await db.get(SecurityUser, challenge.user_id, with_for_update=True)
    if user is None or user.is_revoked:
        db.add(
            LoginAttempt(
                username=challenge.username,
                user_id=challenge.user_id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="otp",
                outcome="blocked",
                failure_reason="REVOKED_ACCOUNT",
                severity="critical",
                is_malicious=True,
                false_negative_status="confirmed_malicious",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account access has been revoked by Security Auditor.",
        )

    is_totp_challenge = challenge.delivery_target == f"totp:{user.email}"
    if challenge.delivery_target != user.email and not is_totp_challenge:
        raise HTTPException(400, "A login OTP is required.")
    if user.is_locked or user.approval_status != "approved" or user.cooldown_until is not None:
        raise HTTPException(403, "Account is unavailable.")

    if _as_utc(challenge.expires_at) < utcnow():
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="otp",
                outcome="failed",
                failure_reason="OTP_EXPIRED",
                severity="medium",
                is_malicious=False,
                false_negative_status="none",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OTP has expired. Request a new 6-digit code.",
        )

    if challenge.attempts >= challenge.max_attempts:
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="otp",
                outcome="blocked",
                failure_reason="OTP_BRUTE_FORCE",
                severity="critical",
                is_malicious=True,
                false_negative_status="confirmed_malicious",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many invalid OTP attempts. Start login again.",
        )

    code_valid = False
    totp_step: int | None = None
    if is_totp_challenge:
        if user.totp_enabled and user.totp_secret:
            totp = pyotp.TOTP(user.totp_secret)
            now_ts = int(datetime.now(timezone.utc).timestamp())
            for offset in (0, -30, 30):
                candidate_ts = now_ts + offset
                candidate_step = candidate_ts // totp.interval
                if secrets.compare_digest(totp.at(candidate_ts), payload.otp_code):
                    if user.totp_last_step is None or candidate_step != user.totp_last_step:
                        code_valid = True
                        totp_step = candidate_step
                    break
    else:
        code_valid = hash_otp(challenge.id, payload.otp_code) == challenge.otp_hash

    if not code_valid:
        challenge.attempts += 1
        user.failed_attempts_count += 1
        is_brute = challenge.attempts >= 3
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="otp",
                outcome="failed",
                failure_reason="INVALID_OTP",
                severity="high" if is_brute else "medium",
                is_malicious=is_brute,
                false_negative_status="suspected" if is_brute else "none",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid 6-digit OTP code.",
        )

    await consume_challenge(db, challenge)
    if is_totp_challenge and totp_step is not None:
        user.totp_last_step = totp_step
    now = utcnow()
    await db.execute(delete(BrowserSession).where(BrowserSession.expires_at <= now))
    session = BrowserSession(
        id=str(uuid4()), user_id=user.id, origin=request.headers.get("origin", ""),
        expires_at=now + (timedelta(days=TRUSTED_DEVICE_TTL_DAYS)
                          if payload.remember_device else timedelta(hours=8)),
    )
    if payload.remember_device:
        set_restore_cookie(response, session, settings, request)
    db.add(session)
    user.last_signed_in_at = utcnow()
    user.last_signed_in_ip = client_ip
    user.failed_attempts_count = 0
    user.cooldown_until = None

    token, expires_at = mint_jwt_token(
        sub=user.username,
        role=user.role,  # type: ignore[arg-type]
        settings=settings, session=session,
    )
    db.add(
        LoginAttempt(
            username=user.username,
            user_id=user.id,
            ip_address=client_ip,
            user_agent=user_agent,
            stage="otp",
            outcome="success",
            failure_reason=None,
            severity="low",
            is_malicious=False,
            false_negative_status="none",
        )
    )
    await write_audit_log(
        db,
        actor_sub=user.username,
        actor_role=user.role,
        action="auth.login_success",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"ip": client_ip, "delivery_target": mask_contact(challenge.delivery_target)},
    )
    await db.commit()
    await db.refresh(user)

    trusted_token = (
        mint_trusted_device_token(user, settings, session) if payload.remember_device else None
    )

    return AuthVerifyOtpResponse(
        access_token=token,
        expires_at=expires_at,
        user=SecurityUserOut.model_validate(user),
        session_id=session.id,
        trusted_device_token=trusted_token,
    )


@app.post("/api/v1/auth/forgot-password", response_model=AuthLoginResponse)
async def auth_forgot_password(
    payload: AuthForgotPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthLoginResponse:
    """Send a 6-digit password-reset OTP to the user's registered email."""
    client_ip, user_agent = _extract_client_meta(request)
    ident = payload.identifier.strip().lower()
    user = await db.scalar(
        select(SecurityUser).where(
            or_(SecurityUser.username == ident, SecurityUser.email == ident)
        ).with_for_update()
    )
    if user is None:
        db.add(
            LoginAttempt(
                username=ident,
                user_id=None,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="password_reset",
                outcome="failed",
                failure_reason="UNKNOWN_USER",
                severity="medium",
                is_malicious=False,
                false_negative_status="none",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No registered account found for that username or email.",
        )

    if user.is_revoked or user.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not eligible for password reset.",
        )

    challenge_id = str(uuid4())
    otp_code = generate_otp_code()
    challenge = OtpChallenge(
        id=challenge_id,
        user_id=user.id,
        username=user.username,
        otp_hash=hash_otp(challenge_id, otp_code),
        delivery_target=f"reset:{user.email}",
        expires_at=utcnow() + timedelta(minutes=5),
    )
    db.add(challenge)
    await write_audit_log(
        db,
        actor_sub=user.username,
        actor_role=user.role,
        action="auth.password_reset_requested",
        resource_type="security_user",
        resource_id=user.id,
        outcome="pending",
        details={"ip": client_ip, "email": mask_contact(user.email)},
    )
    await db.commit()

    webhook_configured = bool(settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET)
    if webhook_configured or settings.ENVIRONMENT == "production":
        await send_password_reset_otp_email(user.email, user.full_name, otp_code, settings)

    return AuthLoginResponse(
        status="otp_required",
        challenge_id=challenge.id,
        username=user.username,
        role=user.role,  # type: ignore[arg-type]
        delivery_target=mask_contact(user.email),
        expires_in_sec=300,
        dev_otp=None
        if webhook_configured
        else (otp_code if settings.ENVIRONMENT != "production" else None),
    )


@app.post("/api/v1/auth/reset-password")
async def auth_reset_password(
    payload: AuthResetPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Verify password-reset OTP and update the user's password in the database."""
    client_ip, user_agent = _extract_client_meta(request)
    challenge = await db.get(OtpChallenge, payload.challenge_id)
    if (
        challenge is None
        or challenge.is_used
        or not challenge.delivery_target.startswith("reset:")
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset challenge is invalid or already used.",
        )

    user = await db.get(SecurityUser, challenge.user_id, with_for_update=True)
    if user is None or user.is_revoked or user.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is unavailable or revoked.",
        )

    if _as_utc(challenge.expires_at) < utcnow():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Reset OTP has expired. Request a new code.",
        )

    if challenge.attempts >= challenge.max_attempts:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many invalid reset OTP attempts.",
        )

    if hash_otp(challenge.id, payload.otp_code) != challenge.otp_hash:
        challenge.attempts += 1
        db.add(
            LoginAttempt(
                username=user.username,
                user_id=user.id,
                ip_address=client_ip,
                user_agent=user_agent,
                stage="password_reset",
                outcome="failed",
                failure_reason="INVALID_RESET_OTP",
                severity="high" if challenge.attempts >= 3 else "medium",
                is_malicious=challenge.attempts >= 3,
                false_negative_status="suspected" if challenge.attempts >= 3 else "none",
            )
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid 6-digit password reset OTP.",
        )

    await consume_challenge(db, challenge)
    await invalidate_sessions(db, user)
    pw_hash, pw_salt = hash_password(payload.new_password)
    user.password_hash = pw_hash
    user.password_salt = pw_salt
    user.failed_attempts_count = 0
    user.updated_at = utcnow()

    email_user = await db.scalar(select(User).where(User.email == user.email))
    if email_user is not None:
        email_user.password_hash = hash_user_password(payload.new_password)

    await write_audit_log(
        db,
        actor_sub=user.username,
        actor_role=user.role,
        action="auth.password_reset_completed",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"ip": client_ip},
    )
    await db.commit()
    return {
        "status": "password_reset",
        "message": "Password updated successfully. You can now sign in.",
    }


@app.get("/api/v1/auth/me", response_model=SecurityUserOut)
async def auth_me(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SecurityUserOut:
    """Return the authenticated user's profile from the database."""
    user = current_user.account or await db.scalar(
        select(SecurityUser).where(SecurityUser.username == current_user.sub)
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User record not found.")
    return SecurityUserOut.model_validate(user)


@app.post("/api/v1/auth/totp/setup", response_model=TotpSetupResponse)
async def setup_totp(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TotpSetupResponse:
    """Generate a TOTP secret and QR code for Google/Microsoft Authenticator."""
    user = await db.scalar(select(SecurityUser).where(SecurityUser.username == current_user.sub))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    secret = pyotp.random_base32()
    user.totp_secret = secret
    user.totp_enabled = False
    user.totp_last_step = None
    user.updated_at = utcnow()
    await db.commit()

    totp = pyotp.TOTP(secret)
    uri = totp.provisioning_uri(name=user.email, issuer_name="DRISHTI Security")
    img = qrcode.make(uri)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    qr_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    return TotpSetupResponse(
        secret=secret,
        otpauth_uri=uri,
        qr_data_url=f"data:image/png;base64,{qr_b64}",
    )


@app.post("/api/v1/auth/totp/confirm", response_model=SecurityUserOut)
async def confirm_totp(
    payload: TotpCodeRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SecurityUserOut:
    """Verify the first 6-digit authenticator code and activate TOTP for the user."""
    user = await db.scalar(select(SecurityUser).where(SecurityUser.username == current_user.sub))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if not user.totp_secret:
        raise HTTPException(status_code=400, detail="Start authenticator setup first.")

    totp = pyotp.TOTP(user.totp_secret)
    now_ts = int(datetime.now(timezone.utc).timestamp())
    matched_step: int | None = None
    for offset in (0, -30, 30):
        candidate_ts = now_ts + offset
        if secrets.compare_digest(totp.at(candidate_ts), payload.code):
            matched_step = candidate_ts // totp.interval
            break
    if matched_step is None:
        raise HTTPException(status_code=400, detail="Invalid 6-digit authenticator code.")

    user.totp_enabled = True
    user.totp_last_step = matched_step
    user.updated_at = utcnow()
    await write_audit_log(
        db,
        actor_sub=user.username,
        actor_role=user.role,
        action="auth.totp_enabled",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username},
    )
    await db.commit()
    await db.refresh(user)
    return SecurityUserOut.model_validate(user)


@app.post("/api/v1/auth/totp/disable", response_model=SecurityUserOut)
async def disable_totp(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SecurityUserOut:
    """Disable authenticator app 2FA and revert to email OTP."""
    user = await db.scalar(select(SecurityUser).where(SecurityUser.username == current_user.sub))
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.totp_enabled = False
    user.totp_secret = None
    user.totp_last_step = None
    user.updated_at = utcnow()
    await write_audit_log(
        db,
        actor_sub=user.username,
        actor_role=user.role,
        action="auth.totp_disabled",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username},
    )
    await db.commit()
    await db.refresh(user)
    return SecurityUserOut.model_validate(user)


@app.patch("/api/v1/auth/profile", response_model=SecurityUserOut)
async def update_my_profile(
    payload: UserProfileUpdateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SecurityUserOut:
    """Update the authenticated user's optional profile fields & availability status."""
    user = await db.scalar(
        select(SecurityUser).where(
            or_(SecurityUser.username == current_user.sub, SecurityUser.email == current_user.sub)
        )
    )
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User record not found.")

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.phone_number is not None:
        user.phone_number = payload.phone_number.strip()
    if payload.department is not None:
        user.department = payload.department.strip() or None
    if payload.location is not None:
        user.location = payload.location.strip() or None
    if payload.bio is not None:
        user.bio = payload.bio.strip() or None
    if payload.availability_status is not None:
        user.availability_status = payload.availability_status

    user.updated_at = utcnow()
    await write_audit_log(
        db,
        actor_sub=user.username,
        actor_role=user.role,
        action="auth.profile_updated",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"availability_status": user.availability_status},
    )
    await db.commit()
    await db.refresh(user)
    return SecurityUserOut.model_validate(user)


async def require_security_auditor_access(
    actor: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AuthenticatedUser:
    """Allow admins or users explicitly granted the security-auditor dashboard."""
    if actor.role == "admin":
        return actor
    user = actor.account or await db.scalar(
        select(SecurityUser).where(
            or_(SecurityUser.username == actor.sub, SecurityUser.email == actor.sub)
        )
    )
    if user is not None and "security-auditor" in normalize_allowed_dashboards(
        user.allowed_dashboards, user.role
    ):
        return actor
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=f"Role '{actor.role}' is not authorized for this resource.",
    )


@app.get("/api/v1/security/summary", response_model=SecurityAuditSummaryOut)
async def security_audit_summary(
    _user: AuthenticatedUser = Depends(require_roles("admin", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> SecurityAuditSummaryOut:
    """Return SOC summary counters for the Security Auditor dashboard."""
    # Each subquery returns one row, so the join cannot multiply the counts.
    users = select(
        func.count().label("total_users"),
        func.count().filter(SecurityUser.is_revoked.is_(True)).label("revoked_users"),
    ).select_from(SecurityUser).subquery()
    attempts = select(
        func.count().label("total_attempts"),
        func.count().filter(LoginAttempt.outcome.in_(["failed", "blocked"])).label("failed_attempts"),
        func.count().filter(LoginAttempt.is_malicious.is_(True)).label("malicious_attempts"),
        func.count().filter(LoginAttempt.false_negative_status == "suspected").label("suspected_false_negatives"),
        func.count().filter(LoginAttempt.false_negative_status == "confirmed_fn").label("confirmed_false_negatives"),
    ).select_from(LoginAttempt).subquery()
    stmt = select(
        users, attempts, (users.c.total_users - users.c.revoked_users).label("active_users")
    ).select_from(users.join(attempts, true()))
    return SecurityAuditSummaryOut.model_validate((await db.execute(stmt)).mappings().one())


@app.get("/api/v1/security/users", response_model=list[SecurityUserOut])
async def list_security_users(
    _user: AuthenticatedUser = Depends(require_roles("admin", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> list[SecurityUserOut]:
    """List all registered users with mandatory contact info and last sign-in metadata."""
    rows = (
        await db.scalars(
            select(SecurityUser)
            .options(defer(SecurityUser.password_hash), defer(SecurityUser.password_salt), defer(SecurityUser.totp_secret))
            .order_by(SecurityUser.created_at.desc())
        )
    ).all()
    return [SecurityUserOut.model_validate(row) for row in rows]


@app.post(
    "/api/v1/security/users",
    response_model=SecurityUserOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_security_user(
    payload: SecurityUserCreate,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserOut:
    """Register a new user with mandatory full name, email, phone number, and password."""
    existing = await db.scalar(
        select(SecurityUser).where(
            or_(SecurityUser.username == payload.username, SecurityUser.email == payload.email)
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with that username or email already exists.",
        )

    pw_hash, pw_salt = hash_password(payload.password)
    dashboards = normalize_allowed_dashboards(payload.allowed_dashboards, payload.role)
    new_user = SecurityUser(
        username=payload.username,
        full_name=payload.full_name.strip(),
        email=payload.email,
        phone_number=payload.phone_number,
        role=payload.role,
        allowed_dashboards=dashboards,
        password_hash=pw_hash,
        password_salt=pw_salt,
    )
    db.add(new_user)
    await db.flush()
    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_created",
        resource_type="security_user",
        resource_id=new_user.id,
        outcome="success",
        details={
            "username": new_user.username,
            "email": new_user.email,
            "phone_number": new_user.phone_number,
            "role": new_user.role,
        },
    )
    await db.commit()
    await db.refresh(new_user)
    if dashboards and settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET:
        try:
            await send_portal_access_assigned_email(
                new_user.email,
                new_user.full_name,
                dashboards,
                dashboards,
                actor.sub,
                settings,
            )
        except HTTPException as exc:
            logger.warning(
                "Portal assignment email failed for %s: %s", new_user.email, exc.detail
            )
    return SecurityUserOut.model_validate(new_user)


@app.post("/api/v1/security/users/{user_id}/password-otp", response_model=AuthLoginResponse)
async def request_password_change(
    user_id: str,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthLoginResponse:
    """Verify the existing mailbox before applying an auditor's password change."""
    user = await db.get(SecurityUser, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(404, "User not found.")
    target = f"auditor_pw:{actor.sub}"
    await db.execute(update(OtpChallenge).where(
        OtpChallenge.user_id == user_id, OtpChallenge.delivery_target == target,
        OtpChallenge.is_used.is_(False),
    ).values(is_used=True))
    code = generate_otp_code()
    cid = str(uuid4())
    db.add(OtpChallenge(
        id=cid, user_id=user_id, username=user.username, otp_hash=hash_otp(cid, code),
        delivery_target=target, expires_at=utcnow() + timedelta(minutes=5),
    ))
    await db.commit()
    if settings.ENVIRONMENT == "production" or (settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET):
        await send_auditor_password_change_otp_email(
            user.email, user.full_name, code, actor.sub, settings
        )
        code = None
    return AuthLoginResponse(
        status="otp_required", challenge_id=cid, username=user.username, role=user.role,
        delivery_target=mask_contact(user.email), dev_otp=code,
    )


@app.patch("/api/v1/security/users/{user_id}/credentials", response_model=SecurityUserOut)
async def update_security_user_credentials(
    user_id: str,
    payload: SecurityUserCredentialsUpdate,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserOut:
    """Update password, email, phone number, full name, or role for a registered user."""
    user = await db.get(SecurityUser, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload.password is not None and payload.email and payload.email != user.email:
        raise HTTPException(400, "Change the password and email separately.")
    if payload.password is not None:
        challenge = await db.get(OtpChallenge, payload.challenge_id) if payload.challenge_id else None
        if (not challenge or challenge.user_id != user.id or challenge.is_used
                or challenge.delivery_target != f"auditor_pw:{actor.sub}"
                or _as_utc(challenge.expires_at) <= utcnow()):
            raise HTTPException(400, "Request a fresh password-change OTP.")
        if challenge.attempts >= challenge.max_attempts:
            raise HTTPException(429, "Too many attempts. Request another code.")
        if not secrets.compare_digest(hash_otp(challenge.id, payload.otp_code or ""), challenge.otp_hash):
            challenge.attempts += 1
            await db.commit()
            raise HTTPException(401, "Invalid password-change OTP.")
        await consume_challenge(db, challenge)

    if payload.password is not None or (payload.email and payload.email != user.email):
        await invalidate_sessions(db, user)

    previous_dashboards = set(normalize_allowed_dashboards(user.allowed_dashboards, user.role))
    changed_fields: list[str] = []
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
        changed_fields.append("full_name")
    if payload.email is not None and payload.email != user.email:
        conflict = await db.scalar(
            select(SecurityUser).where(
                SecurityUser.email == payload.email, SecurityUser.id != user.id
            )
        )
        if conflict is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another user already uses this email address.",
            )
        user.email = payload.email
        changed_fields.append("email")
    if payload.phone_number is not None:
        user.phone_number = payload.phone_number
        changed_fields.append("phone_number")
    if payload.role is not None:
        user.role = payload.role
        changed_fields.append("role")
    if payload.allowed_dashboards is not None:
        user.allowed_dashboards = normalize_allowed_dashboards(
            payload.allowed_dashboards,
            user.role,
        )
        changed_fields.append("allowed_dashboards")

    if payload.password is not None:
        pw_hash, pw_salt = hash_password(payload.password)
        user.password_hash = pw_hash
        user.password_salt = pw_salt
        changed_fields.append("password")

        email_user = await db.scalar(select(User).where(User.email == user.email))
        if email_user is not None:
            email_user.password_hash = hash_user_password(payload.password)

    user.updated_at = utcnow()
    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_credentials_updated",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username, "changed_fields": changed_fields},
    )
    await db.commit()
    await db.refresh(user)

    if payload.allowed_dashboards is not None:
        current_dashboards = normalize_allowed_dashboards(user.allowed_dashboards, user.role)
        newly_assigned = [p for p in current_dashboards if p not in previous_dashboards]
        if newly_assigned and settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET:
            try:
                await send_portal_access_assigned_email(
                    user.email,
                    user.full_name,
                    newly_assigned,
                    current_dashboards,
                    actor.sub,
                    settings,
                )
            except HTTPException as exc:
                logger.warning(
                    "Portal assignment email failed for %s: %s", user.email, exc.detail
                )

    return SecurityUserOut.model_validate(user)


@app.post("/api/v1/security/users/{user_id}/revoke", response_model=SecurityUserOut)
async def revoke_security_user(
    user_id: str,
    payload: SecurityUserRevokeRequest,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserOut:
    """Revoke a registered user's access immediately and notify via email."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.username == actor.sub:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot revoke your own active Security Auditor session.",
        )

    await invalidate_sessions(db, user)
    user.is_revoked = True
    user.revoked_at = utcnow()
    user.revoked_by = actor.sub
    user.revoked_reason = payload.reason.strip()
    user.updated_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_revoked",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username, "reason": user.revoked_reason},
    )
    await db.commit()
    await db.refresh(user)
    await alert_manager.revoke_user(user.username, user.revoked_reason)

    await _try_send_status_email(
        user,
        subject="DRISHTI Security — Account Access Revoked",
        heading="Access Revoked",
        body_text=(
            f"Your DRISHTI account access has been revoked by the Security Auditor "
            f"(Reason: {user.revoked_reason})."
        ),
        accent_hex="#b91c1c",
        settings=settings,
    )
    return SecurityUserOut.model_validate(user)


@app.post("/api/v1/security/users/{user_id}/restore", response_model=SecurityUserOut)
async def restore_security_user(
    user_id: str,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserOut:
    """Restore access for a previously revoked user and notify via email."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.is_revoked = False
    user.revoked_at = None
    user.revoked_by = None
    user.revoked_reason = None
    user.is_locked = False
    user.locked_at = None
    user.locked_reason = None
    user.cooldown_until = None
    user.failed_attempts_count = 0
    user.updated_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_restored",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username},
    )
    await db.commit()
    await db.refresh(user)

    await _try_send_status_email(
        user,
        subject="DRISHTI Security — Account Access Restored",
        heading="Access Restored",
        body_text="Your DRISHTI account access has been restored by the Security Auditor.",
        accent_hex="#059669",
        settings=settings,
    )
    return SecurityUserOut.model_validate(user)


@app.post(
    "/api/v1/security/users/{user_id}/unlock",
    response_model=SecurityUserApprovalResponse,
)
async def unlock_security_user(
    user_id: str,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserApprovalResponse:
    """Unlock a blocked or cooldown-restricted user account and send email notice."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.is_locked = False
    user.locked_at = None
    user.locked_reason = None
    user.cooldown_until = None
    user.failed_attempts_count = 0
    user.updated_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_unlocked",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username, "email": user.email},
    )
    await db.commit()
    await db.refresh(user)

    email_sent, email_error = await _try_send_status_email(
        user,
        subject="DRISHTI Security — Account Unlocked",
        heading="Account Unlocked",
        body_text=(
            "Your DRISHTI account has been unlocked by the Security Auditor. "
            "You may now sign in again."
        ),
        accent_hex="#059669",
        settings=settings,
    )
    return SecurityUserApprovalResponse(
        user=SecurityUserOut.model_validate(user),
        message=f"Account @{user.username} unlocked.",
        email_sent=email_sent,
        email_error=email_error,
    )


@app.post(
    "/api/v1/security/users/{user_id}/block",
    response_model=SecurityUserApprovalResponse,
)
async def block_security_user(
    user_id: str,
    payload: SecurityUserRevokeRequest | None = Body(default=None),
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserApprovalResponse:
    """Block a user account from logging in and send email notice."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.username == actor.sub:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot block your own active Security Auditor session.",
        )

    reason = (
        payload.reason.strip()
        if payload and payload.reason.strip()
        else "Blocked by Security Auditor"
    )
    await invalidate_sessions(db, user)
    user.is_locked = True
    user.locked_at = utcnow()
    user.locked_reason = reason
    user.updated_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_blocked",
        resource_type="security_user",
        resource_id=user.id,
        outcome="blocked",
        details={"username": user.username, "reason": reason},
    )
    await db.commit()
    await db.refresh(user)

    email_sent, email_error = await _try_send_status_email(
        user,
        subject="DRISHTI Security — Account Blocked",
        heading="Account Blocked",
        body_text=(
            f"Your DRISHTI account has been blocked by the Security Auditor ({reason}). "
            "Please contact the Security Auditor to unlock your account."
        ),
        accent_hex="#b91c1c",
        settings=settings,
    )
    return SecurityUserApprovalResponse(
        user=SecurityUserOut.model_validate(user),
        message=f"Account @{user.username} blocked.",
        email_sent=email_sent,
        email_error=email_error,
    )


@app.post(
    "/api/v1/security/users/{user_id}/approve",
    response_model=SecurityUserApprovalResponse,
)
async def approve_security_user(
    user_id: str,
    payload: SecurityUserApproveRequest | None = Body(default=None),
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserApprovalResponse:
    """Approve a pending signup (optionally updating role) and send email verification."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload is not None and payload.role is not None:
        user.role = payload.role
    if payload is not None and payload.allowed_dashboards is not None:
        user.allowed_dashboards = normalize_allowed_dashboards(
            payload.allowed_dashboards,
            user.role,
        )
    elif not user.allowed_dashboards:
        user.allowed_dashboards = normalize_allowed_dashboards(None, user.role)
    user.approval_status = "approved"
    user.approved_by = actor.sub
    user.approved_at = utcnow()
    user.is_revoked = False
    user.revoked_at = None
    user.revoked_by = None
    user.revoked_reason = None
    user.updated_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_approved",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username, "email": user.email, "role": user.role},
    )
    await db.commit()
    await db.refresh(user)

    email_sent = False
    email_error: str | None = None
    if settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET:
        safe_name = html_lib.escape(user.full_name)
        safe_email = html_lib.escape(user.email)
        safe_role = html_lib.escape(user.role.upper())
        approved_portals = normalize_allowed_dashboards(user.allowed_dashboards, user.role)
        safe_portals = ", ".join(
            html_lib.escape(format_portal_label(p)) for p in approved_portals
        )
        html_body = (
            "<div style='font-family:sans-serif;max-width:520px;margin:auto;padding:24px;"
            "border:1px solid #e2e8f0;border-radius:12px;'>"
            "<h2 style='margin:0 0 12px;color:#0f172a;'>DRISHTI Security</h2>"
            f"<p style='color:#334155;font-size:14px;'>Hello <strong>{safe_name}</strong>,</p>"
            f"<p style='color:#334155;font-size:14px;'>Your email address "
            f"<strong>{safe_email}</strong> has been <strong>verified and approved</strong> "
            f"by the DRISHTI Security Auditor for the role <strong>{safe_role}</strong> "
            f"with access to: <strong>{safe_portals}</strong>.</p>"
            "<p style='color:#334155;font-size:14px;'>You can now sign in to DRISHTI using "
            "your email/username, password, and 6-digit email OTP.</p>"
            "<p style='color:#64748b;font-size:12px;margin-top:16px;'>"
            "If you did not request this account, please contact your Security Auditor immediately."
            "</p></div>"
        )
        try:
            await send_webhook_email(
                user.email,
                "DRISHTI Security — Email Verified & Account Approved",
                html_body,
                settings,
            )
            email_sent = True
        except HTTPException as exc:
            email_error = str(exc.detail)
    else:
        email_error = "Email webhook is not configured."

    return SecurityUserApprovalResponse(
        user=SecurityUserOut.model_validate(user),
        email_sent=email_sent,
        email_error=email_error,
    )


@app.post(
    "/api/v1/security/users/{user_id}/reject",
    response_model=SecurityUserApprovalResponse,
)
async def reject_security_user(
    user_id: str,
    payload: SecurityUserRevokeRequest | None = Body(default=None),
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> SecurityUserApprovalResponse:
    """Reject a pending signup request."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    reason = (
        payload.reason.strip()
        if payload and payload.reason.strip()
        else "Registration rejected by Security Auditor"
    )
    user.approval_status = "rejected"
    user.approved_by = actor.sub
    user.approved_at = utcnow()
    await invalidate_sessions(db, user)
    user.is_revoked = True
    user.revoked_at = utcnow()
    user.revoked_by = actor.sub
    user.revoked_reason = reason
    user.updated_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_rejected",
        resource_type="security_user",
        resource_id=user.id,
        outcome="rejected",
        details={"username": user.username, "email": user.email, "reason": reason},
    )
    await db.commit()
    await db.refresh(user)
    return SecurityUserApprovalResponse(
        user=SecurityUserOut.model_validate(user),
        email_sent=False,
    )


@app.post(
    "/api/v1/security/users/{user_id}/disable-authenticator",
    response_model=SecurityUserOut,
)
async def disable_user_authenticator_by_auditor(
    user_id: str,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityUserOut:
    """Disable TOTP authenticator 2FA for a user, log out active sessions, and require re-enrollment."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    await invalidate_sessions(db, user)
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_last_step = None
    user.updated_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_totp_disabled",
        resource_type="security_user",
        resource_id=user.id,
        outcome="success",
        details={"username": user.username, "disabled_by": actor.sub},
    )
    await db.commit()
    await db.refresh(user)
    await alert_manager.revoke_user(
        user.username,
        "Your authenticator app was disabled by the Security Auditor. Please sign in again and re-authenticate using your authenticator app.",
    )

    await _try_send_status_email(
        user,
        subject="DRISHTI Security — Re-authenticate with Authenticator App",
        heading="Authenticator Reset Required",
        body_text=(
            "Your DRISHTI authenticator app (2FA) has been disabled by the Security Auditor and "
            "your active sessions have been signed out. Please sign in again and re-authenticate "
            "by linking your Google or Microsoft Authenticator app when prompted."
        ),
        accent_hex="#b45309",
        settings=settings,
    )
    return SecurityUserOut.model_validate(user)


@app.delete("/api/v1/security/users/{user_id}")
async def delete_security_user(
    user_id: str,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Permanently remove a user and their associated session/OTP records from the database."""
    user = await db.get(SecurityUser, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    if user.username == actor.sub:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own active Security Auditor account.",
        )

    deleted_id = user.id
    deleted_username = user.username
    deleted_email = user.email

    await invalidate_sessions(db, user)
    await alert_manager.revoke_user(
        deleted_username,
        "Account permanently removed from database by Security Auditor",
    )

    await db.execute(delete(BrowserSession).where(BrowserSession.user_id == deleted_id))
    await db.execute(delete(OtpChallenge).where(OtpChallenge.user_id == deleted_id))
    await db.execute(delete(LoginAttempt).where(LoginAttempt.user_id == deleted_id))
    await db.execute(
        delete(BroadcastReadReceipt).where(BroadcastReadReceipt.username == deleted_username)
    )
    await db.execute(
        delete(AdminComplaint).where(AdminComplaint.reporter_username == deleted_username)
    )

    await db.delete(user)
    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.user_deleted",
        resource_type="security_user",
        resource_id=deleted_id,
        outcome="success",
        details={"username": deleted_username, "email": deleted_email, "deleted_by": actor.sub},
    )
    await db.commit()
    return {
        "status": "deleted",
        "message": f"User '{deleted_username}' has been permanently removed from the database.",
    }


@app.get("/api/v1/security/attempts", response_model=list[LoginAttemptOut])
async def list_login_attempts(
    offset: int = Query(default=0, ge=0),
    search: str = Query(default="", max_length=128),
    account_id: str | None = Query(default=None, max_length=64),
    stage: str | None = Query(default=None, max_length=32),
    assessment: str | None = Query(default=None, max_length=32),
    since: datetime | None = None,
    until: datetime | None = None,
    outcome: str | None = Query(default=None),
    malicious_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    _user: AuthenticatedUser = Depends(require_roles("admin", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> list[LoginAttemptOut]:
    """List login attempts for SOC monitoring of failed, malicious, and FN events."""
    stmt = select(LoginAttempt)
    if outcome:
        stmt = stmt.where(LoginAttempt.outcome == outcome)
    if malicious_only:
        stmt = stmt.where(LoginAttempt.is_malicious.is_(True))
    if account_id:
        stmt = stmt.where(LoginAttempt.user_id == account_id)
    if search.strip():
        term = search.strip().lower()
        stmt = stmt.where(or_(
            func.lower(LoginAttempt.username).contains(term, autoescape=True),
            func.lower(LoginAttempt.ip_address).contains(term, autoescape=True),
        ))
    if stage:
        stmt = stmt.where(LoginAttempt.stage == stage)
    if assessment:
        stmt = stmt.where(LoginAttempt.false_negative_status == assessment)
    if since and until and _as_utc(since) >= _as_utc(until):
        raise HTTPException(422, "End date must follow start date.")
    if since:
        stmt = stmt.where(LoginAttempt.created_at >= _as_utc(since))
    if until:
        stmt = stmt.where(LoginAttempt.created_at < _as_utc(until))
    stmt = stmt.order_by(LoginAttempt.created_at.desc(), LoginAttempt.id.desc()).offset(offset).limit(limit)
    rows = (await db.scalars(stmt)).all()
    return [LoginAttemptOut.model_validate(row) for row in rows]


@app.patch("/api/v1/security/attempts/{attempt_id}/review", response_model=LoginAttemptOut)
async def review_login_attempt(
    attempt_id: int,
    payload: LoginAttemptReviewRequest,
    actor: AuthenticatedUser = Depends(require_roles("admin", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> LoginAttemptOut:
    """SOC Auditor review: classify an attempt as false-negative, malicious, or benign."""
    attempt = await db.get(LoginAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Login attempt record not found.",
        )

    attempt.false_negative_status = payload.false_negative_status
    if payload.is_malicious is not None:
        attempt.is_malicious = payload.is_malicious
    elif payload.false_negative_status in ("confirmed_fn", "confirmed_malicious"):
        attempt.is_malicious = True
    elif payload.false_negative_status == "benign":
        attempt.is_malicious = False

    if payload.auditor_notes is not None:
        attempt.auditor_notes = payload.auditor_notes.strip()
    attempt.reviewed_by = actor.sub
    attempt.reviewed_at = utcnow()

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.attempt_reviewed",
        resource_type="login_attempt",
        resource_id=str(attempt.id),
        outcome="success",
        details={
            "username": attempt.username,
            "false_negative_status": attempt.false_negative_status,
            "is_malicious": attempt.is_malicious,
        },
    )
    await db.commit()
    await db.refresh(attempt)
    return LoginAttemptOut.model_validate(attempt)


_worker_started = monotonic()


@app.get("/api/v1/security/resources")
async def security_resources(
    _actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return aggregate runtime measurements without host names or session identifiers."""
    started = monotonic()
    sessions = await db.scalar(
        select(func.count()).select_from(BrowserSession).where(BrowserSession.expires_at > utcnow())
    )
    query_ms = round((monotonic() - started) * 1000, 2)

    # Linux container counters are optional on local and non-cgroup deployments.
    def counter(name: str) -> int | None:
        try:
            return int(FilePath("/sys/fs/cgroup", name).read_text().strip())
        except (OSError, ValueError):
            return None

    resident_bytes = None
    try:
        for line in FilePath("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                resident_bytes = int(line.split()[1]) * 1024
                break
    except (OSError, ValueError, IndexError):
        pass

    return {
        "resident_bytes": resident_bytes,
        "sampled_at": utcnow(),
        "uptime_seconds": int(monotonic() - _worker_started),
        "cpu_seconds": round(process_time(), 2),
        "memory_bytes": counter("memory.current"),
        "memory_limit_bytes": counter("memory.max"),
        "database": db.get_bind().dialect.name,
        "query_ms": query_ms,
        "unexpired_sessions": sessions,
        "cached_cameras": len(frame_store),
        "frame_bytes": sum(len(frame.data) for frame in frame_store.values()),
    }


@app.get("/api/v1/security/audit-logs", response_model=list[AuditLogOut])
async def list_security_audit_logs(
    search: str = Query(default="", max_length=128),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    _user: AuthenticatedUser = Depends(require_roles("admin", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> list[AuditLogOut]:
    """List login- and security-user-related audit log entries (excludes camera/incident logs)."""
    stmt = select(AuditLog).where(or_(AuditLog.action.like("auth.%"), AuditLog.action.like("security.%"), AuditLog.action.like("complaint.%")))
    if search.strip():
        term = search.strip().lower()
        stmt = stmt.where(or_(*(
            func.lower(column).contains(term, autoescape=True)
            for column in (AuditLog.actor_sub, AuditLog.action, AuditLog.resource_id, AuditLog.resource_type)
        )))
    rows = (await db.scalars(
        stmt.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).offset(offset).limit(limit)
    )).all()
    return [AuditLogOut.model_validate(row) for row in rows]


def _portals_for_role(role: str) -> tuple[str, ...]:
    """Return broadcast target_portal values visible to a given user role."""
    if role == "admin":
        return ("all", "security-auditor", "command-center", "ai-portal")
    if role == "analyst":
        return ("all", "ai-portal", "command-center")
    return ("all", "command-center")


@app.post(
    "/api/v1/security/messages",
    response_model=BroadcastMessageOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_broadcast_message(
    payload: BroadcastMessageCreate,
    actor: AuthenticatedUser = Depends(require_roles("admin", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> BroadcastMessageOut:
    """Float a security broadcast message to all or a specific portal and push via WebSocket."""
    msg = BroadcastMessage(
        title=payload.title.strip(),
        body=payload.body.strip(),
        severity=payload.severity,
        target_portal=payload.target_portal,
        sender_sub=actor.sub,
        sender_role=actor.role,
    )
    db.add(msg)
    await db.flush()
    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.broadcast_sent",
        resource_type="broadcast_message",
        resource_id=str(msg.id),
        outcome="success",
        details={
            "title": msg.title,
            "severity": msg.severity,
            "target_portal": msg.target_portal,
        },
    )
    await db.commit()
    await db.refresh(msg)

    out = BroadcastMessageOut(
        id=msg.id,
        title=msg.title,
        body=msg.body,
        severity=msg.severity,
        target_portal=msg.target_portal,
        sender_sub=msg.sender_sub,
        sender_role=msg.sender_role,
        created_at=msg.created_at,
        is_read=False,
    )
    await alert_manager.broadcast(
        {
            "type": "security_broadcast",
            "id": out.id,
            "title": out.title,
            "body": out.body,
            "severity": out.severity,
            "target_portal": out.target_portal,
            "sender_sub": out.sender_sub,
            "sender_role": out.sender_role,
            "created_at": out.created_at.isoformat(),
        }
    )
    return out


@app.get("/api/v1/security/messages", response_model=list[BroadcastMessageOut])
async def list_all_broadcast_messages(
    limit: int = Query(default=100, ge=1, le=500),
    _actor: AuthenticatedUser = Depends(require_roles("admin", "analyst")),
    db: AsyncSession = Depends(get_db),
) -> list[BroadcastMessageOut]:
    """List all broadcast messages sent from the Security Auditor / Analyst console."""
    rows = (
        await db.scalars(
            select(BroadcastMessage).order_by(BroadcastMessage.created_at.desc()).limit(limit)
        )
    ).all()
    return [
        BroadcastMessageOut(
            id=r.id,
            title=r.title,
            body=r.body,
            severity=r.severity,
            target_portal=r.target_portal,
            sender_sub=r.sender_sub,
            sender_role=r.sender_role,
            created_at=r.created_at,
            is_read=True,
        )
        for r in rows
    ]


@app.delete("/api/v1/security/messages/{message_id}")
async def delete_broadcast_message(
    message_id: int,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Delete a broadcast notification message (Admin / Security Auditor only)."""
    msg = await db.get(BroadcastMessage, message_id)
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")

    title = msg.title
    await db.delete(msg)
    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.broadcast_deleted",
        resource_type="broadcast_message",
        resource_id=str(message_id),
        outcome="success",
        details={"title": title},
    )
    await db.commit()
    await alert_manager.broadcast({"type": "security_broadcast_deleted", "id": message_id})
    return {"status": "deleted", "id": message_id}


@app.get("/api/v1/security/email-usage", response_model=SecurityEmailUsageOut)
async def get_security_email_usage(
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> SecurityEmailUsageOut:
    """Return today's Google Mail macro usage out of the 100/day quota across all email types."""
    del actor
    day_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    rows = (
        await db.execute(
            select(EmailDeliveryLog.category, func.count(EmailDeliveryLog.id))
            .where(EmailDeliveryLog.created_at >= day_start)
            .group_by(EmailDeliveryLog.category)
        )
    ).all()
    breakdown: dict[str, int] = {str(cat): int(cnt) for cat, cnt in rows}
    used_today = sum(breakdown.values())
    daily_limit = 100
    return SecurityEmailUsageOut(
        daily_limit=daily_limit,
        used_today=used_today,
        remaining_today=max(0, daily_limit - used_today),
        breakdown=breakdown,
    )


@app.post("/api/v1/security/emails", response_model=SecurityEmailDispatchResponse)
async def dispatch_security_email(
    payload: SecurityEmailDispatchRequest,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SecurityEmailDispatchResponse:
    """Send a Security Auditor email to all approved users or one specific user via the Google macro."""
    if not settings.OTP_WEBHOOK_URL or not settings.OTP_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email delivery webhook is not configured.",
        )

    targets: list[SecurityUser] = []
    if payload.recipient_mode == "user":
        if not payload.user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Select a target user when recipient_mode is 'user'.",
            )
        target_user = await db.get(SecurityUser, payload.user_id)
        if target_user is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found.")
        if not target_user.email:
            raise HTTPException(status_code=400, detail="Target user has no email address.")
        targets = [target_user]
    else:
        rows = (
            await db.scalars(
                select(SecurityUser)
                .where(
                    SecurityUser.is_revoked.is_(False),
                    SecurityUser.approval_status == "approved",
                )
                .order_by(SecurityUser.username.asc())
            )
        ).all()
        targets = [u for u in rows if u.email]

    if not targets:
        raise HTTPException(status_code=400, detail="No eligible recipients found.")

    sem = asyncio.Semaphore(5)

    async def _send_one(target: SecurityUser) -> tuple[SecurityUser, str | None]:
        async with sem:
            try:
                await send_auditor_custom_email(
                    target.email,
                    target.full_name,
                    payload.subject,
                    payload.message,
                    payload.severity,
                    actor.sub,
                    settings,
                )
                return target, None
            except HTTPException as exc:
                return target, f"{target.email}: {exc.detail}"

    results = await asyncio.gather(*(_send_one(t) for t in targets))
    sent_recipients: list[str] = []
    errors: list[str] = []
    for target, err in results:
        if err is None:
            db.add(
                DirectEmailThread(
                    app_code=None,
                    recipient_email=target.email.lower(),
                    recipient_name=target.full_name,
                    subject=payload.subject.strip(),
                    message=payload.message.strip(),
                    sent_by=actor.sub,
                )
            )
            sent_recipients.append(target.email)
        else:
            errors.append(err)

    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="security.email_dispatched",
        resource_type="security_email",
        resource_id=payload.user_id or "all",
        outcome="success" if not errors else "partial",
        details={
            "recipient_mode": payload.recipient_mode,
            "subject": payload.subject,
            "severity": payload.severity,
            "total_targets": len(targets),
            "sent_count": len(sent_recipients),
            "failed_count": len(errors),
        },
    )
    await db.commit()

    return SecurityEmailDispatchResponse(
        total_targets=len(targets),
        sent_count=len(sent_recipients),
        failed_count=len(errors),
        recipients=sent_recipients,
        app_codes=[],
        errors=errors,
    )


_APP_CODE_RE = re.compile(r"\bDRI-MAIL-[A-Z0-9]{6}-[A-Z0-9]{4}\b", re.IGNORECASE)
_NO_REPLY_MARKERS = (
    "do not reply to this email",
    "automated security message",
    "automated acknowledgement",
    "login otp",
    "password reset otp",
    "verification code",
    "new account verification",
)


@app.post("/api/v1/security/email-replies/webhook", response_model=DirectEmailReplyWebhookResponse)
async def receive_direct_email_reply(
    payload: DirectEmailReplyWebhookRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DirectEmailReplyWebhookResponse:
    """Receive an inbound email reply from the Google Mail macro, filter out OTP/no-reply threads, and send an auto-ack with the unique Application Code."""
    header_secret = request.headers.get("x-webhook-secret", "").strip()
    supplied_secret = (payload.secret or header_secret or "").strip()
    if not settings.OTP_WEBHOOK_SECRET or not secrets.compare_digest(
        supplied_secret, settings.OTP_WEBHOOK_SECRET
    ):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook secret.")

    combined = f"{payload.subject}\n{payload.body}".lower()
    if any(marker in combined for marker in _NO_REPLY_MARKERS):
        return DirectEmailReplyWebhookResponse(
            accepted=False,
            reason="ignored_automated_or_no_reply",
            auto_reply_sent=False,
        )

    sender_email = payload.sender_email.strip().lower()
    thread: DirectEmailThread | None = None
    code_match = _APP_CODE_RE.search(f"{payload.subject}\n{payload.body}")
    if code_match:
        thread = await db.scalar(
            select(DirectEmailThread).where(
                DirectEmailThread.app_code == code_match.group(0).upper()
            )
        )
    if thread is None:
        clean_subj = re.sub(r"^(re|fwd):\s*", "", payload.subject.strip(), flags=re.IGNORECASE)
        candidates = (
            await db.scalars(
                select(DirectEmailThread)
                .where(DirectEmailThread.recipient_email == sender_email)
                .order_by(DirectEmailThread.created_at.desc())
            )
        ).all()
        for cand in candidates:
            if cand.subject.lower() in clean_subj.lower() or clean_subj.lower() in cand.subject.lower():
                thread = cand
                break

    if thread is None:
        return DirectEmailReplyWebhookResponse(
            accepted=False,
            reason="no_matching_direct_email",
            auto_reply_sent=False,
        )

    sender_name = (payload.sender_name or thread.recipient_name or sender_email).strip()
    app_code = f"DRI-MAIL-{secrets.token_hex(3).upper()}-{secrets.token_hex(2).upper()}"
    if not thread.app_code:
        thread.app_code = app_code

    auto_reply_sent = False
    if settings.OTP_WEBHOOK_URL and settings.OTP_WEBHOOK_SECRET:
        try:
            await send_direct_email_auto_ack(
                sender_email,
                sender_name,
                app_code,
                thread.subject,
                settings,
            )
            auto_reply_sent = True
        except HTTPException as exc:
            logger.warning("Auto-ack email failed for %s: %s", sender_email, exc.detail)

    reply_row = DirectEmailReply(
        thread_id=thread.id,
        app_code=app_code,
        sender_email=sender_email,
        sender_name=sender_name,
        subject=payload.subject.strip()[:256],
        reply_body=payload.body.strip(),
        auto_reply_sent=auto_reply_sent,
    )
    db.add(reply_row)
    await write_audit_log(
        db,
        actor_sub=sender_email,
        actor_role="user",
        action="security.email_reply_received",
        resource_type="direct_email_thread",
        resource_id=thread.id,
        outcome="success",
        details={
            "app_code": app_code,
            "sender_email": sender_email,
            "auto_reply_sent": auto_reply_sent,
        },
    )
    await db.commit()

    return DirectEmailReplyWebhookResponse(
        accepted=True,
        reason="recorded_and_acknowledged",
        app_code=app_code,
        auto_reply_sent=auto_reply_sent,
    )


@app.get("/api/v1/security/email-replies", response_model=list[DirectEmailReplyOut])
async def list_direct_email_replies(
    limit: int = Query(default=100, ge=1, le=200),
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> list[DirectEmailReplyOut]:
    """List inbound replies to custom direct emails (excludes OTP/no-reply threads)."""
    del actor
    rows = (
        await db.scalars(
            select(DirectEmailReply)
            .order_by(DirectEmailReply.received_at.desc())
            .limit(limit)
        )
    ).all()
    return [DirectEmailReplyOut.model_validate(row) for row in rows]


MAX_ACTIVE_COMPLAINTS_PER_USER = 3


async def _serialize_complaint(db: AsyncSession, row: AdminComplaint) -> AdminComplaintOut:
    return (await _serialize_complaints_batch(db, [row]))[0]


async def _record_update(db, background, entry, *, notify=False, registered=False):
    db.add(entry)
    if notify:
        await db.flush()
        db.add(ComplaintMail(update_id=entry.id, registered=registered))
        background.add_task(send_pending, entry.id)


async def _serialize_complaints_batch(
    db: AsyncSession, rows: list[AdminComplaint]
) -> list[AdminComplaintOut]:
    if not rows:
        return []
    pks = [r.id for r in rows]
    updates = (
        await db.execute(
            select(AdminComplaintUpdate, ComplaintMail.state)
            .outerjoin(ComplaintMail, ComplaintMail.update_id == AdminComplaintUpdate.id)
            .where(AdminComplaintUpdate.complaint_pk.in_(pks))
            .order_by(AdminComplaintUpdate.created_at.asc(), AdminComplaintUpdate.id.asc())
        )
    ).all()
    by_pk: dict[str, list[AdminComplaintUpdateOut]] = {pk: [] for pk in pks}
    for u, state in updates:
        event = AdminComplaintUpdateOut.model_validate(u)
        event.email_status = state
        by_pk[u.complaint_pk].append(event)
    result: list[AdminComplaintOut] = []
    for r in rows:
        out = AdminComplaintOut.model_validate(r)
        out.updates = by_pk.get(r.id, [])
        result.append(out)
    return result


async def _reserve_complaint_slot(db: AsyncSession, username: str) -> str:
    # Serialize concurrent submissions for one account on PostgreSQL.
    reporter_email = await db.scalar(
        select(SecurityUser.email).where(SecurityUser.username == username).with_for_update()
    )
    if not reporter_email:
        raise HTTPException(403, "A registered account is required to submit a complaint.")
    active_count = int(
        await db.scalar(
            select(func.count())
            .select_from(AdminComplaint)
            .where(
                AdminComplaint.reporter_username == username,
                AdminComplaint.status != "resolved",
            )
        )
        or 0
    )
    if active_count >= MAX_ACTIVE_COMPLAINTS_PER_USER:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Maximum of {MAX_ACTIVE_COMPLAINTS_PER_USER} active complaints reached. "
                "Please wait until an existing complaint is resolved."
            ),
        )

    return reporter_email


@app.post("/api/v1/complaints", response_model=AdminComplaintOut, status_code=status.HTTP_201_CREATED)
async def create_admin_complaint(
    background: BackgroundTasks,
    payload: AdminComplaintCreateRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AdminComplaintOut:
    """Lodge a complaint to the Security Auditor (max 3 active/unresolved per user)."""
    reporter_email = await _reserve_complaint_slot(db, current_user.sub)

    complaint_code = f"DRI-CMP-{secrets.token_hex(3).upper()}"
    while await db.scalar(select(AdminComplaint.id).where(AdminComplaint.complaint_id == complaint_code)):
        complaint_code = f"DRI-CMP-{secrets.token_hex(3).upper()}"

    now = utcnow()
    complaint = AdminComplaint(
        complaint_id=complaint_code,
        reporter_username=current_user.sub,
        reporter_email=reporter_email,
        reporter_role=current_user.role,
        source_portal=payload.source_portal.strip().lower(),
        category=payload.category.strip(),
        severity=payload.severity,
        subject=payload.subject.strip(),
        description=payload.description.strip(),
        reference_id=payload.reference_id.strip() if payload.reference_id else None,
        status="received",
        auditor_note="Complaint received and queued for Security Auditor review.",
        created_at=now,
        updated_at=now,
    )
    db.add(complaint)
    await db.flush()
    await _record_update(db, background, AdminComplaintUpdate(
            complaint_pk=complaint.id,
            actor_sub=current_user.sub,
            actor_role=current_user.role,
            status="received",
            message="Complaint lodged and marked as Received.",
        ), notify=True, registered=True)
    await write_audit_log(
        db,
        actor_sub=current_user.sub,
        actor_role=current_user.role,
        action="complaint.created",
        resource_type="admin_complaint",
        resource_id=complaint.complaint_id,
        outcome="success",
        details={
            "complaint_id": complaint.complaint_id,
            "category": complaint.category,
            "severity": complaint.severity,
            "source_portal": complaint.source_portal,
        },
    )
    await db.commit()
    await db.refresh(complaint)
    return await _serialize_complaint(db, complaint)


@dataclass
class ComplaintQuery:
    limit: int = Query(8, ge=1, le=50)
    offset: int = Query(0, ge=0)
    search: str = Query("", max_length=256)
    status: str = Query("", pattern="^(received|under_progress|details_requested|resolved)?$")
    priority: str = Query("", pattern="^(low|medium|high|critical)?$")
    sort: str = Query("updated", pattern="^(updated|priority|oldest)$")
    selected: str = Query("", max_length=64)


async def _complaint_page(db: AsyncSession, q: ComplaintQuery, owner: str | None) -> ComplaintPageOut:
    """Scope both counts and records before filtering. Only the selected case needs history."""
    c = AdminComplaint
    scope = c.reporter_username == owner if owner is not None else true()
    counts = dict((await db.execute(select(c.status, func.count()).where(scope)
                                   .group_by(c.status))).all())
    stmt = select(c.id, c.complaint_id, c.subject, c.updated_at, c.status, c.severity).where(scope)
    if q.status:
        stmt = stmt.where(c.status == q.status)
    if q.priority:
        stmt = stmt.where(c.severity == q.priority)
    term = q.search.strip()
    if term:
        columns = [c.complaint_id, c.subject, c.reference_id, c.category, c.reporter_email, c.reporter_username]
        stmt = stmt.where(or_(*(col.icontains(term, autoescape=True) for col in columns)))
    total = sum(counts.values())
    matches = total
    if term or q.status or q.priority:
        matches = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    if q.sort == "priority":
        stmt = stmt.order_by(case({"critical": 0, "high": 1, "medium": 2}, value=c.severity, else_=3))
    stmt = stmt.order_by(c.created_at if q.sort == "oldest" else c.updated_at.desc(), c.id.desc())
    offset = min(q.offset, max(0, (matches - 1) // q.limit * q.limit))
    rows = (await db.execute(stmt.offset(offset).limit(q.limit))).all()
    detail = None
    if rows:
        selected = next((row for row in rows if row.id == q.selected), rows[0])
        record = await db.scalar(select(c).where(scope, c.id == selected.id))
        if record:
            detail = await _serialize_complaint(db, record)
    return ComplaintPageOut(
        rows=[ComplaintRowOut.model_validate(row) for row in rows], detail=detail,
        total=total, matches=matches, offset=offset, counts=counts,
        max_active=MAX_ACTIVE_COMPLAINTS_PER_USER if owner is not None else None,
    )


@app.get("/api/v1/complaints/page")
async def my_complaint_page(
    q: ComplaintQuery = Depends(),
    user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ComplaintPageOut:
    return await _complaint_page(db, q, user.sub)


@app.get("/api/v1/security/complaints/page")
async def auditor_complaint_page(
    q: ComplaintQuery = Depends(),
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> ComplaintPageOut:
    return await _complaint_page(db, q, None)


@app.get("/api/v1/complaints/mine", response_model=MyComplaintsSummaryOut)
async def list_my_complaints(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> MyComplaintsSummaryOut:
    """Compatibility endpoint for existing clients. Counts cover all pages."""
    owner = AdminComplaint.reporter_username == current_user.sub
    rows = list((await db.scalars(select(AdminComplaint).where(owner)
        .order_by(AdminComplaint.updated_at.desc(), AdminComplaint.id.desc())
        .limit(limit).offset(offset))).all())
    active_count = await db.scalar(select(func.count()).select_from(AdminComplaint)
        .where(owner, AdminComplaint.status != "resolved"))
    return MyComplaintsSummaryOut(
        active_count=active_count,
        max_active=MAX_ACTIVE_COMPLAINTS_PER_USER,
        remaining_slots=max(0, MAX_ACTIVE_COMPLAINTS_PER_USER - active_count),
        complaints=await _serialize_complaints_batch(db, rows),
    )


@app.post("/api/v1/complaints/{complaint_id}/reply", response_model=AdminComplaintOut)
async def reply_to_complaint_details(
    background: BackgroundTasks,
    complaint_id: str,
    payload: AdminComplaintReplyRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> AdminComplaintOut:
    """Allow the complainant to provide requested details on an active complaint."""
    complaint = await db.scalar(
        select(AdminComplaint).with_for_update().where(
            or_(AdminComplaint.complaint_id == complaint_id, AdminComplaint.id == complaint_id)
        )
    )
    if complaint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found.")
    if complaint.reporter_username != current_user.sub:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this complaint.")
    if complaint.status == "resolved":
        raise HTTPException(status_code=400, detail="Resolved complaints cannot be updated.")

    next_status = "under_progress" if complaint.status == "details_requested" else complaint.status
    changed = complaint.status != next_status
    if changed:
        complaint.auditor_note = "Additional information received. Review resumed."
    complaint.status = next_status
    complaint.updated_at = utcnow()
    await _record_update(db, background, AdminComplaintUpdate(
            complaint_pk=complaint.id,
            actor_sub=current_user.sub,
            actor_role=current_user.role,
            status=next_status,
            message=payload.message.strip(),
        ), notify=changed)
    await write_audit_log(
        db,
        actor_sub=current_user.sub,
        actor_role=current_user.role,
        action="complaint.complainant_replied",
        resource_type="admin_complaint",
        resource_id=complaint.complaint_id,
        outcome="success",
        details={"complaint_id": complaint.complaint_id, "status": next_status},
    )
    await db.commit()
    await db.refresh(complaint)
    return await _serialize_complaint(db, complaint)


@app.get("/api/v1/security/complaints", response_model=list[AdminComplaintOut])
async def list_all_security_complaints(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    status_filter: str | None = Query(default=None, alias="status"),
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> list[AdminComplaintOut]:
    """List a page of complaints for the Security Auditor Complaints tab."""
    del actor
    stmt = select(AdminComplaint).order_by(
        AdminComplaint.updated_at.desc(), AdminComplaint.id.desc()
    )
    if status_filter and status_filter != "all":
        stmt = stmt.where(AdminComplaint.status == status_filter)
    rows = list((await db.scalars(stmt.limit(limit).offset(offset))).all())
    return await _serialize_complaints_batch(db, rows)


@app.patch("/api/v1/security/complaints/{complaint_id}/status", response_model=AdminComplaintOut)
async def update_security_complaint_status(
    background: BackgroundTasks,
    complaint_id: str,
    payload: AdminComplaintStatusUpdateRequest,
    actor: AuthenticatedUser = Depends(require_security_auditor_access),
    db: AsyncSession = Depends(get_db),
) -> AdminComplaintOut:
    """Update a complaint's status (Received, Under Progress, Details Requested, Resolved) with an optional note."""
    complaint = await db.scalar(
        select(AdminComplaint).with_for_update().where(
            or_(AdminComplaint.complaint_id == complaint_id, AdminComplaint.id == complaint_id)
        )
    )
    if complaint is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Complaint not found.")

    clean_msg = payload.message.strip() if payload.message else ""
    changed = complaint.status != payload.status
    if payload.expected_updated_at and _as_utc(payload.expected_updated_at) != _as_utc(complaint.updated_at):
        raise HTTPException(409, "This complaint changed. Refresh and review the latest update.")
    if not changed and not clean_msg:
        raise HTTPException(400, "Choose a different status or add a message.")
    if payload.status == "resolved" and not clean_msg:
        raise HTTPException(400, "Describe the resolution for the person who filed the complaint.")
    if payload.status == "details_requested" and not clean_msg:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please provide a message specifying what details are needed from the complainant.",
        )

    if changed and complaint.status == "resolved":
        await _reserve_complaint_slot(db, complaint.reporter_username)

    default_notes = {
        "received": "Marked as Received by Security Auditor.",
        "under_progress": "Security Auditor is actively investigating this issue.",
        "details_requested": clean_msg,
        "resolved": "Marked as Resolved by Security Auditor.",
    }
    note_text = clean_msg or default_notes[payload.status]

    complaint.status = payload.status
    complaint.auditor_note = note_text
    complaint.updated_by = actor.sub
    complaint.updated_at = utcnow()
    if changed and payload.status == "resolved":
        complaint.resolved_at = utcnow()
    elif payload.status != "resolved":
        complaint.resolved_at = None

    await _record_update(db, background, AdminComplaintUpdate(
            complaint_pk=complaint.id,
            actor_sub=actor.sub,
            actor_role=actor.role,
            status=payload.status,
            message=note_text,
        ), notify=changed)
    await write_audit_log(
        db,
        actor_sub=actor.sub,
        actor_role=actor.role,
        action="complaint.status_updated",
        resource_type="admin_complaint",
        resource_id=complaint.complaint_id,
        outcome="success",
        details={
            "complaint_id": complaint.complaint_id,
            "status": payload.status,
            "status_changed": changed,
        },
    )
    await db.commit()
    await db.refresh(complaint)
    return await _serialize_complaint(db, complaint)


@app.get("/api/v1/messages", response_model=BroadcastFeedOut)
async def get_my_broadcast_feed(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> BroadcastFeedOut:
    """Return broadcast messages targeted at the caller's portal with unread count."""
    visible_portals = _portals_for_role(current_user.role)
    read = select(BroadcastReadReceipt.id).where(
        BroadcastReadReceipt.username == current_user.sub,
        BroadcastReadReceipt.message_id == BroadcastMessage.id,
    ).exists()
    rows = (await db.execute(
        select(BroadcastMessage, read)
        .where(BroadcastMessage.target_portal.in_(visible_portals))
        .order_by(BroadcastMessage.created_at.desc())
        .limit(limit)
    )).all()

    items = [
        BroadcastMessageOut(
            id=r.id,
            title=r.title,
            body=r.body,
            severity=r.severity,
            target_portal=r.target_portal,
            sender_sub=r.sender_sub,
            sender_role=r.sender_role,
            created_at=r.created_at,
            is_read=is_read,
        )
        for r, is_read in rows
    ]
    unread_count = sum(1 for item in items if not item.is_read)
    return BroadcastFeedOut(unread_count=unread_count, messages=items)


@app.post("/api/v1/messages/{message_id}/read")
async def mark_broadcast_read(
    message_id: int,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Mark a broadcast message as read for the authenticated user."""
    msg = await db.get(BroadcastMessage, message_id)
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")

    existing = await db.scalar(
        select(BroadcastReadReceipt).where(
            BroadcastReadReceipt.message_id == message_id,
            BroadcastReadReceipt.username == current_user.sub,
        )
    )
    if existing is None:
        db.add(BroadcastReadReceipt(message_id=message_id, username=current_user.sub))
        await db.commit()
    return {"status": "ok", "message_id": message_id}


@app.post("/api/v1/messages/read-all")
async def mark_all_broadcasts_read(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Mark all visible broadcast messages as read for the authenticated user."""
    visible_portals = _portals_for_role(current_user.role)
    msg_ids = (
        await db.scalars(
            select(BroadcastMessage.id).where(
                BroadcastMessage.target_portal.in_(visible_portals)
            )
        )
    ).all()
    if not msg_ids:
        return {"status": "ok", "marked": 0}

    existing_ids = set(
        (
            await db.scalars(
                select(BroadcastReadReceipt.message_id).where(
                    BroadcastReadReceipt.username == current_user.sub,
                    BroadcastReadReceipt.message_id.in_(msg_ids),
                )
            )
        ).all()
    )
    added = 0
    for mid in msg_ids:
        if mid not in existing_ids:
            db.add(BroadcastReadReceipt(message_id=mid, username=current_user.sub))
            added += 1
    if added > 0:
        await db.commit()
    return {"status": "ok", "marked": added}


_VERCEL_ORIGIN_RE = re.compile(r"^https://[a-z0-9.-]+\.vercel\.app$", re.IGNORECASE)


def is_origin_allowed(origin: str | None, allowed_origins: list[str]) -> bool:
    """Return True when a request Origin is permitted by CORS_ORIGINS or Vercel preview/prod domains."""
    if not origin:
        return True
    if "*" in allowed_origins:
        return True
    normalized = origin.strip().rstrip("/").lower()
    if _VERCEL_ORIGIN_RE.match(normalized):
        return True
    return normalized in {allowed.strip().rstrip("/").lower() for allowed in allowed_origins}


@app.websocket("/ws/alerts")
async def ws_alerts(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """Only stream alerts while the caller remains authenticated."""
    origin = websocket.headers.get("origin")
    allowed = settings.cors_origins_list
    if not is_origin_allowed(origin, allowed):
        logger.warning(
            "WebSocket /ws/alerts rejected: origin=%r is not in CORS_ORIGINS=%s",
            origin,
            allowed,
        )
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    # Browsers cannot set an Authorization header for a WebSocket. Only
    # acknowledge the public protocol name, never echo the credential.
    protocols = websocket.scope.get("subprotocols", [])
    protocol = "drishti" if "drishti" in protocols else None
    ws_token = next((p[7:] for p in protocols if p.startswith("bearer.")), token)
    if not ws_token:
        auth_header = websocket.headers.get("authorization")
        if auth_header and auth_header.lower().startswith("bearer "):
            ws_token = auth_header[7:].strip()

    if not ws_token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    try:
        async with get_session_factory()() as db:
            auth_user = await validate_access(ws_token, settings, db)
        await alert_manager.connect(websocket, protocol, subject=auth_user.sub)
        while True:
            # Revalidate on heartbeats and idle connections, including after logout.
            try:
                raw_msg = await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                raw_msg = ""
            async with get_session_factory()() as db:
                await validate_access(ws_token, settings, db)
            trimmed = raw_msg.strip()
            if trimmed == "ping" or '"ping"' in trimmed:
                await websocket.send_json(
                    {"type": "pong", "server_time": datetime.now(timezone.utc).isoformat()}
                )
    except InvalidTokenError:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
    except WebSocketDisconnect:
        pass
    finally:
        alert_manager.disconnect(websocket)
