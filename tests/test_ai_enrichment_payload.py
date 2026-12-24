"""Tests verifying full stored incident payload is sent to AI service on ingest & analyze."""

import json
import os
from pathlib import Path
import sys
from typing import Any

from fastapi.testclient import TestClient
import httpx
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from tests.test_api import mint_token, sample_cv_event  # noqa: E402
from app.main import app  # noqa: E402


def test_ingest_forwards_full_incident_payload_to_ai_and_persists_score(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_payloads: list[dict[str, Any]] = []
    original_async_client = httpx.AsyncClient

    def _mock_ai_transport(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_payloads.append(body)
        return httpx.Response(
            200,
            json={
                "incident_id": body["incident_id"],
                "model_name": "drishti-threat-llm",
                "system_prompt_version": "v1.0",
                "summary": "High-confidence intrusion detected in restricted zone.",
                "explanation": "Sustained loitering followed by perimeter breach.",
                "recommended_review": "Dispatch sector patrol immediately.",
                "threat_score": 84.5,
                "confidence": 0.91,
                "reason_codes": ["INTRUSION", "RESTRICTED_ZONE"],
                "human_review_required": True,
            },
        )

    def _patched_async_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(_mock_ai_transport)
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr("app.main.httpx.AsyncClient", _patched_async_client)

    sys_headers = {"Authorization": f"Bearer {mint_token('system', 'edge-cam-01')}"}
    op_token = mint_token("operator", "ops-01")
    op_headers = {"Authorization": f"Bearer {op_token}"}
    event = sample_cv_event("evt-full-ai-001")
    event["camera_id"] = "CAM-MOBILE-01"
    event["zone_id"] = "ZONE-ENTRY-A"
    event["event_type"] = "intrusion"
    event["duration_sec"] = 18.5
    event["confidence"] = 0.93
    event["metadata"] = {"track_count": 2, "zone_tier": "restricted"}

    with TestClient(app) as client:
        with client.websocket_connect(f"/ws/alerts?token={op_token}") as ws:
            ingest_resp = client.post("/api/v1/events/ingest", json=event, headers=sys_headers)
            assert ingest_resp.status_code == 201
            ws_created = ws.receive_json()
            ws_updated = ws.receive_json()
            assert ws_created["type"] == "incident_created"
            assert ws_updated["type"] == "incident_updated"
            assert ws_updated["threat_score"] == 84.5

        assert len(captured_payloads) == 1
        sent = captured_payloads[0]
        for required_key in (
            "incident_id",
            "event_ids",
            "event_id",
            "camera_id",
            "zone_id",
            "event_type",
            "timestamp",
            "duration_sec",
            "confidence",
            "evidence_uri",
            "evidence_sha256",
            "metadata",
            "camera_context",
        ):
            assert required_key in sent, f"Missing {required_key} in outbound AI payload"

        assert sent["event_id"] == "evt-full-ai-001"
        assert sent["camera_id"] == "CAM-MOBILE-01"
        assert sent["zone_id"] == "ZONE-ENTRY-A"
        assert sent["event_type"] == "intrusion"
        assert sent["duration_sec"] == 18.5
        assert sent["confidence"] == 0.93
        assert sent["metadata"] == {"track_count": 2, "zone_tier": "restricted"}
        assert sent["camera_context"]["event_type"] == "intrusion"
        assert sent["camera_context"]["duration_sec"] == 18.5

        inc_resp = client.get("/api/v1/incidents", headers=op_headers)
        assert inc_resp.status_code == 200
        rows = inc_resp.json()
        assert len(rows) == 1
        assert rows[0]["event_id"] == "evt-full-ai-001"
        assert rows[0]["threat_score"] == 84.5
        assert rows[0]["human_review_required"] is True
        assert rows[0]["ai_analysis_json"]["model_name"] == "drishti-threat-llm"
