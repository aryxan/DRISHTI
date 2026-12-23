"""Tiny mock AI/ML service for local DRISHTI development and testing."""

import asyncio
from typing import Any

from fastapi import FastAPI, Query

app = FastAPI(title="DRISHTI Mock AI Service", version="0.1.0")


@app.post("/analyze")
async def analyze(
    payload: dict[str, Any],
    mode: str = Query(default="ok", description="ok | malformed | slow"),
) -> dict[str, Any]:
    """Return a mock AI analysis response, or simulate malformed/slow failures."""
    if mode == "slow":
        await asyncio.sleep(2.0)

    if mode == "malformed":
        return {"unexpected": "schema", "threat_score": "not-a-number"}

    incident_id = str(payload.get("incident_id", "unknown"))
    event_ids = payload.get("event_ids", [])
    return {
        "incident_id": incident_id,
        "model_name": "mock-behavioral-llm",
        "system_prompt_version": "v1.0",
        "summary": f"Behavioral pattern analyzed for {len(event_ids)} event(s).",
        "explanation": "Loitering duration and zone context indicate moderate anomaly.",
        "recommended_review": "Verify perimeter camera feed and zone access logs.",
        "threat_score": 55.0,
        "confidence": 0.86,
        "reason_codes": ["ZONE_LOITERING", "PERIMETER_PROXIMITY"],
        "human_review_required": False,
    }
