"""Security and functional tests for strict evidence media upload/serve."""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi.testclient import TestClient

from tests.test_api import mint_token, sample_cv_event
from app.main import app


VALID_JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
VALID_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


def test_evidence_upload_blocks_php_and_disguised_scripts() -> None:
    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'cv-cam-01')}"}
    ev = sample_cv_event("evt-evid-sec-001")

    with TestClient(app) as client:
        assert client.post("/api/v1/events/ingest", json=ev, headers=sys_headers).status_code == 201

        malicious_cases = [
            ("shell.php", b"<?php system($_GET['cmd']); ?>", "application/x-httpd-php"),
            ("shell.php.jpg", VALID_JPEG, "image/jpeg"),
            ("fake.jpg", b"<?php echo 1; ?>", "image/jpeg"),
            ("xss.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml"),
            ("run.sh", b"#!/bin/sh\nid\n", "text/x-shellscript"),
            ("mismatch.png", VALID_JPEG, "image/png"),
        ]

        for filename, content, mime in malicious_cases:
            resp = client.post(
                "/api/v1/events/evt-evid-sec-001/evidence",
                files={"file": (filename, content, mime)},
                headers=sys_headers,
            )
            assert resp.status_code == 415, f"Expected 415 for {filename}, got {resp.status_code}"


def test_evidence_upload_accepts_valid_jpeg_and_mp4_and_serves() -> None:
    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'cv-cam-01')}"}
    op_headers = {"Authorization": f"Bearer {mint_token('operator', 'ops-01')}"}
    ev = sample_cv_event("evt-evid-ok-001")

    with TestClient(app) as client:
        assert client.post("/api/v1/events/ingest", json=ev, headers=sys_headers).status_code == 201

        r_jpg = client.post(
            "/api/v1/events/evt-evid-ok-001/evidence",
            files={"file": ("frame.jpg", VALID_JPEG, "image/jpeg")},
            headers=sys_headers,
        )
        assert r_jpg.status_code == 200
        assert r_jpg.json()["content_type"] == "image/jpeg"
        assert r_jpg.json()["evidence_uri"] == "/api/v1/events/evt-evid-ok-001/evidence"

        # Unauthorized GET returns 401
        assert client.get("/api/v1/events/evt-evid-ok-001/evidence").status_code == 401

        # Authorized GET returns JPEG with nosniff
        get_jpg = client.get("/api/v1/events/evt-evid-ok-001/evidence", headers=op_headers)
        assert get_jpg.status_code == 200
        assert get_jpg.content == VALID_JPEG
        assert get_jpg.headers["content-type"] == "image/jpeg"
        assert get_jpg.headers["x-content-type-options"] == "nosniff"

        # Overwrite with valid MP4
        r_mp4 = client.post(
            "/api/v1/events/evt-evid-ok-001/evidence",
            files={"file": ("clip.mp4", VALID_MP4, "video/mp4")},
            headers=sys_headers,
        )
        assert r_mp4.status_code == 200
        assert r_mp4.json()["content_type"] == "video/mp4"

        get_mp4 = client.get("/api/v1/events/evt-evid-ok-001/evidence", headers=op_headers)
        assert get_mp4.status_code == 200
        assert get_mp4.content == VALID_MP4
        assert get_mp4.headers["content-type"] == "video/mp4"


