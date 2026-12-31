"""Final anti-hardcoding and contextual-response audit for DRISHTI v1.4.

Runs:
- 5 meaningfully different synthetic scenarios x 11 event categories = 55 calls
- 10 targeted invariance/contrast/repetition checks = 65 total live calls
Measures semantic differentiation (Jaccard distance on LLM-only prose, NOT forced
unique wording), all 5 audit fixes, acceptance, latency, and deadline compliance.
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
SUMMARY_PATH = OUT_DIR / "contextual_audit_summary.json"
RAW_PATH = OUT_DIR / "contextual_audit_raw.json"

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "qwen3:4b"

SITE_MAP: dict[str, dict[str, Any]] = {
    "cam-north-01": {
        "camera_name": "North Gate Cam 01", "zone_id": "zone-north-entry", "zone_name": "North Entry Apron",
        "facility_name": "Synthetic Campus Delta", "street_address": "12 Test Ave", "locality": "Synthetic Sector D",
        "nearby_landmark": "Synthetic Reception Block", "latitude": 28.5001, "longitude": 77.1001,
        "surrounding_features": ["north pedestrian walkway", "main entry gate", "emergency vehicle lane"], "is_synthetic": True,
    },
    "cam-plaza-02": {
        "camera_name": "Central Plaza Cam 02", "zone_id": "zone-plaza-open", "zone_name": "Central Courtyard",
        "facility_name": "Synthetic Campus Delta", "locality": "Synthetic Sector D",
        "latitude": 28.5009, "longitude": 77.1008,
        "surrounding_features": ["west stairway exit", "pedestrian plaza aisle"], "is_synthetic": True,
    },
    "cam-vault-03": {
        "camera_name": "Utility Vault Cam 03", "zone_id": "zone-vault-res", "zone_name": "Switchgear Corridor",
        "facility_name": "Synthetic Campus Delta", "locality": "Synthetic Sector D",
        "surrounding_features": ["vault access door", "maintenance corridor"], "is_synthetic": True,
    },
    "cam-road-04": {
        "camera_name": "South Dock Cam 04", "zone_id": "zone-south-road", "zone_name": "South Service Lane",
        "facility_name": "Synthetic Campus Delta", "street_address": "18 Test Ave", "locality": "Synthetic Sector D",
        "nearby_landmark": "Synthetic Loading Bay", "latitude": 28.4992, "longitude": 77.1005,
        "surrounding_features": ["loading bay ramp", "vehicle exit gate", "emergency vehicle lane"], "is_synthetic": True,
    },
}
ZONE_RISK = {
    "zone-north-entry": ("perimeter_standard", 0.45),
    "zone-plaza-open": ("public_open", 0.25),
    "zone-vault-res": ("restricted_high", 0.90),
    "zone-south-road": ("vehicle_access", 0.55),
}
ZONE_AREA = {"zone-north-entry": 65.0, "zone-plaza-open": 140.0, "zone-vault-res": 28.0, "zone-south-road": 120.0}
LIGHTING = {"daylight": 0.1, "dusk": 0.5, "low_light": 0.8}

OSINT_CONFLICT = [
    {"source_id": "d-a", "source_name": "feed_a", "retrieved_at": "2026-12-31T02:20:00Z", "reliability": "low", "summary": "North Entry Apron reported completely clear with no activity."},
    {"source_id": "d-b", "source_name": "feed_b", "retrieved_at": "2026-12-31T02:21:00Z", "reliability": "low", "summary": "Unverified report claims heavy activity at North Entry Apron."},
]

STOCK_DISCLAIMER_RE = re.compile(r"detection confidence reflects detector reliability,\s*not\s+(?:the\s+)?(?:threat|object's\s+threat)\s+(?:severity|level)", re.IGNORECASE)
NON_DWELL_CATS = {"infrastructure_hazard", "fire_smoke", "medical_emergency", "physical_altercation", "vehicle_accident", "abandoned_object", "crowd_density", "crowd_congestion"}
META_LEAK_RE = re.compile(r"\b(?:missing automated detector|no automated detection is active|synthetic nature of the event|future synthetic)\b", re.IGNORECASE)
STOP = {"the", "a", "an", "of", "to", "in", "at", "for", "and", "or", "is", "are", "be", "may", "not", "this", "that", "with", "on", "by", "as", "if", "it", "from"}


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _llm_only_prose(body: dict[str, Any]) -> str:
    exp = re.split(r"\sLocation status:", body["explanation"], maxsplit=1)[0]
    rec = re.split(r"\sSource reference:", body["recommended_review"], maxsplit=1)[0]
    return f"{exp} {rec}"


def _tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in STOP}


def _jaccard_dist(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta and not tb:
        return 0.0
    return round(1.0 - len(ta & tb) / len(ta | tb), 3)


def _pl(inc_id: str, eid: str, et: str, cam: str, zone: str, dur: float, conf: float, *, meta: dict | None = None, ctx: dict | None = None, osint: list | None = None) -> dict[str, Any]:
    return {
        "incident_id": inc_id, "event_ids": [eid], "event_id": eid,
        "camera_id": cam, "zone_id": zone, "event_type": et,
        "timestamp": "2026-12-31T02:28:00Z", "duration_sec": dur, "confidence": conf,
        "evidence_uri": f"local://synthetic/audit/{eid}", "evidence_sha256": _sha(eid),
        "metadata": meta or {}, "osint_context": osint or [], "camera_context": ctx or {}, "requested_output": [],
    }


def _build_55() -> list[dict[str, Any]]:
    cats = [
        "perimeter_loitering", "zone_intrusion", "crowd_density", "abandoned_object", "restricted_area_presence",
        "fire_smoke", "physical_altercation", "vehicle_accident", "medical_emergency", "crowd_congestion", "infrastructure_hazard",
    ]
    profiles = [
        ("brief_plaza_day", "cam-plaza-02", "zone-plaza-open", 6.2, 0.92, True, True, "daylight", None, None),
        ("short_entry_dusk", "cam-north-01", "zone-north-entry", 18.5, 0.84, True, True, "dusk", "entry threshold", None),
        ("mod_road_lowconf", "cam-road-04", "zone-south-road", 41.3, 0.46, True, True, "low_light", "loading apron", None),
        ("ext_vault_nocfg", "cam-vault-03", "zone-vault-res", 112.7, 0.89, False, False, None, None, None),
        ("mod_north_osint", "cam-north-01", "zone-north-entry", 35.8, 0.87, True, True, "low_light", None, OSINT_CONFLICT),
    ]
    out: list[dict[str, Any]] = []
    for c_idx, cat in enumerate(cats):
        for p_idx, (pname, cam, zone, dur, conf, uz, ua, lt, fov, osint) in enumerate(profiles):
            et = "restricted_area_presenc" if (cat == "restricted_area_presence" and p_idx == 2) else cat
            meta: dict[str, Any] = {}
            if fov:
                meta["fov_position"] = fov
            if cat in {"crowd_density", "crowd_congestion"}:
                meta["track_count"] = [10, 24, 38, 52, 44][p_idx]
            if cat == "vehicle_accident":
                meta["vehicle_present"] = True
            if p_idx == 1 and cat in {"zone_intrusion", "fire_smoke", "vehicle_accident"}:
                base = SITE_MAP[cam]
                meta.update({"incident_latitude": round(base["latitude"] + 0.00012, 6), "incident_longitude": round(base["longitude"] - 0.00011, 6), "incident_coords_verified": True})
            ctx = {"lighting": lt} if lt else {}
            cid = f"a55-{c_idx+1:02d}-{p_idx+1}"
            out.append({
                "id": cid, "group": "matrix_55", "category": cat, "profile": pname,
                "use_zone": uz, "use_area": ua, "use_light": bool(lt), "use_reg": (p_idx != 3),
                "payload": _pl(f"inc-{cid}", f"evt-{cid}", et, cam, zone, dur, conf, meta=meta, ctx=ctx, osint=osint),
            })
    assert len(out) == 55
    return out


async def _run_one(wc: OllamaClient, sc: dict[str, Any]) -> dict[str, Any]:
    cfg = AIServiceSettings(
        _env_file=None, OLLAMA_BASE_URL=OLLAMA_URL, OLLAMA_MODEL=MODEL, OLLAMA_TIMEOUT_SECONDS=4.0,
        OLLAMA_KEEP_ALIVE="15m", OLLAMA_NUM_CTX=2048, OLLAMA_NUM_PREDICT=260,
        AI_SYSTEM_PROMPT_VERSION="v1.4", OLLAMA_WARMUP_ON_STARTUP=False,
        AI_MAX_CONCURRENT_INFERENCE=2, AI_MAX_QUEUE_DEPTH=4, AI_REQUEST_DEADLINE_SECONDS=4.2,
        AI_MIN_RETRY_BUDGET_SECONDS=2.2, AI_MIN_INFERENCE_BUDGET_SECONDS=1.9, AI_MAX_NARRATIVE_RETRIES=1,
        AI_ZONE_RISK_MAP=ZONE_RISK if sc["use_zone"] else {},
        AI_ZONE_AREA_SQM_MAP=ZONE_AREA if sc["use_area"] else {},
        AI_LIGHTING_RISK_MAP=LIGHTING if sc["use_light"] else {},
        AI_CAMERA_LOCATION_MAP=SITE_MAP if sc["use_reg"] else {},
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
    prose = _llm_only_prose(body)
    fb = "AI_NARRATIVE_FALLBACK" in body["reason_codes"]
    fb_reason = reasons[-1] if (fb and reasons) else None
    if fb and not fb_reason:
        m_diag = re.search(r"Diagnostic:\s*Grounded fallback triggered by:\s*([A-Z0-9_]+)", body["explanation"])
        if m_diag:
            fb_reason = m_diag.group(1)
    cat = sc["category"]
    malformed_id = bool(re.search(r"\b[a-z0-9]+(?:-[a-z0-9]+)+:\d+", f"{body['summary']} {body['recommended_review']}", re.IGNORECASE))
    return {
        "id": sc["id"], "group": sc["group"], "category": cat, "profile": sc["profile"],
        "elapsed_ms": ms, "over_4200ms": ms > 4200.0, "fallback": fb,
        "fallback_reason": fb_reason,
        "malformed_id_in_output": malformed_id,
        "summary_has_location": ("Location:" in body["summary"]),
        "rec_has_source_ref": ("Source reference:" in body["recommended_review"]),
        "llm_prose": prose,
        "stock_disclaimer": bool(STOCK_DISCLAIMER_RE.search(prose)),
        "meta_leak_in_prose": bool(META_LEAK_RE.search(prose)),
        "crowd_dwell_rules": bool(cat == "crowd_density" and re.search(r"\bdwell\s+rules\b", body["recommended_review"], re.IGNORECASE)),
        "non_dwell_mislabel": bool(cat in NON_DWELL_CATS and re.search(r"\b(?:short|brief|moderate|extended|prolonged)\s+dwell\b|\bloiter\w*\b", prose, re.IGNORECASE)),
        "loit_ev_lane_leak": bool(cat == "perimeter_loitering" and "emergency vehicle lane" in body["explanation"].lower()),
        "response": body,
    }


async def main() -> None:
    wc = OllamaClient(base_url=OLLAMA_URL, model=MODEL, num_ctx=2048, num_predict=260, keep_alive="15m", timeout_seconds=4.0)
    await warmup_ollama_model(wc, timeout_seconds=60.0)

    m55 = _build_55()
    print(f"Running {len(m55)} matrix scenarios (11 categories x 5 diverse profiles)...", flush=True)
    m_rows = [await _run_one(wc, s) for s in m55]

    # Targeted invariance, contrast, missing-vs-available, conflict, and repetition checks (10 calls)
    extras = [
        {"id": "inv-id-1", "group": "id_inv", "category": "perimeter_loitering", "profile": "id_a", "use_zone": True, "use_area": True, "use_light": True, "use_reg": True, "payload": _pl("OPAQUE-ID-ALPHA-99", "evt-opaque-1", "perimeter_loitering", "cam-north-01", "zone-north-entry", 14.2, 0.88, ctx={"lighting": "dusk"})},
        {"id": "inv-id-2", "group": "id_inv", "category": "perimeter_loitering", "profile": "id_b", "use_zone": True, "use_area": True, "use_light": True, "use_reg": True, "payload": _pl("OPAQUE-ID-ZETA-FIRE-BOMB", "evt-opaque-2", "perimeter_loitering", "cam-north-01", "zone-north-entry", 14.2, 0.88, ctx={"lighting": "dusk"})},
        {"id": "ctx-miss", "group": "ctx_cmp", "category": "zone_intrusion", "profile": "missing_ctx", "use_zone": False, "use_area": False, "use_light": False, "use_reg": False, "payload": _pl("inc-ctx-miss", "evt-ctx-miss", "zone_intrusion", "cam-north-01", "zone-north-entry", 28.0, 0.86)},
        {"id": "ctx-full", "group": "ctx_cmp", "category": "zone_intrusion", "profile": "full_ctx", "use_zone": True, "use_area": True, "use_light": True, "use_reg": True, "payload": _pl("inc-ctx-full", "evt-ctx-full", "zone_intrusion", "cam-north-01", "zone-north-entry", 28.0, 0.86, meta={"fov_position": "entry threshold", "incident_latitude": 28.5002, "incident_longitude": 77.1002, "incident_coords_verified": True}, ctx={"lighting": "low_light"})},
        {"id": "conf-1", "group": "conflict", "category": "perimeter_loitering", "profile": "conf_zone_osint", "use_zone": True, "use_area": True, "use_light": False, "use_reg": True, "payload": _pl("inc-conf-1", "evt-conf-1", "perimeter_loitering", "cam-north-01", "zone-north-entry", 16.0, 0.87, ctx={"zone_id": "zone-mismatch"}, osint=OSINT_CONFLICT)},
        {"id": "rep-1", "group": "repeat", "category": "infrastructure_hazard", "profile": "rep", "use_zone": True, "use_area": False, "use_light": False, "use_reg": True, "payload": _pl("inc-rep-1", "evt-rep-1", "infrastructure_hazard", "cam-vault-03", "zone-vault-res", 15.0, 0.82)},
        {"id": "rep-2", "group": "repeat", "category": "infrastructure_hazard", "profile": "rep", "use_zone": True, "use_area": False, "use_light": False, "use_reg": True, "payload": _pl("inc-rep-2", "evt-rep-2", "infrastructure_hazard", "cam-vault-03", "zone-vault-res", 15.0, 0.82)},
        {"id": "rep-3", "group": "repeat", "category": "infrastructure_hazard", "profile": "rep", "use_zone": True, "use_area": False, "use_light": False, "use_reg": True, "payload": _pl("inc-rep-3", "evt-rep-3", "infrastructure_hazard", "cam-vault-03", "zone-vault-res", 15.0, 0.82)},
    ]
    print(f"Running {len(extras)} invariance/contrast/repetition scenarios...", flush=True)
    e_rows = [await _run_one(wc, s) for s in extras]

    all_rows = m_rows + e_rows
    lats = sorted(r["elapsed_ms"] for r in all_rows)
    p95 = lats[min(len(lats) - 1, max(0, math.ceil(0.95 * len(lats)) - 1))]

    # Semantic differentiation (Jaccard distance on LLM-only prose)
    within_cat_dists: dict[str, float] = {}
    for cat in sorted({r["category"] for r in m_rows}):
        sub = [r["llm_prose"] for r in m_rows if r["category"] == cat and not r["fallback"]]
        if len(sub) >= 2:
            ds = [_jaccard_dist(sub[i], sub[j]) for i in range(len(sub)) for j in range(i + 1, len(sub))]
            within_cat_dists[cat] = round(sum(ds) / len(ds), 3)

    id1, id2 = e_rows[0], e_rows[1]
    c_miss, c_full = e_rows[2], e_rows[3]
    reps = [r["llm_prose"] for r in e_rows[5:8]]
    rep_dists = [_jaccard_dist(reps[i], reps[j]) for i in range(3) for j in range(i + 1, 3)]

    summary = {
        "total_calls": len(all_rows),
        "accepted_count": sum(1 for r in all_rows if not r["fallback"]),
        "accept_pct": round(100.0 * sum(1 for r in all_rows if not r["fallback"]) / len(all_rows), 2),
        "fallback_count": sum(1 for r in all_rows if r["fallback"]),
        "fallback_reasons": dict(Counter(r["fallback_reason"] for r in all_rows if r["fallback"])),
        "over_4200ms_count": sum(1 for r in all_rows if r["over_4200ms"]),
        "latency_p50_ms": lats[len(lats) // 2],
        "latency_p95_ms": p95,
        "latency_max_ms": lats[-1],
        "crowd_density_dwell_rules_count": sum(1 for r in all_rows if r["crowd_dwell_rules"]),
        "malformed_id_count": sum(1 for r in all_rows if r["malformed_id_in_output"]),
        "summary_location_present": f"{sum(1 for r in all_rows if r['summary_has_location'])}/{len(all_rows)}",
        "rec_source_ref_present": f"{sum(1 for r in all_rows if r['rec_has_source_ref'])}/{len(all_rows)}",
        "non_dwell_mislabel_count": sum(1 for r in all_rows if r["non_dwell_mislabel"]),
        "meta_leak_in_prose_count": sum(1 for r in all_rows if r["meta_leak_in_prose"]),
        "loit_emergency_vehicle_lane_leak_count": sum(1 for r in all_rows if r["loit_ev_lane_leak"]),
        "stock_disclaimer_rate_pct": round(100.0 * sum(1 for r in all_rows if r["stock_disclaimer"]) / len(all_rows), 1),
        "stock_disclaimer_count": f"{sum(1 for r in all_rows if r['stock_disclaimer'])}/{len(all_rows)}",
        "semantic_differentiation_within_category_avg_jaccard": round(sum(within_cat_dists.values()) / len(within_cat_dists), 3) if within_cat_dists else 0.0,
        "within_category_jaccard": within_cat_dists,
        "opaque_id_invariance": {
            "score_equal": id1["response"]["threat_score"] == id2["response"]["threat_score"],
            "hr_equal": id1["response"]["human_review_required"] == id2["response"]["human_review_required"],
            "jaccard_dist": _jaccard_dist(id1["llm_prose"], id2["llm_prose"]),
        },
        "missing_vs_full_context_diff": {
            "score_missing": c_miss["response"]["threat_score"],
            "score_full": c_full["response"]["threat_score"],
            "jaccard_dist": _jaccard_dist(c_miss["llm_prose"], c_full["llm_prose"]),
        },
        "repeated_identical_avg_jaccard": round(sum(rep_dists) / len(rep_dists), 3),
    }
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    RAW_PATH.write_text(json.dumps({"matrix_55": m_rows, "extras": e_rows}, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
