#!/usr/bin/env python3
"""Generate scoped, non-production handoff .env files for CV and AI teammates."""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import re
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.config import Settings  # noqa: E402
from app.security import decode_jwt_token  # noqa: E402
from scripts.mint_tokens import load_dotenv_file, mint_jwt  # noqa: E402

DEFAULT_BACKEND_URLS = {
    "local": "http://localhost:8000",
    "staging": "https://staging-api.drishti.local",
}

PLACEHOLDER_PATTERNS = (
    "replace-with",
    "change-me",
    "changeme",
    "your-secret",
    "your_secret",
    "placeholder",
    "example",
    "dummy",
    "secret-key-here",
    "todo",
)

_PROD_URL_RE = re.compile(r"(^|[./-])prod(uction)?([./:-]|$)", re.IGNORECASE)


def is_placeholder_secret(secret: str) -> bool:
    """Return True if the JWT secret is empty, too short, or looks like a placeholder."""
    stripped = secret.strip()
    if len(stripped) < 16 or len(set(stripped)) <= 3:
        return True
    if (stripped.startswith("<") and stripped.endswith(">")) or (
        stripped.startswith("${") and stripped.endswith("}")
    ):
        return True
    lowered = stripped.lower()
    return any(pattern in lowered for pattern in PLACEHOLDER_PATTERNS)


def is_production_target(environment: str, backend_url: str) -> bool:
    """Return True if the runtime ENVIRONMENT or backend URL indicates production."""
    if environment.strip().lower() in {"prod", "production"}:
        return True
    return bool(_PROD_URL_RE.search(backend_url))


def validate_guardrails(
    *,
    secret: str | None,
    ttl_hours: float,
    environment: str,
    backend_url: str,
    allow_prod: bool,
) -> str:
    """Validate secret strength, TTL, and non-production guardrails."""
    if ttl_hours <= 0:
        raise SystemExit("ERROR: --ttl-hours must be greater than 0.")
    if not secret:
        raise SystemExit("ERROR: JWT_SECRET_KEY is not set in environment, .env, or --secret.")
    if is_placeholder_secret(secret):
        raise SystemExit(
            "ERROR: JWT_SECRET_KEY looks like a placeholder or is shorter than 16 characters. "
            "Set a strong random secret before generating handoff credentials."
        )
    if is_production_target(environment, backend_url) and not allow_prod:
        raise SystemExit(
            "ERROR: Refusing to generate handoff credentials against a production target "
            "(ENVIRONMENT or backend URL indicates production). Pass --allow-prod to override."
        )
    return secret


