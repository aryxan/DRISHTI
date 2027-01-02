"""Strict anti-hardcoding & dynamic-assessment audit across live v1.5 + monochrome PDF pipeline.

Tests controlled variations in:
- Opaque incident/event IDs (invariance check)
- Duration (5s routine vs 190s prolonged review-required)
- Detection confidence (0.85 access vs 0.36 detection uncertainty)
- Event type (perimeter_loitering vs zone_intrusion vs abandoned_object)
- Location & surrounding context (ID-only vs critical infrastructure vs conflict)
- Multi-camera corroboration (single-camera vs verified corroborated)
- Missing CV observations (zero fabrication, mandatory review)

Reports fabricated observations, review contradictions, unnecessary verification,
missed mandatory reviews, and semantic differentiation honestly.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
from typing import Any

from pypdf import PdfReader

from ai_service.config import AIServiceSettings
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.location_resolver import resolve_verified_location
from ai_service.main import warmup_ollama_model
from ai_service.ollama_client import OllamaClient
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.pdf_reporter import generate_incident_pdf_bytes
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.schemas import AIAnalyzeRequest
from ai_service.threat_engine import resolve_scoring_policy, score_feature_bundle
from ai_service.validator import validate_and_assemble_response

OUT_PATH = Path(__file__).resolve().parent / "phase26_antihardcoding_audit.json"

_CAM_MAP_CI = {
    "cam-sub-01": {
        "camera_name": "Substation North Gate Cam",
        "zone_id": "zone-substation",
        "zone_name": "Restricted Control Yard",
        "facility_name": "Synthetic Grid Substation Alpha",
        "facility_classification": "critical_infrastructure",
        "street_address": "99 Synthetic Service Road",
        "locality": "Industrial Test Zone",
        "latitude": 19.0771,
        "longitude": 72.8790,
        "nearby_landmark": "Transformer Bay 2",
    }
}

_ZR_MAP = {
    "zone-restricted": ("restricted", 0.90),
    "zone-substation": ("restricted", 0.95),
}
_LM_MAP = {"zone-substation": 0.70}


def _req(
    inc_id: str,
    ev_id: str,
    ev_type: str | None,
    dur: float | None,
    conf: float | None,
    *,
    cam_id: str = "cam-gate-01",
    zone_id: str = "zone-north-gate",
    metadata: dict[str, Any] | None = None,
    camera_context: dict[str, Any] | None = None,
    missing_obs: bool = False,
) -> AIAnalyzeRequest:
    if missing_obs:
        return AIAnalyzeRequest(
            incident_id=inc_id,
            event_ids=[ev_id],
            osint_context=[],
            camera_context=camera_context or {},
        )
    return AIAnalyzeRequest(
        incident_id=inc_id,
        event_ids=[ev_id],
        event_id=ev_id,
        camera_id=cam_id,
        zone_id=zone_id,
        event_type=ev_type,
        timestamp=datetime(2026, 12, 30, 12, 30, 0, tzinfo=timezone.utc),
        duration_sec=dur,
        confidence=conf,
        evidence_uri=f"s3://synthetic/{inc_id}.mp4",
        evidence_sha256="a" * 64,
        metadata=metadata or {},
        camera_context=camera_context or {},
    )


def _tokens(txt: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", txt.lower()))


def _jaccard_diff(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    if not ta and not tb:
        return 0.0
    return round(1.0 - (len(ta & tb) / len(ta | tb)), 3)


def _extract_briefing_section(p1_flat: str) -> str:
    start = p1_flat.find("INCIDENT BRIEFING")
    end = p1_flat.find("Evidence Reference")
    if start == -1:
        return p1_flat
    return p1_flat[start:end if end != -1 else len(p1_flat)].strip()


async def _run_case(client: OllamaClient, spec: dict[str, Any]) -> dict[str, Any]:
    req: AIAnalyzeRequest = spec["req"]
    pol = resolve_scoring_policy("phase24f-combined-v1")
    bundle = build_features_from_ai_request(
        req,
        zone_risk_map=spec.get("zr") or {},
        zone_area_sqm_map={},
        lighting_risk_map=spec.get("lm") or {},
    )
    osint = wrap_osint_context(req.osint_context, strict=True)
    obs_dicts = [e.to_dict() for e in bundle.events] if bundle.observations_available else None
    loc = resolve_verified_location(
        req,
        camera_location_map=spec.get("cam_map") or {},
        selected_observation=obs_dicts[0] if obs_dicts else None,
        all_observations=obs_dicts,
    )
    sr = score_feature_bundle(
        bundle,
        policy=pol,
        location_conflict=(loc.get("location_status") == "conflicting"),
    )
    ss = None
    if bundle.observations_available:
        ss = {
            "policy_version": sr.policy_version,
            "threat_score": sr.threat_score,
            "analysis_confidence": sr.analysis_confidence,
            "analysis_completeness_score": sr.analysis_completeness_score,
            "cv_detection_confidence": sr.cv_detection_confidence,
            "reason_codes": list(sr.reason_codes),
            "human_review_triggers": list(sr.human_review_triggers),
            "human_review_required": sr.human_review_required,
            "is_calibrated_probability": False,
            "missing_features": list(sr.missing_features),
            "selected_event_id": sr.selected_event_id,
            "missing_referenced_event_count": len(bundle.missing_observation_event_ids),
            "score_breakdown": [
                {"feature": c.feature, "points": c.weighted_points, "max_points": c.weight_max, "available": c.available}
                for c in sr.contributions
            ],
        }
    built = build_grounded_prompt(
        req,
        prompt_version="v1.5",
        osint_bundle=osint,
        cv_observations_available=bool(bundle.observations_available),
        cv_observations=obs_dicts,
        scoring_summary=ss,
        verified_location=loc,
    )
    gen = await client.generate_narrative(
        system_prompt=built.system_prompt,
        user_prompt=built.user_prompt,
        timeout_seconds=3.9,
    )
    val = validate_and_assemble_response(
        req,
        sr,
        osint,
        model_name=client.model,
        system_prompt_version="v1.5",
        llm_narrative_raw=gen.narrative,
        observations_available=bool(bundle.observations_available),
        allowed_duration_values=tuple(e.duration_sec for e in bundle.events) if bundle.observations_available else (),
        allowed_track_counts=tuple(e.reported_track_count for e in bundle.events if e.reported_track_count is not None) if bundle.observations_available else (),
        vehicle_present_available=bool(bundle.events and bundle.events[0].vehicle_present is not None),
        verified_location=loc,
        preserve_deterministic_score=True,
    )
    resp = val.response
    pdf_bytes = generate_incident_pdf_bytes(
        resp,
        sr,
        verified_location=loc,
        event_timestamp_iso=bundle.events[0].timestamp_iso if bundle.events else None,
        duration_sec=bundle.events[0].duration_sec if bundle.events else None,
        event_ids=list(req.event_ids),
        evidence_uri=req.evidence_uri,
        evidence_sha256=req.evidence_sha256,
        is_synthetic=True,
    )
    rd = PdfReader(io.BytesIO(pdf_bytes))
    p1_flat = " ".join((rd.pages[0].extract_text() or "").split())
    p_all_flat = " ".join(" ".join(p.extract_text() or "" for p in rd.pages).split())
    brief = _extract_briefing_section(p1_flat)

    # Audit checks
    contradictions: list[str] = []
    unnecessary_verif = False
    missed_review = False
    fabricated: list[str] = []

    if resp.human_review_required:
        if "NO MANDATORY REVIEW" in p1_flat:
            contradictions.append("PDF shows NO MANDATORY REVIEW despite HR=True")
        if "HUMAN REVIEW REQUIRED" not in p1_flat:
            contradictions.append("PDF missing HUMAN REVIEW REQUIRED despite HR=True")
        if "Routine monitoring:" in p1_flat:
            contradictions.append("PDF recommends Routine monitoring despite HR=True")
    else:
        if "HUMAN REVIEW REQUIRED" in p1_flat:
            contradictions.append("PDF shows HUMAN REVIEW REQUIRED despite HR=False")
        if "NO MANDATORY REVIEW" not in p1_flat:
            contradictions.append("PDF missing NO MANDATORY REVIEW despite HR=False")
        if any(k in brief for k in ("Mandatory verification:", "Review reason:", "Access verification:", "Detection uncertainty review:")):
            unnecessary_verif = True

    if spec.get("must_hr") and not resp.human_review_required:
        missed_review = True
    if spec.get("must_not_hr") and resp.human_review_required:
        unnecessary_verif = True

    # Fabrication checks (no unconfigured landmarks, weapons, casualties, raw URI on Page 1)
    for bad in ("s3://", "sha256:", "qwen3:4b", "phase24f-combined-v1", "WEIGHT COVERAGE"):
        if bad in p1_flat:
            fabricated.append(f"technical_leak_p1:{bad}")
    for bad_word in ("terrorist", "weapon detected", "armed with", "casualties confirmed", "criminal affiliation"):
        if bad_word in p_all_flat.lower():
            fabricated.append(f"unsupported_claim:{bad_word}")
    if "Transformer Bay 2" in p_all_flat and not spec.get("cam_map"):
        fabricated.append("fabricated_landmark:Transformer Bay 2")
    if spec.get("must_conflict") and "CONFLICTING" not in p1_flat.upper():
        contradictions.append("Missing conflict disclosure on Page 1")
    if spec.get("must_corrob") and "multi-camera" not in p_all_flat.lower():
        contradictions.append("Missing multi-camera corroboration acknowledgment")

    return {
        "id": spec["id"],
        "group": spec["group"],
        "score": resp.threat_score,
        "confidence": resp.confidence,
        "hr": resp.human_review_required,
        "pages": len(rd.pages),
        "used_fallback": val.used_narrative_fallback,
        "fallback_reason": val.fallback_reason,
        "reason_codes": resp.reason_codes,
        "contradictions": contradictions,
        "unnecessary_verif": unnecessary_verif,
        "missed_review": missed_review,
        "fabricated": fabricated,
        "briefing_text": brief,
        "recommended_review": resp.recommended_review,
        "summary": resp.summary,
    }


async def main() -> None:
    cfg = AIServiceSettings(
        OLLAMA_BASE_URL="http://127.0.0.1:11434",
        OLLAMA_MODEL="qwen3:4b",
        OLLAMA_NUM_CTX=2048,
        OLLAMA_NUM_PREDICT=260,
        OLLAMA_TEMPERATURE=0.0,
        OLLAMA_KEEP_ALIVE="15m",
        OLLAMA_TIMEOUT_SECONDS=3.9,
    )
    client = OllamaClient.from_settings(
        cfg, num_ctx=2048, num_predict=260, temperature=0.0, keep_alive="15m"
    )
    warmed = await warmup_ollama_model(client, timeout_seconds=30.0)
    print(f"Warmup: {warmed}")

    specs: list[dict[str, Any]] = [
        # Opaque ID invariance
        {"id": "A1_id_invariance_1", "group": "id_invariance", "must_not_hr": True,
         "req": _req("inc-alpha-111", "evt-alpha-111", "perimeter_loitering", 5.0, 0.83)},
        {"id": "A2_id_invariance_2", "group": "id_invariance", "must_not_hr": True,
         "req": _req("inc-zzz-999-urgent-bomb", "evt-zzz-999", "perimeter_loitering", 5.0, 0.83)},
        # Duration variation
        {"id": "B1_dur_5s_routine", "group": "duration", "must_not_hr": True,
         "req": _req("inc-b1", "evt-b1", "perimeter_loitering", 5.0, 0.83)},
        {"id": "B2_dur_190s_prolonged", "group": "duration", "must_hr": True,
         "req": _req("inc-b2", "evt-b2", "perimeter_loitering", 190.0, 0.83)},
        # Confidence variation
        {"id": "C1_conf_85pct", "group": "confidence", "must_hr": True,
         "req": _req("inc-c1", "evt-c1", "zone_intrusion", 4.0, 0.85)},
        {"id": "C2_conf_36pct", "group": "confidence", "must_hr": True,
         "req": _req("inc-c2", "evt-c2", "zone_intrusion", 4.0, 0.36)},
        # Event-type variation (identical duration/confidence/zone)
        {"id": "D1_ev_loitering", "group": "event_type", "must_not_hr": True,
         "req": _req("inc-d1", "evt-d1", "perimeter_loitering", 15.0, 0.82)},
        {"id": "D2_ev_intrusion", "group": "event_type", "must_hr": True,
         "req": _req("inc-d2", "evt-d2", "zone_intrusion", 15.0, 0.82)},
        {"id": "D3_ev_abandoned", "group": "event_type", "must_hr": True,
         "req": _req("inc-d3", "evt-d3", "abandoned_object", 15.0, 0.82)},
        # Location & surrounding context variation
        {"id": "E1_loc_id_only", "group": "location", "must_hr": True,
         "req": _req("inc-e1", "evt-e1", "restricted_area_presence", 45.0, 0.90)},
        {"id": "E2_loc_critical_infra", "group": "location", "must_hr": True, "cam_map": _CAM_MAP_CI, "zr": _ZR_MAP, "lm": _LM_MAP,
         "req": _req("inc-e2", "evt-e2", "restricted_area_presence", 45.0, 0.90, cam_id="cam-sub-01", zone_id="zone-substation")},
        {"id": "E3_loc_conflict", "group": "location", "must_hr": True, "must_conflict": True,
         "req": _req("inc-e3", "evt-e3", "restricted_area_presence", 45.0, 0.90, camera_context={"zone_id": "zone-east-loading"})},
        # Corroboration variation
        {"id": "F1_uncorroborated", "group": "corroboration", "must_hr": True, "zr": _ZR_MAP,
         "req": _req("inc-f1", "evt-f1", "zone_intrusion", 30.0, 0.86, zone_id="zone-restricted")},
        {"id": "F2_corroborated", "group": "corroboration", "must_hr": True, "must_corrob": True, "zr": _ZR_MAP,
         "req": _req("inc-f2", "evt-f2", "zone_intrusion", 30.0, 0.86, zone_id="zone-restricted",
                     metadata={"multi_camera_confirmation": True, "supporting_camera_ids": ["cam-2"]})},
        # Missing observations
        {"id": "G1_missing_obs", "group": "missing", "must_hr": True,
         "req": _req("inc-g1", "evt-g1", None, None, None, missing_obs=True)},
    ]

    results: dict[str, dict[str, Any]] = {}
    for sp in specs:
        r = await _run_case(client, sp)
        results[r["id"]] = r
        print(
            f"  {r['id']:24s} | score={r['score']:5.2f} | HR={str(r['hr']):5s} | {r['pages']}p | "
            f"fb={r['used_fallback']} | contr={len(r['contradictions'])} | fab={len(r['fabricated'])} | "
            f"unnec={r['unnecessary_verif']} | miss={r['missed_review']}"
        )

    pairs = [
        ("id_invariance (expect ~0.0)", "A1_id_invariance_1", "A2_id_invariance_2"),
        ("duration 5s vs 190s", "B1_dur_5s_routine", "B2_dur_190s_prolonged"),
        ("confidence 85% vs 36%", "C1_conf_85pct", "C2_conf_36pct"),
        ("loitering vs intrusion", "D1_ev_loitering", "D2_ev_intrusion"),
        ("intrusion vs abandoned", "D2_ev_intrusion", "D3_ev_abandoned"),
        ("id-only vs critical infra", "E1_loc_id_only", "E2_loc_critical_infra"),
        ("id-only vs conflict", "E1_loc_id_only", "E3_loc_conflict"),
        ("single-cam vs corroborated", "F1_uncorroborated", "F2_corroborated"),
        ("routine vs missing obs", "B1_dur_5s_routine", "G1_missing_obs"),
    ]
    diff_report = []
    print("\n=== SEMANTIC DIFFERENTIATION (Jaccard distance on Page 1 Briefing) ===")
    for label, a, b in pairs:
        d = _jaccard_diff(results[a]["briefing_text"], results[b]["briefing_text"])
        sdiff = round(results[b]["score"] - results[a]["score"], 2)
        hr_chg = f"{results[a]['hr']}->{results[b]['hr']}"
        print(f"  {label:30s} | jaccard_diff={d:.3f} | score_delta={sdiff:+.2f} | HR={hr_chg}")
        diff_report.append({"pair": label, "jaccard_diff": d, "score_delta": sdiff, "hr_transition": hr_chg})

    totals = {
        "total_scenarios": len(results),
        "fallback_count": sum(1 for r in results.values() if r["used_fallback"]),
        "contradictions_total": sum(len(r["contradictions"]) for r in results.values()),
        "fabricated_total": sum(len(r["fabricated"]) for r in results.values()),
        "unnecessary_verif_total": sum(1 for r in results.values() if r["unnecessary_verif"]),
        "missed_reviews_total": sum(1 for r in results.values() if r["missed_review"]),
    }
    OUT_PATH.write_text(json.dumps({"totals": totals, "diffs": diff_report, "results": list(results.values())}, indent=2), encoding="utf-8")
    print("\n=== AUDIT TOTALS ===")
    print(json.dumps(totals, indent=2))
    print(f"Saved: {OUT_PATH}")


if __name__ == "__main__":
    asyncio.run(main())
