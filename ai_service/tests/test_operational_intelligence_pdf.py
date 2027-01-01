"""Unit & PDF verification tests for national-security operational intelligence module."""

from __future__ import annotations

from datetime import datetime, timezone
import io
import json
from typing import Any

from pypdf import PdfReader
import pytest

from ai_service.feature_builder import build_features_from_ai_request
from ai_service.location_resolver import resolve_verified_location
from ai_service.operational_intelligence import (
    EXPERIMENTAL_EMERGENCY_TEMPLATES,
    build_operational_intelligence,
)
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.pdf_reporter import generate_incident_pdf_bytes
from ai_service.schemas import AIAnalyzeRequest
from ai_service.threat_engine import resolve_scoring_policy, score_feature_bundle
from ai_service.validator import validate_and_assemble_response


def _build_case(
    *,
    incident_id: str,
    event_type: str,
    duration_sec: float,
    confidence: float,
    camera_id: str = "cam-gate-01",
    zone_id: str = "zone-north-gate",
    metadata: dict[str, Any] | None = None,
    camera_context: dict[str, Any] | None = None,
    cam_map: dict[str, Any] | None = None,
    zone_risk_map: dict[str, Any] | None = None,
    zone_area_map: dict[str, Any] | None = None,
    lighting_map: dict[str, Any] | None = None,
    narrative: dict[str, str] | None = None,
):
    req = AIAnalyzeRequest(
        incident_id=incident_id,
        event_ids=[f"evt-{incident_id}"],
        event_id=f"evt-{incident_id}",
        camera_id=camera_id,
        zone_id=zone_id,
        event_type=event_type,
        timestamp=datetime(2026, 12, 30, 12, 30, 0, tzinfo=timezone.utc),
        duration_sec=duration_sec,
        confidence=confidence,
        evidence_uri=f"s3://restricted-bucket/{incident_id}.mp4",
        evidence_sha256="f" * 64,
        metadata=metadata or {},
        camera_context=camera_context or {},
    )
    pol = resolve_scoring_policy("phase24f-combined-v1")
    bundle = build_features_from_ai_request(
        req,
        zone_risk_map=zone_risk_map or {},
        zone_area_sqm_map=zone_area_map or {},
        lighting_risk_map=lighting_map or {},
    )
    loc = resolve_verified_location(req, camera_location_map=cam_map or {})
    sr = score_feature_bundle(
        bundle,
        policy=pol,
        location_conflict=(loc.get("location_status") == "conflicting"),
    )
    resp = validate_and_assemble_response(
        req,
        sr,
        wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        llm_narrative_raw=json.dumps(narrative) if narrative else None,
        observations_available=True,
        allowed_duration_values=(duration_sec,),
        verified_location=loc,
        preserve_deterministic_score=True,
    ).response
    return req, resp, sr, loc


def test_routine_incident_stays_one_page_and_does_not_overescalate() -> None:
    req, resp, sr, loc = _build_case(
        incident_id="oi-routine-1",
        event_type="perimeter_loitering",
        duration_sec=5.0,
        confidence=0.83,
        narrative={
            "summary": "Brief perimeter loitering was reported at the source camera for 5.0 seconds with 83% detection confidence.",
            "explanation": "A 5.0-second presence may reflect ordinary passage or a brief pause; sustained dwell was not reported.",
            "recommended_review": "Routine monitoring: retain in normal camera monitoring.",
        },
    )
    op = build_operational_intelligence(resp, sr, verified_location=loc, event_type_raw="perimeter_loitering", duration_sec=5.0)
    assert op.operational_tier == "Routine monitoring"
    assert op.include_intelligence_annex is False
    assert "not configured" in op.critical_infra_relevance.lower()
    assert "never" not in op.executive_significance.lower() or "no national-security significance" in op.executive_significance.lower()

    pdf = generate_incident_pdf_bytes(
        resp, sr, verified_location=loc,
        event_timestamp_iso="2026-12-30T12:30:00+00:00",
        duration_sec=5.0, event_ids=req.event_ids,
        evidence_uri=req.evidence_uri, evidence_sha256=req.evidence_sha256,
        is_synthetic=True,
    )
    assert len(PdfReader(io.BytesIO(pdf)).pages) == 1