def _write_private_env_file(path: Path, lines: list[str]) -> None:
    """Write an env file with restrictive local permissions."""
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def generate_handoff(
    *,
    env_name: str,
    ttl_hours: float,
    backend_url: str,
    camera_id: str,
    zone_id: str,
    ollama_model: str,
    ai_timeout_seconds: int,
    output_dir: Path,
    secret: str,
    algorithm: str,
    issuer: str,
    audience: str,
) -> tuple[Path, Path]:
    """Mint scoped CV/AI tokens, verify them via app.security, and write handoff env files."""
    cv_role = "system"
    ai_role = "analyst"
    if "admin" in (cv_role, ai_role):
        raise SystemExit("ERROR: Handoff script must never mint an admin token.")

    ttl_seconds = int(ttl_hours * 3600)
    cv_sub = f"cv-mate-{env_name}"
    ai_sub = f"ai-mate-{env_name}"

    cv_token = mint_jwt(
        role=cv_role,
        sub=cv_sub,
        secret=secret,
        algorithm=algorithm,
        issuer=issuer,
        audience=audience,
        ttl_seconds=ttl_seconds,
    )
    ai_token = mint_jwt(
        role=ai_role,
        sub=ai_sub,
        secret=secret,
        algorithm=algorithm,
        issuer=issuer,
        audience=audience,
        ttl_seconds=ttl_seconds,
    )

    verification_settings = Settings(
        DATABASE_URL=os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///:memory:"),
        JWT_SECRET_KEY=secret,
        JWT_ALGORITHM=algorithm,
        JWT_ISSUER=issuer,
        JWT_AUDIENCE=audience,
    )
    decoded_cv = decode_jwt_token(cv_token, verification_settings)
    decoded_ai = decode_jwt_token(ai_token, verification_settings)
    if decoded_cv.role != cv_role or decoded_cv.sub != cv_sub:
        raise SystemExit("ERROR: CV token verification failed.")
    if decoded_ai.role != ai_role or decoded_ai.sub != ai_sub:
        raise SystemExit("ERROR: AI token verification failed.")

    output_dir.mkdir(parents=True, exist_ok=True)
    cv_path = output_dir / "cv-mate.env"
    ai_path = output_dir / "ai-mate.env"

    expires_at = (datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )

    _write_private_env_file(
        cv_path,
        [
            f"# DRISHTI CV Teammate Integration Env (env={env_name}, expires={expires_at})",
            "# Scope: role=system (POST /api/v1/events/ingest & frame relay only; non-admin)",
            "# Store locally in .env, NEVER commit this file, and rotate/expire after testing.",
            f"DRISHTI_BACKEND_URL={backend_url}",
            f"DRISHTI_SYSTEM_TOKEN={cv_token}",
            f"CAMERA_ID={camera_id}",
            f"ZONE_ID={zone_id}",
            f"AI_TIMEOUT_SECONDS={ai_timeout_seconds}",
        ],
    )

    _write_private_env_file(
        ai_path,
        [
            f"# DRISHTI AI Teammate Integration Env (env={env_name}, expires={expires_at})",
            "# Scope: role=analyst (POST /api/v1/ai/analyze & incident readback only; non-admin)",
            "# Store locally in .env, NEVER commit this file, and rotate/expire after testing.",
            f"DRISHTI_BACKEND_URL={backend_url}",
            f"DRISHTI_AI_TOKEN={ai_token}",
            f"OLLAMA_MODEL={ollama_model}",
            f"AI_TIMEOUT_SECONDS={ai_timeout_seconds}",
        ],
    )

    return cv_path, ai_path


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Generate scoped, gitignored handoff .env files for CV and AI teammates."
    )
    parser.add_argument(
        "--env",
        choices=("local", "staging"),
        default="local",
        help="Target integration environment (default: local).",
    )
    parser.add_argument(
        "--ttl-hours",
        type=float,
        default=24,
        help="Token TTL in hours (default: 24).",
    )
    parser.add_argument(
        "--backend-url",
        help="Override DRISHTI_BACKEND_URL (defaults to local/staging URL or env var).",
    )
    parser.add_argument(
        "--camera-id",
        default=os.environ.get("CAMERA_ID", "CAM-01"),
        help="Default CAMERA_ID for CV mate (default: CAM-01).",
    )
    parser.add_argument(
        "--zone-id",
        default=os.environ.get("ZONE_ID", "ZONE-A"),
        help="Default ZONE_ID for CV mate (default: ZONE-A).",
    )
    parser.add_argument(
        "--ollama-model",
        default="qwen2.5:3b",
        help="Default OLLAMA_MODEL for AI mate (default: qwen2.5:3b).",
    )
    parser.add_argument(
        "--ai-timeout-seconds",
        type=int,
        default=12,
        help="AI_TIMEOUT_SECONDS value for both mates (default: 12).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "handoff",
        help="Output directory for handoff env files (default: handoff/).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=REPO_ROOT / ".env",
        help="Path to backend .env file (default: .env).",
    )
    parser.add_argument(
        "--secret",
        help="JWT signing secret (defaults to JWT_SECRET_KEY from environment or .env).",
    )
    parser.add_argument(
        "--allow-prod",
        action="store_true",
        help="Explicitly allow running when ENVIRONMENT or backend URL indicates production.",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    load_dotenv_file(args.env_file)

    environment = os.environ.get("ENVIRONMENT", "development")
    backend_url = (
        args.backend_url
        or os.environ.get("DRISHTI_BACKEND_URL")
        or DEFAULT_BACKEND_URLS[args.env]
    )
    secret = validate_guardrails(
        secret=args.secret or os.environ.get("JWT_SECRET_KEY"),
        ttl_hours=args.ttl_hours,
        environment=environment,
        backend_url=backend_url,
        allow_prod=args.allow_prod,
    )

    algorithm = os.environ.get("JWT_ALGORITHM", "HS256")
    issuer = os.environ.get("JWT_ISSUER", "drishti-auth")
    audience = os.environ.get("JWT_AUDIENCE", "drishti-api")

    cv_path, ai_path = generate_handoff(
        env_name=args.env,
        ttl_hours=args.ttl_hours,
        backend_url=backend_url,
        camera_id=args.camera_id,
        zone_id=args.zone_id,
        ollama_model=args.ollama_model,
        ai_timeout_seconds=args.ai_timeout_seconds,
        output_dir=args.output_dir,
        secret=secret,
        algorithm=algorithm,
        issuer=issuer,
        audience=audience,
    )

    print(f"Generated CV handoff: {cv_path} (role=system, ttl={args.ttl_hours:g}h)")
    print(f"Generated AI handoff: {ai_path} (role=analyst, ttl={args.ttl_hours:g}h)")
    print("\nTeammate Handoff Checklist:")
    print("  1. Store your assigned values in your local .env file only.")
    print("  2. NEVER commit .env, handoff/, or *.handoff.env to git.")
    print("  3. Rotate JWT_SECRET_KEY and let these tokens expire after the integration test.")


if __name__ == "__main__":
    main()
