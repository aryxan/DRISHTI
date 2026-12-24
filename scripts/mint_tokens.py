#!/usr/bin/env python3
"""Mint short-lived development JWTs for DRISHTI RBAC roles."""

import argparse
import os
from pathlib import Path
import time

import jwt

ROLES = ("admin", "operator", "analyst", "viewer", "system")


def load_dotenv_file(env_path: Path) -> None:
    """Populate missing os.environ values from a local .env file."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def mint_jwt(
    *,
    role: str,
    sub: str,
    secret: str,
    algorithm: str,
    issuer: str,
    audience: str,
    ttl_seconds: int,
) -> str:
    """Create a signed JWT for the specified role."""
    now = int(time.time())
    payload = {
        "sub": sub,
        "role": role,
        "iss": issuer,
        "aud": audience,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    return jwt.encode(payload, secret, algorithm=algorithm)


def main() -> None:
    parser = argparse.ArgumentParser(description="Mint JWTs for DRISHTI roles.")
    parser.add_argument("--role", choices=ROLES, help="Mint token for a single role.")
    parser.add_argument("--sub", help="Custom subject (defaults to dev-<role>).")
    parser.add_argument(
        "--secret",
        help="JWT signing secret (defaults to JWT_SECRET_KEY from environment or .env).",
    )
    parser.add_argument(
        "--ttl",
        type=int,
        default=604800,
        help="Token TTL in seconds (default: 604800 = 7 days).",
    )
    parser.add_argument(
        "--days",
        type=int,
        help="Token TTL in days (overrides --ttl if provided).",
    )
    parser.add_argument(
        "--raw",
        action="store_true",
        help="Print only the raw token without the '<role>: ' prefix (requires --role).",
    )
    parser.add_argument(
        "--env-file",
        type=Path,
        default=Path(__file__).resolve().parent.parent / ".env",
        help="Path to .env file.",
    )
    args = parser.parse_args()

    if args.raw and not args.role:
        raise SystemExit("ERROR: --raw requires --role to be specified.")

    load_dotenv_file(args.env_file)
    secret = args.secret or os.environ.get("JWT_SECRET_KEY")
    if not secret:
        raise SystemExit("ERROR: JWT_SECRET_KEY is not set in environment, .env, or --secret.")

    ttl_seconds = args.days * 86400 if args.days is not None else args.ttl
    algorithm = os.environ.get("JWT_ALGORITHM", "HS256")
    issuer = os.environ.get("JWT_ISSUER", "drishti-auth")
    audience = os.environ.get("JWT_AUDIENCE", "drishti-api")

    target_roles = (args.role,) if args.role else ROLES
    for role in target_roles:
        sub = args.sub or f"dev-{role}"
        token = mint_jwt(
            role=role,
            sub=sub,
            secret=secret,
            algorithm=algorithm,
            issuer=issuer,
            audience=audience,
            ttl_seconds=ttl_seconds,
        )
        print(token if args.raw else f"{role}: {token}")


if __name__ == "__main__":
    main()
