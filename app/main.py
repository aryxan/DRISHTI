"""FastAPI entrypoint for DRISHTI (Team NetraVyuh) Backend & Security service."""

from contextlib import asynccontextmanager
import logging
from typing import Any

from fastapi import Depends, FastAPI, Query, WebSocket, WebSocketDisconnect, status
from fastapi.middleware.cors import CORSMiddleware
import httpx
from jwt import InvalidTokenError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import (
    CameraQuarantine,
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
    IncidentOut,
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


def stub_network_quarantine_hook(camera_id: str, reason: str) -> str:
    """Stubbed network isolation hook for local development (no VLAN/mTLS yet)."""
    logger.warning(
        "STUB network quarantine hook invoked for camera_id=%s reason=%s",
        camera_id,
        reason,
    )
    return "stub_enforced"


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
            "incident_id": incident.id,
            "event_id": incident.event_id,
            "camera_id": incident.camera_id,
            "event_type": incident.event_type,
            "zone_id": incident.zone_id,
            "confidence": incident.confidence,
            "evidence_sha256": incident.evidence_sha256,
            "human_review_required": incident.human_review_required,
            "timestamp": incident.timestamp.isoformat(),
        }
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
    """Forward locked analysis request to AI_SERVICE_URL/analyze and validate response."""
    target_url = f"{settings.AI_SERVICE_URL.rstrip('/')}/analyze"
    ai_result: AIAnalyzeResponse
    outcome = "success"
    reason = "ok"

    try:
        async with httpx.AsyncClient(timeout=settings.AI_TIMEOUT_SECONDS) as client:
            resp = await client.post(target_url, json=payload.model_dump(mode="json"))
            resp.raise_for_status()
            raw_json = resp.json()
        ai_result = AIAnalyzeResponse.model_validate(raw_json)
        if ai_result.threat_score >= settings.HIGH_RISK_THREAT_THRESHOLD:
            ai_result.human_review_required = True
        if ai_result.confidence < settings.LOW_CONFIDENCE_THRESHOLD:
            ai_result.human_review_required = True
    except httpx.TimeoutException:
        outcome = "fallback"
        reason = "AI_SERVICE_TIMEOUT"
        ai_result = _build_ai_fallback(
            incident_id=payload.incident_id,
            prompt_version=settings.AI_SYSTEM_PROMPT_VERSION,
            reason_code=reason,
            summary="AI analysis timed out; fallback active.",
            explanation="The AI service did not respond within the configured timeout.",
        )
    except (httpx.HTTPError, ValueError, ValidationError) as exc:
        outcome = "fallback"
        reason = "AI_INVALID_SCHEMA" if isinstance(exc, ValidationError) else "AI_SERVICE_ERROR"
        ai_result = _build_ai_fallback(
            incident_id=payload.incident_id,
            prompt_version=settings.AI_SYSTEM_PROMPT_VERSION,
            reason_code=reason,
            summary="AI analysis unavailable or returned invalid schema; fallback active.",
            explanation=f"AI response validation/request failed ({type(exc).__name__}).",
        )

    incident = await db.scalar(select(Incident).where(Incident.id == payload.incident_id))
    if incident is not None:
        incident.threat_score = ai_result.threat_score
        incident.human_review_required = (
            incident.human_review_required or ai_result.human_review_required
        )
        incident.ai_analysis_json = ai_result.model_dump(mode="json")

    await write_audit_log(
        db,
        actor_sub=user.sub,
        actor_role=user.role,
        action="ai_analyze",
        resource_type="incident",
        resource_id=payload.incident_id,
        outcome=outcome,
        details={
            "reason": reason,
            "threat_score": ai_result.threat_score,
            "confidence": ai_result.confidence,
            "human_review_required": ai_result.human_review_required,
        },
    )
    await db.commit()
    return ai_result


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
            created_at=row.created_at,
        )
        for row in rows
    ]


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
