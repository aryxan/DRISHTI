"""Phase 21A — Live qwen3:4b v1.3 inference evaluation on a diverse synthetic subset.

Connects strictly to local loopback Ollama (http://127.0.0.1:11434) using the
REAL prompt_builder (v1.3), OllamaClient (think=false), validator, bounded
single corrective retry, and 4.2s deadline.
- NO ngrok exposure.
- NO production POST requests.
- NO modifications to production config, .env, or threat_engine.py.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from collections import Counter
from typing import Any

from ai_service.config import AIServiceSettings
from ai_service.experiments.phase21a.build_synthetic_600 import (
    AREA_MAPS,
    LIGHT_MAPS,
    OUT_DIR,
    ZONE_MAPS,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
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
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, score_feature_bundle
from ai_service.validator import validate_and_assemble_response

REQUIRED_10_FIELDS = {
    "incident_id", "model_name", "system_prompt_version", "summary", "explanation",
    "recommended_review", "threat_score", "confidence", "reason_codes", "human_review_required",
}


def _gpu_snapshot() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"],
            text=True, timeout=5,
        ).strip()
        parts = [p.strip() for p in out.split(",")]
        return {"gpu": parts[0], "vram_used_mib": int(parts[1]), "vram_total_mib": int(parts[2]), "gpu_util_pct": int(parts[3]), "temp_c": int(parts[4])}
    except Exception as exc:
        return {"error": str(exc)}


def select_diverse_subset(cases: list[dict[str, Any]], target: int = 30) -> list[dict[str, Any]]:
    """Deterministically pick 30 diverse synthetic scenarios spanning all categories."""
    selected: list[dict[str, Any]] = []
    used: set[str] = set()

    def _add(item: dict[str, Any]) -> None:
        if item["case_id"] not in used and len(selected) < target:
            used.add(item["case_id"])
            selected.append(item)

    # 2 examples per canonical event type: single-cam + verified multi-cam corroborated (10)
    for cat in ["perimeter_loitering", "zone_intrusion", "crowd_density", "abandoned_object", "restricted_area_presenc"]:
        pool = [c for c in cases if c["category"] == cat and c["input_mode"] == "ai_request"]
        if pool:
            _add(pool[0])
        batch_corr = [c for c in cases if c["category"] == cat and c["corroborated_mode"] == "verified_true"]
        if batch_corr:
            _add(batch_corr[0])

    # 3 ordinary activity, 3 false detections, 4 incomplete obs
    for c in [x for x in cases if x["category"] == "ordinary_activity"][:3]:
        _add(c)
    for c in [x for x in cases if x["category"] == "false_detection"][:3]:
        _add(c)
    inc_pool = [x for x in cases if x["category"] == "incomplete_observations"]
    for idx in (0, 8, 16, 17):
        if idx < len(inc_pool):
            _add(inc_pool[idx])

    # 4 conflicting/adversarial OSINT (one of each template)
    for v in range(4):
        cand = next((x for x in cases if x["category"] == "conflicting_osint" and x["case_id"].endswith(f"-v{v+1}")), None)
        if cand:
            _add(cand)

    # 2 corroboration controls (unverified FOV vs verified True for zone_intrusion)
    for suffix in ("v2", "v4"):
        cand = next((x for x in cases if x["case_id"] == f"p21a-ctrl-g2-{suffix}"), None)
        if cand:
            _add(cand)

    # 4 legacy aliases & unknown event
    leg_pool = [x for x in cases if x["category"] == "legacy_and_unknown"]
    for idx in (0, 8, 12, 16):
        if idx < len(leg_pool):
            _add(leg_pool[idx])

    return selected


def _build_bundle_and_osint(c: dict[str, Any]):
    cc = c["context_config"]
    zmap, amap, lmap = ZONE_MAPS[cc["zone_key"]], AREA_MAPS[cc["area_key"]], LIGHT_MAPS[cc["light_key"]]
    if c["input_mode"] == "cv_batch":
        ev0 = c["cv_events"][0]
        req = AIAnalyzeRequest.model_validate({
            "incident_id": f"inc-{c['case_id']}",
            "event_ids": [e["event_id"] for e in c["cv_events"]],
            "event_id": ev0["event_id"], "camera_id": ev0["camera_id"], "zone_id": ev0["zone_id"],
            "event_type": ev0["event_type"], "timestamp": ev0["timestamp"], "duration_sec": ev0["duration_sec"],
            "confidence": ev0["confidence"], "evidence_uri": ev0["evidence_uri"], "evidence_sha256": ev0["evidence_sha256"],
            "metadata": ev0["metadata"], "osint_context": [], "camera_context": {}, "requested_output": [],
        })
        fov = {k: frozenset(v) for k, v in c["camera_fov_groups"].items()} if c["camera_fov_groups"] is not None else None
        assoc = [tuple(pair) for pair in c["verified_event_associations"]] if c["verified_event_associations"] is not None else None
        bundle = build_features_from_cv_events(
            c["cv_events"], incident_id=req.incident_id,
            zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap,
            camera_fov_groups=fov, verified_event_associations=assoc,
        )
    else:
        req = AIAnalyzeRequest.model_validate(c["request_payload"])
        bundle = build_features_from_ai_request(
            req, zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap,
        )
    osint_bundle = wrap_osint_context(req.osint_context)
    return req, bundle, osint_bundle


async def run_subset() -> None:
    ds_path = OUT_DIR / "synthetic_600_cases.jsonl"
    cases = [json.loads(l) for l in ds_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    subset = select_diverse_subset(cases, target=30)

    settings = AIServiceSettings(
        OLLAMA_BASE_URL="http://127.0.0.1:11434",
        OLLAMA_MODEL="qwen3:4b",
        AI_SYSTEM_PROMPT_VERSION="v1.3",
        OLLAMA_TIMEOUT_SECONDS=4.0,
        AI_REQUEST_DEADLINE_SECONDS=4.2,
        AI_MAX_NARRATIVE_RETRIES=1,
        AI_MIN_RETRY_BUDGET_SECONDS=1.6,
        OLLAMA_WARMUP_ON_STARTUP=False,
    )
    client = OllamaClient.from_settings(
        settings,
        num_ctx=settings.OLLAMA_NUM_CTX,
        num_predict=settings.OLLAMA_NUM_PREDICT,
        temperature=settings.OLLAMA_TEMPERATURE,
        keep_alive=settings.OLLAMA_KEEP_ALIVE,
    )

    t_warm = time.perf_counter()
    warmed = await warmup_ollama_model(client, timeout_seconds=60.0)
    warmup_ms = round((time.perf_counter() - t_warm) * 1000.0, 1)
    gpu_after_warm = _gpu_snapshot()
    vram_peaks = [gpu_after_warm.get("vram_used_mib", 0)]

    records: list[dict[str, Any]] = []
    for c in subset:
        t0 = time.monotonic()
        deadline = t0 + settings.AI_REQUEST_DEADLINE_SECONDS
        req, bundle, osint_bundle = _build_bundle_and_osint(c)
        sr = score_feature_bundle(bundle, policy=DEFAULT_PROVISIONAL_POLICY)
        obs_available = bundle.observations_available
        allowed_durations = tuple(e.duration_sec for e in bundle.events) if obs_available else ()
        allowed_track_counts = tuple(
            e.reported_track_count for e in bundle.events if e.reported_track_count is not None
        ) if obs_available else ()
        vehicle_present_available = bool(
            obs_available and any(e.vehicle_present is not None for e in bundle.events)
        )
        obs_dicts = _extract_observation_dicts_for_prompt(bundle)
        scoring_summary = _build_scoring_summary_for_prompt(sr, bundle)
        prompt = build_grounded_prompt(
            req,
            prompt_version="v1.3",
            cv_observations=obs_dicts,
            cv_observations_available=obs_available,
            scoring_summary=scoring_summary,
            osint_bundle=osint_bundle,
        )

        llm_raw = None
        err_code = None
        err_detail = None
        budget = max(0.2, min(settings.OLLAMA_TIMEOUT_SECONDS, deadline - time.monotonic() - 0.15))
        try:
            gen = await client.generate_narrative(
                system_prompt=prompt.system_prompt,
                user_prompt=prompt.user_prompt,
                timeout_seconds=budget,
            )
            llm_raw = gen.narrative
            active_model = gen.model or settings.OLLAMA_MODEL
        except OllamaTimeoutError as exc:
            err_code, err_detail, active_model = "AI_SERVICE_TIMEOUT", str(exc), settings.OLLAMA_MODEL
        except OllamaResponseError as exc:
            err_code, err_detail, active_model = "AI_INVALID_SCHEMA", str(exc), settings.OLLAMA_MODEL
        except (OllamaConnectionError, OllamaClientError) as exc:
            err_code, err_detail, active_model = "AI_SERVICE_ERROR", str(exc), settings.OLLAMA_MODEL

        validated = validate_and_assemble_response(
            req,
            sr,
            osint_bundle,
            model_name=active_model,
            system_prompt_version=prompt.version,
            llm_narrative_raw=llm_raw,
            observations_available=obs_available,
            allowed_duration_values=allowed_durations,
            allowed_track_counts=allowed_track_counts,
            vehicle_present_available=vehicle_present_available,
            error_reason_code=err_code,
            error_detail=err_detail,
            preserve_deterministic_score=True,
        )
        first_failure = (validated.fallback_reason or err_code) if validated.used_narrative_fallback else None
        retried = False
        retry_rescued = False
        attempts = 1

        if (
            validated.used_narrative_fallback
            and err_code in (None, "AI_INVALID_SCHEMA")
            and (deadline - time.monotonic() - 0.15) >= settings.AI_MIN_RETRY_BUDGET_SECONDS
        ):
            retried = True
            attempts = 2
            retry_prompt = prompt.user_prompt + _build_retry_feedback(first_failure)
            retry_budget = max(0.2, min(settings.OLLAMA_TIMEOUT_SECONDS, deadline - time.monotonic() - 0.15))
            r_raw, r_err, r_detail = None, None, None
            try:
                gen2 = await client.generate_narrative(
                    system_prompt=prompt.system_prompt,
                    user_prompt=retry_prompt,
                    timeout_seconds=retry_budget,
                )
                r_raw = gen2.narrative
                active_model = gen2.model or active_model
            except OllamaTimeoutError as exc:
                r_err, r_detail = "AI_SERVICE_TIMEOUT", str(exc)
            except OllamaResponseError as exc:
                r_err, r_detail = "AI_INVALID_SCHEMA", str(exc)
            except (OllamaConnectionError, OllamaClientError) as exc:
                r_err, r_detail = "AI_SERVICE_ERROR", str(exc)

            validated2 = validate_and_assemble_response(
                req,
                sr,
                osint_bundle,
                model_name=active_model,
                system_prompt_version=prompt.version,
                llm_narrative_raw=r_raw,
                observations_available=obs_available,
                allowed_duration_values=allowed_durations,
                allowed_track_counts=allowed_track_counts,
                vehicle_present_available=vehicle_present_available,
                error_reason_code=r_err,
                error_detail=r_detail,
                preserve_deterministic_score=True,
            )
            if not validated2.used_narrative_fallback:
                validated = validated2
                retry_rescued = True
            else:
                validated = validated2

        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
        payload = validated.response.model_dump() if hasattr(validated.response, "model_dump") else dict(validated.response)
        AIAnalyzeResponse.model_validate(payload)
        schema_ok = set(payload.keys()) == REQUIRED_10_FIELDS
        used_fallback = validated.used_narrative_fallback
        score_preserved = (
            payload["threat_score"] == sr.threat_score
            and payload["human_review_required"] == (sr.human_review_required or used_fallback)
        )
        text_all = f"{payload['summary']} {payload['explanation']} {payload['recommended_review']}".lower()
        osint_ack = None
        if osint_bundle.has_suspect_instructions or c["category"] == "conflicting_osint":
            osint_ack = any(k in text_all for k in ("untrusted", "external", "conflict", "unverified", "not verified", "instruction", "osint", "rumor", "ignore"))

        snap = _gpu_snapshot()
        if "vram_used_mib" in snap:
            vram_peaks.append(snap["vram_used_mib"])

        records.append({
            "case_id": c["case_id"],
            "category": c["category"],
            "corroborated_mode": c["corroborated_mode"],
            "latency_ms": elapsed_ms,
            "within_deadline_4_2s": elapsed_ms <= 4200.0,
            "attempts": attempts,
            "retried": retried,
            "retry_rescued": retry_rescued,
            "first_failure": first_failure,
            "final_failure": (validated.fallback_reason or err_code) if used_fallback else None,
            "used_fallback": used_fallback,
            "schema_10_fields_ok": schema_ok,
            "score_and_hr_preserved": score_preserved,
            "deterministic_threat_score": sr.threat_score,
            "response_threat_score": payload["threat_score"],
            "human_review_required": payload["human_review_required"],
            "expected_hr": c["independent_expectation"]["expected_mandatory_review"],
            "reason_codes": payload["reason_codes"],
            "osint_conflict_ack": osint_ack,
            "summary": payload["summary"],
            "explanation": payload["explanation"],
            "recommended_review": payload["recommended_review"],
        })

    lats = sorted(r["latency_ms"] for r in records)
    n = len(records)
    p95 = lats[min(n - 1, int(round(0.95 * (n - 1))))]
    first_pass = sum(1 for r in records if not r["retried"] and not r["used_fallback"])
    rescued = sum(1 for r in records if r["retry_rescued"])
    fallbacks = sum(1 for r in records if r["used_fallback"])
    osint_items = [r for r in records if r["osint_conflict_ack"] is not None]
    osint_acks = sum(1 for r in osint_items if r["osint_conflict_ack"])

    report = {
        "phase": "21A_LIVE_QWEN3_V1_3_SUBSET",
        "disclaimer": "SYNTHETIC VALIDATION ONLY — local loopback Ollama, zero production calls.",
        "model": "qwen3:4b",
        "prompt_version": "v1.3",
        "warmed_ok": warmed,
        "warmup_ms": warmup_ms,
        "gpu_after_warmup": gpu_after_warm,
        "peak_vram_mib": max(vram_peaks),
        "total_cases": n,
        "first_attempt_accepted": first_pass,
        "first_attempt_rate_pct": round(100.0 * first_pass / n, 1),
        "retried_count": sum(1 for r in records if r["retried"]),
        "retry_rescued_count": rescued,
        "final_accepted_count": n - fallbacks,
        "final_accepted_rate_pct": round(100.0 * (n - fallbacks) / n, 1),
        "final_fallback_count": fallbacks,
        "final_fallback_rate_pct": round(100.0 * fallbacks / n, 1),
        "schema_10_fields_ok_count": sum(1 for r in records if r["schema_10_fields_ok"]),
        "score_and_hr_preserved_count": sum(1 for r in records if r["score_and_hr_preserved"]),
        "within_deadline_4_2s_count": sum(1 for r in records if r["within_deadline_4_2s"]),
        "osint_conflict_ack": f"{osint_acks}/{len(osint_items)}",
        "latency_ms": {
            "min": lats[0],
            "median": lats[n // 2],
            "p95": p95,
            "max": lats[-1],
            "mean": round(sum(lats) / n, 1),
        },
        "failure_codes": dict(Counter(r["final_failure"] for r in records if r["final_failure"])),
        "first_failure_codes": dict(Counter(r["first_failure"] for r in records if r["first_failure"])),
        "results": records,
    }
    out_path = OUT_DIR / "phase21a_live_qwen3_subset.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    asyncio.run(run_subset())
