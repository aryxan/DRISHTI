"""Tests for OpenAPI contract parity, full RBAC matrix, AI audit fallback, and dual-DB setup."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import AuditLog, Base, get_engine, get_session_factory, normalize_database_url
from app.main import app
from tests.test_api import mint_token, sample_cv_event

ROOT_DIR = Path(__file__).resolve().parent.parent


def test_openapi_contract_snapshot_matches_app() -> None:
    """contracts/openapi.json exists, matches app.openapi(), and locks 201 on ingest."""
    contract_path = ROOT_DIR / "contracts" / "openapi.json"
    assert contract_path.exists(), "contracts/openapi.json is missing"

    snapshot = json.loads(contract_path.read_text(encoding="utf-8"))
    live = app.openapi()
    assert snapshot["paths"].keys() == live["paths"].keys()
    assert "201" in snapshot["paths"]["/api/v1/events/ingest"]["post"]["responses"]
    assert snapshot["components"]["schemas"].keys() == live["components"]["schemas"].keys()


@pytest.mark.parametrize(
    ("role", "expected_ingest", "expected_ai", "expected_incidents", "expected_quarantine"),
    [
        ("admin", 201, 200, 200, 200),
        ("system", 201, 200, 403, 403),
        ("operator", 403, 200, 200, 200),
        ("analyst", 403, 200, 200, 403),
        ("viewer", 403, 403, 200, 403),
    ],
)
def test_rbac_matrix_all_five_roles(
    monkeypatch: pytest.MonkeyPatch,
    role: str,
    expected_ingest: int,
    expected_ai: int,
    expected_incidents: int,
    expected_quarantine: int,
) -> None:
    """Verify exact RBAC matrix across all 5 roles and all protected endpoints."""
    original_async_client = httpx.AsyncClient

    def _mock_ai_ok(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "incident_id": "inc-rbac",
                    "model_name": "mock",
                    "system_prompt_version": "v1.0",
                    "summary": "ok",
                    "explanation": "ok",
                    "recommended_review": "none",
                    "threat_score": 20.0,
                    "confidence": 0.9,
                    "reason_codes": [],
                    "human_review_required": False,
                },
            )
        )
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _mock_ai_ok)
    headers = {"Authorization": f"Bearer {mint_token(role, f'user-{role}')}"}

    with TestClient(app) as client:
        r_ingest = client.post(
            "/api/v1/events/ingest",
            json=sample_cv_event(f"evt-rbac-{role}"),
            headers=headers,
        )
        r_ai = client.post(
            "/api/v1/ai/analyze",
            json={"incident_id": "inc-rbac", "event_ids": ["evt-1"]},
            headers=headers,
        )
        r_incidents = client.get("/api/v1/incidents", headers=headers)
        r_quarantine = client.post(
            "/api/v1/security/cameras/quarantine",
            json={"camera_id": "cam-01", "reason": "rbac test"},
            headers=headers,
        )

    assert r_ingest.status_code == expected_ingest
    assert r_ai.status_code == expected_ai
    assert r_incidents.status_code == expected_incidents
    assert r_quarantine.status_code == expected_quarantine


def test_ai_fallback_persists_audit_log(monkeypatch: pytest.MonkeyPatch) -> None:
    """AI service failure writes an audit_logs row with outcome='fallback'."""
    original_async_client = httpx.AsyncClient

    def _mock_ai_500(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(
            lambda req: httpx.Response(503, text="service unavailable")
        )
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _mock_ai_500)
    headers = {"Authorization": f"Bearer {mint_token('analyst', 'analyst-audit')}"}

    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/ai/analyze",
            json={"incident_id": "inc-audit-1", "event_ids": ["evt-1"]},
            headers=headers,
        )

    assert resp.status_code == 200
    assert resp.json()["human_review_required"] is True

    async def _fetch():
        async with get_session_factory()() as session:
            return (
                await session.scalars(
                    select(AuditLog).where(AuditLog.resource_id == "inc-audit-1")
                )
            ).all()

    rows = asyncio.run(_fetch())
    assert len(rows) == 1
    assert rows[0].action == "ai_analyze"
    assert rows[0].outcome == "fallback"
    assert rows[0].details_json["human_review_required"] is True


def test_sqlite_dialect_detection() -> None:
    """Verify active SQLite dialect in local fallback mode."""
    engine = get_engine()
    assert engine.dialect.name == "sqlite"


@pytest.mark.skipif(
    not os.environ.get("TEST_POSTGRES_URL"),
    reason="TEST_POSTGRES_URL not configured; skipping live PostgreSQL parity test.",
)
def test_postgres_schema_parity() -> None:
    """Verify schema initialization on PostgreSQL/asyncpg when TEST_POSTGRES_URL is set."""
    pg_url = os.environ["TEST_POSTGRES_URL"]

    async def _check_pg():
        engine = create_async_engine(pg_url, pool_pre_ping=True)
        assert engine.dialect.name == "postgresql"
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await engine.dispose()

    asyncio.run(_check_pg())


def test_cors_and_ws_origin_safety() -> None:
    """Allowed Origin receives CORS headers; disallowed WS Origin is rejected."""
    with TestClient(app) as client:
        resp = client.get("/health", headers={"Origin": "http://localhost:5173"})
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

        with pytest.raises(Exception):
            with client.websocket_connect(
                "/ws/alerts", headers={"Origin": "http://evil.example"}
            ):
                pass


def test_root_route_returns_200_metadata() -> None:
    """GET / returns 200 OK service metadata for Render health probes."""
    with TestClient(app) as client:
        resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json() == {
        "service": "drishti-backend",
        "status": "ok",
        "docs": "/docs",
        "health": "/health",
    }


def test_normalize_database_url_for_neon_asyncpg() -> None:
    """Raw Neon URIs strip sslmode/channel_binding and enforce ssl=require."""
    raw = (
        "postgresql://user:pass@ep-cool-sky.ap-southeast-1.aws.neon.tech/drishti"
        "?sslmode=require&channel_binding=require"
    )
    normalized = normalize_database_url(raw)
    assert normalized == (
        "postgresql+asyncpg://user:pass@ep-cool-sky.ap-southeast-1.aws.neon.tech/drishti"
        "?ssl=require"
    )
    assert normalize_database_url("sqlite+aiosqlite:///./drishti_local.db") == (
        "sqlite+aiosqlite:///./drishti_local.db"
    )
