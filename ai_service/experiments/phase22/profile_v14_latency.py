"""Phase 22 Latency Profiler: exact stage-by-stage breakdown for v1.4 (108 scenarios).

Records per request:
- queue_wait_ms
- prompt_eval_ms / prompt_eval_count
- token_gen_ms / eval_count
- load_duration_ms (warm vs cold)
- validation_ms
- retry_ms (and retry reason / token counts)
- serialization_ms
- total_ms / within_4_2s
- GPU util & VRAM snapshots
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

from ai_service.config import AIServiceSettings
from ai_service.experiments.phase22.eval_phase22_v13_vs_v14 import (
    OUT_DIR,
    _prep,
    build_108_scenarios,
)
from ai_service.main import (
    _build_retry_feedback,
    _build_scoring_summary_for_prompt,
    _extract_observation_dicts_for_prompt,
    warmup_ollama_model,
)
from ai_service.ollama_client import (
    OllamaClient,
    OllamaClientError,
    OllamaConnectionError,
    OllamaResponseError,
    OllamaTimeoutError,
)
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.schemas import AIAnalyzeResponse
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, score_feature_bundle
from ai_service.validator import validate_and_assemble_response


def gpu_snap() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
            text=True, timeout=5,
        ).strip()
        a, b, c, d = [int(x.strip()) for x in out.split(",")]
        return {"vram_used_mib": a, "vram_total_mib": b, "gpu_util_pct": c, "temp_c": d}
    except Exception as exc:
        return {"error": str(exc)}


async def run_profiled_one(
    client: OllamaClient,
    settings: AIServiceSettings,
    c: dict[str, Any],
    *,
    sem: asyncio.Semaphore,
    queue_state: dict[str, int],
    prompt_version: str = "v1.4",
    min_retry_budget: float | None = None,
    max_queue_depth: int = 8,
) -> dict[str, Any]:
    t_start = time.monotonic()
    deadline = t_start + settings.AI_REQUEST_DEADLINE_SECONDS
    retry_min = settings.AI_MIN_RETRY_BUDGET_SECONDS if min_retry_budget is None else min_retry_budget

    req, bundle, osint_b = _prep(c)
    sr = score_feature_bundle(bundle, policy=DEFAULT_PROVISIONAL_POLICY)
    obs_avail = bundle.observations_available
    durs = tuple(e.duration_sec for e in bundle.events) if obs_avail else ()
    tcs = tuple(e.reported_track_count for e in bundle.events if e.reported_track_count is not None) if obs_avail else ()
    veh = bool(obs_avail and any(e.vehicle_present is not None for e in bundle.events))
    prompt = build_grounded_prompt(
        req, prompt_version=prompt_version,
        cv_observations=_extract_observation_dicts_for_prompt(bundle),
        cv_observations_available=obs_avail,
        scoring_summary=_build_scoring_summary_for_prompt(sr, bundle),
        osint_bundle=osint_b,
    )

    queue_wait_ms = 0.0
    prompt_eval_ms = 0.0
    token_gen_ms = 0.0
    load_duration_ms = 0.0
    prompt_tokens = 0
    output_tokens = 0
    done_reason = None
    validation_ms = 0.0
    retry_ms = 0.0
    retry_prompt_tokens = 0
    retry_output_tokens = 0
    retry_reason = None
    retry_skipped_low_budget = False
    queue_rejected = False
    retried = False
    rescued = False
    raw, err, detail, active_model = None, None, None, settings.OLLAMA_MODEL

    # Bounded queue admission + semaphore wait
    t_q = time.monotonic()
    if queue_state["waiting"] >= max_queue_depth:
        queue_rejected = True
        err = "AI_SERVICE_TIMEOUT"
        detail = f"Queue depth limit ({max_queue_depth}) reached; immediate fallback."
    else:
        acquired = False
        queue_state["waiting"] += 1
        try:
            rem_q = max(0.05, deadline - time.monotonic() - 0.28)
            try:
                await asyncio.wait_for(sem.acquire(), timeout=rem_q)
                acquired = True
            except asyncio.TimeoutError:
                err = "AI_SERVICE_TIMEOUT"
                detail = "Timed out waiting in inference queue."
            finally:
                queue_state["waiting"] -= 1
            queue_wait_ms = round((time.monotonic() - t_q) * 1000.0, 1)

            if acquired:
                ollama_budget = deadline - time.monotonic() - 0.28
                if ollama_budget <= 0.15:
                    err = "AI_SERVICE_TIMEOUT"
                    detail = "Insufficient deadline budget after queue wait."
                else:
                    try:
                        gen = await client.generate_narrative(
                            system_prompt=prompt.system_prompt,
                            user_prompt=prompt.user_prompt,
                            timeout_seconds=min(settings.OLLAMA_TIMEOUT_SECONDS, ollama_budget),
                        )
                        raw = gen.narrative
                        active_model = gen.model or active_model
                        prompt_eval_ms = round(float(gen.prompt_eval_duration_ms or 0.0), 1)
                        token_gen_ms = round(float(gen.eval_duration_ms or 0.0), 1)
                        load_duration_ms = round(float(gen.load_duration_ms or 0.0), 1)
                        prompt_tokens = int(gen.prompt_eval_count or 0)
                        output_tokens = int(gen.eval_count or 0)
                        done_reason = gen.done_reason
                    except OllamaTimeoutError as exc:
                        err, detail = "AI_SERVICE_TIMEOUT", str(exc)
                    except OllamaResponseError as exc:
                        err, detail = "AI_INVALID_SCHEMA", str(exc)
                    except (OllamaConnectionError, OllamaClientError) as exc:
                        err, detail = "AI_SERVICE_ERROR", str(exc)
        finally:
            if acquired:
                sem.release()

    t_val = time.monotonic()
    val = validate_and_assemble_response(
        req, sr, osint_b, model_name=active_model, system_prompt_version=prompt_version,
        llm_narrative_raw=raw, observations_available=obs_avail,
        allowed_duration_values=durs, allowed_track_counts=tcs,
        vehicle_present_available=veh, error_reason_code=err, error_detail=detail,
        preserve_deterministic_score=True,
    )
    validation_ms = round((time.monotonic() - t_val) * 1000.0, 2)
    first_fail = (val.fallback_reason or err) if val.used_narrative_fallback else None

    # Deadline-aware single corrective retry
    if val.used_narrative_fallback and err in (None, "AI_INVALID_SCHEMA") and not queue_rejected:
        rem_retry = deadline - time.monotonic() - 0.28
        if rem_retry >= retry_min and queue_state["waiting"] < max_queue_depth:
            retried = True
            retry_reason = first_fail
            t_r = time.monotonic()
            r_raw, r_err, r_det = None, None, None
            r_acq = False
            queue_state["waiting"] += 1
            try:
                try:
                    await asyncio.wait_for(sem.acquire(), timeout=max(0.05, rem_retry - 0.1))
                    r_acq = True
                except asyncio.TimeoutError:
                    r_err, r_det = "AI_SERVICE_TIMEOUT", "Retry queue wait timed out."
                finally:
                    queue_state["waiting"] -= 1
                if r_acq:
                    r_budget = min(settings.OLLAMA_TIMEOUT_SECONDS, deadline - time.monotonic() - 0.28)
                    try:
                        gen2 = await client.generate_narrative(
                            system_prompt=prompt.system_prompt,
                            user_prompt=prompt.user_prompt + _build_retry_feedback(first_fail),
                            timeout_seconds=max(0.2, r_budget),
                        )
                        r_raw = gen2.narrative
                        retry_prompt_tokens = int(gen2.prompt_eval_count or 0)
                        retry_output_tokens = int(gen2.eval_count or 0)
                    except OllamaTimeoutError as exc:
                        r_err, r_det = "AI_SERVICE_TIMEOUT", str(exc)
                    except OllamaResponseError as exc:
                        r_err, r_det = "AI_INVALID_SCHEMA", str(exc)
                    except (OllamaConnectionError, OllamaClientError) as exc:
                        r_err, r_det = "AI_SERVICE_ERROR", str(exc)
            finally:
                if r_acq:
                    sem.release()
            v2 = validate_and_assemble_response(
                req, sr, osint_b, model_name=active_model, system_prompt_version=prompt_version,
                llm_narrative_raw=r_raw, observations_available=obs_avail,
                allowed_duration_values=durs, allowed_track_counts=tcs,
                vehicle_present_available=veh, error_reason_code=r_err, error_detail=r_det,
                preserve_deterministic_score=True,
            )
            retry_ms = round((time.monotonic() - t_r) * 1000.0, 1)
            if not v2.used_narrative_fallback:
                rescued = True
            val = v2
        else:
            retry_skipped_low_budget = True

    t_ser = time.monotonic()
    payload = val.response.model_dump()
    AIAnalyzeResponse.model_validate(payload)
    _ = json.dumps(payload)
    ser_ms = round((time.monotonic() - t_ser) * 1000.0, 2)

    total_ms = round((time.monotonic() - t_start) * 1000.0, 1)
    return {
        "case_id": c["case_id"],
        "group": c["group"],
        "event_type": c["event_type"],
        "total_ms": total_ms,
        "within_4_2s": total_ms <= 4200.0,
        "queue_wait_ms": queue_wait_ms,
        "load_duration_ms": load_duration_ms,
        "prompt_eval_ms": prompt_eval_ms,
        "token_gen_ms": token_gen_ms,
        "validation_ms": validation_ms,
        "retry_ms": retry_ms,
        "serialization_ms": ser_ms,
        "prompt_tokens": prompt_tokens,
        "output_tokens": output_tokens,
        "retry_prompt_tokens": retry_prompt_tokens,
        "retry_output_tokens": retry_output_tokens,
        "done_reason": done_reason,
        "retried": retried,
        "rescued": rescued,
        "retry_skipped_low_budget": retry_skipped_low_budget,
        "queue_rejected": queue_rejected,
        "used_fallback": val.used_narrative_fallback,
        "first_failure": first_fail,
        "final_failure": (val.fallback_reason or err) if val.used_narrative_fallback else None,
        "schema_10_ok": len(payload) == 10,
        "hr": payload["human_review_required"],
        "threat_score": payload["threat_score"],
        "summary": payload["summary"],
        "explanation": payload["explanation"],
        "recommended_review": payload["recommended_review"],
    }


async def profile_run(label: str, *, num_predict: int, min_retry_budget: float, out_name: str, run_conc: bool = False) -> dict[str, Any]:
    cases = build_108_scenarios()
    settings = AIServiceSettings(
        _env_file=None, OLLAMA_BASE_URL="http://127.0.0.1:11434", OLLAMA_MODEL="qwen3:4b",
        OLLAMA_TIMEOUT_SECONDS=4.0, AI_REQUEST_DEADLINE_SECONDS=4.2,
        AI_MAX_NARRATIVE_RETRIES=1, AI_MIN_RETRY_BUDGET_SECONDS=min_retry_budget,
        OLLAMA_NUM_PREDICT=num_predict, OLLAMA_WARMUP_ON_STARTUP=False,
    )
    client = OllamaClient.from_settings(settings, num_ctx=2048, num_predict=num_predict, temperature=0.0, keep_alive="15m")
    warm_ok = await warmup_ollama_model(client, timeout_seconds=60.0)
    gpu_warm = gpu_snap()
    sem = asyncio.Semaphore(2)
    qstate = {"waiting": 0}

    rows = []
    vram_peaks = [gpu_warm.get("vram_used_mib", 0)]
    for idx, c in enumerate(cases):
        r = await run_profiled_one(client, settings, c, sem=sem, queue_state=qstate, min_retry_budget=min_retry_budget)
        rows.append(r)
        if idx % 20 == 0:
            s = gpu_snap()
            if "vram_used_mib" in s:
                vram_peaks.append(s["vram_used_mib"])

    lats = sorted(r["total_ms"] for r in rows)
    n = len(rows)
    over = [r for r in rows if not r["within_4_2s"]]
    slowest = sorted(rows, key=lambda x: -x["total_ms"])[:5]
    retries = [r for r in rows if r["retried"] or r["retry_skipped_low_budget"]]

    conc = {}
    if run_conc:
        sample_c = [cases[0], cases[10], cases[50], cases[55], cases[60], cases[65], cases[70], cases[90]]
        for c_lvl in (1, 2, 4, 8):
            c_sem = asyncio.Semaphore(2)
            c_q = {"waiting": 0}
            t0 = time.monotonic()
            outs = await asyncio.gather(*[
                run_profiled_one(client, settings, sample_c[i % len(sample_c)], sem=c_sem, queue_state=c_q, min_retry_budget=min_retry_budget, max_queue_depth=8)
                for i in range(c_lvl)
            ])
            c_lats = sorted(o["total_ms"] for o in outs)
            conc[f"c={c_lvl}"] = {
                "batch_ms": round((time.monotonic() - t0) * 1000.0, 1),
                "per_req_ms": [o["total_ms"] for o in outs],
                "max_queue_wait_ms": max(o["queue_wait_ms"] for o in outs),
                "p95_ms": c_lats[min(len(c_lats) - 1, int(round(0.95 * (len(c_lats) - 1))))],
                "fallbacks": sum(1 for o in outs if o["used_fallback"]),
                "queue_rejected": sum(1 for o in outs if o["queue_rejected"]),
                "over_4_2s": sum(1 for o in outs if not o["within_4_2s"]),
                "schema_10_ok": sum(1 for o in outs if o["schema_10_ok"]),
            }

    summary = {
        "label": label,
        "num_predict": num_predict,
        "min_retry_budget": min_retry_budget,
        "warm_ok": warm_ok,
        "gpu_after_warm": gpu_warm,
        "peak_vram_mib": max(vram_peaks),
        "n": n,
        "first_attempt_accepted": sum(1 for r in rows if not r["retried"] and not r["retry_skipped_low_budget"] and not r["used_fallback"]),
        "retried": sum(1 for r in rows if r["retried"]),
        "rescued": sum(1 for r in rows if r["rescued"]),
        "retry_skipped_low_budget": sum(1 for r in rows if r["retry_skipped_low_budget"]),
        "final_fallbacks": sum(1 for r in rows if r["used_fallback"]),
        "within_4_2s": sum(1 for r in rows if r["within_4_2s"]),
        "truncated_count": sum(1 for r in rows if r["done_reason"] == "length"),
        "schema_10_ok": sum(1 for r in rows if r["schema_10_ok"]),
        "avg_prompt_tokens": round(sum(r["prompt_tokens"] for r in rows) / n, 1),
        "avg_output_tokens": round(sum(r["output_tokens"] for r in rows) / n, 1),
        "avg_stage_ms": {
            "queue_wait": round(sum(r["queue_wait_ms"] for r in rows) / n, 2),
            "load": round(sum(r["load_duration_ms"] for r in rows) / n, 2),
            "prompt_eval": round(sum(r["prompt_eval_ms"] for r in rows) / n, 1),
            "token_gen": round(sum(r["token_gen_ms"] for r in rows) / n, 1),
            "validation": round(sum(r["validation_ms"] for r in rows) / n, 2),
            "serialization": round(sum(r["serialization_ms"] for r in rows) / n, 2),
        },
        "latency_ms": {
            "min": lats[0], "median": lats[n // 2], "mean": round(sum(lats) / n, 1),
            "p95": lats[min(n - 1, int(round(0.95 * (n - 1))))], "max": lats[-1],
        },
        "first_failure_codes": dict(Counter(r["first_failure"] for r in rows if r["first_failure"])),
        "final_failure_codes": dict(Counter(r["final_failure"] for r in rows if r["final_failure"])),
        "over_4_2s_cases": over,
        "retry_cases": retries,
        "top_5_slowest": slowest,
        "concurrency": conc,
    }
    (OUT_DIR / out_name).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("over_4_2s_cases", "retry_cases", "top_5_slowest")}, indent=2))
    print("OVER_4_2S:", [(x["case_id"], x["total_ms"], x["first_failure"], x["final_failure"], x["retried"]) for x in over])
    print("RETRIES:", [(x["case_id"], x["total_ms"], x["first_failure"], x["final_failure"], x["retried"], x["retry_skipped_low_budget"]) for x in retries])
    return summary


if __name__ == "__main__":
    async def _opt():
        # 1. Retest the exact 2 previously failing cases 5x each
        cases_map = {c["case_id"]: c for c in build_108_scenarios()}
        s = AIServiceSettings(
            _env_file=None, OLLAMA_BASE_URL="http://127.0.0.1:11434", OLLAMA_MODEL="qwen3:4b",
            OLLAMA_TIMEOUT_SECONDS=4.0, AI_REQUEST_DEADLINE_SECONDS=4.2,
            AI_MAX_NARRATIVE_RETRIES=1, AI_MIN_RETRY_BUDGET_SECONDS=2.2,
            OLLAMA_NUM_PREDICT=260, OLLAMA_WARMUP_ON_STARTUP=False,
        )
        cl = OllamaClient.from_settings(s, num_ctx=2048, num_predict=260, temperature=0.0, keep_alive="15m")
        await warmup_ollama_model(cl, timeout_seconds=60.0)
        retest = {}
        for cid in ("p22-zone_-04", "p22-hipri-01"):
            sem, q = asyncio.Semaphore(2), {"waiting": 0}
            outs = [await run_profiled_one(cl, s, cases_map[cid], sem=sem, queue_state=q, min_retry_budget=2.2) for _ in range(5)]
            retest[cid] = {
                "runs": [(o["total_ms"], o["output_tokens"], o["used_fallback"], o["retried"], o["first_failure"]) for o in outs],
                "passed_5_of_5": sum(1 for o in outs if not o["used_fallback"] and o["within_4_2s"]),
            }
        print("RETEST_2_OVERRUNS_5X:", json.dumps(retest, indent=2))
        # 2. Full 108-case optimized v1.4 benchmark + c=1,2,4,8 concurrency check
        await profile_run("optimized_v1_4_profile", num_predict=260, min_retry_budget=2.2, out_name="phase22_latency_optimized.json", run_conc=True)

    asyncio.run(_opt())
