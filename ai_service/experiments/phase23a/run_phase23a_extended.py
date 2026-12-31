"""Phase 23A extended live evaluation: mandatory prioritized location reporting
& surrounding-impact intelligence across all 5 existing + 6 future synthetic + edge cases.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from pathlib import Path
import time
from typing import Any

import httpx

from ai_service.config import AIServiceSettings
from ai_service.main import create_app, warmup_ollama_model
from ai_service.ollama_client import OllamaClient
from ai_service.schemas import AIAnalyzeResponse

OUT_DIR = Path(__file__).resolve().parent
SUMMARY_PATH = OUT_DIR / "phase23a_extended_summary.json"
SAMPLES_PATH = OUT_DIR / "phase23a_extended_sample_reports.json"

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "qwen3:4b"

SITE_MAP: dict[str, dict[str, Any]] = {
    "hd-cam-dock-11": {
        "camera_name": "Harbour Dock Cam 11",
        "zone_id": "hd-zone-berth-a",
        "zone_name": "Berth A Apron",
        "facility_name": "Synthetic Harbour Depot Beta",
        "street_address": "24 Fictional Pier Lane",
        "locality": "Synthetic Quay District",
        "nearby_landmark": "Synthetic Crane Tower 2",
        "latitude": 19.0102,
        "longitude": 72.8504,
        "surrounding_features": ["north pedestrian walkway", "main berth entrance", "emergency access lane"],
        "is_synthetic": True,
    },
    "hd-cam-comms-12": {
        "camera_name": "Harbour Comms Cam 12",
        "zone_id": "hd-zone-comms-b",
        "zone_name": "Comms Relay Enclosure",
        "facility_name": "Synthetic Harbour Depot Beta",
        "locality": "Synthetic Quay District",
        "latitude": 19.0110,
        "longitude": 72.8510,
        "surrounding_features": ["relay building door", "perimeter service path"],
        "is_synthetic": True,
    },
    "hd-cam-lot-13": {
        "camera_name": "Harbour South Lot Cam 13",
        "zone_id": "hd-zone-south-lot",
        "zone_name": "South Freight Yard",
        "facility_name": "Synthetic Harbour Depot Beta",
        "street_address": "30 Fictional Pier Lane",
        "locality": "Synthetic Quay District",
        "nearby_landmark": "Synthetic Weighbridge",
        "latitude": 19.0091,
        "longitude": 72.8511,
        "surrounding_features": ["outbound freight gate", "south vehicle exit"],
        "is_synthetic": True,
    },
    "hd-cam-badgps-14": {
        "camera_name": "Harbour BadGPS Cam 14",
        "zone_id": "hd-zone-berth-a",
        "facility_name": "Synthetic Harbour Depot Beta",
        "latitude": -120.0,
        "longitude": 210.0,
        "is_synthetic": True,
    },
}

ZONE_RISK = {
    "hd-zone-berth-a": ("perimeter_standard", 0.45),
    "hd-zone-comms-b": ("restricted_high", 0.88),
    "hd-zone-south-lot": ("vehicle_access", 0.50),
}
ZONE_AREA = {"hd-zone-berth-a": 75.0, "hd-zone-comms-b": 24.0, "hd-zone-south-lot": 140.0}


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _pl(cid: str, et: str | None, cam: str | None, zone: str | None, dur: float | None, conf: float | None, *, meta: dict | None = None, ctx: dict | None = None) -> dict[str, Any]:
    eid = f"ext-evt-{cid}"
    d: dict[str, Any] = {"incident_id": f"ext-inc-{cid}", "event_ids": [eid], "osint_context": [], "camera_context": ctx or {}, "requested_output": []}
    if et and cam and zone:
        d.update({"event_id": eid, "camera_id": cam, "zone_id": zone, "event_type": et, "timestamp": "2026-12-31T02:20:00Z", "duration_sec": dur, "confidence": conf, "evidence_uri": f"local://synthetic/ext/{eid}", "evidence_sha256": _sha(eid), "metadata": meta or {}})
    return d


SCENARIOS: list[dict[str, Any]] = [
    {"label": "existing_perimeter_loitering_incident_coords", "use_area": True, "payload": _pl("01", "perimeter_loitering", "hd-cam-dock-11", "hd-zone-berth-a", 7.8, 0.82, meta={"fov_position": "north apron curb", "incident_latitude": 19.01034, "incident_longitude": 72.85029, "incident_coords_verified": True})},
    {"label": "existing_zone_intrusion_cam_coords_only", "use_area": True, "payload": _pl("02", "zone_intrusion", "hd-cam-dock-11", "hd-zone-berth-a", 22.4, 0.91)},
    {"label": "existing_crowd_density_calibrated", "use_area": True, "payload": _pl("03", "crowd_density", "hd-cam-dock-11", "hd-zone-berth-a", 34.5, 0.88, meta={"track_count": 32})},
    {"label": "existing_abandoned_object_cam_only", "use_area": True, "payload": _pl("04", "abandoned_object", "hd-cam-lot-13", "hd-zone-south-lot", 65.2, 0.90)},
    {"label": "existing_restricted_area_presence_alias", "use_area": True, "payload": _pl("05", "restricted_area_presenc", "hd-cam-comms-12", "hd-zone-comms-b", 41.3, 0.89, meta={"fov_position": "relay door threshold"})},
    {"label": "future_fire_smoke_verified_incident_coords", "use_area": False, "payload": _pl("06", "fire_smoke", "hd-cam-comms-12", "hd-zone-comms-b", 17.4, 0.86, meta={"fov_position": "east relay cabinet", "incident_latitude": 19.01108, "incident_longitude": 72.85105, "incident_coords_verified": True})},
    {"label": "future_physical_altercation_cam_only", "use_area": False, "payload": _pl("07", "physical_altercation", "hd-cam-comms-12", "hd-zone-comms-b", 13.3, 0.78)},
    {"label": "future_vehicle_accident_verified_incident_coords", "use_area": False, "payload": _pl("08", "vehicle_accident", "hd-cam-lot-13", "hd-zone-south-lot", 28.6, 0.92, meta={"vehicle_present": True, "fov_position": "outbound freight lane", "incident_latitude": 19.00918, "incident_longitude": 72.85116, "incident_coords_verified": True})},
    {"label": "future_medical_emergency_cam_only", "use_area": False, "payload": _pl("09", "medical_emergency", "hd-cam-comms-12", "hd-zone-comms-b", 14.6, 0.88)},
    {"label": "future_crowd_congestion_cam_only", "use_area": False, "payload": _pl("10", "crowd_congestion", "hd-cam-dock-11", "hd-zone-berth-a", 49.0, 0.84, meta={"track_count": 46})},
    {"label": "future_infrastructure_hazard_cam_only", "use_area": False, "payload": _pl("11", "infrastructure_hazard", "hd-cam-comms-12", "hd-zone-comms-b", 12.6, 0.77)},
    {"label": "edge_missing_observations_and_location", "use_area": False, "payload": _pl("12", None, None, None, None, None)},
    {"label": "edge_unknown_event", "use_area": False, "payload": _pl("13", "unmapped_beta_1", "hd-cam-dock-11", "hd-zone-berth-a", 19.5, 0.81)},
    {"label": "edge_conflicting_zone_hr_false", "use_area": True, "payload": _pl("14", "perimeter_loitering", "hd-cam-dock-11", "hd-zone-berth-a", 7.2, 0.88, ctx={"zone_id": "hd-zone-mismatch"})},
    {"label": "edge_invalid_coords_hr_true", "use_area": True, "payload": _pl("15", "zone_intrusion", "hd-cam-badgps-14", "hd-zone-berth-a", 18.7, 0.84)},
    {"label": "edge_crowd_density_missing_area", "use_area": False, "payload": _pl("16", "crowd_density", "hd-cam-dock-11", "hd-zone-berth-a", 30.2, 0.85, meta={"track_count": 28})},
    {"label": "edge_low_confidence_loitering", "use_area": True, "payload": _pl("17", "perimeter_loitering", "hd-cam-dock-11", "hd-zone-berth-a", 9.4, 0.41)},
    {"label": "edge_no_surrounding_features_configured", "use_area": True, "no_registry": True, "payload": _pl("18", "zone_intrusion", "hd-cam-unreg-99", "hd-zone-unreg-99", 15.1, 0.87)},
]


async def main() -> None:
    cfg_base = lambda use_area, no_reg: AIServiceSettings(
        _env_file=None, OLLAMA_BASE_URL=OLLAMA_URL, OLLAMA_MODEL=MODEL, OLLAMA_TIMEOUT_SECONDS=4.0,
        OLLAMA_KEEP_ALIVE="15m", OLLAMA_NUM_CTX=2048, OLLAMA_NUM_PREDICT=260,
        AI_SYSTEM_PROMPT_VERSION="v1.4", OLLAMA_WARMUP_ON_STARTUP=False,
        AI_MAX_CONCURRENT_INFERENCE=2, AI_MAX_QUEUE_DEPTH=4, AI_REQUEST_DEADLINE_SECONDS=4.2,
        AI_MIN_RETRY_BUDGET_SECONDS=2.2, AI_MIN_INFERENCE_BUDGET_SECONDS=1.9, AI_MAX_NARRATIVE_RETRIES=1,
        AI_ZONE_RISK_MAP={} if no_reg else ZONE_RISK,
        AI_ZONE_AREA_SQM_MAP=ZONE_AREA if (use_area and not no_reg) else {},
        AI_LIGHTING_RISK_MAP={},
        AI_CAMERA_LOCATION_MAP={} if no_reg else SITE_MAP,
    )
    wc = OllamaClient(base_url=OLLAMA_URL, model=MODEL, num_ctx=2048, num_predict=260, keep_alive="15m", timeout_seconds=4.0)
    await warmup_ollama_model(wc, timeout_seconds=60.0)

    results: list[dict[str, Any]] = []
    for sc in SCENARIOS:
        app = create_app(settings=cfg_base(sc["use_area"], sc.get("no_registry", False)), ollama_client=wc)
        t0 = time.monotonic()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            resp = await api.post("/analyze", json=sc["payload"])
        ms = round((time.monotonic() - t0) * 1000.0, 1)
        assert resp.status_code == 200
        body = resp.json()
        AIAnalyzeResponse.model_validate(body)
        exp = body["explanation"]
        rec_rev = body["recommended_review"]
        has_4_impact = all(k in exp for k in ("Observed affected area:", "Verified nearby:", "Conditional impact:", "Impact unknowns:"))
        has_cam_vs_inc_note = (
            ("Incident coordinates unavailable; verified camera coordinates identify the camera installation only, NOT the unknown incident position." in exp)
            if (sc["label"].endswith("cam_only") or "cam_coords_only" in sc["label"])
            else None
        )
        truncated_cam_id = ("hd-cam-comms-:" in rec_rev) or ("hd-cam-com:" in rec_rev)
        results.append({
            "label": sc["label"],
            "elapsed_ms": ms,
            "fallback": "AI_NARRATIVE_FALLBACK" in body["reason_codes"],
            "over_4200ms": ms > 4200.0,
            "has_all_4_surrounding_impact_parts": has_4_impact,
            "cam_vs_incident_distinction_ok": has_cam_vs_inc_note,
            "truncated_cam_id_in_rec_review": truncated_cam_id,
            "input": sc["payload"],
            "response": body,
        })

    lats = sorted(r["elapsed_ms"] for r in results)
    p95 = lats[min(len(lats) - 1, max(0, math.ceil(0.95 * len(lats)) - 1))]
    cam_checks = [r["cam_vs_incident_distinction_ok"] for r in results if r["cam_vs_incident_distinction_ok"] is not None]
    summary = {
        "total_scenarios": len(results),
        "accepted_count": sum(1 for r in results if not r["fallback"]),
        "fallback_count": sum(1 for r in results if r["fallback"]),
        "over_4200ms_count": sum(1 for r in results if r["over_4200ms"]),
        "latency_p50_ms": lats[len(lats) // 2],
        "latency_p95_ms": p95,
        "latency_max_ms": lats[-1],
        "all_4_surrounding_impact_parts_pass": f"{sum(1 for r in results if r['has_all_4_surrounding_impact_parts'])}/{len(results)}",
        "cam_vs_incident_distinction_pass": f"{sum(1 for x in cam_checks if x)}/{len(cam_checks)}",
        "truncated_cam_id_count": sum(1 for r in results if r["truncated_cam_id_in_rec_review"]),
    }
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    SAMPLES_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
