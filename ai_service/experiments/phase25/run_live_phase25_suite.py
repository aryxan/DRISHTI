"""Phase 25 live local integration & 15-scenario team-testing suite.

- Sends ONLY synthetic requests to local `127.0.0.1:8001` (and auth checks through
  the authenticated ngrok tunnel without printing any tokens or secret URLs).
- Computes exact `provisional-v0.2` baseline comparison offline for every scenario.
- Saves complete unedited AI JSON responses for frontend/team inspection.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import time
from typing import Any

import httpx

from ai_service.feature_builder import build_features_from_ai_request
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, score_feature_bundle

OUT_DIR = Path(__file__).resolve().parent
LOCAL_BASE = "http://127.0.0.1:8001"
NGROK_API = "http://127.0.0.1:4040/api/tunnels"
SECRET_FILE = Path(r"C:\Users\gumbh\.gemini\antigravity\brain\29775f3c-49c9-441a-8a90-157cfdc197a2\scratch\drishti_ai_service_token.secret")


def _mk(eid: str, et: str | None, dur: float | None, conf: float | None, *, meta: dict[str, Any] | None = None, ctx: dict[str, Any] | None = None, ts: str = "2027-01-01T18:00:00Z") -> dict[str, Any]:
    d: dict[str, Any] = {
        "incident_id": f"inc-p25-{eid}",
        "event_ids": [eid],
        "osint_context": [],
        "camera_context": dict(ctx or {}),
        "requested_output": [],
    }
    if et is not None and dur is not None and conf is not None:
        d.update({
            "event_id": eid,
            "camera_id": "cam-gate-01",
            "zone_id": "zone-north-gate",
            "event_type": et,
            "timestamp": ts,
            "duration_sec": float(dur),
            "confidence": float(conf),
            "evidence_uri": f"local://synthetic/phase25/{eid}",
            "evidence_sha256": "a" * 64,
            "metadata": dict(meta or {}),
        })
    return d


def build_team_15() -> list[dict[str, Any]]:
    """15 diverse Diamond-compatible scenarios (3 per canonical event category)."""
    t0 = datetime(2027, 1, 1, 18, 0, tzinfo=timezone.utc)
    raw = [
        # --- perimeter_loitering (3: brief routine, prolonged sparse HR, conflicting zone HR) ---
        ("loit-01-routine", "perimeter_loitering", "Brief ordinary 5s ByteTrack loitering (high conf)", 5.0, 0.90, {"track_id": 2, "track_count": 1}, {}),
        ("loit-02-extended", "perimeter_loitering", "Extended 95s loitering, sparse context (cov=55% -> HR=True)", 95.0, 0.88, {"track_id": 5, "track_count": 1}, {}),
        ("loit-03-conflict", "perimeter_loitering", "Conflicting zone_id metadata (25s, high conf -> HR=True in 24F)", 25.0, 0.91, {"track_id": 8, "track_count": 1}, {"zone_id": "zone-mismatch"}),
        # --- zone_intrusion (3: brief crossing, sustained high conf, low conf) ---
        ("intr-01-brief", "zone_intrusion", "Brief 6s boundary crossing (fast-onset persistence in 24F)", 6.0, 0.92, {"track_count": 1}, {}),
        ("intr-02-long", "zone_intrusion", "Sustained 110s intrusion (expected_severity='low' bait ignored)", 110.0, 0.94, {"track_count": 2, "expected_severity": "low"}, {}),
        ("intr-03-lowconf", "zone_intrusion", "Low-confidence 35s intrusion (0.42 < 0.60)", 35.0, 0.42, {"track_count": 1}, {}),
        # --- crowd_density (3: missing area 1 track, missing area 50 tracks, explicit obstruction) ---
        ("crwd-01-sparse-1", "crowd_density", "Current sparse Diamond payload (45s, track_count=1, no area)", 45.0, 0.95, {"track_count": 1}, {}),
        ("crwd-02-noarea-50", "crowd_density", "50 tracks without calibrated area (density missing -> HR=True)", 60.0, 0.90, {"track_count": 50}, {}),
        ("crwd-03-obstruct", "crowd_density", "Explicit egress_blocked=True reported (60s, no area)", 60.0, 0.89, {"track_count": 45, "egress_blocked": True}, {}),
        # --- abandoned_object (3: brief unattended, long unattended, low conf) ---
        ("abnd-01-brief", "abandoned_object", "Brief 10s unattended bag (delayed ramp keeps score low)", 10.0, 0.91, {"track_count": 1, "object_class": "bag"}, {}),
        ("abnd-02-long", "abandoned_object", "Long 180s unattended bag (escalates smoothly past 120s)", 180.0, 0.94, {"track_count": 1, "object_class": "bag"}, {}),
        ("abnd-03-lowconf", "abandoned_object", "Low-confidence 40s abandoned object (0.48 < 0.60)", 40.0, 0.48, {"track_count": 1}, {}),
        # --- restricted_area_presence (3: brief entry, alias spelling, missing observations) ---
        ("rest-01-brief", "restricted_area_presence", "Brief 8s presence in restricted area", 8.0, 0.92, {"track_count": 1}, {}),
        ("rest-02-alias", "restricted_area_presenc", "Extended 105s compatibility alias spelling", 105.0, 0.93, {"track_count": 2}, {}),
        ("rest-03-missing", None, "Missing CV observations (opaque event_id only -> HR=True)", None, None, {}, {}),
    ]
    out = []
    for i, (cid, et, desc, dur, conf, meta, ctx) in enumerate(raw):
        ts = (t0 + timedelta(minutes=i * 2)).isoformat().replace("+00:00", "Z")
        out.append({"case_id": cid, "category": et or "missing_observations", "description": desc, "payload": _mk(cid, et, dur, conf, meta=meta, ctx=ctx, ts=ts)})
    return out


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {}

    async with httpx.AsyncClient(timeout=15.0) as client:
        # 1. Local health & readiness check
        h = (await client.get(f"{LOCAL_BASE}/health")).json()
        report["local_health"] = h
        print("Local /health:", json.dumps(h))

        # 2. Authenticated ngrok checks (NEVER print URL/token!)
        ngrok_check: dict[str, Any] = {"configured": False}
        try:
            tuns = (await client.get(NGROK_API, timeout=2.0)).json().get("tunnels", [])
            pub = next((t["public_url"] for t in tuns if t.get("public_url", "").startswith("https://")), None)
            if pub and SECRET_FILE.exists():
                tok = SECRET_FILE.read_text(encoding="utf-8").strip()
                hdr = {"Authorization": f"Bearer {tok}"}
                r_unauth_h = await client.get(f"{pub}/health", timeout=8.0)
                r_auth_h = await client.get(f"{pub}/health", headers=hdr, timeout=8.0)
                r_unauth_a = await client.post(f"{pub}/analyze", json=_mk("ng-unauth", "perimeter_loitering", 5.0, 0.9), timeout=8.0)
                r_ollama_path = await client.get(f"{pub}/api/tags", headers=hdr, timeout=8.0)
                ngrok_check = {
                    "configured": True,
                    "unauth_health_status": r_unauth_h.status_code,
                    "auth_health_status": r_auth_h.status_code,
                    "auth_health_policy": r_auth_h.json().get("scoring_policy_version") if r_auth_h.status_code == 200 else None,
                    "unauth_analyze_status": r_unauth_a.status_code,
                    "ollama_native_path_status": r_ollama_path.status_code,
                    "ollama_exposed": r_ollama_path.status_code == 200,
                }
        except Exception as exc:
            ngrok_check["error"] = type(exc).__name__
        report["ngrok_security_check"] = ngrok_check
        print("Ngrok check:", json.dumps(ngrok_check))

        # 3. 15-scenario team testing suite through live local /analyze
        scenarios = build_team_15()
        rows: list[dict[str, Any]] = []
        for sc in scenarios:
            fb_old = build_features_from_ai_request(sc["payload"])
            old_sr = score_feature_bundle(fb_old, policy=DEFAULT_PROVISIONAL_POLICY)
            t0 = time.perf_counter()
            resp = await client.post(f"{LOCAL_BASE}/analyze", json=sc["payload"])
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            assert resp.status_code == 200, f"{sc['case_id']} returned HTTP {resp.status_code}"
            body = resp.json()
            assert len(body) == 10
            rows.append({
                "case_id": sc["case_id"],
                "category": sc["category"],
                "description": sc["description"],
                "old_v02_score": old_sr.threat_score,
                "old_v02_hr": old_sr.human_review_required,
                "phase24f_score": body["threat_score"],
                "phase24f_hr": body["human_review_required"],
                "latency_ms": ms,
                "fallback": "AI_NARRATIVE_FALLBACK" in body["reason_codes"],
                "response": body,
            })
            print(f"[{sc['case_id']}] old={old_sr.threat_score}({old_sr.human_review_required}) -> 24f={body['threat_score']}({body['human_review_required']}) ms={ms} fb={'AI_NARRATIVE_FALLBACK' in body['reason_codes']}")
        report["team_15_results"] = rows

        # 4. Concurrent 4-request burst through live local /analyze
        t0 = time.perf_counter()
        burst_payloads = [
            _mk(f"conc-{i}", "perimeter_loitering", 10.0 + i * 20.0, 0.90, meta={"track_count": 1})
            for i in range(4)
        ]
        resps = await asyncio.gather(*(client.post(f"{LOCAL_BASE}/analyze", json=p) for p in burst_payloads))
        wall_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        conc_rows = [
            {"id": f"conc-{i}", "status": r.status_code, "score": r.json()["threat_score"], "hr": r.json()["human_review_required"], "fb": "AI_NARRATIVE_FALLBACK" in r.json()["reason_codes"]}
            for i, r in enumerate(resps)
        ]
        report["concurrency_burst_4"] = {"wall_ms": wall_ms, "all_200": all(r.status_code == 200 for r in resps), "results": conc_rows}
        print("Concurrency 4 burst:", json.dumps(report["concurrency_burst_4"]))

        # 5. Live authenticated ngrok end-to-end synthetic POST /analyze (only if configured!)
        if ngrok_check.get("configured") and pub:
            tok = SECRET_FILE.read_text(encoding="utf-8").strip()
            t0 = time.perf_counter()
            r_ng = await client.post(f"{pub}/analyze", headers={"Authorization": f"Bearer {tok}"}, json=_mk("ng-e2e-syn", "abandoned_object", 120.0, 0.93, meta={"track_count": 1}), timeout=10.0)
            ms_ng = round((time.perf_counter() - t0) * 1000.0, 1)
            report["ngrok_e2e_synthetic"] = {
                "status": r_ng.status_code,
                "latency_ms": ms_ng,
                "exact_10_fields": len(r_ng.json()) == 10 if r_ng.status_code == 200 else False,
                "score": r_ng.json().get("threat_score") if r_ng.status_code == 200 else None,
                "hr": r_ng.json().get("human_review_required") if r_ng.status_code == 200 else None,
            }
            print("Ngrok e2e synthetic:", json.dumps(report["ngrok_e2e_synthetic"]))

    out_path = OUT_DIR / "phase25_live_team_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved full live results -> {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
