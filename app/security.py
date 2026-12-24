"""JWT authentication, RBAC dependencies, and HTTP security headers."""

from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from jwt import InvalidTokenError
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import Settings, get_settings
from app.schemas import Role, VALID_ROLES

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    """Verified caller identity extracted from Bearer JWT."""

    sub: str
    role: Role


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
    return AuthenticatedUser(sub=sub, role=role)


def get_current_user(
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
        return decode_jwt_token(credentials.credentials, settings)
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
        response.headers["Cache-Control"] = "no-store"
        return response
