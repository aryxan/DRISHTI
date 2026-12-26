"""FastAPI entrypoint for DRISHTI (Team NetraVyuh) Backend & Security service."""

from contextlib import asynccontextmanager
import base64
from dataclasses import dataclass
from datetime import datetime
import hashlib
import logging
from typing import Any

from fastapi import Body, Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import httpx
from jwt import InvalidTokenError
from pydantic import ValidationError
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import (
    CameraQuarantine,
    EvidenceBlob,
    Incident,
    close_db,
    get_db,
    get_engine,
    init_db,
    utcnow,
    write_audit_log,
)
from app.schemas import (
    AIAnalyzeRequest,
    AIAnalyzeResponse,
    CVEventIn,
    CVEventIngestResponse,
    CameraQuarantineRequest,
    CameraQuarantineResponse,
    EventAcknowledgeRequest,
    EventAcknowledgeResponse,
    EvidenceUploadResponse,
    IncidentOut,
    IncidentStatusUpdateRequest,
    IncidentStatusUpdateResponse,
)
from app.security import (
    AuthenticatedUser,
    SecurityHeadersMiddleware,
    decode_jwt_token,
    require_roles,
)

logger = logging.getLogger("drishti.backend")


class AlertConnectionManager:
    """In-memory WebSocket hub for broadcasting live alerts and quarantine notices."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast(self, message: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(message)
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
    try:
        yield
    finally:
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
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    expose_headers=[
        "X-Camera-Id",
        "X-Evidence-Sha256",
        "X-Frame-Timestamp",
        "X-Frame-Fps",
    ],
)
app.add_middleware(SecurityHeadersMiddleware)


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
    stmt = select(Incident).order_by(Incident.created_at.desc()).limit(limit).offset(offset)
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


@app.get("/api/v1/events/{event_id}/evidence")
async def get_event_evidence(
    event_id: str,
    token: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(_optional_bearer),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Serve stored forensic image/video evidence bytes for authorized callers."""
    raw_token = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else token
    if not raw_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user = decode_jwt_token(raw_token, settings)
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
    if blob is None:
        raise HTTPException(status_code=404, detail="No uploaded evidence media for this event.")

    return Response(
        content=blob.data,
        media_type=blob.content_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "X-Evidence-Sha256": blob.sha256,
            "Content-Disposition": "inline",
        },
    )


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
        user = decode_jwt_token(raw_token, settings)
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


def is_origin_allowed(origin: str | None, allowed_origins: list[str]) -> bool:
    """Return True when a request Origin is permitted by CORS_ORIGINS."""
    if not origin:
        return True
    if "*" in allowed_origins:
        return True
    normalized = origin.strip().rstrip("/").lower()
    return normalized in {allowed.strip().rstrip("/").lower() for allowed in allowed_origins}


@app.websocket("/ws/alerts")
async def ws_alerts(
    websocket: WebSocket,
    token: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> None:
    """Live alert hub WebSocket endpoint with browser origin and optional JWT validation."""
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

    ws_token = token
    if not ws_token:
        auth_header = websocket.headers.get("authorization")
        if auth_header and auth_header.lower().startswith("bearer "):
            ws_token = auth_header[7:].strip()

    if ws_token:
        try:
            decode_jwt_token(ws_token, settings)
        except InvalidTokenError as exc:
            logger.warning(
                "WebSocket /ws/alerts rejected: invalid or expired JWT (%s)",
                type(exc).__name__,
            )
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

    await alert_manager.connect(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        alert_manager.disconnect(websocket)
