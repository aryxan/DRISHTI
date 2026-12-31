"""Email-only OTP authentication router (/auth) for DRISHTI Security."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import html
import logging
import re
import secrets
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, status
import httpx
import jwt
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.db import EmailDeliveryLog, EmailOtpChallenge, User, get_db, get_session_factory, utcnow

logger = logging.getLogger("drishti.auth")

router = APIRouter(prefix="/auth", tags=["auth"])

_password_hasher = PasswordHasher()
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
AllowedUserRole = Literal["admin", "operator", "analyst", "viewer"]


def _as_utc(dt: datetime) -> datetime:
    """Ensure datetime retrieved from SQLite/Postgres is timezone-aware UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def hash_user_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_user_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def generate_email_otp() -> str:
    """Generate a cryptographically random 6-digit OTP."""
    return f"{secrets.randbelow(1_000_000):06d}"


def compute_otp_hmac(user_id: str, code: str, secret: str) -> str:
    """Compute HMAC-SHA256 over f'{user_id}:{code}' using JWT_SECRET."""
    msg = f"{user_id}:{code}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _build_standard_footer() -> str:
    """Build the Do-Not-Reply notice and Security Team Drishti signature without Gmail trimming."""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (
        "<div style='margin-top:18px;padding-top:12px;border-top:1px dashed #cbd5e1;'>"
        "<p style='color:#64748b;font-size:12px;margin:0 0 8px;'>"
        "<strong>Do not reply to this email.</strong> This is an automated security message "
        "from an unmonitored mailbox.</p>"
        "<p style='color:#334155;font-size:13px;margin:0 0 6px;'>Regards,<br/>"
        "<strong>Security Team Drishti</strong></p>"
        f"<p style='color:#94a3b8;font-size:10px;margin:0;'>Security Ref: {stamp}</p>"
        "</div>"
    )


def _with_standard_footer(html_body: str) -> str:
    """Append the mandatory Do-Not-Reply notice and Security Team Drishti signature."""
    footer = _build_standard_footer()
    if html_body.endswith("</div>"):
        return f"{html_body[:-6]}{footer}</div>"
    return f"{html_body}{footer}"


async def send_webhook_email(
    email: str,
    subject: str,
    html_body: str,
    settings: Settings,
    *,
    append_footer: bool = True,
) -> None:
    """Send an HTML email via the configured webhook and verify ok=True."""
    if not settings.OTP_WEBHOOK_URL or not settings.OTP_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email OTP delivery is not configured.",
        )

    payload = {
        "secret": settings.OTP_WEBHOOK_SECRET,
        "email": email,
        "subject": subject,
        "html": _with_standard_footer(html_body) if append_footer else html_body,
    }

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=20.0) as client:
            resp = await client.post(settings.OTP_WEBHOOK_URL, json=payload)
    except httpx.HTTPError as exc:
        logger.error("Email webhook request failed for %s: %s", email, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to reach email delivery service.",
        ) from exc

    if resp.status_code != 200:
        logger.warning("Email webhook returned HTTP %s for %s", resp.status_code, email)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Email delivery service returned an error.",
        )

    try:
        data = resp.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Invalid response from email delivery service.",
        ) from exc

    if data.get("ok") is not True:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Email delivery was not confirmed.",
        )

    lowered_subj = subject.lower()
    if "password reset" in lowered_subj or "password change" in lowered_subj:
        category = "password_reset"
    elif "otp" in lowered_subj or "verification" in lowered_subj:
        category = "otp"
    elif "portal access" in lowered_subj:
        category = "portal_access"
    elif "approved" in lowered_subj or "revoked" in lowered_subj or "blocked" in lowered_subj or "unlocked" in lowered_subj or "restored" in lowered_subj:
        category = "account_status"
    else:
        category = "auditor_email"

    try:
        async with get_session_factory()() as log_db:
            log_db.add(
                EmailDeliveryLog(
                    recipient_email=email,
                    category=category,
                    subject=subject[:256],
                )
            )
            await log_db.commit()
    except Exception as exc:
        logger.warning("Failed to record email delivery log for %s: %s", email, exc)


