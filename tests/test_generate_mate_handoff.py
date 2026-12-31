"""Tests for scripts/generate_mate_handoff.py."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import jwt
import pytest

from app.config import Settings
from app.security import decode_jwt_token
from scripts.generate_mate_handoff import (
    is_placeholder_secret,
    is_production_target,
    validate_guardrails,
)

SCRIPT_PATH = REPO_ROOT / "scripts" / "generate_mate_handoff.py"
STRONG_TEST_SECRET = "test-only-random-9f3a8c71e2b4d605a1b2c3d4"


def _parse_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        k, v = stripped.split("=", 1)
        values[k.strip()] = v.strip()
    return values


def test_gitignore_covers_handoff_artifacts() -> None:
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "handoff/" in gitignore
    assert "*.handoff.env" in gitignore


def test_placeholder_and_production_detection() -> None:
    assert is_placeholder_secret("replace-with-a-random-secret-key-at-least-32-chars")
    assert is_placeholder_secret("short")
    assert is_placeholder_secret("<insert-secret-here>")
    assert not is_placeholder_secret(STRONG_TEST_SECRET)

    assert is_production_target("production", "http://localhost:8000")
    assert is_production_target("development", "https://prod.drishti.internal")
    assert not is_production_target("staging", "https://staging-api.drishti.local")


def test_guardrails_refuse_placeholder_and_prod_without_flag() -> None:
    with pytest.raises(SystemExit, match="placeholder"):
        validate_guardrails(
            secret="replace-with-a-random-secret-key-at-least-32-chars",
            ttl_hours=24,
            environment="development",
            backend_url="http://localhost:8000",
            allow_prod=False,
        )

    with pytest.raises(SystemExit, match="production"):
        validate_guardrails(
            secret=STRONG_TEST_SECRET,
            ttl_hours=24,
            environment="production",
            backend_url="http://localhost:8000",
            allow_prod=False,
        )

    assert (
        validate_guardrails(
            secret=STRONG_TEST_SECRET,
            ttl_hours=24,
            environment="production",
            backend_url="https://prod.drishti.internal",
            allow_prod=True,
        )
        == STRONG_TEST_SECRET
    )


def test_cli_generates_scoped_env_files_and_checklist(tmp_path: Path) -> None:
    out_dir = tmp_path / "handoff"
    env_file = tmp_path / "empty.env"
    env_file.write_text("", encoding="utf-8")

    proc = subprocess.run(
        [
            sys.executable,
            str(SCRIPT_PATH),
            "--env",
            "staging",
            "--ttl-hours",
            "12",
            "--backend-url",
            "https://staging-api.drishti.local",
            "--output-dir",
            str(out_dir),
            "--env-file",
            str(env_file),
            "--secret",
            STRONG_TEST_SECRET,
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    cv_file = out_dir / "cv-mate.env"
    ai_file = out_dir / "ai-mate.env"
    assert cv_file.exists()
    assert ai_file.exists()

    cv_env = _parse_env(cv_file)
    ai_env = _parse_env(ai_file)

    assert cv_env["DRISHTI_BACKEND_URL"] == "https://staging-api.drishti.local"
    assert cv_env["CAMERA_ID"] == "CAM-01"
    assert cv_env["ZONE_ID"] == "ZONE-A"
    assert cv_env["AI_TIMEOUT_SECONDS"] == "12"
    assert "DRISHTI_SYSTEM_TOKEN" in cv_env

    assert ai_env["DRISHTI_BACKEND_URL"] == "https://staging-api.drishti.local"
    assert ai_env["OLLAMA_MODEL"] == "qwen2.5:3b"
    assert ai_env["AI_TIMEOUT_SECONDS"] == "12"
    assert "DRISHTI_AI_TOKEN" in ai_env

    settings = Settings(
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        JWT_SECRET_KEY=STRONG_TEST_SECRET,
    )
    cv_user = decode_jwt_token(cv_env["DRISHTI_SYSTEM_TOKEN"], settings)
    ai_user = decode_jwt_token(ai_env["DRISHTI_AI_TOKEN"], settings)

    assert cv_user.role == "system"
    assert ai_user.role == "analyst"
    assert cv_user.role != "admin"
    assert ai_user.role != "admin"

    cv_claims = jwt.decode(
        cv_env["DRISHTI_SYSTEM_TOKEN"],
        STRONG_TEST_SECRET,
        algorithms=["HS256"],
        audience="drishti-api",
        issuer="drishti-auth",
    )
    assert cv_claims["exp"] - cv_claims["iat"] == 12 * 3600

    # Checklist printed, secrets/tokens NOT leaked to stdout
    assert "Teammate Handoff Checklist:" in proc.stdout
    assert STRONG_TEST_SECRET not in proc.stdout
    assert cv_env["DRISHTI_SYSTEM_TOKEN"] not in proc.stdout
    assert ai_env["DRISHTI_AI_TOKEN"] not in proc.stdout
