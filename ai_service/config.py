"""Typed environment configuration for the DRISHTI AI/ML & OSINT service."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_ENV_FILE = Path(__file__).resolve().parent / ".env"


class AIServiceSettings(BaseSettings):
    """Runtime settings loaded from environment variables or ai_service/.env.

    No secrets or credentials are hardcoded here. Ollama model selection is
    intentionally deferred to Phase 7.
    """

    model_config = SettingsConfigDict(
        env_file=_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    AI_SERVICE_HOST: str = "127.0.0.1"
    AI_SERVICE_PORT: int = Field(default=8001, ge=1, le=65535)
    LOG_LEVEL: str = "INFO"

    # Model metadata echoed in AIAnalyzeResponse (v1.0 remains registered for audit/rollback)
    AI_MODEL_NAME: str = Field(default="drishti-behavioral-llm", min_length=1, max_length=128)
    AI_SYSTEM_PROMPT_VERSION: str = Field(default="v1.2", min_length=1, max_length=64)
    # Configurable deterministic scoring policy ("provisional-v0.2" default for safe rollback;
    # set "phase24f-combined-v1" via environment/.env to activate Phase 24F).
    AI_SCORING_POLICY_VERSION: str = Field(default="provisional-v0.2", min_length=1, max_length=64)

    # Mandatory human-review thresholds (aligned with backend app/config.py)
    HIGH_RISK_THREAT_THRESHOLD: float = Field(default=70.0, ge=0.0, le=100.0)
    LOW_CONFIDENCE_THRESHOLD: float = Field(default=0.6, ge=0.0, le=1.0)

    # Operator-approved, local-only contextual configuration. No inferred zone risk.
    AI_ZONE_RISK_MAP: dict[str, tuple[str, Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]]] = Field(default_factory=dict)
    AI_ZONE_AREA_SQM_MAP: dict[str, Annotated[float, Field(gt=0, allow_inf_nan=False)]] = Field(default_factory=dict)
    AI_LIGHTING_RISK_MAP: dict[str, Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]] = Field(default_factory=dict)
    # Optional operator-approved camera geographical metadata (never fabricated).
    AI_CAMERA_LOCATION_MAP: dict[str, dict[str, Any]] = Field(default_factory=dict)

    # Local Ollama configuration
    OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
    OLLAMA_MODEL: str = ""
    OLLAMA_TIMEOUT_SECONDS: float = Field(default=4.0, gt=0.0)
    OLLAMA_WARMUP_ON_STARTUP: bool = True
    OLLAMA_WARMUP_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0.0)
    OLLAMA_NUM_CTX: int = Field(default=2048, ge=256)
    OLLAMA_NUM_PREDICT: int = Field(default=350, ge=16)
    OLLAMA_TEMPERATURE: float = Field(default=0.0, ge=0.0, le=2.0)
    OLLAMA_KEEP_ALIVE: str = "15m"
    # Single-GPU concurrency guard (prevents VRAM thrash on 8 GB RTX 5050)
    AI_MAX_CONCURRENT_INFERENCE: int = Field(default=1, ge=1, le=16)
    # Bounded queue & end-to-end service-side deadline (reserves ~0.8s network headroom inside backend 5.0s timeout)
    AI_REQUEST_DEADLINE_SECONDS: float = Field(default=4.2, gt=0.0)
    AI_MAX_QUEUE_DEPTH: int = Field(default=8, ge=1, le=64)
    # Phase 20: at most 1 corrective retry when validation fails & budget permits
    AI_MAX_NARRATIVE_RETRIES: int = Field(default=1, ge=0, le=1)
    AI_MIN_RETRY_BUDGET_SECONDS: float = Field(default=1.6, ge=0.0)
    # Phase 22A/22B: fail-fast post-queue threshold (0.0 disables for legacy callers/tests)
    AI_MIN_INFERENCE_BUDGET_SECONDS: float = Field(default=0.0, ge=0.0)
    # Phase 26: optional async background A4 PDF reporting (strictly decoupled from 4.2s /analyze deadline)
    AI_PDF_ENABLED: bool = False
    AI_PDF_REPORTS_DIR: str = Field(
        default_factory=lambda: str(Path(__file__).resolve().parent / "data" / "reports_pdf")
    )


@lru_cache
def get_settings() -> AIServiceSettings:
    """Return cached settings instance for the AI service."""
    return AIServiceSettings()
