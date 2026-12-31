"""Application configuration loaded from environment variables."""

from functools import lru_cache
import json
import os
from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def parse_cors_origins(raw: str) -> list[str]:
    """Parse CORS_ORIGINS from a comma-separated string or JSON array."""
    stripped = raw.strip()
    if not stripped:
        return []

    if stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
            candidates = [str(item) for item in parsed] if isinstance(parsed, list) else stripped.split(",")
        except json.JSONDecodeError:
            candidates = stripped.split(",")
    else:
        candidates = stripped.split(",")

    origins: list[str] = []
    for item in candidates:
        cleaned = item.strip().strip("\"'").strip()
        if cleaned != "/":
            cleaned = cleaned.rstrip("/")
        if cleaned:
            origins.append(cleaned)
    return origins


class Settings(BaseSettings):
    """Runtime settings for the DRISHTI backend service."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "DRISHTI Backend"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    # Database (PostgreSQL asyncpg in runtime; sqlite+aiosqlite supported for tests)
    DATABASE_URL: str = Field(..., min_length=1)

    # JWT Authentication (no hardcoded secret; supports JWT_SECRET or JWT_SECRET_KEY)
    JWT_SECRET: str = ""
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "drishti-auth"
    JWT_AUDIENCE: str = "drishti-api"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Email-only OTP Configuration (read from environment)
    OTP_WEBHOOK_URL: str = ""
    OTP_WEBHOOK_SECRET: str = ""
    OTP_TTL_SECONDS: int = 300
    OTP_MAX_ATTEMPTS: int = 5
    OTP_RESEND_COOLDOWN_SECONDS: int = 60

    @model_validator(mode="after")
    def _sync_jwt_secrets(self) -> "Settings":
        if self.JWT_SECRET_KEY and self.JWT_SECRET_KEY != self.JWT_SECRET:
            resolved = self.JWT_SECRET_KEY.strip()
        else:
            resolved = (self.JWT_SECRET or self.JWT_SECRET_KEY).strip()
        if len(resolved) < 16:
            raise ValueError("JWT_SECRET (or JWT_SECRET_KEY) must be at least 16 characters.")
        self.JWT_SECRET = resolved
        self.JWT_SECRET_KEY = resolved
        return self

    # AI Service integration
    AI_SERVICE_URL: str = "http://localhost:8001"
    AI_SERVICE_TOKEN: str = ""
    AI_TIMEOUT_SECONDS: float = 35.0
    AI_SYSTEM_PROMPT_VERSION: str = "v1.0"

    # Risk & confidence thresholds forcing human review
    HIGH_RISK_THREAT_THRESHOLD: float = 70.0
    LOW_CONFIDENCE_THRESHOLD: float = 0.6

    # Supabase private evidence storage (credentials read from env; never expose to frontend)
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_SECRET_KEY: str = ""
    SUPABASE_EVIDENCE_BUCKET: str = "drishti-evidence"
    SUPABASE_SIGNED_URL_TTL_SECONDS: int = 300

    @model_validator(mode="after")
    def _sync_supabase_keys(self) -> "Settings":
        self.SUPABASE_URL = self.SUPABASE_URL.strip().rstrip("/")
        resolved = (self.SUPABASE_SERVICE_ROLE_KEY or self.SUPABASE_SECRET_KEY).strip()
        self.SUPABASE_SERVICE_ROLE_KEY = resolved
        self.SUPABASE_SECRET_KEY = resolved
        self.SUPABASE_EVIDENCE_BUCKET = self.SUPABASE_EVIDENCE_BUCKET.strip() or "drishti-evidence"
        return self

    # Comma-separated allowed CORS & WebSocket origins
    CORS_ORIGINS: str = (
        "http://localhost:3000,http://localhost:5173,"
        "http://127.0.0.1:3000,http://127.0.0.1:5173"
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Return parsed list of allowed CORS/WebSocket origins."""
        return parse_cors_origins(self.CORS_ORIGINS)


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