def test_critical_infrastructure_corroborated_expands_to_three_pages_and_redacts() -> None:
    cam_map = {
        "cam-sub-01": {
            "camera_name": "Substation North Gate Cam",
            "zone_id": "zone-substation",
            "zone_name": "Restricted Control Yard",
            "facility_name": "Synthetic Grid Substation Alpha",
            "facility_classification": "critical_infrastructure",
            "street_address": "99 Secret Service Road",
            "locality": "Industrial Sector",
            "latitude": 19.0771,
            "longitude": 72.8790,
            "nearby_landmark": "Transformer Bay 2",
        }
    }
    req, resp, sr, loc = _build_case(
        incident_id="oi-crit-infra-1",
        event_type="restricted_area_presence",
        duration_sec=45.0,
        confidence=0.92,
        camera_id="cam-sub-01",
        zone_id="zone-substation",
        metadata={"multi_camera_confirmation": True, "supporting_camera_ids": ["cam-sub-02"]},
        cam_map=cam_map,
        zone_risk_map={"zone-substation": ("restricted", 0.95)},
        lighting_map={"zone-substation": 0.7},
        narrative={
            "summary": "Restricted area presence was reported at the source camera for 45.0 seconds with 92% detection confidence.",
            "explanation": "A 45.0-second presence in a restricted zone may reflect scheduled work or unscheduled entry.",
            "recommended_review": "Access verification: check approved access schedules at the source camera.",
        },
    )
    assert sr.threat_score >= 50.0
    op = build_operational_intelligence(
        resp, sr, verified_location=loc, event_type_raw="restricted_area_presence",
        duration_sec=45.0, event_timestamp_iso="2026-12-30T12:30:00+00:00",
        last_observed_timestamp_iso="2026-12-30T12:30:45+00:00",
        evidence_sha256=req.evidence_sha256,
    )
    assert op.operational_tier == "Potentially significant incident"
    assert op.facility_classification_verified is True
    assert op.include_intelligence_annex is True
    assert "multi-camera" in op.corroboration_summary.lower()
    assert "45 s" in op.progression_status

    pdf_full = generate_incident_pdf_bytes(
        resp, sr, verified_location=loc,
        event_timestamp_iso="2026-12-30T12:30:00+00:00",
        last_observed_timestamp_iso="2026-12-30T12:30:45+00:00",
        duration_sec=45.0, event_ids=req.event_ids,
        evidence_uri=req.evidence_uri, evidence_sha256=req.evidence_sha256,
        is_synthetic=True, redact_sensitive_details=False,
    )
    rd = PdfReader(io.BytesIO(pdf_full))
    assert len(rd.pages) == 3
    p2_flat = " ".join((rd.pages[1].extract_text() or "").split())
    assert "OPERATIONAL INTELLIGENCE ANNEX" in p2_flat.upper()
    assert "SIX-DOMAIN OPERATIONAL IMPACT" in p2_flat.upper()
    assert "EVIDENCE SEPARATION" in p2_flat.upper()
    assert "critical infrastructure" in p2_flat.lower()
    assert "does not infer hostile intent" in p2_flat.lower()

    # Distributable redacted copy MUST strip street address, raw GPS, and full evidence URI!
    pdf_red = generate_incident_pdf_bytes(
        resp, sr, verified_location=loc,
        event_timestamp_iso="2026-12-30T12:30:00+00:00",
        last_observed_timestamp_iso="2026-12-30T12:30:45+00:00",
        duration_sec=45.0, event_ids=req.event_ids,
        evidence_uri=req.evidence_uri, evidence_sha256=req.evidence_sha256,
        is_synthetic=True, redact_sensitive_details=True,
    )
    red_text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf_red)).pages)
    assert "99 Secret Service Road" not in red_text
    assert "19.0771" not in red_text
    assert "s3://restricted-bucket/oi-crit-infra-1.mp4" not in red_text
    assert "Redacted (distributable copy)" in red_text


def test_crowd_obstruction_marks_potentially_significant_three_pages() -> None:
    req, resp, sr, loc = _build_case(
        incident_id="oi-obs-1",
        event_type="crowd_density",
        duration_sec=60.0,
        confidence=0.89,
        metadata={"track_count": 45, "obstruction_reported": True},
        zone_risk_map={"zone-north-gate": ("controlled", 0.6)},
        zone_area_map={"zone-north-gate": 15.0},
        narrative={
            "summary": "Crowd density activity was reported at the source camera for 60.0 seconds with 89% detection confidence.",
            "explanation": "Elevated measured density over the calibrated zone area may affect pedestrian circulation.",
            "recommended_review": "Hazard verification: inspect live footage for pedestrian flow and egress clearance.",
        },
    )
    pdf = generate_incident_pdf_bytes(
        resp, sr, verified_location=loc,
        event_timestamp_iso="2026-12-30T12:30:00+00:00",
        duration_sec=60.0, event_ids=req.event_ids,
        evidence_uri=req.evidence_uri, evidence_sha256=req.evidence_sha256,
        is_synthetic=True,
    )
    rd = PdfReader(io.BytesIO(pdf))
    assert len(rd.pages) == 3
    p2_flat = " ".join((rd.pages[1].extract_text() or "").split())
    assert "Potentially significant incident" in p2_flat
    assert "egress obstruction" in p2_flat.lower()


@pytest.mark.parametrize("ev_key", sorted(EXPERIMENTAL_EMERGENCY_TEMPLATES.keys()))
def test_all_six_experimental_emergency_templates_render_clearly_marked(ev_key: str) -> None:
    assert EXPERIMENTAL_EMERGENCY_TEMPLATES[ev_key]["experimental"] is True
    req, resp, sr, loc = _build_case(
        incident_id=f"oi-exp-{ev_key}",
        event_type="zone_intrusion",
        duration_sec=15.0,
        confidence=0.85,
        narrative={
            "summary": "An experimental emergency event fixture was reported at the source camera for 15.0 seconds with 85% detection confidence.",
            "explanation": "Automated CV detection and scoring for this category remain experimental and unvalidated.",
            "recommended_review": "Priority operator assessment: inspect live footage before following approved emergency SOP.",
        },
    )
    pdf = generate_incident_pdf_bytes(
        resp, sr, verified_location=loc,
        event_timestamp_iso="2026-12-30T12:30:00+00:00",
        duration_sec=15.0, event_ids=req.event_ids,
        event_type_override=ev_key,
        is_synthetic=True,
    )
    rd = PdfReader(io.BytesIO(pdf))
    assert len(rd.pages) == 3
    p1_flat = " ".join((rd.pages[0].extract_text() or "").split())
    assert "EXPERIMENTAL EMERGENCY TEMPLATE" in p1_flat
    assert "UNVALIDATED" in p1_flat
