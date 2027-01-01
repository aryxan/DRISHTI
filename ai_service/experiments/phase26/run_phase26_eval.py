"""Phase 26 live evaluation: v1.4 vs v1.5 side-by-side replay & A4 PDF sample generation.

Connects directly to warm localhost Ollama (127.0.0.1:11434, qwen3:4b, think=false)
using an in-process FastAPI TestClient per configuration — ZERO disruption to the
live port 8001 service and ZERO production POST requests.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import time
from typing import Any

from pypdf import PdfReader

from ai_service.config import AIServiceSettings
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.location_resolver import resolve_verified_location
from ai_service.ollama_client import OllamaClient
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.pdf_reporter import generate_incident_pdf_bytes
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.report_store import PDFReportStore
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import resolve_scoring_policy, score_feature_bundle
from ai_service.validator import validate_and_assemble_response

OUT_DIR = Path(__file__).resolve().parent
PDF_DIR = OUT_DIR / "sample_pdfs"
PDF_DIR.mkdir(parents=True, exist_ok=True)


def _req(
    incident_id: str,
    event_type: str,
    duration_sec: float | None,
    confidence: float | None,
    *,
    camera_id: str = "cam-gate-01",
    zone_id: str = "zone-north-gate",
    metadata: dict[str, Any] | None = None,
    camera_context: dict[str, Any] | None = None,
    missing_obs: bool = False,
) -> AIAnalyzeRequest:
    if missing_obs:
        return AIAnalyzeRequest(
            incident_id=incident_id,
            event_ids=[f"evt-{incident_id}"],
            osint_context=[],
            camera_context=camera_context or {},
        )
    return AIAnalyzeRequest(
        incident_id=incident_id,
        event_ids=[f"evt-{incident_id}"],
        event_id=f"evt-{incident_id}",
        camera_id=camera_id,
        zone_id=zone_id,
        event_type=event_type,
        timestamp=datetime(2026, 12, 30, 12, 30, 0, tzinfo=timezone.utc),
        duration_sec=duration_sec,
        confidence=confidence,
        evidence_uri=f"s3://synthetic/{incident_id}.mp4",
        evidence_sha256="b" * 64,
        metadata=metadata or {},
        camera_context=camera_context or {},
    )


SCREENSHOT_CASES: list[dict[str, Any]] = [
    {
        "label": "CASE_A_zone_intrusion_2s_79pct",
        "req": _req("p26-case-a", "zone_intrusion", 2.0, 0.79),
        "expected_score": 39.02,
        "expected_hr": True,
        "note": "Exact live screenshot Case A (zone_intrusion, 2.0s, 79%)",
    },
    {
        "label": "CASE_B_perimeter_loitering_5s_63pct",
        "req": _req("p26-case-b", "perimeter_loitering", 5.0, 0.63),
        "expected_score": 17.25,
        "expected_hr": False,
        "note": "Exact live screenshot Case B (routine monitoring, HR=False)",
    },
    {
        "label": "CASE_C_zone_intrusion_4s_36pct",
        "req": _req("p26-case-c", "zone_intrusion", 4.0, 0.36),
        "expected_score": 39.29,
        "expected_hr": True,
        "note": "Exact live screenshot Case C (low conf 36%, detection uncertainty)",
    },
    {
        "label": "CASE_D_perimeter_loitering_5s_83pct",
        "req": _req("p26-case-d", "perimeter_loitering", 5.0, 0.83),
        "expected_score": 17.25,
        "expected_hr": False,
        "note": "Exact live screenshot Case D (routine monitoring, high conf 83%)",
    },
]

CATEGORY_CASES: list[dict[str, Any]] = [
    {
        "label": "CAT_perimeter_loitering_prolonged",
        "req": _req("p26-cat-loiter-prolonged", "perimeter_loitering", 190.0, 0.86, zone_id="zone-north-gate"),
        "note": "Prolonged sparse perimeter loitering (190s, unconfigured zone)",
    },
    {
        "label": "CAT_zone_intrusion_loc_conflict",
        "req": _req(
            "p26-cat-intrusion-conflict",
            "zone_intrusion",
            8.0,
            0.84,
            zone_id="zone-north-gate",
            camera_context={"zone_id": "zone-east-loading"},
        ),
        "cam_map": {
            "cam-gate-01": {
                "camera_name": "North Gate Cam",
                "zone_id": "zone-north-gate",
                "latitude": 19.0760,
                "longitude": 72.8777,
                "facility_name": "Synthetic Test Campus",
                "locality": "Synthetic Sector",
            }
        },
        "note": "Zone intrusion with conflicting zone metadata & verified camera GPS",
    },
    {
        "label": "CAT_crowd_density_missing_area",
        "req": _req(
            "p26-cat-crowd-missing-area",
            "crowd_density",
            45.0,
            0.81,
            metadata={"track_count": 18},
        ),
        "note": "Crowd density with raw track count but missing calibrated area",
    },
    {
        "label": "CAT_crowd_density_obstruction",
        "req": _req(
            "p26-cat-crowd-obstruction",
            "crowd_density",
            60.0,
            0.89,
            metadata={"track_count": 45, "obstruction_reported": True},
        ),
        "zone_area_map": {"zone-north-gate": 15.0},
        "zone_risk_map": {"zone-north-gate": ("controlled", 0.6)},
        "note": "Crowd density with calibrated area (3.0 tracks/sqm) & explicit egress obstruction",
    },
    {
        "label": "CAT_abandoned_object",
        "req": _req(
            "p26-cat-abandoned-object",
            "abandoned_object",
            120.0,
            0.82,
            camera_id="cam-lobby-02",
            zone_id="zone-main-lobby",
        ),
        "cam_map": {
            "cam-lobby-02": {
                "camera_name": "Main Lobby Camera",
                "zone_id": "zone-main-lobby",
                "zone_name": "Main Lobby Entrance",
                "facility_name": "Synthetic HQ Block",
                "latitude": 19.0765,
                "longitude": 72.8781,
                "nearby_landmark": "Main Reception Desk",
            }
        },
        "zone_risk_map": {"zone-main-lobby": ("controlled", 0.65)},
        "note": "Abandoned object (120s) with verified camera GPS (no incident GPS)",
    },
    {
        "label": "CAT_restricted_area_presence_corroborated",
        "req": _req(
            "p26-cat-restricted",
            "restricted_area_presence",
            35.0,
            0.91,
            camera_id="cam-vault-01",
            zone_id="zone-server-room",
            metadata={"multi_camera_confirmation": True, "supporting_camera_ids": ["cam-corridor-04"]},
        ),
        "cam_map": {
            "cam-vault-01": {
                "camera_name": "Server Room Door Cam",
                "zone_id": "zone-server-room",
                "zone_name": "Restricted Server Room",
                "facility_name": "Synthetic Data Annex",
                "latitude": 19.0771,
                "longitude": 72.8790,
            }
        },
        "zone_risk_map": {"zone-server-room": ("restricted", 0.95)},
        "lighting_map": {"zone-server-room": 0.7},
        "note": "Restricted area presence with high zone risk, lighting, & corroboration",
    },
    {
        "label": "CAT_missing_cv_observations",
        "req": _req("p26-cat-missing-obs", "perimeter_loitering", None, None, missing_obs=True),
        "note": "Missing CV observations (must never fabricate facts or assume safe)",
    },
]


def _scoring_summary(score_result: Any, bundle: Any) -> dict[str, Any] | None:
    if not bundle.observations_available:
        return None
    return {
        "policy_version": score_result.policy_version,
        "threat_score": score_result.threat_score,
        "analysis_confidence": score_result.analysis_confidence,
        "analysis_completeness_score": score_result.analysis_completeness_score,
        "cv_detection_confidence": score_result.cv_detection_confidence,
        "reason_codes": list(score_result.reason_codes),
        "human_review_triggers": list(score_result.human_review_triggers),
        "human_review_required": score_result.human_review_required,
        "is_calibrated_probability": False,
        "missing_features": list(score_result.missing_features),
        "selected_event_id": score_result.selected_event_id,
        "missing_referenced_event_count": len(bundle.missing_observation_event_ids),
        "score_breakdown": [
            {"feature": c.feature, "points": c.weighted_points, "max_points": c.weight_max, "available": c.available}
            for c in score_result.contributions
        ],
    }


async def _run_one(
    client: OllamaClient,
    case: dict[str, Any],
    prompt_version: str,
    store: PDFReportStore | None = None,
) -> dict[str, Any]:
    req: AIAnalyzeRequest = case["req"]
    pol = resolve_scoring_policy("phase24f-combined-v1")
    bundle = build_features_from_ai_request(
        req,
        zone_risk_map=case.get("zone_risk_map") or {},
        zone_area_sqm_map=case.get("zone_area_map") or {},
        lighting_risk_map=case.get("lighting_map") or {},
    )
    osint_bundle = wrap_osint_context(req.osint_context, strict=True)
    obs_dicts = [e.to_dict() for e in bundle.events] if bundle.observations_available else None
    loc = resolve_verified_location(
        req,
        camera_location_map=case.get("cam_map") or {},
        selected_observation=obs_dicts[0] if obs_dicts else None,
        all_observations=obs_dicts,
    )
    loc_conflict = loc.get("location_status") == "conflicting"
    sr = score_feature_bundle(bundle, policy=pol, location_conflict=loc_conflict)
    built = build_grounded_prompt(
        req,
        prompt_version=prompt_version,
        osint_bundle=osint_bundle,
        cv_observations_available=bool(bundle.observations_available),
        cv_observations=obs_dicts,
        scoring_summary=_scoring_summary(sr, bundle),
        verified_location=loc,
    )

    allowed_durs = tuple(e.duration_sec for e in bundle.events) if bundle.observations_available else ()
    allowed_tracks = tuple(e.reported_track_count for e in bundle.events if e.reported_track_count is not None) if bundle.observations_available else ()
    veh_avail = bool(bundle.events and bundle.events[0].vehicle_present is not None)

    t0 = time.perf_counter()
    err_code = None
    err_detail = None
    raw_narr = None
    try:
        gen = await client.generate_narrative(
            system_prompt=built.system_prompt,
            user_prompt=built.user_prompt,
            timeout_seconds=3.9,
        )
        raw_narr = gen.narrative
    except Exception as exc:
        err_code = "AI_SERVICE_TIMEOUT"
        err_detail = str(exc)
    ai_ms = (time.perf_counter() - t0) * 1000.0

    val = validate_and_assemble_response(
        req,
        sr,
        osint_bundle,
        model_name=client.model,
        system_prompt_version=prompt_version,
        llm_narrative_raw=raw_narr,
        observations_available=bool(bundle.observations_available),
        allowed_duration_values=allowed_durs,
        allowed_track_counts=allowed_tracks,
        vehicle_present_available=veh_avail,
        verified_location=loc,
        error_reason_code=err_code,
        error_detail=err_detail,
        preserve_deterministic_score=True,
    )
    resp: AIAnalyzeResponse = val.response
    result: dict[str, Any] = {
        "label": case["label"],
        "note": case.get("note", ""),
        "prompt_version": prompt_version,
        "threat_score": resp.threat_score,
        "confidence": resp.confidence,
        "human_review_required": resp.human_review_required,
        "reason_codes": resp.reason_codes,
        "ai_latency_ms": round(ai_ms, 1),
        "used_fallback": val.used_narrative_fallback,
        "fallback_reason": val.fallback_reason,
        "violations": list(val.grounding_result.violations) if val.grounding_result else [],
        "field_count": len(resp.model_dump()),
        "response": resp.model_dump(),
    }

    if store is not None:
        ev_ts = bundle.events[0].timestamp_iso if bundle.events else None
        dur_s = bundle.events[0].duration_sec if bundle.events else None
        tp = time.perf_counter()
        pdf_bytes = generate_incident_pdf_bytes(
            resp,
            sr,
            verified_location=loc,
            event_timestamp_iso=ev_ts,
            duration_sec=dur_s,
            is_synthetic=True,
        )
        meta = store.save_report(
            incident_id=case["label"],
            pdf_bytes=pdf_bytes,
            model_name=resp.model_name,
            prompt_version=prompt_version,
            policy_version=sr.policy_version,
            response_json=resp.model_dump(),
        )
        pdf_ms = (time.perf_counter() - tp) * 1000.0
        reader = PdfReader(io.BytesIO(pdf_bytes))
        result["pdf"] = {
            "filename": meta["filename"],
            "size_bytes": meta["size_bytes"],
            "sha256": meta["pdf_sha256"][:16],
            "pages": len(reader.pages),
            "pdf_latency_ms": round(pdf_ms, 1),
            "valid_header": pdf_bytes.startswith(b"%PDF-"),
            "extracted_chars": sum(len(p.extract_text() or "") for p in reader.pages),
        }
    return result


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
        cfg,
        num_ctx=cfg.OLLAMA_NUM_CTX,
        num_predict=cfg.OLLAMA_NUM_PREDICT,
        temperature=cfg.OLLAMA_TEMPERATURE,
        keep_alive=cfg.OLLAMA_KEEP_ALIVE,
    )
    store = PDFReportStore(PDF_DIR)

    # Ensure model is warm in VRAM before timed replay (matches production startup warmup)
    from ai_service.main import warmup_ollama_model
    warmed = await warmup_ollama_model(client, timeout_seconds=30.0)
    print(f"Warmup status: {warmed}")

    comparisons: list[dict[str, Any]] = []
    print("=== 1. EXACT SCREENSHOT REPLAY: v1.4 vs v1.5 ===")
    for case in SCREENSHOT_CASES:
        r14 = await _run_one(client, case, "v1.4", store=None)
        r15 = await _run_one(client, case, "v1.5", store=store)
        assert abs(r15["threat_score"] - case["expected_score"]) < 0.02, f"{case['label']}: {r15['threat_score']} != {case['expected_score']}"
        assert r15["human_review_required"] is case["expected_hr"]
        assert r14["threat_score"] == r15["threat_score"]
        assert r14["human_review_required"] == r15["human_review_required"]
        print(
            f"  {case['label']}: score={r15['threat_score']} HR={r15['human_review_required']} | "
            f"v1.4={r14['ai_latency_ms']}ms fb={r14['used_fallback']} | "
            f"v1.5={r15['ai_latency_ms']}ms fb={r15['used_fallback']} ({r15['fallback_reason']}) | "
            f"PDF={r15['pdf']['pages']}p {r15['pdf']['pdf_latency_ms']}ms"
        )
        comparisons.append({"label": case["label"], "v1_4": r14, "v1_5": r15})

    print("\n=== 2. ALL 5 CANONICAL CATEGORIES + EDGE CASES (v1.5 + PDF) ===")
    category_results: list[dict[str, Any]] = []
    for case in CATEGORY_CASES:
        r15 = await _run_one(client, case, "v1.5", store=store)
        print(
            f"  {case['label']}: score={r15['threat_score']} HR={r15['human_review_required']} | "
            f"ai={r15['ai_latency_ms']}ms fb={r15['used_fallback']} ({r15['fallback_reason']}) | "
            f"PDF={r15['pdf']['pages']}p {r15['pdf']['pdf_latency_ms']}ms ({r15['pdf']['size_bytes']}B)"
        )
        category_results.append(r15)

    out_path = OUT_DIR / "phase26_v14_vs_v15_results.json"
    out_path.write_text(
        json.dumps(
            {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "model": "qwen3:4b",
                "think": False,
                "scoring_policy": "phase24f-combined-v1",
                "screenshot_comparisons": comparisons,
                "category_results": category_results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nSaved: {out_path}")
    print(f"PDFs dir: {PDF_DIR}")


if __name__ == "__main__":
    asyncio.run(main())