async def send_otp_email(email: str, code: str, settings: Settings) -> None:
    """Deliver a 6-digit OTP via the configured email webhook."""
    safe_email = html.escape(email)
    safe_code = html.escape(code)
    ttl_minutes = max(1, settings.OTP_TTL_SECONDS // 60)
    html_body = (
        "<div style='font-family:sans-serif;max-width:480px;margin:auto;padding:24px;"
        "border:1px solid #e2e8f0;border-radius:12px;'>"
        "<h2 style='margin:0 0 12px;color:#0f172a;'>DRISHTI Security</h2>"
        f"<p style='color:#334155;font-size:14px;'>Use the verification code below to sign in as "
        f"<strong>{safe_email}</strong>:</p>"
        f"<div style='font-size:28px;font-weight:700;letter-spacing:6px;padding:14px 18px;"
        f"background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px;text-align:center;"
        f"color:#1d4ed8;margin:16px 0;font-family:monospace;user-select:all;-webkit-user-select:all;'>"
        f"<code style='font-family:monospace;user-select:all;-webkit-user-select:all;'>{safe_code}</code></div>"
        f"<p style='color:#64748b;font-size:11px;margin:0 0 10px;text-align:center;'>"
        "Click or tap the 6-digit code above to select and copy it.</p>"
        f"<p style='color:#64748b;font-size:12px;'>This code expires in {ttl_minutes} minutes "
        "and can only be used once. If you did not request this, ignore this email.</p>"
        "</div>"
    )
    await send_webhook_email(email, "DRISHTI Security — Login OTP", html_body, settings)


_PORTAL_DISPLAY_NAMES: dict[str, tuple[str, str]] = {
    "command-center": (
        "Command Centre",
        "Real-time surveillance monitoring, tactical geospatial radar, and incident dispatch.",
    ),
    "ai-portal": (
        "AI Investigation Portal",
        "AI-assisted incident analysis, OSINT correlation, and forensic timeline investigation.",
    ),
    "security-auditor": (
        "Security Auditor Panel",
        "User access governance, portal role administration, and immutable security audit logs.",
    ),
}


def format_portal_label(portal_id: str) -> str:
    """Return human-readable portal title for notification emails."""
    return _PORTAL_DISPLAY_NAMES.get(portal_id, (portal_id, ""))[0]


async def send_portal_access_assigned_email(
    email: str,
    full_name: str,
    newly_assigned_portals: list[str],
    all_portals: list[str],
    assigned_by: str,
    settings: Settings,
) -> None:
    """Send a professional HTML notification when new portal access is granted."""
    safe_name = html.escape(full_name)
    safe_email = html.escape(email)
    safe_actor = html.escape(assigned_by)

    new_items_html = "".join(
        f"<li style='margin:6px 0;color:#0f172a;'>"
        f"<strong>{html.escape(format_portal_label(p))}</strong>"
        f"<div style='font-size:12px;color:#475569;'>"
        f"{html.escape(_PORTAL_DISPLAY_NAMES.get(p, ('', 'Authorized DRISHTI operational workspace.'))[1])}"
        f"</div></li>"
        for p in newly_assigned_portals
    )
    all_badges_html = " ".join(
        f"<span style='display:inline-block;padding:4px 10px;margin:2px 4px 2px 0;"
        f"border-radius:999px;background:#eff6ff;border:1px solid #bfdbfe;"
        f"color:#1d4ed8;font-size:12px;font-weight:600;'>"
        f"{html.escape(format_portal_label(p))}</span>"
        for p in all_portals
    )

    multi_note = (
        "<p style='color:#334155;font-size:13px;margin:12px 0;'>"
        "Because your account has access to multiple portals, you will be prompted to "
        "choose which portal to enter immediately after signing in.</p>"
        if len(all_portals) > 1
        else ""
    )

    html_body = (
        "<div style='font-family:sans-serif;max-width:540px;margin:auto;padding:24px;"
        "border:1px solid #bfdbfe;border-radius:12px;background:#ffffff;'>"
        "<div style='font-size:11px;font-weight:700;letter-spacing:1.2px;color:#1d4ed8;"
        "text-transform:uppercase;margin-bottom:6px;'>Portal Access Granted</div>"
        "<h2 style='margin:0 0 12px;color:#0f172a;'>DRISHTI Access Update</h2>"
        f"<p style='color:#334155;font-size:14px;'>Hello <strong>{safe_name}</strong>,</p>"
        f"<p style='color:#334155;font-size:14px;'>Your DRISHTI account "
        f"(<strong>{safe_email}</strong>) has been granted access to the following new "
        f"portal(s) by Security Auditor <strong>{safe_actor}</strong>:</p>"
        "<div style='background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;"
        "padding:12px 16px;margin:14px 0;'>"
        f"<ul style='margin:0;padding-left:18px;'>{new_items_html}</ul>"
        "</div>"
        "<div style='margin:14px 0;'>"
        "<div style='font-size:12px;font-weight:600;color:#475569;margin-bottom:6px;'>"
        "All Authorized Portals on Your Account:</div>"
        f"<div>{all_badges_html}</div>"
        "</div>"
        f"{multi_note}"
        "<p style='color:#64748b;font-size:12px;margin-top:16px;'>"
        "If you did not expect this access change, please contact the DRISHTI Security "
        "Auditor immediately.</p>"
        "</div>"
    )
    subject_portals = ", ".join(format_portal_label(p) for p in newly_assigned_portals)
    await send_webhook_email(
        email,
        f"DRISHTI Security — Portal Access Granted ({subject_portals})",
        html_body,
        settings,
    )


async def send_auditor_custom_email(
    email: str,
    full_name: str,
    subject: str,
    message: str,
    severity: str,
    sender_sub: str,
    settings: Settings,
    app_code: str | None = None,
) -> None:
    """Deliver a Security Auditor direct email as a normal, unboxed email via the webhook macro."""
    del severity, sender_sub  # Kept in signature for API compatibility; normal email signs as DRISHTI Security.
    safe_name = html.escape(full_name)
    safe_paragraphs = "<br/>".join(
        html.escape(line) for line in message.strip().splitlines()
    )
    ref_line = (
        f"<p style='margin:12px 0 0;color:#64748b;font-size:12px;'>Application Code: "
        f"<strong>{html.escape(app_code)}</strong></p>"
        if app_code
        else ""
    )

    html_body = (
        "<div style='font-family:sans-serif;color:#1e293b;font-size:14px;line-height:1.6;'>"
        f"<p style='margin:0 0 12px;'>Hello {safe_name},</p>"
        f"<p style='margin:0 0 16px;'>{safe_paragraphs}</p>"
        "<p style='margin:0;'>Regards,<br/>DRISHTI Security</p>"
        f"{ref_line}"
        "</div>"
    )
    await send_webhook_email(
        email,
        subject.strip(),
        html_body,
        settings,
        append_footer=False,
    )


async def send_direct_email_auto_ack(
    email: str,
    full_name: str,
    app_code: str,
    original_subject: str,
    settings: Settings,
) -> None:
    """Send an automated acknowledgement with the unique application code for direct-email replies."""
    safe_name = html.escape(full_name)
    safe_code = html.escape(app_code)
    safe_subj = html.escape(original_subject.strip())

    html_body = (
        "<div style='font-family:sans-serif;color:#1e293b;font-size:14px;line-height:1.6;'>"
        f"<p style='margin:0 0 12px;'>Hello {safe_name},</p>"
        f"<p style='margin:0 0 12px;'>We have received your reply regarding "
        f"<strong>{safe_subj}</strong> and logged it for the DRISHTI Security Auditor.</p>"
        f"<p style='margin:0 0 12px;'>Your unique Application Code is: "
        f"<strong>{safe_code}</strong></p>"
        "<p style='margin:0 0 12px;color:#475569;font-size:13px;'>"
        "Please keep this Application Code for your reference. This is an automated acknowledgement — "
        "do not reply to this email.</p>"
        "<p style='margin:0;'>Regards,<br/>DRISHTI Security</p>"
        "</div>"
    )
    await send_webhook_email(
        email,
        f"Re: {original_subject.strip()} [{app_code}] — Reply Received",
        html_body,
        settings,
        append_footer=False,
    )


async def send_password_reset_otp_email(
    email: str, full_name: str, code: str, settings: Settings
) -> None:
    """Deliver a 6-digit password-reset OTP using a dedicated security reset template."""
    safe_email = html.escape(email)
    safe_name = html.escape(full_name)
    safe_code = html.escape(code)
    ttl_minutes = max(1, settings.OTP_TTL_SECONDS // 60)
    html_body = (
        "<div style='font-family:sans-serif;max-width:500px;margin:auto;padding:24px;"
        "border:1px solid #fecaca;border-radius:12px;background:#fff;'>"
        "<div style='font-size:11px;font-weight:700;letter-spacing:1.2px;color:#b91c1c;"
        "text-transform:uppercase;margin-bottom:6px;'>Password Reset Request</div>"
        "<h2 style='margin:0 0 12px;color:#0f172a;'>DRISHTI Security</h2>"
        f"<p style='color:#334155;font-size:14px;'>Hello <strong>{safe_name}</strong>,</p>"
        f"<p style='color:#334155;font-size:14px;'>We received a request to reset the password "
        f"for your DRISHTI account (<strong>{safe_email}</strong>). Enter this 6-digit code to "
        "set a new password:</p>"
        f"<div style='font-size:28px;font-weight:700;letter-spacing:6px;padding:14px 18px;"
        f"background:#fef2f2;border:1px solid #fca5a5;border-radius:8px;text-align:center;"
        f"color:#b91c1c;margin:16px 0;font-family:monospace;user-select:all;-webkit-user-select:all;'>"
        f"<code style='font-family:monospace;user-select:all;-webkit-user-select:all;'>{safe_code}</code></div>"
        f"<p style='color:#64748b;font-size:11px;margin:0 0 10px;text-align:center;'>"
        "Click or tap the 6-digit code above to select and copy it.</p>"
        f"<p style='color:#64748b;font-size:12px;'>This password-reset code expires in "
        f"{ttl_minutes} minutes and can only be used once. If you did not request a password "
        "reset, do not share this code and alert your Security Auditor immediately.</p>"
        "</div>"
    )
    await send_webhook_email(
        email, "DRISHTI Security — Password Reset OTP", html_body, settings
    )


async def send_signup_otp_email(
    email: str, full_name: str, code: str, settings: Settings
) -> None:
    """Deliver a 6-digit email verification OTP during public signup."""
    safe_email = html.escape(email)
    safe_name = html.escape(full_name)
    safe_code = html.escape(code)
    ttl_minutes = max(1, settings.OTP_TTL_SECONDS // 60)
    html_body = (
        "<div style='font-family:sans-serif;max-width:500px;margin:auto;padding:24px;"
        "border:1px solid #bfdbfe;border-radius:12px;background:#fff;'>"
        "<div style='font-size:11px;font-weight:700;letter-spacing:1.2px;color:#1d4ed8;"
        "text-transform:uppercase;margin-bottom:6px;'>New Account Verification</div>"
        "<h2 style='margin:0 0 12px;color:#0f172a;'>DRISHTI Security</h2>"
        f"<p style='color:#334155;font-size:14px;'>Hello <strong>{safe_name}</strong>,</p>"
        f"<p style='color:#334155;font-size:14px;'>Enter the 6-digit code below to verify your "
        f"email address (<strong>{safe_email}</strong>) and complete your DRISHTI signup "
        "request:</p>"
        f"<div style='font-size:28px;font-weight:700;letter-spacing:6px;padding:14px 18px;"
        f"background:#eff6ff;border:1px solid #93c5fd;border-radius:8px;text-align:center;"
        f"color:#1d4ed8;margin:16px 0;font-family:monospace;user-select:all;-webkit-user-select:all;'>"
        f"<code style='font-family:monospace;user-select:all;-webkit-user-select:all;'>{safe_code}</code></div>"
        f"<p style='color:#64748b;font-size:11px;margin:0 0 10px;text-align:center;'>"
        "Click or tap the 6-digit code above to select and copy it.</p>"
        f"<p style='color:#64748b;font-size:12px;'>This verification code expires in "
        f"{ttl_minutes} minutes. After verification, your request will be reviewed by the "
        "Security Auditor.</p></div>"
    )
    await send_webhook_email(
        email, "DRISHTI Security — Verify Your Signup Email", html_body, settings
    )


async def send_auditor_password_change_otp_email(
    email: str, full_name: str, code: str, auditor_sub: str, settings: Settings
) -> None:
    """Send 6-digit OTP when Security Auditor initiates a password change for a user."""
    safe_email = html.escape(email)
    safe_name = html.escape(full_name)
    safe_auditor = html.escape(auditor_sub)
    safe_code = html.escape(code)
    ttl_minutes = max(1, settings.OTP_TTL_SECONDS // 60)
    html_body = (
        "<div style='font-family:sans-serif;max-width:500px;margin:auto;padding:24px;"
        "border:1px solid #fed7aa;border-radius:12px;background:#fff;'>"
        "<div style='font-size:11px;font-weight:700;letter-spacing:1.2px;color:#c2410c;"
        "text-transform:uppercase;margin-bottom:6px;'>Auditor-Initiated Password Change</div>"
        "<h2 style='margin:0 0 12px;color:#0f172a;'>DRISHTI Security</h2>"
        f"<p style='color:#334155;font-size:14px;'>Hello <strong>{safe_name}</strong>,</p>"
        f"<p style='color:#334155;font-size:14px;'>The Security Auditor "
        f"(<strong>{safe_auditor}</strong>) has initiated a password change for your "
        f"DRISHTI account (<strong>{safe_email}</strong>). Please use the 6-digit OTP below "
        "to verify this password change:</p>"
        f"<div style='font-size:28px;font-weight:700;letter-spacing:6px;padding:14px 18px;"
        f"background:#fff7ed;border:1px solid #fdba74;border-radius:8px;text-align:center;"
        f"color:#c2410c;margin:16px 0;font-family:monospace;user-select:all;-webkit-user-select:all;'>"
        f"<code style='font-family:monospace;user-select:all;-webkit-user-select:all;'>{safe_code}</code></div>"
        f"<p style='color:#64748b;font-size:11px;margin:0 0 10px;text-align:center;'>"
        "Click or tap the 6-digit code above to select and copy it.</p>"
        f"<p style='color:#64748b;font-size:12px;'>This verification code expires in "
        f"{ttl_minutes} minutes. If you did not expect this change, contact your Security "
        "Auditor immediately.</p></div>"
    )
    await send_webhook_email(
        email, "DRISHTI Security — Auditor Initiated Password Change", html_body, settings
    )


async def send_security_status_email(
    email: str,
    full_name: str,
    subject: str,
    heading: str,
    body_text: str,
    accent_hex: str,
    settings: Settings,
) -> None:
    """Send a security status notification email (cooldown, lock, unlock, revoke, restore)."""
    safe_name = html.escape(full_name)
    safe_heading = html.escape(heading)
    safe_body = html.escape(body_text)
    html_body = (
        "<div style='font-family:sans-serif;max-width:500px;margin:auto;padding:24px;"
        "border:1px solid #e2e8f0;border-radius:12px;background:#fff;'>"
        f"<div style='font-size:11px;font-weight:700;letter-spacing:1.2px;color:{accent_hex};"
        f"text-transform:uppercase;margin-bottom:6px;'>{safe_heading}</div>"
        "<h2 style='margin:0 0 12px;color:#0f172a;'>DRISHTI Security</h2>"
        f"<p style='color:#334155;font-size:14px;'>Hello <strong>{safe_name}</strong>,</p>"
        f"<p style='color:#334155;font-size:14px;'>{safe_body}</p>"
        "<p style='color:#64748b;font-size:12px;margin-top:16px;'>"
        "If you need assistance, please contact your DRISHTI Security Auditor."
        "</p></div>"
    )
    await send_webhook_email(email, subject, html_body, settings)


def mint_access_token(user: User, settings: Settings) -> tuple[str, int]:
    """Mint an HS256 JWT containing sub, role, iat, and exp."""
    now = datetime.now(timezone.utc)
    ttl_seconds = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    exp = now + timedelta(seconds=ttl_seconds)
    payload = {
        "sub": user.email,
        "role": user.role,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return token, ttl_seconds


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=256)
    password: str = Field(..., min_length=8, max_length=128)
    role: AllowedUserRole = "operator"

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("A valid email address is required.")
        return cleaned


class RegisterResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    role: str
    is_active: bool
    created_at: datetime


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=256)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("A valid email address is required.")
        return cleaned


class ResendOtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("A valid email address is required.")
        return cleaned


class VerifyOtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=256)
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("A valid email address is required.")
        return cleaned


class OtpSentResponse(BaseModel):
    status: Literal["otp_sent"] = "otp_sent"
    channel: Literal["email"] = "email"
    email: str


class VerifyOtpResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


async def _enforce_cooldown(user_id: str, settings: Settings, db: AsyncSession) -> None:
    latest = await db.scalar(
        select(EmailOtpChallenge)
        .where(EmailOtpChallenge.user_id == user_id)
        .order_by(EmailOtpChallenge.created_at.desc())
        .limit(1)
    )
    if latest is None:
        return
    elapsed = (utcnow() - _as_utc(latest.created_at)).total_seconds()
    if elapsed < settings.OTP_RESEND_COOLDOWN_SECONDS:
        retry_after = int(settings.OTP_RESEND_COOLDOWN_SECONDS - elapsed) + 1
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Please wait {retry_after}s before requesting another OTP.",
            headers={"Retry-After": str(retry_after)},
        )


@router.post("/register", response_model=RegisterResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: RegisterRequest,
    db: AsyncSession = Depends(get_db),
) -> RegisterResponse:
    """Register a new user with an Argon2-hashed password."""
    if payload.role == "admin":
        raise HTTPException(403, "Administrator access requires Security Auditor approval.")
    existing = await db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        )

    user = User(
        email=payload.email,
        password_hash=hash_user_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return RegisterResponse.model_validate(user)


@router.post("/login", response_model=OtpSentResponse)
async def login_user(
    payload: LoginRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OtpSentResponse:
    """Verify email and password, then dispatch a 6-digit email OTP."""
    user = await db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_user_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    await _enforce_cooldown(user.id, settings, db)

    code = generate_email_otp()
    challenge = EmailOtpChallenge(
        user_id=user.id,
        email=user.email,
        code_hash=compute_otp_hmac(user.id, code, settings.JWT_SECRET),
        expires_at=utcnow() + timedelta(seconds=settings.OTP_TTL_SECONDS),
    )
    db.add(challenge)
    await db.commit()

    await send_otp_email(user.email, code, settings)
    return OtpSentResponse(email=user.email)


@router.post("/resend-otp", response_model=OtpSentResponse)
async def resend_otp(
    payload: ResendOtpRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> OtpSentResponse:
    """Enforce resend cooldown, issue a fresh hashed OTP, and email it."""
    user = await db.scalar(select(User).where(User.email == payload.email))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active user not found.",
        )

    await _enforce_cooldown(user.id, settings, db)

    now = utcnow()
    unconsumed = (
        await db.scalars(
            select(EmailOtpChallenge).where(
                EmailOtpChallenge.user_id == user.id,
                EmailOtpChallenge.consumed_at.is_(None),
            )
        )
    ).all()
    for old in unconsumed:
        old.consumed_at = now

    code = generate_email_otp()
    challenge = EmailOtpChallenge(
        user_id=user.id,
        email=user.email,
        code_hash=compute_otp_hmac(user.id, code, settings.JWT_SECRET),
        expires_at=now + timedelta(seconds=settings.OTP_TTL_SECONDS),
    )
    db.add(challenge)
    await db.commit()

    await send_otp_email(user.email, code, settings)
    return OtpSentResponse(email=user.email)


@router.post("/verify-otp", response_model=VerifyOtpResponse)
async def verify_otp(
    payload: VerifyOtpRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> VerifyOtpResponse:
    """Verify the latest unconsumed email OTP and mint an HS256 access token."""
    user = await db.scalar(select(User).where(User.email == payload.email))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user or inactive account.",
        )

    challenge = await db.scalar(
        select(EmailOtpChallenge)
        .where(
            EmailOtpChallenge.user_id == user.id,
            EmailOtpChallenge.consumed_at.is_(None),
        )
        .order_by(EmailOtpChallenge.created_at.desc())
        .limit(1)
    )
    if challenge is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active OTP challenge found.",
        )

    now = utcnow()
    if _as_utc(challenge.expires_at) < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OTP has expired.",
        )

    if challenge.attempts >= settings.OTP_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum OTP verification attempts exceeded.",
        )

    expected_hash = compute_otp_hmac(user.id, payload.code, settings.JWT_SECRET)
    if not hmac.compare_digest(challenge.code_hash, expected_hash):
        challenge.attempts += 1
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid OTP code.",
        )

    challenge.consumed_at = now
    await db.commit()

    token, expires_in = mint_access_token(user, settings)
    return VerifyOtpResponse(access_token=token, expires_in=expires_in)
