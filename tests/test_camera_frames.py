"""Tests for live camera frame relay endpoints and /ws/alerts frame_update broadcast."""

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import sys

from fastapi.testclient import TestClient
import jwt

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

TEST_DB_PATH = ROOT_DIR / "tests" / "test_drishti.sqlite3"
TEST_JWT_SECRET = "test-only-jwt-secret-key-at-least-32-chars"

os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{TEST_DB_PATH}")
os.environ.setdefault("JWT_SECRET_KEY", TEST_JWT_SECRET)
os.environ.setdefault("JWT_ALGORITHM", "HS256")
os.environ.setdefault("JWT_ISSUER", "drishti-auth")
os.environ.setdefault("JWT_AUDIENCE", "drishti-api")

from app.main import app, frame_store  # noqa: E402


def mint_token(role: str, sub: str = "test-user") -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "role": role,
            "iss": os.environ["JWT_ISSUER"],
            "aud": os.environ["JWT_AUDIENCE"],
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=15)).timestamp()),
        },
        os.environ["JWT_SECRET_KEY"],
        algorithm=os.environ["JWT_ALGORITHM"],
    )


def test_frame_upload_get_and_ws_broadcast() -> None:
    frame_store.clear()
    sys_token = mint_token("system", sub="edge-node-01")
    op_token = mint_token("operator", sub="ops-01")
    jpeg_bytes = b"\xff\xd8\xff\xe0MOCKJPEGDATA\xff\xd9"
    expected_sha = hashlib.sha256(jpeg_bytes).hexdigest()

    with TestClient(app) as client:
        # Unauthenticated GET is rejected
        unauth = client.get("/api/v1/cameras/CAM-MOBILE-01/frame")
        assert unauth.status_code == 401

        # Missing frame returns 404
        missing = client.get(
            "/api/v1/cameras/CAM-MOBILE-01/frame",
            headers={"Authorization": f"Bearer {op_token}"},
        )
        assert missing.status_code == 404

        with client.websocket_connect(f"/ws/alerts?token={op_token}") as ws:
            up = client.post(
                "/api/v1/cameras/CAM-MOBILE-01/frame?fps=2.0",
                content=jpeg_bytes,
                headers={
                    "Authorization": f"Bearer {sys_token}",
                    "Content-Type": "image/jpeg",
                },
            )
            assert up.status_code == 200
            body = up.json()
            assert body["status"] == "accepted"
            assert body["camera_id"] == "CAM-MOBILE-01"
            assert body["evidence_sha256"] == expected_sha

            ws_msg = ws.receive_json()
            assert ws_msg["type"] == "frame_update"
            assert ws_msg["camera_id"] == "CAM-MOBILE-01"
            assert ws_msg["evidence_sha256"] == expected_sha
            assert ws_msg["fps"] == 2.0

        get_res = client.get(
            "/api/v1/cameras/CAM-MOBILE-01/frame",
            headers={"Authorization": f"Bearer {op_token}"},
        )
        assert get_res.status_code == 200
        assert get_res.headers["content-type"].startswith("image/jpeg")
        assert get_res.headers["x-evidence-sha256"] == expected_sha
        assert get_res.content == jpeg_bytes


def test_frame_upload_base64_json() -> None:
    frame_store.clear()
    sys_token = mint_token("system", sub="edge-node-01")
    op_token = mint_token("operator", sub="ops-01")
    raw_bytes = b"\xff\xd8\xff\xe0BASE64JPEG\xff\xd9"
    b64_data = "data:image/jpeg;base64," + base64.b64encode(raw_bytes).decode()

    with TestClient(app) as client:
        up = client.post(
            "/api/v1/cameras/CAM-MOBILE-01/frame",
            json={"image_base64": b64_data, "fps": 1.5},
            headers={"Authorization": f"Bearer {sys_token}"},
        )
        assert up.status_code == 200
        get_res = client.get(f"/api/v1/cameras/CAM-MOBILE-01/frame?token={op_token}")
        assert get_res.status_code == 200
        assert get_res.content == raw_bytes
