"""Pytest suite for DRISHTI Backend & Security API."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
from typing import Any

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = ROOT_DIR / "tests" / "test_drishti.sqlite3"
TEST_JWT_SECRET = "test-only-jwt-secret-key-at-least-32-chars"

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH}"
os.environ["JWT_SECRET_KEY"] = TEST_JWT_SECRET
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["JWT_ISSUER"] = "drishti-auth"
os.environ["JWT_AUDIENCE"] = "drishti-api"
os.environ["AI_SERVICE_URL"] = "http://mock-ai.local"
os.environ["AI_TIMEOUT_SECONDS"] = "0.25"

from app.config import get_settings  # noqa: E402
from app.db import AuditLog, Base, close_db, get_engine, get_session_factory  # noqa: E402
from app.main import app  # noqa: E402
from tests.mock_ai_service import app as mock_ai_app  # noqa: E402


def mint_token(role: str, sub: str = "test-user") -> str:
    """Mint a signed JWT for test requests."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": sub,
        "role": role,
        "iss": "drishti-auth",
        "aud": "drishti-api",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
    }
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


def sample_cv_event(event_id: str = "evt-001") -> dict[str, Any]:
    """Build a valid behavioral CVEventIn payload."""
    return {
        "event_id": event_id,
        "camera_id": "cam-gate-01",
        "event_type": "perimeter_loitering",
        "timestamp": "2026-12-24T01:00:00Z",
        "zone_id": "zone-north-gate",
        "duration_sec": 42.5,
        "confidence": 0.91,
        "evidence_uri": "s3://drishti-evidence/cam-gate-01/evt-001.mp4",
        "evidence_sha256": "a" * 64,
        "metadata": {"track_count": 1, "posture": "standing"},
    }


@pytest.fixture(autouse=True)
def reset_db():
    """Reset SQLite test database before each test."""
    import asyncio

    get_settings.cache_clear()

    async def _dispose():
        await close_db()

    asyncio.run(_dispose())
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()

    async def _setup():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_setup())
    yield
    asyncio.run(_dispose())
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


def test_health_and_security_headers() -> None:
    """GET /health returns 200 and mandatory security headers are attached."""
    with TestClient(app) as client:
        resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["Cache-Control"] == "no-store"


def test_401_without_token() -> None:
    """Protected endpoints return 401 Unauthorized when no Bearer token is provided."""
    with TestClient(app) as client:
        r_ingest = client.post("/api/v1/events/ingest", json=sample_cv_event())
        r_incidents = client.get("/api/v1/incidents")
        r_ai = client.post(
            "/api/v1/ai/analyze",
            json={"incident_id": "inc-1", "event_ids": ["evt-001"]},
        )
        r_quarantine = client.post(
            "/api/v1/security/cameras/quarantine",
            json={"camera_id": "cam-01", "reason": "tampering"},
        )

    assert r_ingest.status_code == 401
    assert r_incidents.status_code == 401
    assert r_ai.status_code == 401
    assert r_quarantine.status_code == 401


def test_403_for_wrong_rbac_role() -> None:
    """Endpoints enforce exact RBAC roles and return 403 Forbidden otherwise."""
    viewer_headers = {"Authorization": f"Bearer {mint_token('viewer', 'viewer-1')}"}
    analyst_headers = {"Authorization": f"Bearer {mint_token('analyst', 'analyst-1')}"}
    operator_headers = {"Authorization": f"Bearer {mint_token('operator', 'operator-1')}"}

    with TestClient(app) as client:
        # viewer cannot ingest, analyze, or quarantine
        assert (
            client.post(
                "/api/v1/events/ingest",
                json=sample_cv_event(),
                headers=viewer_headers,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/ai/analyze",
                json={"incident_id": "inc-1", "event_ids": ["evt-001"]},
                headers=viewer_headers,
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/security/cameras/quarantine",
                json={"camera_id": "cam-01", "reason": "tampering"},
                headers=viewer_headers,
            ).status_code
            == 403
        )
        # operator cannot ingest (only system/admin)
        assert (
            client.post(
                "/api/v1/events/ingest",
                json=sample_cv_event(),
                headers=operator_headers,
            ).status_code
            == 403
        )
        # analyst cannot quarantine (only admin/operator)
        assert (
            client.post(
                "/api/v1/security/cameras/quarantine",
                json={"camera_id": "cam-01", "reason": "tampering"},
                headers=analyst_headers,
            ).status_code
            == 403
        )
        # viewer CAN list incidents
        assert client.get("/api/v1/incidents", headers=viewer_headers).status_code == 200


