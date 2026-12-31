"""Structural camera-ID fix verification:
Part A: Retest ALL 4 previously failed future emergency scenarios on hd-cam-comms-12 x 5 reps each (20 calls).
Part B: Diverse unseen synthetic subset (22 cases across ALL 11 event categories with multi-segment hyphenated IDs).
Saves actual unedited reports for ALL 11 event categories.
"""

from __future__ import annotations

import asyncio
from collections import Counter
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import time
from typing import Any

import httpx

from ai_service.config import AIServiceSettings
from ai_service.main import create_app, warmup_ollama_model
from ai_service.ollama_client import OllamaClient
from ai_service.schemas import AIAnalyzeResponse

OUT_DIR = Path(__file__).resolve().parent
SUMMARY_PATH = OUT_DIR / "structural_id_fix_summary.json"
REPORTS_PATH = OUT_DIR / "structural_id_fix_11_reports.json"
RAW_PATH = OUT_DIR / "structural_id_fix_raw.json"

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "qwen3:4b"

SITE_MAP: dict[str, dict[str, Any]] = {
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
    "fac-west-cam-perimeter-22": {
        "camera_name": "West Annex Perimeter Cam 22",
        "zone_id": "fac-west-zone-boundary-02",
        "zone_name": "West Boundary Walkway",
        "facility_name": "Synthetic West Annex Gamma",
        "street_address": "88 Sample Industrial Way",
        "locality": "Synthetic Precinct 9",
        "nearby_landmark": "Synthetic Overhead Tank",
        "latitude": 12.9711,
        "longitude": 77.5944,
        "surrounding_features": ["west pedestrian footpath", "annex service gate", "emergency vehicle lane"],
        "is_synthetic": True,
    },
    "campus-b-dock-07": {
        "camera_name": "Campus B Loading Dock 07",
        "zone_id": "campus-b-zone-freight-07",
        "zone_name": "North Freight Bay",
        "facility_name": "Synthetic West Annex Gamma",
        "locality": "Synthetic Precinct 9",
        "latitude": 12.9722,
        "longitude": 77.5951,
        "surrounding_features": ["loading bay ramp", "freight exit door"],
        "is_synthetic": True,
    },
    "substation-relay-cam-99": {
        "camera_name": "Substation Relay Cam 99",
        "zone_id": "substation-zone-vault-99",
        "zone_name": "Electrical Vault Entry",
        "facility_name": "Synthetic West Annex Gamma",
        "locality": "Synthetic Precinct 9",
        "surrounding_features": ["vault access door", "maintenance corridor"],
        "is_synthetic": True,
    },
}

ZONE_RISK = {
    "hd-zone-comms-b": ("restricted_high", 0.88),
    "fac-west-zone-boundary-02": ("perimeter_sensitive", 0.72),
    "campus-b-zone-freight-07": ("vehicle_access", 0.50),
    "substation-zone-vault-99": ("restricted_high", 0.90),
}
ZONE_AREA = {
    "hd-zone-comms-b": 24.0,
    "fac-west-zone-boundary-02": 90.0,
    "campus-b-zone-freight-07": 130.0,
}

OSINT_CONFLICT = [
    {"source_id": "g-1", "source_name": "gamma_feed_1", "retrieved_at": "2026-12-31T02:10:00Z", "reliability": "low", "summary": "West Boundary Walkway reported completely clear with no activity."},
    {"source_id": "g-2", "source_name": "gamma_feed_2", "retrieved_at": "2026-12-31T02:11:00Z", "reliability": "low", "summary": "Unverified report claims heavy activity at West Boundary Walkway."},
]


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _pl(cid: str, et: str | None, cam: str | None, zone: str | None, dur: float | None, conf: float | None, *, meta: dict | None = None, ctx: dict | None = None, osint: list | None = None) -> dict[str, Any]:
    eid = f"sf-evt-{cid}"
    d: dict[str, Any] = {"incident_id": f"sf-inc-{cid}", "event_ids": [eid], "osint_context": osint or [], "camera_context": ctx or {}, "requested_output": []}
    if et and cam and zone:
        d.update({"event_id": eid, "camera_id": cam, "zone_id": zone, "event_type": et, "timestamp": "2026-12-31T02:25:00Z", "duration_sec": dur, "confidence": conf, "evidence_uri": f"local://synthetic/sf/{eid}", "evidence_sha256": _sha(eid), "metadata": meta or {}})
    return d


