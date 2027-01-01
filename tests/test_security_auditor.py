"""Pytest suite for DRISHTI Security Auditor, OTP login, user registry, and SOC telemetry."""

import os
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import httpx
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = ROOT_DIR / "tests" / "test_drishti.sqlite3"
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{TEST_DB_PATH}")
os.environ.setdefault("JWT_SECRET_KEY", "test-only-jwt-secret-key-at-least-32-chars")
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("JWT_ISSUER", "drishti-auth")
os.environ.setdefault("JWT_AUDIENCE", "drishti-api")

from app.main import app  # noqa: E402


def _login_and_get_token(client: TestClient, username: str, password: str) -> tuple[str, dict]:
    step1 = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert step1.status_code == 200, step1.text
    challenge = step1.json()
    assert challenge["status"] == "otp_required"
    assert challenge["dev_otp"] and len(challenge["dev_otp"]) == 6

    step2 = client.post(
        "/api/v1/auth/verify-otp",
        json={"challenge_id": challenge["challenge_id"], "otp_code": challenge["dev_otp"]},
    )
    assert step2.status_code == 200, step2.text
    data = step2.json()
    return data["access_token"], data["user"]


def test_otp_login_user_lifecycle_and_soc_audit(monkeypatch: pytest.MonkeyPatch) -> None:
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()

    monkeypatch.setenv("OTP_WEBHOOK_URL", "")
    monkeypatch.setenv("OTP_WEBHOOK_SECRET", "")
    from app.config import get_settings

    get_settings.cache_clear()

    with TestClient(app) as client:
        # 0. Empty DB requires one-time bootstrap of first Security Auditor
        status_resp = client.get("/api/v1/auth/bootstrap-status")
        assert status_resp.status_code == 200
        assert status_resp.json()["needs_bootstrap"] is True

        boot_resp = client.post(
            "/api/v1/auth/bootstrap",
            json={
                "username": "auditor",
                "full_name": "SOC Security Auditor",
                "email": "auditor@example.com",
                "phone_number": "+91-9800000001",
                "password": "StrongAdminPassword@1",
                "role": "admin",
            },
        )
        assert boot_resp.status_code == 201, boot_resp.text

        # Second bootstrap attempt must be rejected
        boot_again = client.post(
            "/api/v1/auth/bootstrap",
            json={
                "username": "rogue",
                "full_name": "Rogue",
                "email": "rogue@example.com",
                "phone_number": "+91-9800000099",
                "password": "StrongAdminPassword@1",
                "role": "admin",
            },
        )
        assert boot_again.status_code == 403

        # 1. Bootstrapped auditor can log in via username + password + 6-digit OTP
        admin_token, admin_user = _login_and_get_token(client, "auditor", "StrongAdminPassword@1")
        assert admin_user["username"] == "auditor"
        assert admin_user["role"] == "admin"
        assert admin_user["last_signed_in_at"] is not None
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # 2. Failed login & unknown user attempts are logged for SOC
        bad_pw = client.post(
            "/api/v1/auth/login",
            json={"username": "auditor", "password": "wrong-password"},
        )
        assert bad_pw.status_code == 401

        unknown_user = client.post(
            "/api/v1/auth/login",
            json={"username": "attacker99", "password": "Password123!"},
        )
        assert unknown_user.status_code == 401

        # 3. Create a new user with mandatory name, email, phone_number
        missing_phone = client.post(
            "/api/v1/security/users",
            headers=admin_headers,
            json={
                "username": "newanalyst",
                "full_name": "Analyst One",
                "email": "analyst1@drishti.sec",
                "phone_number": "",
                "password": "StrongPassword@1",
                "role": "analyst",
            },
        )
        assert missing_phone.status_code == 422

        created_resp = client.post(
            "/api/v1/security/users",
            headers=admin_headers,
            json={
                "username": "newanalyst",
                "full_name": "Analyst One",
                "email": "analyst1@drishti.sec",
                "phone_number": "+91-9876543210",
                "password": "StrongPassword@1",
                "role": "analyst",
            },
        )
        assert created_resp.status_code == 201, created_resp.text
        created_user = created_resp.json()
        assert created_user["email"] == "analyst1@drishti.sec"
        assert created_user["phone_number"] == "+91-9876543210"

        # 4. Require a distinct OTP before changing the registered password.
        url = f"/api/v1/security/users/{created_user['id']}"
        assert client.patch(f"{url}/credentials", headers=admin_headers,
                            json={"password": "RotatedPassword@2"}).status_code == 400
        otp = client.post(f"{url}/password-otp", headers=admin_headers).json()
        proof = {"challenge_id": otp["challenge_id"], "otp_code": otp["dev_otp"]}
        assert client.post("/api/v1/auth/verify-otp", json=proof).status_code == 400
        patch_resp = client.patch(
            f"/api/v1/security/users/{created_user['id']}/credentials",
            headers=admin_headers,
            json={
                **proof,
                "phone_number": "+91-9999999999",
                "password": "RotatedPassword@2",
            },
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["phone_number"] == "+91-9999999999"

        # Old password must fail, new password + resend OTP must succeed
        old_pw_fail = client.post(
            "/api/v1/auth/login",
            json={"username": "newanalyst", "password": "StrongPassword@1"},
        )
        assert old_pw_fail.status_code == 401

        step1_new = client.post(
            "/api/v1/auth/login",
            json={"username": "newanalyst", "password": "RotatedPassword@2"},
        )
        assert step1_new.status_code == 200
        resend_resp = client.post(
            "/api/v1/auth/resend-otp",
            json={"challenge_id": step1_new.json()["challenge_id"]},
        )
        assert resend_resp.status_code == 200
        resent = resend_resp.json()
        verify_new = client.post(
            "/api/v1/auth/verify-otp",
            json={"challenge_id": resent["challenge_id"], "otp_code": resent["dev_otp"]},
        )
        assert verify_new.status_code == 200

        # 5. Revoke user and verify login is blocked + logged as critical malicious
        revoke_resp = client.post(
            f"/api/v1/security/users/{created_user['id']}/revoke",
            headers=admin_headers,
            json={"reason": "Suspected credential leak"},
        )
        assert revoke_resp.status_code == 200
        assert revoke_resp.json()["is_revoked"] is True

        blocked_login = client.post(
            "/api/v1/auth/login",
            json={"username": "newanalyst", "password": "RotatedPassword@2"},
        )
        assert blocked_login.status_code == 403

        # Restore user
        restore_resp = client.post(
            f"/api/v1/security/users/{created_user['id']}/restore",
            headers=admin_headers,
        )
        assert restore_resp.status_code == 200
        assert restore_resp.json()["is_revoked"] is False

        # 6. Check login attempts & perform SOC false-negative review
        attempts_resp = client.get("/api/v1/security/attempts", headers=admin_headers)
        assert attempts_resp.status_code == 200
        attempts = attempts_resp.json()
        assert any(a["failure_reason"] == "REVOKED_ACCOUNT" for a in attempts)
        assert any(a["failure_reason"] == "UNKNOWN_USER" for a in attempts)

        target_attempt = next(a for a in attempts if a["failure_reason"] == "INVALID_PASSWORD")
        review_resp = client.patch(
            f"/api/v1/security/attempts/{target_attempt['id']}/review",
            headers=admin_headers,
            json={
                "false_negative_status": "confirmed_fn",
                "is_malicious": True,
                "auditor_notes": "Detected credential stuffing pattern on operator account.",
            },
        )
        assert review_resp.status_code == 200
        reviewed = review_resp.json()
        assert reviewed["false_negative_status"] == "confirmed_fn"
        assert reviewed["is_malicious"] is True
        assert reviewed["reviewed_by"] == "auditor"

        summary_resp = client.get("/api/v1/security/summary", headers=admin_headers)
        assert summary_resp.status_code == 200
        summary = summary_resp.json()
        assert summary["confirmed_false_negatives"] >= 1
        assert summary["failed_attempts"] >= 3


def test_public_signup_auditor_approval_and_verification_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()

    import json

    sent_emails: list[dict] = []
    original_async_client = httpx.AsyncClient

    def _transport(request: httpx.Request) -> httpx.Response:
        sent_emails.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True})

    def _patched_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(_transport)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.auth_router.httpx.AsyncClient", _patched_client)
    monkeypatch.setenv("OTP_WEBHOOK_URL", "https://mock-webhook.local/exec")
    monkeypatch.setenv("OTP_WEBHOOK_SECRET", "mock-webhook-secret")
    from app.config import get_settings

    get_settings.cache_clear()

    try:
        with TestClient(app) as client:
            # Bootstrap admin
            boot = client.post(
                "/api/v1/auth/bootstrap",
                json={
                    "username": "auditor",
                    "full_name": "SOC Auditor",
                    "email": "auditor@example.com",
                    "phone_number": "+91-9800000001",
                    "password": "StrongAdminPassword@1",
                    "role": "admin",
                },
            )
            assert boot.status_code == 201

            # Admin login via email OTP webhook
            step1 = client.post(
                "/api/v1/auth/login",
                json={"username": "auditor@example.com", "password": "StrongAdminPassword@1"},
            )
            assert step1.status_code == 200
            assert len(sent_emails) == 1
            import re

            otp = re.search(r"\b(\d{6})\b", re.sub(r"<[^>]+>", " ", sent_emails[0]["html"])).group(1)
            verify = client.post(
                "/api/v1/auth/verify-otp",
                json={"challenge_id": step1.json()["challenge_id"], "otp_code": otp},
            )
            assert verify.status_code == 200
            admin_headers = {"Authorization": f"Bearer {verify.json()['access_token']}"}

            # Public signup (no phone_number) creates pending user and sends signup OTP
            signup = client.post(
                "/api/v1/auth/signup",
                json={
                    "full_name": "Field Operator",
                    "email": "field.op@example.com",
                    "password": "OperatorPassword@1",
                    "role": "operator",
                },
            )
            assert signup.status_code == 201, signup.text
            pending_user = signup.json()["user"]
            assert pending_user["approval_status"] == "pending"
            assert len(sent_emails) == 2
            assert sent_emails[1]["subject"] == "DRISHTI Security — Verify Your Signup Email"
            signup_otp = re.search(
                r"\b(\d{6})\b", re.sub(r"<[^>]+>", " ", sent_emails[1]["html"])
            ).group(1)

            verify_signup = client.post(
                "/api/v1/auth/verify-signup-otp",
                json={
                    "challenge_id": signup.json()["challenge_id"],
                    "otp_code": signup_otp,
                },
            )
            assert verify_signup.status_code == 200, verify_signup.text

            # Pending user cannot log in yet
            blocked = client.post(
                "/api/v1/auth/login",
                json={"username": "field.op@example.com", "password": "OperatorPassword@1"},
            )
            assert blocked.status_code == 403

            # Security Auditor approves -> automatically sends verification email
            approve = client.post(
                f"/api/v1/security/users/{pending_user['id']}/approve",
                headers=admin_headers,
            )
            assert approve.status_code == 200, approve.text
            assert approve.json()["user"]["approval_status"] == "approved"
            assert approve.json()["email_sent"] is True
            assert len(sent_emails) == 3
            assert (
                sent_emails[2]["subject"]
                == "DRISHTI Security — Email Verified & Account Approved"
            )
            assert "field.op@example.com" in sent_emails[2]["email"]

            # Approved user can now log in
            approved_login = client.post(
                "/api/v1/auth/login",
                json={"username": "field.op@example.com", "password": "OperatorPassword@1"},
            )
            assert approved_login.status_code == 200
            assert len(sent_emails) == 4

            # Forgot password sends dedicated reset OTP template to registered email
            forgot = client.post(
                "/api/v1/auth/forgot-password",
                json={"identifier": "field.op@example.com"},
            )
            assert forgot.status_code == 200, forgot.text
            assert len(sent_emails) == 5
            assert sent_emails[4]["subject"] == "DRISHTI Security — Password Reset OTP"
            assert "Password Reset Request" in sent_emails[4]["html"]
            reset_otp = re.search(
                r"\b(\d{6})\b", re.sub(r"<[^>]+>", " ", sent_emails[4]["html"])
            ).group(1)

            reset_ok = client.post(
                "/api/v1/auth/reset-password",
                json={
                    "challenge_id": forgot.json()["challenge_id"],
                    "otp_code": reset_otp,
                    "new_password": "BrandNewPassword@9",
                },
            )
            assert reset_ok.status_code == 200, reset_ok.text

            # Old password fails, new password works
            old_fail = client.post(
                "/api/v1/auth/login",
                json={"username": "field.op@example.com", "password": "OperatorPassword@1"},
            )
            assert old_fail.status_code == 401
            new_ok = client.post(
                "/api/v1/auth/login",
                json={"username": "field.op@example.com", "password": "BrandNewPassword@9"},
            )
            assert new_ok.status_code == 200

            # Auditor-initiated password change sends dedicated OTP email
            auditor_pw = client.post(
                f"/api/v1/security/users/{pending_user['id']}/password-otp",
                headers=admin_headers,
            )
            assert auditor_pw.status_code == 200
            assert (
                sent_emails[-1]["subject"]
                == "DRISHTI Security — Auditor Initiated Password Change"
            )
            assert "Security Auditor" in sent_emails[-1]["html"]

            # old_fail already counted as failed attempt #1; 3 more -> 401, 5th -> 429 cooldown
            for idx in range(3):
                fail = client.post(
                    "/api/v1/auth/login",
                    json={"username": "field.op@example.com", "password": "WrongPassword!"},
                )
                assert fail.status_code == 401, f"attempt {idx+2}"

            fifth = client.post(
                "/api/v1/auth/login",
                json={"username": "field.op@example.com", "password": "WrongPassword!"},
            )
            assert fifth.status_code == 429
            assert "15-minute cooldown" in fifth.json()["detail"]
            assert (
                sent_emails[-1]["subject"]
                == "DRISHTI Security — 15-Minute Login Cooldown Activated"
            )

            # Fast-forward past cooldown -> next attempt locks account (403)
            import asyncio
            from datetime import timedelta
            from sqlalchemy import select
            from app.db import AuditLog, SecurityUser, get_session_factory, utcnow

            async def _expire_cooldown_and_insert_cam_log() -> None:
                async with get_session_factory()() as db:
                    su = await db.scalar(
                        select(SecurityUser).where(SecurityUser.email == "field.op@example.com")
                    )
                    assert su is not None
                    su.cooldown_until = utcnow() - timedelta(seconds=5)
                    db.add(
                        AuditLog(
                            actor_sub="ops",
                            actor_role="operator",
                            action="camera.quarantined",
                            resource_type="camera",
                            resource_id="CAM-01",
                            outcome="success",
                            details_json={},
                        )
                    )
                    await db.commit()

            asyncio.run(_expire_cooldown_and_insert_cam_log())

            locked_resp = client.post(
                "/api/v1/auth/login",
                json={"username": "field.op@example.com", "password": "WrongPassword!"},
            )
            assert locked_resp.status_code == 403
            assert "Security Auditor" in locked_resp.json()["detail"]
            assert sent_emails[-1]["subject"] == "DRISHTI Security — Account Blocked"

            # Security Auditor unlocks account -> sends email & allows login again
            unlock_resp = client.post(
                f"/api/v1/security/users/{pending_user['id']}/unlock",
                headers=admin_headers,
            )
            assert unlock_resp.status_code == 200
            assert unlock_resp.json()["email_sent"] is True
            assert sent_emails[-1]["subject"] == "DRISHTI Security — Account Unlocked"

            # Audit trail excludes camera.quarantined and only shows auth/security actions
            logs_resp = client.get("/api/v1/security/audit-logs", headers=admin_headers)
            assert logs_resp.status_code == 200
            actions = [row["action"] for row in logs_resp.json()]
            assert "camera.quarantined" not in actions
            assert all(a.startswith("auth.") or a.startswith("security.") for a in actions)

            # Profile defaults to at_work and persists availability_status updates
            me_resp = client.get("/api/v1/auth/me", headers=admin_headers)
            assert me_resp.status_code == 200
            assert me_resp.json()["availability_status"] == "at_work"

            prof_resp = client.patch(
                "/api/v1/auth/profile",
                headers=admin_headers,
                json={
                    "availability_status": "holiday",
                    "department": "SOC Command",
                    "location": "New Delhi",
                },
            )
            assert prof_resp.status_code == 200
            assert prof_resp.json()["availability_status"] == "holiday"
            assert prof_resp.json()["department"] == "SOC Command"

            users_list = client.get("/api/v1/security/users", headers=admin_headers).json()
            auditor_row = next(u for u in users_list if u["username"] == "auditor")
            assert auditor_row["availability_status"] == "holiday"

            # Broadcast messages: float to all / command-center, check unread count, mark read
            b1 = client.post(
                "/api/v1/security/messages",
                headers=admin_headers,
                json={
                    "title": "Grid Maintenance",
                    "body": "Scheduled key rotation at 02:00 UTC.",
                    "severity": "warning",
                    "target_portal": "all",
                },
            )
            assert b1.status_code == 201, b1.text
            msg_id = b1.json()["id"]

            feed = client.get("/api/v1/messages", headers=admin_headers)
            assert feed.status_code == 200
            assert feed.json()["unread_count"] == 1
            assert feed.json()["messages"][0]["title"] == "Grid Maintenance"

            mark_one = client.post(f"/api/v1/messages/{msg_id}/read", headers=admin_headers)
            assert mark_one.status_code == 200

            feed_after = client.get("/api/v1/messages", headers=admin_headers)
            assert feed_after.json()["unread_count"] == 0

            del_msg = client.delete(f"/api/v1/security/messages/{msg_id}", headers=admin_headers)
            assert del_msg.status_code == 200
            assert del_msg.json()["status"] == "deleted"

            feed_deleted = client.get("/api/v1/messages", headers=admin_headers)
            assert feed_deleted.json()["messages"] == []
    finally:
        monkeypatch.delenv("OTP_WEBHOOK_URL", raising=False)
        monkeypatch.delenv("OTP_WEBHOOK_SECRET", raising=False)
        get_settings.cache_clear()