def test_idempotent_event_ingest_and_audit_row() -> None:
    """POST /api/v1/events/ingest is idempotent by event_id and writes audit_logs."""
    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'cv-edge-01')}"}
    payload = sample_cv_event("evt-idempotent-1")

    with TestClient(app) as client:
        first = client.post("/api/v1/events/ingest", json=payload, headers=sys_headers)
        second = client.post("/api/v1/events/ingest", json=payload, headers=sys_headers)

    assert first.status_code == 201
    assert first.json()["status"] == "created"
    assert second.json()["status"] == "duplicate"
    assert first.json()["incident_id"] == second.json()["incident_id"]

    import asyncio

    async def _fetch_audits():
        async with get_session_factory()() as session:
            rows = (
                await session.scalars(select(AuditLog).order_by(AuditLog.id.asc()))
            ).all()
            return [(r.action, r.outcome, r.actor_role) for r in rows]

    audits = asyncio.run(_fetch_audits())
    assert ("event_ingest_created", "success", "system") in audits
    assert ("event_ingest_duplicate", "duplicate", "system") in audits


def test_privacy_rejects_biometric_fields() -> None:
    """Behavioral-only privacy guard rejects biometric/Aadhaar/raw-frame fields."""
    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'cv-edge-01')}"}
    bad_payload = sample_cv_event("evt-privacy-1")
    bad_payload["metadata"] = {"aadhaar_number": "1234-5678-9012"}

    with TestClient(app) as client:
        resp = client.post("/api/v1/events/ingest", json=bad_payload, headers=sys_headers)
    assert resp.status_code == 422


def test_ai_analyze_happy_path_and_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    """POST /api/v1/ai/analyze validates happy path and falls back on bad schema/timeout."""
    analyst_headers = {"Authorization": f"Bearer {mint_token('analyst', 'analyst-1')}"}
    req_body = {
        "incident_id": "inc-ai-001",
        "event_ids": ["evt-001"],
        "osint_context": [
            {
                "source_id": "osint-1",
                "source_name": "Local Advisory Feed",
                "retrieved_at": "2026-12-24T00:45:00Z",
                "reliability": 0.85,
                "summary": "No active regional disruptions reported.",
            }
        ],
        "camera_context": {"camera_id": "cam-gate-01", "zone_id": "zone-north-gate"},
        "requested_output": ["summary", "threat_score", "reason_codes"],
    }

    # 1. Happy path using mock_ai_app via ASGITransport
    original_async_client = httpx.AsyncClient

    def _make_client_ok(*args, **kwargs):
        kwargs["transport"] = httpx.ASGITransport(app=mock_ai_app)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _make_client_ok)
    with TestClient(app) as client:
        ok_resp = client.post("/api/v1/ai/analyze", json=req_body, headers=analyst_headers)
    assert ok_resp.status_code == 200
    ok_data = ok_resp.json()
    assert ok_data["incident_id"] == "inc-ai-001"
    assert ok_data["model_name"] == "mock-behavioral-llm"
    assert ok_data["threat_score"] == 55.0
    assert ok_data["human_review_required"] is False

    # 2. Malformed AI schema -> fallback with human_review_required=True
    def _make_client_malformed(*args, **kwargs):
        transport = httpx.MockTransport(
            lambda request: httpx.Response(200, json={"bad": "schema", "threat_score": "invalid"})
        )
        kwargs["transport"] = transport
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _make_client_malformed)
    with TestClient(app) as client:
        bad_resp = client.post("/api/v1/ai/analyze", json=req_body, headers=analyst_headers)
    assert bad_resp.status_code == 200
    bad_data = bad_resp.json()
    assert bad_data["human_review_required"] is True
    assert "AI_INVALID_SCHEMA" in bad_data["reason_codes"]

    # 3. Timeout -> fallback with human_review_required=True
    def _make_client_timeout(*args, **kwargs):
        def _raise_timeout(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("simulated timeout", request=request)

        kwargs["transport"] = httpx.MockTransport(_raise_timeout)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _make_client_timeout)
    with TestClient(app) as client:
        timeout_resp = client.post("/api/v1/ai/analyze", json=req_body, headers=analyst_headers)
    assert timeout_resp.status_code == 200
    timeout_data = timeout_resp.json()
    assert timeout_data["human_review_required"] is True
    assert "AI_SERVICE_TIMEOUT" in timeout_data["reason_codes"]


def test_quarantine_and_ws_alerts() -> None:
    """POST /api/v1/security/cameras/quarantine audits and broadcasts over /ws/alerts."""
    operator_headers = {"Authorization": f"Bearer {mint_token('operator', 'op-1')}"}

    with TestClient(app) as client:
        with client.websocket_connect("/ws/alerts", headers=operator_headers) as ws:
            resp = client.post(
                "/api/v1/security/cameras/quarantine",
                json={"camera_id": "cam-gate-01", "reason": "Suspected feed tampering"},
                headers=operator_headers,
            )
            assert resp.status_code == 200
            assert resp.json()["status"] == "quarantined"
            ws_msg = ws.receive_json()
            assert ws_msg["type"] == "camera_quarantined"
            assert ws_msg["camera_id"] == "cam-gate-01"