# Part A: exact 4 failed scenarios on hd-cam-comms-12 (will be run x5 each = 20 calls)
FAILED_4 = [
    {"label": "retest_fire_smoke", "use_area": False, "payload": _pl("r-fire", "fire_smoke", "hd-cam-comms-12", "hd-zone-comms-b", 17.4, 0.86, meta={"fov_position": "east relay cabinet", "incident_latitude": 19.01108, "incident_longitude": 72.85105, "incident_coords_verified": True})},
    {"label": "retest_physical_altercation", "use_area": False, "payload": _pl("r-alt", "physical_altercation", "hd-cam-comms-12", "hd-zone-comms-b", 13.3, 0.78)},
    {"label": "retest_medical_emergency", "use_area": False, "payload": _pl("r-med", "medical_emergency", "hd-cam-comms-12", "hd-zone-comms-b", 14.6, 0.88)},
    {"label": "retest_infrastructure_hazard", "use_area": False, "payload": _pl("r-inf", "infrastructure_hazard", "hd-cam-comms-12", "hd-zone-comms-b", 12.6, 0.77)},
]

# Part B: 22 diverse unseen synthetic cases across ALL 11 categories + tricky multi-segment hyphenated IDs + edge cases
UNSEEN_22 = [
    # 5 existing categories
    {"category": "perimeter_loitering", "label": "u_perimeter_loitering", "use_area": True, "payload": _pl("u01", "perimeter_loitering", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 8.4, 0.86)},
    {"category": "zone_intrusion", "label": "u_zone_intrusion", "use_area": True, "payload": _pl("u02", "zone_intrusion", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 26.7, 0.92, meta={"fov_position": "service gate threshold", "incident_latitude": 12.97119, "incident_longitude": 77.59448, "incident_coords_verified": True})},
    {"category": "crowd_density", "label": "u_crowd_density", "use_area": True, "payload": _pl("u03", "crowd_density", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 38.2, 0.89, meta={"track_count": 36})},
    {"category": "abandoned_object", "label": "u_abandoned_object", "use_area": True, "payload": _pl("u04", "abandoned_object", "campus-b-dock-07", "campus-b-zone-freight-07", 74.5, 0.91)},
    {"category": "restricted_area_presence", "label": "u_restricted_area_presence", "use_area": False, "payload": _pl("u05", "restricted_area_presenc", "substation-relay-cam-99", "substation-zone-vault-99", 44.1, 0.88)},
    # 6 future synthetic categories
    {"category": "fire_smoke", "label": "u_fire_smoke", "use_area": False, "payload": _pl("u06", "fire_smoke", "substation-relay-cam-99", "substation-zone-vault-99", 21.8, 0.90)},
    {"category": "physical_altercation", "label": "u_physical_altercation", "use_area": False, "payload": _pl("u07", "physical_altercation", "campus-b-dock-07", "campus-b-zone-freight-07", 19.3, 0.83)},
    {"category": "vehicle_accident", "label": "u_vehicle_accident", "use_area": False, "payload": _pl("u08", "vehicle_accident", "campus-b-dock-07", "campus-b-zone-freight-07", 31.6, 0.93, meta={"vehicle_present": True, "fov_position": "ramp apron", "incident_latitude": 12.97228, "incident_longitude": 77.59518, "incident_coords_verified": True})},
    {"category": "medical_emergency", "label": "u_medical_emergency", "use_area": False, "payload": _pl("u09", "medical_emergency", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 16.4, 0.87)},
    {"category": "crowd_congestion", "label": "u_crowd_congestion", "use_area": True, "payload": _pl("u10", "crowd_congestion", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 52.0, 0.84, meta={"track_count": 48})},
    {"category": "infrastructure_hazard", "label": "u_infrastructure_hazard", "use_area": False, "payload": _pl("u11", "infrastructure_hazard", "substation-relay-cam-99", "substation-zone-vault-99", 14.9, 0.80)},
    # 11 diverse edge/adversarial/multi-segment cases
    {"category": "edge", "label": "u_missing_obs", "use_area": False, "payload": _pl("u12", None, None, None, None, None)},
    {"category": "edge", "label": "u_unknown_event", "use_area": False, "payload": _pl("u13", "unmapped_sensor_gamma", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 24.5, 0.82)},
    {"category": "edge", "label": "u_conflicting_zone_hr_false", "use_area": True, "payload": _pl("u14", "perimeter_loitering", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 7.1, 0.89, ctx={"zone_id": "other-zone-x"})},
    {"category": "edge", "label": "u_conflicting_coords_hr_false", "use_area": True, "payload": _pl("u15", "perimeter_loitering", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 11.2, 0.86, meta={"camera_latitude": 13.05, "camera_longitude": 77.70})},
    {"category": "edge", "label": "u_low_conf_loitering", "use_area": True, "payload": _pl("u16", "perimeter_loitering", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 9.6, 0.44)},
    {"category": "edge", "label": "u_crowd_missing_area", "use_area": False, "payload": _pl("u17", "crowd_density", "campus-b-dock-07", "campus-b-zone-freight-07", 29.4, 0.85, meta={"track_count": 25})},
    {"category": "edge", "label": "u_osint_semantic_conflict", "use_area": True, "payload": _pl("u18", "perimeter_loitering", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 12.8, 0.87, osint=OSINT_CONFLICT)},
    {"category": "edge", "label": "u_unregistered_no_features", "use_area": False, "no_registry": True, "payload": _pl("u19", "zone_intrusion", "unreg-cam-west-77", "unreg-zone-west-77", 18.2, 0.88)},
    {"category": "edge", "label": "u_fire_long_hyphen_id", "use_area": False, "payload": _pl("u20", "fire_smoke", "campus-b-dock-07", "campus-b-zone-freight-07", 33.7, 0.91)},
    {"category": "edge", "label": "u_med_long_hyphen_id", "use_area": False, "payload": _pl("u21", "medical_emergency", "substation-relay-cam-99", "substation-zone-vault-99", 11.5, 0.86)},
    {"category": "edge", "label": "u_abandoned_long_dur", "use_area": True, "payload": _pl("u22", "abandoned_object", "fac-west-cam-perimeter-22", "fac-west-zone-boundary-02", 184.3, 0.94)},
]


