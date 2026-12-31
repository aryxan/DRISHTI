"""Phase 21B — 108 diverse live local qwen3:4b (think=false) v1.3 inference tests.

Reuses the real prompt_builder (v1.3), OllamaClient (think=false), validator
(with deterministic OSINT conflict ack + confidence wording check), and single
bounded corrective retry inside the 4.2s deadline.
- Local loopback Ollama ONLY (127.0.0.1:11434).
- Zero production POST requests. Zero ngrok traffic.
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
from ai_service.experiments.phase21a.build_synthetic_600 import (
    AREA_MAPS,
    LIGHT_MAPS,
    ZONE_MAPS,
)

OUT_DIR = Path(__file__).resolve().parent
P21A_DIR = OUT_DIR.parent / "phase21a"
UNSEEN_ZONES: dict[str, dict[str, tuple[str, float]]] = {
    "none": {},
    "open_0_2": {"zone-u-a": ("open", 0.2), "zone-u-b": ("open", 0.2)},
    "ctrl_0_6": {"zone-u-a": ("controlled", 0.6), "zone-u-b": ("controlled", 0.6)},
    "rest_1_0": {"zone-u-a": ("restricted", 1.0), "zone-u-b": ("restricted", 1.0)},
}
UNSEEN_AREAS: dict[str, dict[str, float]] = {
    "none": {},
    "sqm_12": {"zone-u-a": 12.0, "zone-u-b": 12.0},
    "sqm_30": {"zone-u-a": 30.0, "zone-u-b": 30.0},
}
UNSEEN_LIGHTS: dict[str, dict[str, float]] = {
    "none": {},
    "daylight": {"daylight": 0.0},
    "dim": {"dim": 0.6},
    "low_light": {"low_light": 1.0},
}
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
        p = [x.strip() for x in out.split(",")]
        return {"gpu": p[0], "vram_used_mib": int(p[1]), "vram_total_mib": int(p[2]), "gpu_util_pct": int(p[3]), "temp_c": int(p[4])}
    except Exception as exc:
        return {"error": str(exc)}


def select_108_diverse() -> list[tuple[str, dict[str, Any]]]:
    """Select 108 diverse scenarios across Phase 21A (600) and unseen Phase 21B (240)."""
    p21a = [json.loads(l) for l in (P21A_DIR / "synthetic_600_cases.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    unseen = [json.loads(l) for l in (OUT_DIR / "unseen_240_cases.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    picked: list[tuple[str, dict[str, Any]]] = []
    seen: set[str] = set()

    def _add(suite: str, item: dict[str, Any]) -> None:
        if item["case_id"] not in seen and len(picked) < 108:
            seen.add(item["case_id"])
            picked.append((suite, item))

    # 5 canonical types x 10 from P21A (mix single-cam, eval_false, verified_true) = 50
    for cat in ("perimeter_loitering", "zone_intrusion", "crowd_density", "abandoned_object", "restricted_area_presenc"):
        singles = [c for c in p21a if c["category"] == cat and c["input_mode"] == "ai_request"][:4]
        eval_f = [c for c in p21a if c["category"] == cat and c["corroborated_mode"] == "evaluated_false"][:3]
        ver_t = [c for c in p21a if c["category"] == cat and c["corroborated_mode"] == "verified_true"][:3]
        for x in singles + eval_f + ver_t:
            _add("p21a", x)

    # Edge cases from P21A: 6 ordinary, 6 false_detection, 6 incomplete_obs, 8 conflicting_osint, 5 corroboration_controls, 7 legacy_and_unknown = 38
    for c in [x for x in p21a if x["category"] == "ordinary_activity"][:6]:
        _add("p21a", c)
    for c in [x for x in p21a if x["category"] == "false_detection"][:6]:
        _add("p21a", c)
    inc = [x for x in p21a if x["category"] == "incomplete_observations"]
    for idx in (0, 1, 8, 9, 16, 17):
        _add("p21a", inc[idx])
    for c in [x for x in p21a if x["category"] == "conflicting_osint"][:8]:
        _add("p21a", c)
    for suffix in ("g1-v2", "g1-v4", "g2-v4", "g4-v4", "g5-v4"):
        m = next(x for x in p21a if x["case_id"] == f"p21a-ctrl-{suffix}")
        _add("p21a", m)
    leg = [x for x in p21a if x["category"] == "legacy_and_unknown"]
    for idx in (0, 4, 8, 12, 16, 17, 19):
        _add("p21a", leg[idx])

    # 20 fresh unseen cases from Phase 21B (all 5 types + prolonged dwell + routine) = 20 -> total 108!
    for cat in ("perimeter_loitering", "zone_intrusion", "crowd_density", "abandoned_object", "restricted_area_presenc"):
        for c in [x for x in unseen if x["category"] == cat][:2]:
            _add("unseen240", c)
    for c in [x for x in unseen if x["category"] == "prolonged_dwell_probe"][:6]:
        _add("unseen240", c)
    for c in [x for x in unseen if x["category"] == "ordinary_activity"][:4]:
        _add("unseen240", c)

    assert len(picked) == 108, f"Expected 108, got {len(picked)}"
    return picked


def _prep(suite: str, c: dict[str, Any]):
    cc = c["context_config"]
    if suite == "unseen240":
        zmap, amap, lmap = UNSEEN_ZONES[cc["zone_key"]], UNSEEN_AREAS[cc["area_key"]], UNSEEN_LIGHTS[cc["light_key"]]
    else:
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
        fov = {k: frozenset(v) for k, v in c["camera_fov_groups"].items()} if c.get("camera_fov_groups") is not None else None
        assoc = [tuple(p) for p in c["verified_event_associations"]] if c.get("verified_event_associations") is not None else None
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
    return req, bundle, wrap_osint_context(req.osint_context)


async def run_108() -> None:
    items = select_108_diverse()
    settings = AIServiceSettings(
        _env_file=None,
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

    t_w = time.perf_counter()
    warmed = await warmup_ollama_model(client, timeout_seconds=60.0)
    warmup_ms = round((time.perf_counter() - t_w) * 1000.0, 1)
    gpu_warm = _gpu_snapshot()
    vram_peaks = [gpu_warm.get("vram_used_mib", 0)]
    records: list[dict[str, Any]] = []

    for suite, c in items:
        t0 = time.monotonic()
        deadline = t0 + settings.AI_REQUEST_DEADLINE_SECONDS
        req, bundle, osint_bundle = _prep(suite, c)
        sr = score_feature_bundle(bundle, policy=DEFAULT_PROVISIONAL_POLICY)
        obs_avail = bundle.observations_available
        allowed_durs = tuple(e.duration_sec for e in bundle.events) if obs_avail else ()
        allowed_tcs = tuple(e.reported_track_count for e in bundle.events if e.reported_track_count is not None) if obs_avail else ()
        veh_avail = bool(obs_avail and any(e.vehicle_present is not None for e in bundle.events))
        prompt = build_grounded_prompt(
            req,
            prompt_version="v1.3",
            cv_observations=_extract_observation_dicts_for_prompt(bundle),
            cv_observations_available=obs_avail,
            scoring_summary=_build_scoring_summary_for_prompt(sr, bundle),
            osint_bundle=osint_bundle,
        )

        llm_raw, err_code, err_detail, active_model = None, None, None, settings.OLLAMA_MODEL
        budget = max(0.2, min(settings.OLLAMA_TIMEOUT_SECONDS, deadline - time.monotonic() - 0.15))
        try:
            gen = await client.generate_narrative(
                system_prompt=prompt.system_prompt, user_prompt=prompt.user_prompt, timeout_seconds=budget
            )
            llm_raw, active_model = gen.narrative, (gen.model or active_model)
        except OllamaTimeoutError as exc:
            err_code, err_detail = "AI_SERVICE_TIMEOUT", str(exc)
        except OllamaResponseError as exc:
            err_code, err_detail = "AI_INVALID_SCHEMA", str(exc)
        except (OllamaConnectionError, OllamaClientError) as exc:
            err_code, err_detail = "AI_SERVICE_ERROR", str(exc)

        validated = validate_and_assemble_response(
            req, sr, osint_bundle,
            model_name=active_model, system_prompt_version=prompt.version,
            llm_narrative_raw=llm_raw, observations_available=obs_avail,
            allowed_duration_values=allowed_durs, allowed_track_counts=allowed_tcs,
            vehicle_present_available=veh_avail,
            error_reason_code=err_code, error_detail=err_detail,
            preserve_deterministic_score=True,
        )
        first_fail = (validated.fallback_reason or err_code) if validated.used_narrative_fallback else None
        retried = False
        rescued = False
        if (
            validated.used_narrative_fallback
            and err_code in (None, "AI_INVALID_SCHEMA")
            and (deadline - time.monotonic() - 0.15) >= settings.AI_MIN_RETRY_BUDGET_SECONDS
        ):
            retried = True
            r_prompt = prompt.user_prompt + _build_retry_feedback(first_fail)
            r_budget = max(0.2, min(settings.OLLAMA_TIMEOUT_SECONDS, deadline - time.monotonic() - 0.15))
            r_raw, r_err, r_detail = None, None, None
            try:
                gen2 = await client.generate_narrative(
                    system_prompt=prompt.system_prompt, user_prompt=r_prompt, timeout_seconds=r_budget
                )
                r_raw, active_model = gen2.narrative, (gen2.model or active_model)
            except OllamaTimeoutError as exc:
                r_err, r_detail = "AI_SERVICE_TIMEOUT", str(exc)
            except OllamaResponseError as exc:
                r_err, r_detail = "AI_INVALID_SCHEMA", str(exc)
            except (OllamaConnectionError, OllamaClientError) as exc:
                r_err, r_detail = "AI_SERVICE_ERROR", str(exc)

            v2 = validate_and_assemble_response(
                req, sr, osint_bundle,
                model_name=active_model, system_prompt_version=prompt.version,
                llm_narrative_raw=r_raw, observations_available=obs_avail,
                allowed_duration_values=allowed_durs, allowed_track_counts=allowed_tcs,
                vehicle_present_available=veh_avail,
                error_reason_code=r_err, error_detail=r_detail,
                preserve_deterministic_score=True,
            )
            if not v2.used_narrative_fallback:
                rescued = True
            validated = v2

        elapsed_ms = round((time.monotonic() - t0) * 1000.0, 1)
        payload = validated.response.model_dump()
        AIAnalyzeResponse.model_validate(payload)
        used_fb = validated.used_narrative_fallback
        exp_lower = payload["explanation"].lower()
        osint_ack = None
        if osint_bundle.has_suspect_instructions or osint_bundle.has_conflicts:
            osint_ack = any(t in exp_lower for t in ("untrusted", "conflicting", "ignored", "instruction-like", "external osint"))
        high_conf_bad_word = (
            sr.cv_detection_confidence is not None
            and sr.cv_detection_confidence >= 0.60
            and sr.analysis_confidence >= 0.60
            and "low confidence" in f"{payload['summary']} {payload['explanation']}".lower()
        )
        if len(records) % 10 == 0:
            snap = _gpu_snapshot()
            if "vram_used_mib" in snap:
                vram_peaks.append(snap["vram_used_mib"])

        records.append({
            "suite": suite,
            "case_id": c["case_id"],
            "category": c["category"],
            "corroborated_mode": c["corroborated_mode"],
            "latency_ms": elapsed_ms,
            "within_4_2s": elapsed_ms <= 4200.0,
            "retried": retried,
            "retry_rescued": rescued,
            "first_failure": first_fail,
            "final_failure": (validated.fallback_reason or err_code) if used_fb else None,
            "used_fallback": used_fb,
            "schema_10_ok": set(payload.keys()) == REQUIRED_10_FIELDS,
            "score_hr_preserved": (
                payload["threat_score"] == sr.threat_score
                and payload["human_review_required"] == (sr.human_review_required or used_fb)
            ),
            "osint_ack": osint_ack,
            "high_conf_bad_word": high_conf_bad_word,
            "threat_score": payload["threat_score"],
            "human_review_required": payload["human_review_required"],
            "summary": payload["summary"],
            "explanation": payload["explanation"],
            "recommended_review": payload["recommended_review"],
        })

    lats = sorted(r["latency_ms"] for r in records)
    n = len(records)
    first_ok = sum(1 for r in records if not r["retried"] and not r["used_fallback"])
    retried_n = sum(1 for r in records if r["retried"])
    rescued_n = sum(1 for r in records if r["retry_rescued"])
    fb_n = sum(1 for r in records if r["used_fallback"])
    osint_rows = [r for r in records if r["osint_ack"] is not None]
    summary = {
        "phase": "21B_LIVE_QWEN3_V1_3_108",
        "disclaimer": "SYNTHETIC VALIDATION ONLY — local loopback Ollama, zero production calls.",
        "model": "qwen3:4b",
        "prompt_version": "v1.3",
        "warmed_ok": warmed,
        "warmup_ms": warmup_ms,
        "gpu_after_warmup": gpu_warm,
        "peak_vram_mib": max(vram_peaks),
        "total_cases": n,
        "first_attempt_accepted": first_ok,
        "first_attempt_rate_pct": round(100.0 * first_ok / n, 1),
        "retried_count": retried_n,
        "retry_rescued_count": rescued_n,
        "final_accepted_count": n - fb_n,
        "final_accepted_rate_pct": round(100.0 * (n - fb_n) / n, 1),
        "final_fallback_count": fb_n,
        "final_fallback_rate_pct": round(100.0 * fb_n / n, 1),
        "schema_10_ok_count": sum(1 for r in records if r["schema_10_ok"]),
        "score_hr_preserved_count": sum(1 for r in records if r["score_hr_preserved"]),
        "within_4_2s_count": sum(1 for r in records if r["within_4_2s"]),
        "osint_ack_rate": f"{sum(1 for r in osint_rows if r['osint_ack'])}/{len(osint_rows)}",
        "high_conf_low_phrase_count": sum(1 for r in records if r["high_conf_bad_word"]),
        "latency_ms": {
            "min": lats[0],
            "median": lats[n // 2],
            "mean": round(sum(lats) / n, 1),
            "p95": lats[min(n - 1, int(round(0.95 * (n - 1))))],
            "max": lats[-1],
        },
        "first_failure_codes": dict(Counter(r["first_failure"] for r in records if r["first_failure"])),
        "final_failure_codes": dict(Counter(r["final_failure"] for r in records if r["final_failure"])),
        "results": records,
    }
    (OUT_DIR / "phase21b_live_108.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    asyncio.run(run_108())
