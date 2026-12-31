"""JWT authentication, RBAC dependencies, and HTTP security headers."""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Callable

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import InvalidTokenError
from starlette.middleware.base import BaseHTTPMiddleware

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.db import BrowserSession, SecurityUser, get_db, utcnow
from app.config import Settings, get_settings
from app.schemas import Role, VALID_ROLES

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified caller identity extracted from Bearer JWT."""

    sub: str
    role: Role
    sid: str | None = None
    # Reuse the validated row only within this request (e.g. GET /auth/me).
    account: SecurityUser | None = field(default=None, repr=False, compare=False)


def decode_jwt_token(token: str, settings: Settings) -> AuthenticatedUser:
    """Decode and validate a JWT string against application settings."""
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        audience=settings.JWT_AUDIENCE,
        issuer=settings.JWT_ISSUER,
    )
    sub = payload.get("sub")
    role = payload.get("role")
    if not isinstance(sub, str) or not sub or role not in VALID_ROLES:
        raise InvalidTokenError("Token missing valid subject or role.")
    return AuthenticatedUser(sub=sub, role=role, sid=payload.get("sid"))


async def validate_access(token: str, settings: Settings, db: AsyncSession) -> AuthenticatedUser:
    """Check revocation on every browser request, including direct media URLs."""
    actor = decode_jwt_token(token, settings)
    if actor.sid is None:
        # Service credentials have no browser session. Retire pre-upgrade
        # dashboard JWTs so they cannot survive a password change.
        if actor.role != "system" and await db.scalar(
            select(SecurityUser.id).where(or_(SecurityUser.username == actor.sub, SecurityUser.email == actor.sub))
        ):
            raise InvalidTokenError("Sign in again.")
        return actor
    user = await db.scalar(
        select(SecurityUser).join(BrowserSession, BrowserSession.user_id == SecurityUser.id)
        .options(defer(SecurityUser.password_hash), defer(SecurityUser.password_salt), defer(SecurityUser.totp_secret))
        .where(BrowserSession.id == actor.sid, BrowserSession.expires_at > utcnow())
    )
    if (user is None or user.is_revoked or user.is_locked or user.approval_status != "approved"
            or user.username != actor.sub or user.role != actor.role):
        raise InvalidTokenError("Session no longer valid.")
    return replace(actor, account=user)


async def get_current_user(
    db: AsyncSession = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Validate Bearer JWT and return the authenticated user."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid authentication credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return await validate_access(credentials.credentials, settings, db)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def require_roles(*allowed_roles: Role) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """Build a FastAPI dependency enforcing RBAC role membership."""

    def _role_checker(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not authorized for this resource.",
            )
        return user

    return _role_checker


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach mandatory security headers to all HTTP responses."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path.startswith("/api/v1/auth/") and response.status_code == 200:
            response.headers["X-Dashboard-Reads"] = request.app.state.dashboard_reads
        response.headers["Cache-Control"] = "no-store"
        return response


_PBKDF2_ITERATIONS = 120_000


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Hash a password with a random 16-byte hex salt using PBKDF2-HMAC-SHA256."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        actual_salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    )
    return digest.hex(), actual_salt


def verify_password(password: str, expected_hash: str, salt: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    computed_hash, _ = hash_password(password, salt=salt)
    return hmac.compare_digest(computed_hash, expected_hash)


def generate_otp_code() -> str:
    """Generate a cryptographically random 6-digit OTP code."""
    return f"{secrets.randbelow(900000) + 100000:06d}"


def hash_otp(challenge_id: str, otp_code: str) -> str:
    """Compute a deterministic SHA-256 digest binding an OTP code to its challenge ID."""
    return hashlib.sha256(f"{challenge_id}:{otp_code}".encode("utf-8")).hexdigest()


def mask_contact(target: str) -> str:
    """Mask an email address or phone number for safe display in OTP prompts."""
    cleaned = target.strip()
    if "@" in cleaned:
        local, domain = cleaned.split("@", 1)
        if len(local) <= 2:
            return f"{local[0]}***@{domain}"
        return f"{local[:2]}***@{domain}"
    if len(cleaned) <= 4:
        return "***"
    return f"{cleaned[:2]}***{cleaned[-2:]}"


def mint_jwt_token(
    sub: str,
    role: Role,
    settings: Settings,
    expires_hours: int = 8,
    session: BrowserSession | None = None,
) -> tuple[str, datetime]:
    """Issue a signed JWT for an authenticated user."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(hours=expires_hours)
    payload = {
        "sub": sub,
        "role": role,
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    if session is not None:
        deadline = session.expires_at
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=timezone.utc)
        expires_at = min(expires_at, deadline)
        payload.update(sid=session.id, exp=int(expires_at.timestamp()))
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, expires_at
