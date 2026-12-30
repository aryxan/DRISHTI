"""Pytest suite for DRISHTI email-only OTP authentication (/auth)."""

from datetime import timedelta
import json
import os
from pathlib import Path
import re
import sys

from fastapi.testclient import TestClient
import httpx
import jwt
import pytest
from sqlalchemy import select

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = ROOT_DIR / "tests" / "test_drishti.sqlite3"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB_PATH}"
os.environ["JWT_SECRET"] = "test-only-jwt-secret-key-at-least-32-chars"
os.environ["JWT_SECRET_KEY"] = "test-only-jwt-secret-key-at-least-32-chars"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["JWT_ISSUER"] = "drishti-auth"
os.environ["JWT_AUDIENCE"] = "drishti-api"
os.environ["OTP_WEBHOOK_URL"] = "https://mock-webhook.local/exec"
os.environ["OTP_WEBHOOK_SECRET"] = "mock-webhook-secret"
os.environ["OTP_TTL_SECONDS"] = "300"
os.environ["OTP_MAX_ATTEMPTS"] = "3"
os.environ["OTP_RESEND_COOLDOWN_SECONDS"] = "60"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "60"

from app.config import get_settings  # noqa: E402
from app.db import EmailOtpChallenge, get_session_factory, utcnow  # noqa: E402
from app.main import app  # noqa: E402

get_settings.cache_clear()


def _extract_otp_from_html(html_body: str) -> str:
    match = re.search(r"\b(\d{6})\b", re.sub(r"<[^>]+>", " ", html_body))
    assert match is not None, f"Could not find 6-digit OTP in {html_body}"
    return match.group(1)


def _install_mock_webhook(monkeypatch: pytest.MonkeyPatch, sent_emails: list[dict]) -> None:
    original_async_client = httpx.AsyncClient

    def _transport(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        sent_emails.append(body)
        return httpx.Response(200, json={"ok": True})

    def _patched_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(_transport)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.auth_router.httpx.AsyncClient", _patched_client)


def test_email_otp_full_lifecycle_cooldown_expiry_cap_and_reuse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()

    sent_emails: list[dict] = []
    _install_mock_webhook(monkeypatch, sent_emails)

    with TestClient(app) as client:
        assert client.post("/auth/register", json={
            "email": "admin@example.com", "password": "SecurePassword@1", "role": "admin",
        }).status_code == 403

        # 1. Register user (email normalized to lowercase)
        reg = client.post(
            "/auth/register",
            json={
                "email": "Analyst.One@Example.COM",
                "password": "StrongPassword@2026",
                "role": "analyst",
            },
        )
        assert reg.status_code == 201, reg.text
        assert reg.json()["email"] == "analyst.one@example.com"
        assert reg.json()["role"] == "analyst"

        # Duplicate registration -> 409
        dup = client.post(
            "/auth/register",
            json={"email": "analyst.one@example.com", "password": "StrongPassword@2026"},
        )
        assert dup.status_code == 409

        # 2. Login triggers email OTP webhook
        login_resp = client.post(
            "/auth/login",
            json={"email": "analyst.one@example.com", "password": "StrongPassword@2026"},
        )
        assert login_resp.status_code == 200, login_resp.text
        assert login_resp.json() == {
            "status": "otp_sent",
            "channel": "email",
            "email": "analyst.one@example.com",
        }
        assert len(sent_emails) == 1
        assert sent_emails[0]["secret"] == "mock-webhook-secret"
        assert sent_emails[0]["subject"] == "DRISHTI Security — Login OTP"
        otp_1 = _extract_otp_from_html(sent_emails[0]["html"])

        # 3. Immediate resend hits cooldown -> 429
        cooldown_resp = client.post(
            "/auth/resend-otp",
            json={"email": "analyst.one@example.com"},
        )
        assert cooldown_resp.status_code == 429

        # 4. Wrong OTP attempt cap (OTP_MAX_ATTEMPTS=3) -> 401 x3, then 429
        for _ in range(3):
            bad = client.post(
                "/auth/verify-otp",
                json={"email": "analyst.one@example.com", "code": "000000" if otp_1 != "000000" else "999999"},
            )
            assert bad.status_code == 401
        capped = client.post(
            "/auth/verify-otp",
            json={"email": "analyst.one@example.com", "code": otp_1},
        )
        assert capped.status_code == 429

        # 5. Age the challenge past cooldown, resend, and test expired OTP -> 401
        import asyncio

        async def _backdate_latest_challenge(seconds: int, expire: bool = False) -> None:
            async with get_session_factory()() as session:
                ch = await session.scalar(
                    select(EmailOtpChallenge)
                    .where(EmailOtpChallenge.email == "analyst.one@example.com")
                    .order_by(EmailOtpChallenge.created_at.desc())
                    .limit(1)
                )
                assert ch is not None
                ch.created_at = utcnow() - timedelta(seconds=seconds)
                if expire:
                    ch.expires_at = utcnow() - timedelta(seconds=5)
                await session.commit()

        asyncio.run(_backdate_latest_challenge(120, expire=False))
        resend_resp = client.post(
            "/auth/resend-otp",
            json={"email": "analyst.one@example.com"},
        )
        assert resend_resp.status_code == 200
        otp_2 = _extract_otp_from_html(sent_emails[1]["html"])

        asyncio.run(_backdate_latest_challenge(120, expire=True))
        expired_resp = client.post(
            "/auth/verify-otp",
            json={"email": "analyst.one@example.com", "code": otp_2},
        )
        assert expired_resp.status_code == 401

        # 6. Resend again, verify valid OTP -> mints HS256 JWT, and reuse -> 400
        resend_resp_2 = client.post(
            "/auth/resend-otp",
            json={"email": "analyst.one@example.com"},
        )
        assert resend_resp_2.status_code == 200
        otp_3 = _extract_otp_from_html(sent_emails[2]["html"])

        verify_ok = client.post(
            "/auth/verify-otp",
            json={"email": "analyst.one@example.com", "code": otp_3},
        )
        assert verify_ok.status_code == 200, verify_ok.text
        token_data = verify_ok.json()
        assert token_data["token_type"] == "bearer"
        assert token_data["expires_in"] == 3600

        decoded = jwt.decode(
            token_data["access_token"],
            os.environ["JWT_SECRET"],
            algorithms=["HS256"],
            audience="drishti-api",
            issuer="drishti-auth",
        )
        assert decoded["sub"] == "analyst.one@example.com"
        assert decoded["role"] == "analyst"
        assert "iat" in decoded and "exp" in decoded

        # Reusing the same consumed OTP -> 400
        reuse_resp = client.post(
            "/auth/verify-otp",
            json={"email": "analyst.one@example.com", "code": otp_3},
        )
        assert reuse_resp.status_code == 400
