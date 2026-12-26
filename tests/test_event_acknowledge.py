"""Tests for POST /api/v1/events/{event_id}/acknowledge."""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from fastapi.testclient import TestClient

from tests.test_api import mint_token, sample_cv_event
from app.main import app


def test_acknowledge_event_by_event_id_and_incident_id_and_ws_broadcast() -> None:
    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'cv-cam-01')}"}
    op_token = mint_token("operator", "ops-lead")
    op_headers = {"Authorization": f"Bearer {op_token}"}
    viewer_headers = {"Authorization": f"Bearer {mint_token('viewer', 'viewer-01')}"}

    ev = sample_cv_event("evt-ack-001")
    with TestClient(app) as client:
        ingest_resp = client.post("/api/v1/events/ingest", json=ev, headers=sys_headers)
        assert ingest_resp.status_code == 201
        incident_id = ingest_resp.json()["incident_id"]

        # 401 without token
        assert client.post("/api/v1/events/evt-ack-001/acknowledge").status_code == 401

        # 403 for viewer and system
        assert (
            client.post("/api/v1/events/evt-ack-001/acknowledge", headers=viewer_headers).status_code
            == 403
        )
        assert (
            client.post("/api/v1/events/evt-ack-001/acknowledge", headers=sys_headers).status_code
            == 403
        )

        # 404 for unknown event
        assert (
            client.post("/api/v1/events/evt-does-not-exist/acknowledge", headers=op_headers).status_code
            == 404
        )

        # 200 without body + WS broadcast
        with client.websocket_connect(f"/ws/alerts?token={op_token}") as ws:
            ack_resp = client.post("/api/v1/events/evt-ack-001/acknowledge", headers=op_headers)
            assert ack_resp.status_code == 200
            body = ack_resp.json()
            assert body["status"] == "acknowledged"
            assert body["event_id"] == "evt-ack-001"
            assert body["incident_id"] == incident_id
            assert body["acknowledged_by"] == "ops-lead"

            ws_msg = ws.receive_json()
            assert ws_msg["type"] == "incident_updated"
            assert ws_msg["event_id"] == "evt-ack-001"
            assert ws_msg["status"] == "acknowledged"

        # Also works when addressed by incident.id with optional JSON body
        ack_by_inc = client.post(
            f"/api/v1/events/{incident_id}/acknowledge",
            json={"acknowledged_by": "shift-commander", "notes": "Patrol dispatched"},
            headers=op_headers,
        )
        assert ack_by_inc.status_code == 200
        assert ack_by_inc.json()["acknowledged_by"] == "shift-commander"
        assert ack_by_inc.json()["notes"] == "Patrol dispatched"

        # OpenAPI includes route
        openapi = app.openapi()
        assert "/api/v1/events/{event_id}/acknowledge" in openapi["paths"]
        assert "post" in openapi["paths"]["/api/v1/events/{event_id}/acknowledge"]
        assert "/api/v1/incidents/{incident_id}/status" in openapi["paths"]
        assert "post" in openapi["paths"]["/api/v1/incidents/{incident_id}/status"]


def test_update_incident_status_persists_and_broadcasts() -> None:
    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'cv-cam-02')}"}
    op_token = mint_token("operator", "ops-lead")
    op_headers = {"Authorization": f"Bearer {op_token}"}

    ev = sample_cv_event("evt-status-001")
    with TestClient(app) as client:
        ingest_resp = client.post("/api/v1/events/ingest", json=ev, headers=sys_headers)
        assert ingest_resp.status_code == 201
        incident_id = ingest_resp.json()["incident_id"]

        assert (
            client.post(
                "/api/v1/incidents/missing-id/status",
                json={"status": "investigating"},
                headers=op_headers,
            ).status_code
            == 404
        )

        with client.websocket_connect(f"/ws/alerts?token={op_token}") as ws:
            upd_resp = client.post(
                f"/api/v1/incidents/{incident_id}/status",
                json={"status": "investigating", "notes": "Checking camera feed"},
                headers=op_headers,
            )
            assert upd_resp.status_code == 200
            body = upd_resp.json()
            assert body["status"] == "investigating"
            assert body["incident_id"] == incident_id
            assert body["updated_by"] == "ops-lead"

            ws_msg = ws.receive_json()
            assert ws_msg["type"] == "incident_updated"
            assert ws_msg["incident_id"] == incident_id
            assert ws_msg["status"] == "investigating"