def test_supabase_evidence_signed_url_for_ingested_event(monkeypatch) -> None:
    """Ingested Supabase evidence_uri returns a short-lived signed URL for authorized users."""
    from fastapi.testclient import TestClient

    import app.main as main_mod
    from app.config import get_settings

    monkeypatch.setenv("SUPABASE_URL", "https://example-proj.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "sb-secret-service-role-key")
    monkeypatch.setenv("SUPABASE_EVIDENCE_BUCKET", "drishti-evidence")
    monkeypatch.setenv("SUPABASE_SIGNED_URL_TTL_SECONDS", "300")
    monkeypatch.setenv("AI_SERVICE_URL", "")
    get_settings.cache_clear()

    captured: dict[str, object] = {}

    class _FakeResp:
        status_code = 200
        text = "{}"

        def json(self):
            return {
                "signedURL": "/object/sign/drishti-evidence/perimeter_loitering/EVT-cam-gate-01-001.mp4?token=signed-jwt-token"
            }

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, headers=None, json=None):
            captured["url"] = url
            captured["headers"] = headers
            captured["json"] = json
            return _FakeResp()

    monkeypatch.setattr(main_mod.httpx, "AsyncClient", _FakeAsyncClient)

    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'cv-edge-node')}"}
    analyst_headers = {"Authorization": f"Bearer {mint_token('analyst', 'analyst-1')}"}
    sha = "b" * 64

    with TestClient(app) as client:
        ingest = client.post(
            "/api/v1/events/ingest",
            headers=sys_headers,
            json={
                "event_id": "EVT-cam-gate-01-001",
                "camera_id": "cam-gate-01",
                "event_type": "perimeter_loitering",
                "timestamp": "2026-12-30T12:00:00Z",
                "zone_id": "zone-north-gate",
                "duration_sec": 8.0,
                "confidence": 0.91,
                "evidence_uri": "drishti-evidence/perimeter_loitering/EVT-cam-gate-01-001.mp4",
                "evidence_sha256": sha,
            },
        )
        assert ingest.status_code == 201
        assert ingest.json()["evidence_sha256"] == sha

        # Unauthenticated request rejected
        assert client.get("/api/v1/events/EVT-cam-gate-01-001/evidence").status_code == 401

        # Authorized analyst receives signed playback URL JSON
        ev = client.get("/api/v1/events/EVT-cam-gate-01-001/evidence", headers=analyst_headers)
        assert ev.status_code == 200
        body = ev.json()
        assert body == {
            "event_id": "EVT-cam-gate-01-001",
            "evidence_available": True,
            "evidence_url": (
                "https://example-proj.supabase.co/storage/v1/object/sign/"
                "drishti-evidence/perimeter_loitering/EVT-cam-gate-01-001.mp4?token=signed-jwt-token"
            ),
            "expires_in": 300,
        }
        assert captured["url"] == (
            "https://example-proj.supabase.co/storage/v1/object/sign/"
            "drishti-evidence/perimeter_loitering/EVT-cam-gate-01-001.mp4"
        )
        assert captured["json"] == {"expiresIn": 300}
        assert captured["headers"] == {
            "apikey": "sb-secret-service-role-key",
            "Authorization": "Bearer sb-secret-service-role-key",
            "Content-Type": "application/json",
        }

    get_settings.cache_clear()


def test_evidence_storage_links():
    from app.main import _extract_supabase_object_path

    origin = "https://example.supabase.co"
    for kind in ("sign", "authenticated", "public"):
        url = f"{origin}/storage/v1/object/{kind}/clips/gate%201/clip.mp4?token=old"
        assert _extract_supabase_object_path(url, "clips", origin) == ("clips", "gate 1/clip.mp4")
    assert _extract_supabase_object_path("supabase://clips/gate/one.mp4", "clips") == ("clips", "gate/one.mp4")
    for invalid in ("supabase://private/file", "clips/../secret", "https://other.example/video"):
        assert _extract_supabase_object_path(invalid, "clips", origin) is None


def test_https_camera_clip_requires_auth_and_returns_direct_url():
    ev = sample_cv_event("evt-https-clip")
    ev["evidence_uri"] = "https://media.example.org/camera/one.mp4?version=2"
    with TestClient(app) as client:
        headers = {"Authorization": f"Bearer {mint_token('system', 'camera')}"}
        assert client.post("/api/v1/events/ingest", json=ev, headers=headers).status_code == 201
        path = "/api/v1/events/evt-https-clip/evidence"
        assert client.get(path).status_code == 401
        result = client.get(path, headers=headers).json()
        assert result["evidence_available"] and result["evidence_url"] == ev["evidence_uri"]