@pytest.fixture
def fresh_auditor(monkeypatch, tmp_path):
    """Give each browser test its own database, independent of collection order."""
    from app.config import get_settings

    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'sessions.db'}")
    monkeypatch.setenv("OTP_WEBHOOK_URL", "")
    monkeypatch.setenv("OTP_WEBHOOK_SECRET", "")
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    with TestClient(app) as client:
        created = client.post("/api/v1/auth/bootstrap", json={
            "username": "auditor", "password": "StrongAdminPassword@1", "role": "admin",
            "email": "auditor@example.com", "phone_number": "+919800000001",
            "full_name": "Security Auditor",
        })
        assert created.status_code == 201, created.text
    yield
    get_settings.cache_clear()


def test_remember_device_skips_otp_for_three_days(fresh_auditor):
    """Remembering a device skips email OTP for 3 days and requires OTP again after expiry."""
    import jwt
    from datetime import datetime, timedelta, timezone
    from app.config import get_settings

    with TestClient(app) as client:
        login_res = client.post(
            "/api/v1/auth/login",
            json={"username": "auditor", "password": "StrongAdminPassword@1"},
        )
        assert login_res.status_code == 200, login_res.text
        login_data = login_res.json()
        assert login_data["status"] == "otp_required"

        verify_res = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "challenge_id": login_data["challenge_id"],
                "otp_code": login_data["dev_otp"],
                "remember_device": True,
            },
        )
        assert verify_res.status_code == 200, verify_res.text
        trusted_token = verify_res.json().get("trusted_device_token")
        assert trusted_token

        # Next login within 3 days skips OTP
        fast_login = client.post(
            "/api/v1/auth/login",
            json={
                "username": "auditor",
                "password": "StrongAdminPassword@1",
                "trusted_device_token": trusted_token,
            },
        )
        assert fast_login.status_code == 200, fast_login.text
        fast_data = fast_login.json()
        assert fast_data["status"] == "authenticated"
        assert fast_data["access_token"]

        # Expired (>3 days) trusted token must fall back to email OTP
        settings = get_settings()
        decoded = jwt.decode(
            trusted_token,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
            issuer=settings.JWT_ISSUER,
            audience="drishti-trusted-device",
        )
        decoded["exp"] = int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp())
        expired_token = jwt.encode(decoded, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

        expired_login = client.post(
            "/api/v1/auth/login",
            json={
                "username": "auditor",
                "password": "StrongAdminPassword@1",
                "trusted_device_token": expired_token,
            },
        )
        assert expired_login.status_code == 200, expired_login.text
        assert expired_login.json()["status"] == "otp_required"


def test_dashboard_rights_assignment_in_security_auditor(fresh_auditor) -> None:
    """Security Auditor can assign and update multi-dashboard rights (command-center & security-auditor)."""
    with TestClient(app) as client:
        admin_token, _ = _login_and_get_token(client, "auditor", "StrongAdminPassword@1")
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # Create operator with both Command Centre and Security Auditor dashboard rights
        created = client.post(
            "/api/v1/security/users",
            headers=admin_headers,
            json={
                "username": "dualuser",
                "full_name": "Dual Portal User",
                "email": "dualuser@drishti.sec",
                "phone_number": "+919876543211",
                "password": "DualUserPass@1",
                "role": "operator",
                "allowed_dashboards": ["command-center", "security-auditor"],
            },
        )
        assert created.status_code == 201, created.text
        user_data = created.json()
        assert user_data["allowed_dashboards"] == ["command-center", "security-auditor"]

        # Operator with security-auditor dashboard right can access Security Auditor endpoints
        dual_token, _ = _login_and_get_token(client, "dualuser", "DualUserPass@1")
        dual_headers = {"Authorization": f"Bearer {dual_token}"}
        create_by_dual = client.post(
            "/api/v1/security/users",
            headers=dual_headers,
            json={
                "username": "cmdonly",
                "full_name": "Command Only User",
                "email": "cmdonly@drishti.sec",
                "phone_number": "+919876543212",
                "password": "CmdOnlyPass@1",
                "role": "operator",
            },
        )
        assert create_by_dual.status_code == 201, create_by_dual.text
        assert create_by_dual.json()["allowed_dashboards"] == ["command-center"]

        # Operator without security-auditor right is still blocked
        cmd_token, _ = _login_and_get_token(client, "cmdonly", "CmdOnlyPass@1")
        cmd_only_headers = {"Authorization": f"Bearer {cmd_token}"}
        forbidden = client.post(
            "/api/v1/security/users",
            headers=cmd_only_headers,
            json={
                "username": "blocked",
                "full_name": "Blocked User",
                "email": "blocked@drishti.sec",
                "phone_number": "+919876543213",
                "password": "BlockedPass@1",
                "role": "operator",
            },
        )
        assert forbidden.status_code == 403

        # Grant AI access without changing either existing dashboard assignment.
        rights = ["command-center", "security-auditor", "ai-portal"]
        updated = client.patch(
            f"/api/v1/security/users/{user_data['id']}/credentials",
            headers=admin_headers,
            json={"allowed_dashboards": rights},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["allowed_dashboards"] == rights
        rows = client.get("/api/v1/security/users", headers=admin_headers).json()
        assert next(row for row in rows if row["id"] == user_data["id"])["allowed_dashboards"] == rights

        # Auditor can revoke security-auditor dashboard right via credentials update
        updated = client.patch(
            f"/api/v1/security/users/{user_data['id']}/credentials",
            headers=admin_headers,
            json={"allowed_dashboards": ["command-center"]},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["allowed_dashboards"] == ["command-center"]



@pytest.mark.parametrize("action", ["reset", "logout", "expire", "auditor"])
def test_browser_session_revocation(fresh_auditor, action):
    from datetime import timedelta
    from app.db import BrowserSession, get_session_factory, utcnow

    base = "/api/v1/auth"
    creds = {"username": "auditor", "password": "StrongAdminPassword@1"}

    def proof(challenge):
        return {"challenge_id": challenge["challenge_id"], "otp_code": challenge["dev_otp"]}

    with TestClient(app, base_url="https://testserver") as client:
        challenge = client.post(f"{base}/login", json=creds).json()
        verified = client.post(f"{base}/verify-otp", json={**proof(challenge), "remember_device": True})
        cookie = verified.headers["set-cookie"]
        assert "HttpOnly" in cookie and "Secure" in cookie and "Partitioned" in cookie
        data = verified.json()
        marker = {"session_id": data["session_id"]}
        headers = {"Authorization": "Bearer " + data["access_token"]}
        assert client.post(f"{base}/verify-otp", json=proof(challenge)).status_code == 400
        assert client.get(f"{base}/me", headers=headers).status_code == 200
        assert client.post(f"{base}/session", json=marker).status_code == 200
        assert client.post(f"{base}/session", json=marker,
                           headers={"Origin": "https://other.example"}).status_code == 401

        async def verify_deadline():
            async with get_session_factory()() as db:
                row = await db.get(BrowserSession, marker["session_id"])
                remaining = row.expires_at - utcnow().replace(tzinfo=None)
                assert timedelta(hours=71, minutes=59) < remaining <= timedelta(hours=72)
                if action == "expire":
                    row.expires_at = utcnow() - timedelta(seconds=1)
                    await db.commit()

        client.portal.call(verify_deadline)
        if action == "logout":
            protocols = ["drishti", "bearer." + data["access_token"]]
            with client.websocket_connect("/ws/alerts", subprotocols=protocols) as ws:
                assert ws.accepted_subprotocol == "drishti"
                ws.send_text("ping")
                assert ws.receive_json()["type"] == "pong"
                assert client.post(f"{base}/logout", headers=headers).status_code == 200
                ws.send_text("ping")
                assert ws.receive()["code"] == 1008
        elif action in ("reset", "auditor"):
            pending = client.post(f"{base}/login", json=creds).json()
            creds["password"] = "UpdatedPassword@2"
            if action == "reset":
                reset = client.post(f"{base}/forgot-password", json={"identifier": "auditor"}).json()
                assert client.post(f"{base}/verify-otp", json=proof(reset)).status_code == 400
                changed = client.post(f"{base}/reset-password", json={
                    **proof(reset), "new_password": creds["password"],
                })
            else:
                url = f"/api/v1/security/users/{data['user']['id']}"
                change = client.post(f"{url}/password-otp", headers=headers).json()
                changed = client.patch(f"{url}/credentials", headers=headers, json={
                    **proof(change), "password": creds["password"],
                })
            assert changed.status_code == 200, changed.text
            assert client.post(f"{base}/verify-otp", json=proof(pending)).status_code == 400

        assert client.post(f"{base}/session", json=marker).status_code == 401
        assert client.get(f"{base}/me", headers=headers).status_code == 401
        retry = client.post(f"{base}/login", json={
            **creds, "trusted_device_token": data["trusted_device_token"],
        })
        assert retry.json()["status"] == "otp_required"


def test_dashboard_query_counts(fresh_auditor):
    """Count actual SELECTs including the per-request session validation."""
    from sqlalchemy import event
    from app.db import get_engine

    with TestClient(app) as client:
        token, _ = _login_and_get_token(client, "auditor", "StrongAdminPassword@1")
        headers = {"Authorization": f"Bearer {token}"}
        queries = []

        def record(_conn, _cursor, statement, *_args):
            if statement.lstrip().upper().startswith("SELECT"):
                queries.append(statement)

        engine = get_engine().sync_engine
        event.listen(engine, "before_cursor_execute", record)
        try:
            profile = client.get("/api/v1/auth/me", headers=headers)
            assert profile.status_code == 200
            assert profile.headers["X-Dashboard-Reads"] == "none"
            assert len(queries) == 1
            queries.clear()
            summary = client.get("/api/v1/security/summary", headers=headers)
            assert summary.status_code == 200
            assert summary.json() == {
                "total_users": 1, "active_users": 1, "revoked_users": 0,
                "total_attempts": 1, "failed_attempts": 0, "malicious_attempts": 0,
                "suspected_false_negatives": 0, "confirmed_false_negatives": 0,
            }
            assert len(queries) == 2
        finally:
            event.remove(engine, "before_cursor_execute", record)


def test_auditor_pages_filters_and_resources(fresh_auditor):
    with TestClient(app) as client:
        root = "/api/v1/security"
        assert client.get(root + "/resources").status_code in (401, 403)
        token, _ = _login_and_get_token(client, "auditor", "StrongAdminPassword@1")
        headers = {"Authorization": f"Bearer {token}"}
        metrics = client.get(root + "/resources", headers=headers)
        assert metrics.status_code == 200
        assert metrics.json()["query_ms"] >= 0
        assert metrics.json()["database"] == "sqlite"
        for endpoint in ("/attempts", "/audit-logs"):
            rows = client.get(root + endpoint, headers=headers).json()
            assert rows
            for offset in (0, 1):
                page = client.get(root + endpoint, params={"limit": 1, "offset": offset}, headers=headers)
                assert page.json() == rows[offset:offset + 1]
            assert client.get(root + endpoint, params={"search": "%_%"}, headers=headers).json() == []
        attempts = root + "/attempts"
        row = client.get(attempts, headers=headers).json()[0]
        filters = {"search": "AUDITOR", "outcome": row["outcome"], "stage": row["stage"],
                   "account_id": row["user_id"], "assessment": row["false_negative_status"]}
        assert row in client.get(attempts, params=filters, headers=headers).json()
        assert client.get(attempts, params={"until": "2000-01-01T00:00:00Z"}, headers=headers).json() == []
        assert client.get(attempts, params={"offset": -1}, headers=headers).status_code == 422


def test_complaint_lifecycle_and_mail(fresh_auditor, monkeypatch):
    from app import complaint_mail

    sent = []

    async def capture(email, subject, body, settings):
        sent.append((email, subject, body))

    monkeypatch.setattr(complaint_mail, "send_webhook_email", capture)
    with TestClient(app) as client:
        def login(username, password):
            token, _ = _login_and_get_token(client, username, password)
            return {"Authorization": f"Bearer {token}"}

        admin = login("auditor", "StrongAdminPassword@1")
        created = client.post("/api/v1/security/users", headers=admin, json={
            "username": "caseuser", "email": "caseuser@example.com", "phone_number": "+919800000002",
            "role": "operator", "password": "OperatorPass@1", "full_name": "Case User",
        })
        assert created.status_code == 201, created.text
        filer = login("caseuser", "OperatorPass@1")
        base = "/api/v1/complaints"
        queue = "/api/v1/security/complaints"
        payload = {"subject": "Test incident", "description": "Private details", "category": "Other"}
        assert client.post(base, headers=filer, json={**payload, "description": "     "}).status_code == 422
        response = client.post(base, headers=filer, json=payload)
        assert response.status_code == 201, response.text
        case = response.json()
        number = case["complaint_id"]
        assert number.startswith("DRI-CMP-")
        assert len(sent) == 1 and "Received" in sent[0][1]
        mine = client.get(base + "/mine", headers=filer).json()
        assert mine["remaining_slots"] == 2
        assert mine["complaints"][0]["updates"][0]["email_status"] == "sent"
        assert client.get(base + "/mine", headers=admin).json()["complaints"] == []
        assert client.get(queue, headers=filer).status_code == 403
        url = f"{queue}/{number}/status"
        reply = f"{base}/{number}/reply"
        assert client.patch(url, headers=filer, json={"status": "under_progress"}).status_code == 403
        assert client.post(reply, headers=admin, json={"message": "Not mine"}).status_code == 403
        assert client.patch(url, headers=admin, json={"status": "resolved"}).status_code == 400
        msg = {"status": "details_requested", "message": "Which camera?", "expected_updated_at": case["updated_at"]}
        assert client.patch(url, headers=admin, json=msg).status_code == 200
        assert client.patch(url, headers=admin, json=msg).status_code == 409
        assert client.post(reply, headers=filer, json={"message": "Camera 2"}).json()["status"] == "under_progress"
        assert client.patch(url, headers=admin, json={"status": "under_progress", "message": "Checking"}).status_code == 200
        assert len(sent) == 3
        result = client.patch(url, headers=admin, json={"status": "resolved", "message": "Access restored"})
        assert result.status_code == 200 and result.json()["resolved_at"]
        assert client.post(reply, headers=filer, json={"message": "Too late"}).status_code == 400
        assert len(sent) == 4
        for (recipient, subject, body), label in zip(sent, ["Received", "Details requested", "In progress", "Resolved"]):
            assert recipient == "caseuser@example.com"
            assert number in subject and number in body and label in subject and label in body
            assert "Private details" not in body and "Which camera?" not in body

        async def offline(*args):
            import httpx
            from app.config import get_settings
            request = httpx.Request("POST", get_settings().OTP_WEBHOOK_URL)
            raise httpx.ConnectError("Offline", request=request)

        monkeypatch.setattr(complaint_mail, "send_webhook_email", offline)
        for _ in range(3):
            assert client.post(base, headers=filer, json=payload).status_code == 201
        assert client.post(base, headers=filer, json=payload).status_code == 400
        mine = client.get(base + "/mine", headers=filer).json()
        assert mine["active_count"] == 3
        assert mine["complaints"][0]["updates"][0]["email_status"] == "retrying"
        # Simulate elapsed backoff and recovery without contacting the real webhook.
        from app.db import ComplaintMail, get_session_factory, utcnow

        async def retry(event_id):
            async with get_session_factory()() as db:
                notification = await db.get(ComplaintMail, event_id)
                notification.next_attempt = utcnow()
                await db.commit()
            await complaint_mail.deliver(event_id)
            await complaint_mail.deliver(event_id)

        monkeypatch.setattr(complaint_mail, "send_webhook_email", capture)
        client.portal.call(retry, mine["complaints"][0]["updates"][0]["id"])
        assert len(sent) == 5
        assert client.get(base + "/mine", headers=filer).json()["complaints"][0]["updates"][0]["email_status"] == "sent"

        # A resolved case cannot take a fourth active slot.
        reopen = {"status": "under_progress"}
        assert client.patch(url, headers=admin, json=reopen).status_code == 400
        page = base + "/page"
        assert client.get(page, headers=admin, params={"selected": case["id"]}).json()["detail"] is None
        assert client.get(queue + "/page", headers=filer).status_code == 403
        assert client.get(page, headers=filer, params={"limit": 51}).status_code == 422
        assert client.get(page, headers=filer, params={"offset": -1}).status_code == 422
        assert client.get(page, headers=filer, params={"search": "%_"}).json()["matches"] == 0
        first = client.get(page, headers=filer, params={"limit": 2}).json()
        second = client.get(page, headers=filer, params={"limit": 2, "offset": 2}).json()
        assert first["total"] == 4 and first["counts"] == {"received": 3, "resolved": 1}
        assert len({r["id"] for r in first["rows"] + second["rows"]}) == 4
        assert "updates" not in first["rows"][0]
        assert first["detail"]["updates"]
        filtered = client.get(queue + "/page", headers=admin, params={
            "status": "resolved", "priority": "medium", "search": "CASEUSER", "sort": "priority"
        }).json()
        assert filtered["matches"] == 1 and filtered["detail"]["complaint_id"] == number
        assert client.get(base + "/mine?limit=1", headers=filer).json()["active_count"] == 3

        calls = []
        async def lost_ack(*args):
            calls.append(1)
            raise TimeoutError("No confirmation")

        monkeypatch.setattr(complaint_mail, "send_webhook_email", lost_ack)
        active = first["rows"][0]["complaint_id"]
        closed = client.patch(f"{queue}/{active}/status", headers=admin,
                              json={"status": "resolved", "message": "Completed"})
        assert closed.status_code == 200
        client.portal.call(retry, closed.json()["updates"][-1]["id"])
        assert len(calls) == 1
        detail = client.get(page, headers=filer, params={"search": active}).json()["detail"]
        assert detail["updates"][-1]["email_status"] == "unknown"
        assert client.patch(url, headers=admin, json=reopen).status_code == 200
        assert client.get(base + "/mine", headers=filer).json()["active_count"] == 3


def test_auditor_disable_authenticator_and_delete_user(fresh_auditor) -> None:
    """Security Auditor can disable a user's authenticator and permanently delete non-self users."""
    from app.db import SecurityUser, get_session_factory

    with TestClient(app) as client:
        admin_token, admin_user = _login_and_get_token(client, "auditor", "StrongAdminPassword@1")
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        created = client.post(
            "/api/v1/security/users",
            headers=admin_headers,
            json={
                "username": "tempuser",
                "full_name": "Temp User",
                "email": "tempuser@drishti.sec",
                "phone_number": "+919876543299",
                "password": "TempUserPass@1",
                "role": "operator",
            },
        )
        assert created.status_code == 201, created.text
        user_id = created.json()["id"]

        user_token, _ = _login_and_get_token(client, "tempuser", "TempUserPass@1")
        user_headers = {"Authorization": f"Bearer {user_token}"}
        assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 200

        async def enable_totp():
            async with get_session_factory()() as db:
                row = await db.get(SecurityUser, user_id)
                row.totp_enabled = True
                row.totp_secret = "JBSWY3DPEHPK3PXP"
                await db.commit()

        client.portal.call(enable_totp)

        disabled = client.post(
            f"/api/v1/security/users/{user_id}/disable-authenticator",
            headers=admin_headers,
        )
        assert disabled.status_code == 200, disabled.text
        assert disabled.json()["totp_enabled"] is False
        assert client.get("/api/v1/auth/me", headers=user_headers).status_code == 401

        # Cannot delete own active Security Auditor account
        self_delete = client.delete(
            f"/api/v1/security/users/{admin_user['id']}",
            headers=admin_headers,
        )
        assert self_delete.status_code == 400

        # Can permanently delete another user from database
        deleted = client.delete(
            f"/api/v1/security/users/{user_id}",
            headers=admin_headers,
        )
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["status"] == "deleted"

        users = client.get("/api/v1/security/users", headers=admin_headers).json()
        assert all(row["id"] != user_id for row in users)
