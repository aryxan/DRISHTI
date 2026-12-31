"""Tests for _run_ai_enrichment auth headers, ngrok bypass, and diagnostics."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./tests/test_drishti.sqlite3")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-for-drishti-ci-only-32chars")

import httpx  # noqa: E402
import pytest  # noqa: E402

from tests.test_api import TEST_JWT_SECRET  # noqa: E402
from app.config import Settings  # noqa: E402
from app.db import get_session_factory, init_db  # noqa: E402
from app.main import _run_ai_enrichment  # noqa: E402

_ = TEST_JWT_SECRET


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_run_ai_enrichment_skips_when_url_unset(caplog: pytest.LogCaptureFixture) -> None:
    await init_db()
    settings = Settings(
        DATABASE_URL="sqlite+aiosqlite:///./tests/test_drishti.sqlite3",
        JWT_SECRET_KEY="test-secret-key-for-drishti-ci-only-32chars",
        AI_SERVICE_URL="   ",
        AI_SERVICE_TOKEN="secret-should-not-log",
    )
    async with get_session_factory()() as db:
        with caplog.at_level(logging.WARNING, logger="drishti.backend"):
            res = await _run_ai_enrichment(
                db=db,
                settings=settings,
                actor_sub="cv-mate",
                actor_role="system",
                incident=None,
                incident_id="inc-empty-url",
                event_ids=["evt-empty-url"],
                osint_context=[],
                camera_context={},
                requested_output=[],
            )
    assert res.reason_codes == ["AI_SERVICE_UNCONFIGURED"]
    assert "AI_SERVICE_URL is not configured; skipping AI enrichment" in caplog.text
    assert "secret-should-not-log" not in caplog.text


@pytest.mark.anyio
async def test_run_ai_enrichment_sends_ngrok_and_bearer_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await init_db()
    captured_headers: dict[str, str] = {}
    captured_url: list[str] = []
    original_async_client = httpx.AsyncClient

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        captured_url.append(str(request.url))
        captured_headers.update(dict(request.headers))
        return httpx.Response(
            200,
            json={
                "incident_id": "inc-hdr-001",
                "model_name": "qwen3:4b",
                "system_prompt_version": "v1.1",
                "summary": "Verified",
                "explanation": "Verified",
                "recommended_review": "Monitor",
                "threat_score": 30.0,
                "confidence": 0.9,
                "reason_codes": ["OK"],
                "human_review_required": False,
            },
        )

    def _patched_client(*args: Any, **kwargs: Any):
        kwargs["transport"] = httpx.MockTransport(_mock_transport)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _patched_client)

    settings = Settings(
        DATABASE_URL="sqlite+aiosqlite:///./tests/test_drishti.sqlite3",
        JWT_SECRET_KEY="test-secret-key-for-drishti-ci-only-32chars",
        AI_SERVICE_URL="https://demo.ngrok-free.app///",
        AI_SERVICE_TOKEN="  tok-ai-secret-123  ",
        AI_TIMEOUT_SECONDS=35.0,
    )
    async with get_session_factory()() as db:
        res = await _run_ai_enrichment(
            db=db,
            settings=settings,
            actor_sub="analyst-01",
            actor_role="analyst",
            incident=None,
            incident_id="inc-hdr-001",
            event_ids=["evt-hdr-001"],
            osint_context=[],
            camera_context={},
            requested_output=[],
        )

    assert captured_url == ["https://demo.ngrok-free.app/analyze"]
    assert captured_headers.get("ngrok-skip-browser-warning") == "true"
    assert captured_headers.get("authorization") == "Bearer tok-ai-secret-123"
    assert res.threat_score == 30.0


@pytest.mark.anyio
async def test_run_ai_enrichment_logs_non_2xx_without_token(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await init_db()
    original_async_client = httpx.AsyncClient
    secret_token = "super-secret-ai-token-xyz"

    def _mock_transport(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="Upstream ngrok tunnel offline")

    def _patched_client(*args: Any, **kwargs: Any):
        kwargs["transport"] = httpx.MockTransport(_mock_transport)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _patched_client)

    settings = Settings(
        DATABASE_URL="sqlite+aiosqlite:///./tests/test_drishti.sqlite3",
        JWT_SECRET_KEY="test-secret-key-for-drishti-ci-only-32chars",
        AI_SERVICE_URL="https://demo.ngrok-free.app",
        AI_SERVICE_TOKEN=secret_token,
    )
    async with get_session_factory()() as db:
        with caplog.at_level(logging.ERROR, logger="drishti.backend"):
            res = await _run_ai_enrichment(
                db=db,
                settings=settings,
                actor_sub="analyst-01",
                actor_role="analyst",
                incident=None,
                incident_id="inc-502-001",
                event_ids=["evt-502-001"],
                osint_context=[],
                camera_context={},
                requested_output=[],
            )

    assert res.reason_codes == ["AI_SERVICE_ERROR"]
    assert "HTTP 502" in caplog.text
    assert "https://demo.ngrok-free.app/analyze" in caplog.text
    assert "Upstream ngrok tunnel offline" in caplog.text
    assert secret_token not in caplog.text
