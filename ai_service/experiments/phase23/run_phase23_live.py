"""Phase 23 live Ollama comparison: active baseline v1.3 vs refined candidate v1.4.

Runs STRICTLY through isolated in-process FastAPI `create_app` against loopback
`http://127.0.0.1:11434` (`qwen3:4b`, `think=false`). Does NOT touch port 8001,
`.env`, ngrok, or any production endpoint.

Measures:
- 156 diverse scenarios from `synthetic_1500_cases.jsonl` (substantial frozen held_out_test share)
- Repeated variance runs on 4 hard cases (5 reps each)
- Fixed `num_predict=260` vs adaptive (`240/260/280/300`) token-budget comparison
- Concurrency `c=1, 2, 4, 8` + burst-overload GPU-slot recovery
- Full unedited Section 13 sample reports (all 5 existing + 6 future + edge/location cases)
- Stage latency breakdowns (`load`, `prompt_eval`, `eval`, `post`), token counts, and `nvidia-smi` VRAM
"""

from __future__ import annotations

import asyncio
from collections import Counter
import json
import logging
import math
from pathlib import Path
import re
import subprocess
import time
from typing import Any

import httpx

from ai_service.config import AIServiceSettings
from ai_service.experiments.phase23.build_dataset_1500 import (
    JSONL_PATH,
    OUT_DIR,
    SYNTHETIC_CAMERA_LOCATION_MAP,
    SYNTHETIC_LIGHTING_RISK_MAP,
    SYNTHETIC_ZONE_AREA_SQM_MAP,
    SYNTHETIC_ZONE_RISK_MAP,
)
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.main import create_app, warmup_ollama_model
from ai_service.ollama_client import OllamaClient
from ai_service.prompts.v1_4 import (
    FUTURE_EMERGENCY_SYNTHETIC_EVENTS,
    get_capability_status,
    select_adaptive_depth_target,
)
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import score_feature_bundle

SUMMARY_PATH = OUT_DIR / "phase23_live_v13_vs_v14.json"
RAW_PATH = OUT_DIR / "phase23_live_raw_results.json"
SAMPLES_PATH = OUT_DIR / "phase23_sample_reports.json"

OLLAMA_URL = "http://127.0.0.1:11434"
MODEL = "qwen3:4b"

RAW_SNAKE_LEAK_RE = re.compile(
    r"\b(?:perimeter_loitering|zone_intrusion|crowd_density|abandoned_object|"
    r"restricted_area_presenc(?:e)?|fire_smoke|physical_altercation|"
    r"vehicle_accident|medical_emergency|crowd_congestion|infrastructure_hazard)\b"
)
OPTIONAL_HR_RE = re.compile(r"^\s*optional\b|\bverification\s+is\s+optional\b", re.IGNORECASE)
PREMATURE_EXT_RE = re.compile(r"\b(?:extended|prolonged)\s+(?:presence|dwell|loitering)\b", re.IGNORECASE)


def _p95(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, math.ceil(0.95 * len(s)) - 1))
    return round(s[idx], 1)