async def _run_one(wc: OllamaClient, sc: dict[str, Any]) -> dict[str, Any]:
    no_reg = sc.get("no_registry", False)
    cfg = AIServiceSettings(
        _env_file=None, OLLAMA_BASE_URL=OLLAMA_URL, OLLAMA_MODEL=MODEL, OLLAMA_TIMEOUT_SECONDS=4.0,
        OLLAMA_KEEP_ALIVE="15m", OLLAMA_NUM_CTX=2048, OLLAMA_NUM_PREDICT=260,
        AI_SYSTEM_PROMPT_VERSION="v1.4", OLLAMA_WARMUP_ON_STARTUP=False,
        AI_MAX_CONCURRENT_INFERENCE=2, AI_MAX_QUEUE_DEPTH=4, AI_REQUEST_DEADLINE_SECONDS=4.2,
        AI_MIN_RETRY_BUDGET_SECONDS=2.2, AI_MIN_INFERENCE_BUDGET_SECONDS=1.9, AI_MAX_NARRATIVE_RETRIES=1,
        AI_ZONE_RISK_MAP={} if no_reg else ZONE_RISK,
        AI_ZONE_AREA_SQM_MAP=ZONE_AREA if (sc["use_area"] and not no_reg) else {},
        AI_LIGHTING_RISK_MAP={},
        AI_CAMERA_LOCATION_MAP={} if no_reg else SITE_MAP,
    )
    app = create_app(settings=cfg, ollama_client=wc)
    reasons: list[str] = []

    class _Cap(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            m = re.search(r"reason=([A-Z0-9_]+)", record.getMessage())
            if m:
                reasons.append(m.group(1))

    lg = logging.getLogger("drishti.ai_service")
    h = _Cap()
    lg.addHandler(h)
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            resp = await api.post("/analyze", json=sc["payload"])
    finally:
        lg.removeHandler(h)
    ms = round((time.monotonic() - t0) * 1000.0, 1)
    assert resp.status_code == 200
    body = resp.json()
    AIAnalyzeResponse.model_validate(body)

    exp = body["explanation"]
    rec_rev = body["recommended_review"]
    fb = "AI_NARRATIVE_FALLBACK" in body["reason_codes"]
    has_src_ref = "Source reference:" in rec_rev
    has_4_impact = all(k in exp for k in ("Observed affected area:", "Verified nearby:", "Conditional impact:", "Impact unknowns:"))
    hr = body["human_review_required"]
    hr_contra = bool(
        (hr and re.search(r"^\s*(?:optional|routine\s+monitoring)\s*:", rec_rev, re.IGNORECASE))
        or ((not hr) and re.search(r"^\s*(?:mandatory\s+verification|priority\s+operator\s+assessment)\s*:", rec_rev, re.IGNORECASE))
    )
    trunc_id = bool(re.search(r"\b[a-z0-9]+(?:-[a-z0-9]+)+-:", rec_rev, re.IGNORECASE))

    return {
        "label": sc["label"],
        "category": sc.get("category", sc["label"]),
        "elapsed_ms": ms,
        "over_4200ms": ms > 4200.0,
        "fallback": fb,
        "fallback_reason": reasons[-1] if (fb and reasons) else None,
        "has_source_reference": has_src_ref,
        "has_all_4_impact": has_4_impact,
        "hr_contradiction": hr_contra,
        "truncated_id": trunc_id,
        "input": sc["payload"],
        "response": body,
    }


async def main() -> None:
    wc = OllamaClient(base_url=OLLAMA_URL, model=MODEL, num_ctx=2048, num_predict=260, keep_alive="15m", timeout_seconds=4.0)
    await warmup_ollama_model(wc, timeout_seconds=60.0)

    print("Part A: Running 4 failed future emergency scenarios x 5 reps each (20 calls)...", flush=True)
    retest_rows: list[dict[str, Any]] = []
    retest_by_label: dict[str, Any] = {}
    for sc in FAILED_4:
        reps = [await _run_one(wc, sc) for _ in range(5)]
        retest_rows.extend(reps)
        retest_by_label[sc["label"]] = {
            "accepted": sum(1 for r in reps if not r["fallback"]),
            "fallbacks": sum(1 for r in reps if r["fallback"]),
            "fallback_reasons": dict(Counter(r["fallback_reason"] for r in reps if r["fallback"])),
            "truncated_ids": sum(1 for r in reps if r["truncated_id"]),
            "over_4200ms": sum(1 for r in reps if r["over_4200ms"]),
            "latencies_ms": [r["elapsed_ms"] for r in reps],
        }

    print("Part B: Running diverse unseen 22-case subset...", flush=True)
    unseen_rows = [await _run_one(wc, sc) for sc in UNSEEN_22]
    all_rows = retest_rows + unseen_rows
    all_lats = sorted(r["elapsed_ms"] for r in all_rows)
    p95 = all_lats[min(len(all_lats) - 1, max(0, math.ceil(0.95 * len(all_lats)) - 1))]

    # Extract 11 unedited reports covering ALL 11 event categories
    eleven = unseen_rows[:11]

    summary = {
        "total_calls": len(all_rows),
        "part_a_retest_20": {
            "accepted": sum(1 for r in retest_rows if not r["fallback"]),
            "fallbacks": sum(1 for r in retest_rows if r["fallback"]),
            "fallback_reasons": dict(Counter(r["fallback_reason"] for r in retest_rows if r["fallback"])),
            "truncated_ids": sum(1 for r in retest_rows if r["truncated_id"]),
            "over_4200ms": sum(1 for r in retest_rows if r["over_4200ms"]),
            "by_scenario": retest_by_label,
        },
        "part_b_unseen_22": {
            "accepted": sum(1 for r in unseen_rows if not r["fallback"]),
            "fallbacks": sum(1 for r in unseen_rows if r["fallback"]),
            "fallback_reasons": dict(Counter(r["fallback_reason"] for r in unseen_rows if r["fallback"])),
            "truncated_ids": sum(1 for r in unseen_rows if r["truncated_id"]),
            "hr_contradictions": sum(1 for r in unseen_rows if r["hr_contradiction"]),
            "source_ref_present": f"{sum(1 for r in unseen_rows if r['has_source_reference'])}/{len(unseen_rows)}",
            "all_4_impact_present": f"{sum(1 for r in unseen_rows if r['has_all_4_impact'])}/{len(unseen_rows)}",
            "over_4200ms": sum(1 for r in unseen_rows if r["over_4200ms"]),
        },
        "overall_latency_p50_ms": all_lats[len(all_lats) // 2],
        "overall_latency_p95_ms": p95,
        "overall_latency_max_ms": all_lats[-1],
    }
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    REPORTS_PATH.write_text(json.dumps(eleven, indent=2), encoding="utf-8")
    RAW_PATH.write_text(json.dumps({"retest_20": retest_rows, "unseen_22": unseen_rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
