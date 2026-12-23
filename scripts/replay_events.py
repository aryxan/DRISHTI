#!/usr/bin/env python3
"""Replay/smoke script for DRISHTI behavioral ingest, privacy guard, and AI analyze."""

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import uuid

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.mint_tokens import load_dotenv_file, mint_jwt  # noqa: E402


def build_event(event_id: str, *, include_biometric: bool = False) -> dict:
    """Build a sample CVEventIn payload."""
    metadata: dict = {"track_count": 2, "posture": "standing"}
    if include_biometric:
        metadata["aadhaar_number"] = "1234-5678-9012"
    return {
        "event_id": event_id,
        "camera_id": "cam-gate-01",
        "event_type": "perimeter_loitering",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "zone_id": "zone-north-gate",
        "duration_sec": 35.0,
        "confidence": 0.92,
        "evidence_uri": f"s3://drishti-evidence/cam-gate-01/{event_id}.mp4",
        "evidence_sha256": "c" * 64,
        "metadata": metadata,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay sample events against DRISHTI API.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Backend base URL.")
    parser.add_argument(
        "--env-file",
        type=Path,
        default=ROOT_DIR / ".env",
        help="Path to .env file.",
    )
    args = parser.parse_args()

    load_dotenv_file(args.env_file)
    secret = os.environ.get("JWT_SECRET_KEY")
    if not secret:
        raise SystemExit("ERROR: JWT_SECRET_KEY is not set in environment or .env.")

    algorithm = os.environ.get("JWT_ALGORITHM", "HS256")
    issuer = os.environ.get("JWT_ISSUER", "drishti-auth")
    audience = os.environ.get("JWT_AUDIENCE", "drishti-api")

    sys_tok = mint_jwt(
        role="system",
        sub="replay-cv",
        secret=secret,
        algorithm=algorithm,
        issuer=issuer,
        audience=audience,
        ttl_seconds=600,
    )
    analyst_tok = mint_jwt(
        role="analyst",
        sub="replay-analyst",
        secret=secret,
        algorithm=algorithm,
        issuer=issuer,
        audience=audience,
        ttl_seconds=600,
    )

    event_id = f"replay-{uuid.uuid4().hex[:10]}"
    base = args.base_url.rstrip("/")

    with httpx.Client(timeout=10.0) as client:
        # 1. Health check
        health = client.get(f"{base}/health")
        health.raise_for_status()
        print("[1/5] /health ->", health.status_code, health.json())

        # 2. Initial ingest (201 created)
        ev = build_event(event_id)
        r1 = client.post(
            f"{base}/api/v1/events/ingest",
            headers={"Authorization": f"Bearer {sys_tok}"},
            json=ev,
        )
        assert r1.status_code == 201, f"Expected 201, got {r1.status_code}: {r1.text}"
        d1 = r1.json()
        print("[2/5] First ingest ->", r1.status_code, d1)

        # 3. Duplicate ingest (201 duplicate, same incident_id)
        r2 = client.post(
            f"{base}/api/v1/events/ingest",
            headers={"Authorization": f"Bearer {sys_tok}"},
            json=ev,
        )
        assert r2.status_code == 201, f"Expected 201, got {r2.status_code}: {r2.text}"
        d2 = r2.json()
        assert d2["status"] == "duplicate" and d2["incident_id"] == d1["incident_id"]
        print("[3/5] Duplicate ingest ->", r2.status_code, d2)

        # 4. Biometric privacy rejection (422)
        bad_ev = build_event(f"{event_id}-bio", include_biometric=True)
        r_bio = client.post(
            f"{base}/api/v1/events/ingest",
            headers={"Authorization": f"Bearer {sys_tok}"},
            json=bad_ev,
        )
        assert r_bio.status_code == 422, f"Expected 422, got {r_bio.status_code}: {r_bio.text}"
        print("[4/5] Privacy guard (biometric rejected) ->", r_bio.status_code)

        # 5. AI analyze (happy path if AI service is up, or safe fallback)
        r_ai = client.post(
            f"{base}/api/v1/ai/analyze",
            headers={"Authorization": f"Bearer {analyst_tok}"},
            json={
                "incident_id": d1["incident_id"],
                "event_ids": [event_id],
                "osint_context": [],
                "camera_context": {"camera_id": "cam-gate-01", "zone_id": "zone-north-gate"},
                "requested_output": ["summary", "threat_score", "reason_codes"],
            },
        )
        assert r_ai.status_code == 200, f"Expected 200, got {r_ai.status_code}: {r_ai.text}"
        ai_data = r_ai.json()
        mode = "fallback" if ai_data["model_name"] == "fallback" else "live-ai"
        print(
            f"[5/5] AI analyze ({mode}) ->",
            r_ai.status_code,
            f"threat_score={ai_data['threat_score']}",
            f"human_review_required={ai_data['human_review_required']}",
            f"reason_codes={ai_data['reason_codes']}",
        )


if __name__ == "__main__":
    main()