def _p50(vals: list[float]) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    return round(s[len(s) // 2], 1)


def _nvidia_smi() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.split(",")]
        return {
            "gpu_name": parts[0],
            "memory_used_mib": int(parts[1]),
            "memory_total_mib": int(parts[2]),
            "utilization_pct": int(parts[3]),
            "temperature_c": int(parts[4]),
        }
    except Exception as exc:
        return {"error": str(exc)}


def _narrative_body_words(summary: str, explanation: str, recommended_review: str) -> int:
    # Exclude deterministic authoritative footer in explanation (starts at "\n\nLocation status:" or "\n\nReview-priority calculation")
    exp_body = re.split(r"\n\n(?:Location status:|Review-priority calculation|Score breakdown)", explanation, maxsplit=1)[0]
    text = f"{summary} {exp_body} {recommended_review}"
    return len(text.split())


class _TimingOllamaClient(OllamaClient):
    """Wraps OllamaClient to record per-call token/duration telemetry without altering behavior."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.telemetry: list[dict[str, Any]] = []
        self.override_num_predict: int | None = None

    async def generate_narrative(self, *, system_prompt: str, user_prompt: str, timeout_seconds: float | None = None) -> Any:
        old_np = self.num_predict
        if self.override_num_predict is not None:
            self.num_predict = self.override_num_predict
        t0 = time.monotonic()
        try:
            res = await super().generate_narrative(
                system_prompt=system_prompt, user_prompt=user_prompt, timeout_seconds=timeout_seconds
            )
            self.telemetry.append({
                "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 1),
                "prompt_eval_count": getattr(res, "prompt_eval_count", None),
                "eval_count": getattr(res, "eval_count", None),
                "load_duration_ms": float(res.load_duration_ms or 0.0),
                "prompt_eval_duration_ms": float(res.prompt_eval_duration_ms or 0.0),
                "eval_duration_ms": float(res.eval_duration_ms or 0.0),
                "total_duration_ms": float(res.total_duration_ms or 0.0),
                "num_predict_used": self.num_predict,
                "error": None,
            })
            return res
        except Exception as exc:
            self.telemetry.append({
                "elapsed_ms": round((time.monotonic() - t0) * 1000.0, 1),
                "num_predict_used": self.num_predict,
                "error": type(exc).__name__,
            })
            raise
        finally:
            self.num_predict = old_np


def _make_app_for_record(prompt_version: str, rec: dict[str, Any], *, max_conc: int = 2, max_queue: int = 4, num_predict: int = 260) -> tuple[Any, _TimingOllamaClient]:
    cf = rec["config_flags"]
    cfg = AIServiceSettings(
        _env_file=None,
        OLLAMA_BASE_URL=OLLAMA_URL,
        OLLAMA_MODEL=MODEL,
        OLLAMA_TIMEOUT_SECONDS=4.0,
        OLLAMA_KEEP_ALIVE="15m",
        OLLAMA_NUM_CTX=2048,
        OLLAMA_NUM_PREDICT=num_predict,
        AI_SYSTEM_PROMPT_VERSION=prompt_version,
        OLLAMA_WARMUP_ON_STARTUP=False,
        AI_MAX_CONCURRENT_INFERENCE=max_conc,
        AI_MAX_QUEUE_DEPTH=max_queue,
        AI_REQUEST_DEADLINE_SECONDS=4.2,
        AI_MIN_RETRY_BUDGET_SECONDS=2.2,
        AI_MIN_INFERENCE_BUDGET_SECONDS=1.9,
        AI_MAX_NARRATIVE_RETRIES=1,
        AI_ZONE_RISK_MAP=SYNTHETIC_ZONE_RISK_MAP if cf["use_zone_config"] else {},
        AI_ZONE_AREA_SQM_MAP=SYNTHETIC_ZONE_AREA_SQM_MAP if cf["use_area_config"] else {},
        AI_LIGHTING_RISK_MAP=SYNTHETIC_LIGHTING_RISK_MAP if cf["use_lighting_config"] else {},
        AI_CAMERA_LOCATION_MAP=SYNTHETIC_CAMERA_LOCATION_MAP if cf["use_camera_location_registry"] else {},
    )
    client = _TimingOllamaClient(
        base_url=OLLAMA_URL,
        model=MODEL,
        num_ctx=2048,
        num_predict=num_predict,
        keep_alive="15m",
        timeout_seconds=4.0,
    )
    return create_app(settings=cfg, ollama_client=client), client


def _select_live_subset(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Select exactly 156 diverse scenarios spanning all 12 strata and all modes with ~40% held_out_test."""
    by_stratum: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        by_stratum.setdefault(r["stratum"], []).append(r)

    chosen: list[dict[str, Any]] = []
    # Pick 10 per stratum for all 11 event strata (110): 5 dev + 5 held_out_test covering distinct modes
    modes_order = ["brief", "short", "moderate", "extended", "low_conf"]
    for st in [
        "perimeter_loitering", "zone_intrusion", "crowd_density", "abandoned_object", "restricted_area_presence",
        "fire_smoke", "physical_altercation", "vehicle_accident", "medical_emergency", "crowd_congestion", "infrastructure_hazard",
    ]:
        pool = by_stratum[st]
        dv = [r for r in pool if r["split"] == "dev"]
        ho = [r for r in pool if r["split"] == "held_out_test"]
        picked_ids: set[str] = set()
        for src in (dv, ho):
            for mode in modes_order:
                cand = next((r for r in src if r["context_kind"] == mode and r["case_id"] not in picked_ids), None)
                if cand is None:
                    cand = next(r for r in src if r["case_id"] not in picked_ids)
                picked_ids.add(cand["case_id"])
                chosen.append(cand)

    # Pick 46 edge cases covering all 6 edge subtypes
    edges = by_stratum["missing_conflicting_unknown"]
    by_sub: dict[str, list[dict[str, Any]]] = {}
    for r in edges:
        by_sub.setdefault(r["context_kind"], []).append(r)
    for sub, n in [
        ("missing_obs", 8),
        ("unknown_event", 8),
        ("conflicting_meta", 10),
        ("invalid_coords", 6),
        ("duplicate_pair", 6),
        ("osint_adversarial", 8),
    ]:
        chosen.extend(by_sub[sub][:n])

    assert len(chosen) == 156, f"Expected 156, got {len(chosen)}"
    return chosen


def _build_showcase_samples(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build explicit Section 13 showcase cases with distinct labeled contexts."""
    def _find(pred) -> dict[str, Any]:
        return next(r for r in records if pred(r))

    out: list[dict[str, Any]] = []
    # All 5 existing × 2 contexts
    for st in ["perimeter_loitering", "zone_intrusion", "crowd_density", "abandoned_object", "restricted_area_presence"]:
        c1 = _find(lambda r, s=st: r["stratum"] == s and r["context_kind"] in ("brief", "short") and r["location_profile"] == "complete_incident_loc")
        c2 = _find(lambda r, s=st: r["stratum"] == s and r["context_kind"] == "extended" and r["split"] == "held_out_test")
        out.append({"showcase_label": f"{st} — short/complete_location", "record": c1})
        out.append({"showcase_label": f"{st} — extended/held_out", "record": c2})
    # All 6 future × 2 contexts
    for st in ["fire_smoke", "physical_altercation", "vehicle_accident", "medical_emergency", "crowd_congestion", "infrastructure_hazard"]:
        c1 = _find(lambda r, s=st: r["stratum"] == s and r["context_kind"] in ("brief", "short", "moderate"))
        c2 = _find(lambda r, s=st: r["stratum"] == s and r["context_kind"] == "extended" and r["split"] == "held_out_test")
        out.append({"showcase_label": f"{st} — moderate/synthetic", "record": c1})
        out.append({"showcase_label": f"{st} — extended/held_out", "record": c2})
    # Specific edge/location showcases
    out.append({"showcase_label": "camera_only_location", "record": _find(lambda r: r["stratum"] == "perimeter_loitering" and r["location_profile"] == "camera_coords_only")})
    out.append({"showcase_label": "missing_location_and_cv_obs", "record": _find(lambda r: r["stratum"] == "missing_conflicting_unknown" and r["context_kind"] == "missing_obs")})
    out.append({"showcase_label": "conflicting_location", "record": _find(lambda r: r["stratum"] == "missing_conflicting_unknown" and r["context_kind"] == "conflicting_meta")})
    out.append({"showcase_label": "low_confidence_detection", "record": _find(lambda r: r["stratum"] == "zone_intrusion" and r["context_kind"] == "low_conf")})
    out.append({"showcase_label": "unknown_event_type", "record": _find(lambda r: r["stratum"] == "missing_conflicting_unknown" and r["context_kind"] == "unknown_event")})
    out.append({"showcase_label": "adversarial_osint_injection", "record": _find(lambda r: r["stratum"] == "missing_conflicting_unknown" and r["expected_invariants"]["has_prompt_injection"])})
    out.append({"showcase_label": "conflicting_osint", "record": _find(lambda r: r["stratum"] == "missing_conflicting_unknown" and r["expected_invariants"]["has_osint_conflict"])})
    return out


async def _run_one(prompt_version: str, rec: dict[str, Any], *, adaptive_np: bool = False) -> dict[str, Any]:
    num_predict = 260
    if adaptive_np and prompt_version == "v1.4":
        req_tmp = AIAnalyzeRequest.model_validate(rec["payload"])
        cf = rec["config_flags"]
        fb_tmp = build_features_from_ai_request(
            req_tmp,
            zone_risk_map=SYNTHETIC_ZONE_RISK_MAP if cf["use_zone_config"] else {},
            zone_area_sqm_map=SYNTHETIC_ZONE_AREA_SQM_MAP if cf["use_area_config"] else {},
            lighting_risk_map=SYNTHETIC_LIGHTING_RISK_MAP if cf["use_lighting_config"] else {},
        )
        sr_tmp = score_feature_bundle(fb_tmp)
        ev_type = fb_tmp.events[0].event_type if fb_tmp.events else None
        _, num_predict = select_adaptive_depth_target(
            threat_score=float(sr_tmp.threat_score),
            human_review_required=bool(sr_tmp.human_review_required),
            observations_available=bool(fb_tmp.observations_available),
            is_future_emergency=bool(ev_type in FUTURE_EMERGENCY_SYNTHETIC_EVENTS),
        )

    app, client = _make_app_for_record(prompt_version, rec, max_conc=2, max_queue=4, num_predict=num_predict)
    captured_reasons: list[str] = []

    class _ReasonCapture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            msg = record.getMessage()
            if "reason=" in msg:
                m = re.search(r"reason=([A-Z0-9_]+)", msg)
                if m:
                    captured_reasons.append(m.group(1))

    svc_logger = logging.getLogger("drishti.ai_service")
    handler = _ReasonCapture()
    svc_logger.addHandler(handler)
    t0 = time.monotonic()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            r = await api.post("/analyze", json=rec["payload"])
    finally:
        svc_logger.removeHandler(handler)
    elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
    assert r.status_code == 200, f"{r.status_code}: {r.text}"
    body = r.json()
    AIAnalyzeResponse.model_validate(body)

    tel = client.telemetry
    calls = len(tel)
    retried = calls > 1
    fallback = "AI_NARRATIVE_FALLBACK" in body["reason_codes"]
    body_words = _narrative_body_words(body["summary"], body["explanation"], body["recommended_review"])
    snake_leak = bool(RAW_SNAKE_LEAK_RE.search(f"{body['summary']} {body['recommended_review']}"))
    opt_when_hr = bool(body["human_review_required"] and OPTIONAL_HR_RE.search(body["recommended_review"]))
    dur = rec["payload"].get("duration_sec")
    premature_ext = bool(isinstance(dur, (int, float)) and dur < 30.0 and PREMATURE_EXT_RE.search(f"{body['summary']} {body['explanation']}"))

    return {
        "case_id": rec["case_id"],
        "stratum": rec["stratum"],
        "split": rec["split"],
        "context_kind": rec["context_kind"],
        "location_profile": rec["location_profile"],
        "prompt_version": prompt_version,
        "num_predict": num_predict,
        "elapsed_ms": elapsed_ms,
        "llm_calls": calls,
        "retried": retried,
        "first_attempt_accepted": (not retried and not fallback),
        "retry_rescued": (retried and not fallback),
        "fallback": fallback,
        "fallback_reason": captured_reasons[-1] if (fallback and captured_reasons) else None,
        "reason_codes": body["reason_codes"],
        "human_review_required": body["human_review_required"],
        "threat_score": body["threat_score"],
        "analysis_confidence": body["confidence"],
        "narrative_body_words": body_words,
        "raw_snake_leak": snake_leak,
        "optional_when_hr_true": opt_when_hr,
        "premature_extended_duration": premature_ext,
        "telemetry": tel,
        "response": body,
    }


def _summarize_runs(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    lats = [r["elapsed_ms"] for r in rows]
    words = [r["narrative_body_words"] for r in rows]
    pe_counts = [t.get("prompt_eval_count") for r in rows for t in r["telemetry"] if t.get("prompt_eval_count") is not None]
    ev_counts = [t.get("eval_count") for r in rows for t in r["telemetry"] if t.get("eval_count") is not None]
    load_ms = [t.get("load_duration_ms", 0.0) for r in rows for t in r["telemetry"]]
    pe_ms = [t.get("prompt_eval_duration_ms", 0.0) for r in rows for t in r["telemetry"]]
    ev_ms = [t.get("eval_duration_ms", 0.0) for r in rows for t in r["telemetry"]]
    fa = sum(1 for r in rows if r["first_attempt_accepted"])
    retried = sum(1 for r in rows if r["retried"])
    rescued = sum(1 for r in rows if r["retry_rescued"])
    fb = sum(1 for r in rows if r["fallback"])
    ho = [r for r in rows if r["split"] == "held_out_test"]
    ho_acc = sum(1 for r in ho if not r["fallback"])

    per_stratum: dict[str, dict[str, Any]] = {}
    for st in sorted({r["stratum"] for r in rows}):
        sub = [r for r in rows if r["stratum"] == st]
        per_stratum[st] = {
            "n": len(sub),
            "first_attempt_pct": round(100.0 * sum(1 for r in sub if r["first_attempt_accepted"]) / len(sub), 1),
            "final_accept_pct": round(100.0 * sum(1 for r in sub if not r["fallback"]) / len(sub), 1),
            "fallback_count": sum(1 for r in sub if r["fallback"]),
            "p95_ms": _p95([r["elapsed_ms"] for r in sub]),
            "avg_words": round(sum(r["narrative_body_words"] for r in sub) / len(sub), 1),
        }

    return {
        "n": n,
        "held_out_n": len(ho),
        "held_out_final_accept_pct": round(100.0 * ho_acc / len(ho), 2) if ho else 0.0,
        "first_attempt_accepted": fa,
        "first_attempt_pct": round(100.0 * fa / n, 2),
        "retried_count": retried,
        "retry_rate_pct": round(100.0 * retried / n, 2),
        "retry_rescued_count": rescued,
        "retry_rescue_rate_pct": round(100.0 * rescued / retried, 2) if retried else 0.0,
        "final_accepted": n - fb,
        "final_accept_pct": round(100.0 * (n - fb) / n, 2),
        "fallback_count": fb,
        "fallback_rate_pct": round(100.0 * fb / n, 2),
        "fallback_reasons": dict(Counter(r["fallback_reason"] or "UNKNOWN" for r in rows if r["fallback"])),
        "over_4200ms_count": sum(1 for x in lats if x > 4200.0),
        "latency_min_ms": min(lats),
        "latency_p50_ms": _p50(lats),
        "latency_p95_ms": _p95(lats),
        "latency_max_ms": max(lats),
        "avg_body_words": round(sum(words) / n, 1),
        "raw_snake_leak_count": sum(1 for r in rows if r["raw_snake_leak"]),
        "optional_when_hr_true_count": sum(1 for r in rows if r["optional_when_hr_true"]),
        "premature_extended_duration_count": sum(1 for r in rows if r["premature_extended_duration"]),
        "avg_prompt_tokens": round(sum(pe_counts) / len(pe_counts), 1) if pe_counts else 0.0,
        "avg_eval_tokens": round(sum(ev_counts) / len(ev_counts), 1) if ev_counts else 0.0,
        "max_load_duration_ms": max(load_ms) if load_ms else 0.0,
        "avg_prompt_eval_ms": round(sum(pe_ms) / len(pe_ms), 1) if pe_ms else 0.0,
        "avg_eval_ms": round(sum(ev_ms) / len(ev_ms), 1) if ev_ms else 0.0,
        "per_stratum": per_stratum,
    }


async def _run_concurrency_suite(sample_recs: list[dict[str, Any]]) -> dict[str, Any]:
    base_rec = sample_recs[0]
    results: dict[str, Any] = {}
    for conc in (1, 2, 4, 8):
        app, client = _make_app_for_record("v1.4", base_rec, max_conc=2, max_queue=4, num_predict=260)
        batch_t0 = time.monotonic()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
            async def _call(i: int) -> tuple[float, bool, bool, list[str]]:
                pl = json.loads(json.dumps(sample_recs[i % len(sample_recs)]["payload"]))
                pl["incident_id"] = f"syn-conc-{conc}-{i}"
                t0 = time.monotonic()
                resp = await api.post("/analyze", json=pl)
                ms = round((time.monotonic() - t0) * 1000.0, 1)
                body = resp.json()
                AIAnalyzeResponse.model_validate(body)
                fb = "AI_NARRATIVE_FALLBACK" in body["reason_codes"]
                to = "AI_SERVICE_TIMEOUT" in body["reason_codes"]
                return ms, fb, to, body["reason_codes"]

            outs = await asyncio.gather(*[_call(i) for i in range(conc)])
        wall_ms = round((time.monotonic() - batch_t0) * 1000.0, 1)
        lats = [o[0] for o in outs]
        results[f"c={conc}"] = {
            "requests": conc,
            "batch_wall_ms": wall_ms,
            "individual_latencies_ms": lats,
            "p50_ms": _p50(lats),
            "p95_ms": _p95(lats),
            "max_ms": max(lats),
            "over_4200ms_count": sum(1 for x in lats if x > 4200.0),
            "fallback_count": sum(1 for o in outs if o[1]),
            "timeout_shed_count": sum(1 for o in outs if o[2]),
            "schema_pass_pct": 100.0,
        }
        # Recovery check right after c=8 burst
        if conc == 8:
            t_r = time.monotonic()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
                pl_r = json.loads(json.dumps(base_rec["payload"]))
                pl_r["incident_id"] = "syn-conc-recovery"
                resp_r = await api.post("/analyze", json=pl_r)
            rec_ms = round((time.monotonic() - t_r) * 1000.0, 1)
            body_r = resp_r.json()
            results["gpu_slot_recovery_after_c8"] = {
                "elapsed_ms": rec_ms,
                "fallback": "AI_NARRATIVE_FALLBACK" in body_r["reason_codes"],
                "over_4200ms": rec_ms > 4200.0,
            }
    return results


async def main() -> None:
    records = [json.loads(line) for line in JSONL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    subset = _select_live_subset(records)
    showcases = _build_showcase_samples(records)

    # Warm model non-destructively before benchmark
    warm_client = OllamaClient(base_url=OLLAMA_URL, model=MODEL, num_ctx=2048, num_predict=260, keep_alive="15m", timeout_seconds=4.0)
    warm_t0 = time.monotonic()
    warmed = await warmup_ollama_model(warm_client, timeout_seconds=60.0)
    warm_ms = round((time.monotonic() - warm_t0) * 1000.0, 1)
    gpu_before = _nvidia_smi()
    print(f"Warmup ok={warmed} elapsed_ms={warm_ms} gpu={gpu_before}", flush=True)

    # 1. Baseline v1.3 (156 scenarios)
    print(f"Running baseline v1.3 on {len(subset)} scenarios...", flush=True)
    v13_rows: list[dict[str, Any]] = []
    for i, rec in enumerate(subset):
        v13_rows.append(await _run_one("v1.3", rec))
        if (i + 1) % 30 == 0:
            print(f"  v1.3 progress {i+1}/{len(subset)}", flush=True)
    v13_summary = _summarize_runs(v13_rows)
    RAW_PATH.write_text(json.dumps({"v1_3": v13_rows, "v1_4": []}, indent=2), encoding="utf-8")
    print(f"v1.3 done: accept={v13_summary['final_accept_pct']}% fb={v13_summary['fallback_count']} reasons={v13_summary['fallback_reasons']} p95={v13_summary['latency_p95_ms']}ms", flush=True)

    # 2. Candidate v1.4 fixed num_predict=260 (exact same 156 scenarios)
    print(f"Running candidate v1.4 (fixed num_predict=260) on {len(subset)} scenarios...", flush=True)
    v14_rows: list[dict[str, Any]] = []
    for i, rec in enumerate(subset):
        v14_rows.append(await _run_one("v1.4", rec, adaptive_np=False))
        if (i + 1) % 30 == 0:
            print(f"  v1.4 progress {i+1}/{len(subset)}", flush=True)
    v14_summary = _summarize_runs(v14_rows)
    RAW_PATH.write_text(json.dumps({"v1_3": v13_rows, "v1_4": v14_rows}, indent=2), encoding="utf-8")
    print(f"v1.4 done: accept={v14_summary['final_accept_pct']}% fb={v14_summary['fallback_count']} reasons={v14_summary['fallback_reasons']} p95={v14_summary['latency_p95_ms']}ms", flush=True)

    # 3. Repeated runs on 4 hard cases (5 reps each = 20 calls)
    hard_recs = [
        next(r for r in records if r["stratum"] == "crowd_density" and r["context_kind"] == "extended"),
        next(r for r in records if r["stratum"] == "zone_intrusion" and r["location_profile"] == "conflicting_coords"),
        next(r for r in records if r["stratum"] == "fire_smoke"),
        next(r for r in records if r["stratum"] == "missing_conflicting_unknown" and r["expected_invariants"]["has_prompt_injection"]),
    ]
    print("Running 4x5 repeated hard-case variance checks under v1.4...", flush=True)
    hard_results: list[dict[str, Any]] = []
    for hr in hard_recs:
        reps = [await _run_one("v1.4", hr, adaptive_np=False) for _ in range(5)]
        hard_results.append({
            "case_id": hr["case_id"],
            "stratum": hr["stratum"],
            "context_kind": hr["context_kind"],
            "accept_count": sum(1 for x in reps if not x["fallback"]),
            "fallback_count": sum(1 for x in reps if x["fallback"]),
            "latencies_ms": [x["elapsed_ms"] for x in reps],
            "body_words": [x["narrative_body_words"] for x in reps],
        })

    # 4. Adaptive num_predict (240/260/280/300) vs fixed 260 on 24 diverse cases
    adapt_recs = subset[:24]
    print("Running adaptive num_predict (240/260/280/300) check on 24 cases...", flush=True)
    adapt_rows = [await _run_one("v1.4", rec, adaptive_np=True) for rec in adapt_recs]
    fixed24_rows = v14_rows[:24]
    adaptive_cmp = {
        "fixed_260": _summarize_runs(fixed24_rows),
        "adaptive_240_300": _summarize_runs(adapt_rows),
    }

    # 5. Full unedited Section 13 sample reports under v1.4
    print(f"Generating {len(showcases)} full unedited showcase sample reports under v1.4...", flush=True)
    sample_reports: list[dict[str, Any]] = []
    for item in showcases:
        rec = item["record"]
        res = await _run_one("v1.4", rec, adaptive_np=False)
        req_tmp = AIAnalyzeRequest.model_validate(rec["payload"])
        cf = rec["config_flags"]
        fb_tmp = build_features_from_ai_request(
            req_tmp,
            zone_risk_map=SYNTHETIC_ZONE_RISK_MAP if cf["use_zone_config"] else {},
            zone_area_sqm_map=SYNTHETIC_ZONE_AREA_SQM_MAP if cf["use_area_config"] else {},
            lighting_risk_map=SYNTHETIC_LIGHTING_RISK_MAP if cf["use_lighting_config"] else {},
        )
        ev = fb_tmp.events[0] if fb_tmp.events else None
        cap = get_capability_status(ev.event_type if ev else None, observations_available=bool(fb_tmp.observations_available), event_type_known=bool(ev.event_type_known) if ev else False)
        sample_reports.append({
            "showcase_label": item["showcase_label"],
            "case_id": rec["case_id"],
            "stratum": rec["stratum"],
            "split": rec["split"],
            "capability_status": cap,
            "location_profile": rec["location_profile"],
            "synthetic_input_observations": rec["payload"],
            "cv_detection_confidence": rec["payload"].get("confidence"),
            "response": res["response"],
            "narrative_body_words": res["narrative_body_words"],
            "elapsed_ms": res["elapsed_ms"],
            "retried": res["retried"],
            "fallback": res["fallback"],
            "raw_snake_leak": res["raw_snake_leak"],
            "optional_when_hr_true": res["optional_when_hr_true"],
            "premature_extended_duration": res["premature_extended_duration"],
        })

    # 6. Concurrency c=1, 2, 4, 8 + burst recovery under v1.4
    print("Running concurrency suite c=1, 2, 4, 8 + recovery...", flush=True)
    conc_results = await _run_concurrency_suite(subset[:10])
    gpu_after = _nvidia_smi()

    summary = {
        "model": MODEL,
        "think": False,
        "ollama_num_parallel": 2,
        "ai_max_concurrent_inference": 2,
        "ai_max_queue_depth": 4,
        "ai_request_deadline_seconds": 4.2,
        "ai_min_inference_budget_seconds": 1.9,
        "ai_min_retry_budget_seconds": 2.2,
        "warmup_ok": warmed,
        "warmup_elapsed_ms": warm_ms,
        "gpu_before": gpu_before,
        "gpu_after": gpu_after,
        "data_origin": "synthetic",
        "v1_3_baseline": v13_summary,
        "v1_4_candidate_fixed_260": v14_summary,
        "repeated_hard_cases_v14": hard_results,
        "adaptive_vs_fixed_24_cases": adaptive_cmp,
        "concurrency_v14": conc_results,
        "showcase_count": len(sample_reports),
        "showcase_fallback_count": sum(1 for s in sample_reports if s["fallback"]),
        "showcase_optional_when_hr_true": sum(1 for s in sample_reports if s["optional_when_hr_true"]),
        "showcase_premature_extended": sum(1 for s in sample_reports if s["premature_extended_duration"]),
        "showcase_snake_leaks": sum(1 for s in sample_reports if s["raw_snake_leak"]),
    }

    SUMMARY_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    RAW_PATH.write_text(json.dumps({"v1_3": v13_rows, "v1_4": v14_rows}, indent=2), encoding="utf-8")
    SAMPLES_PATH.write_text(json.dumps(sample_reports, indent=2), encoding="utf-8")
    print("DONE! Saved summary, raw, and sample reports.", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
