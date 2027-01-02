"""Phase 26 regression & security tests: v1.5 prompt, 7 analyst categories, and async A4 PDF reporting."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import io
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from pypdf import PdfReader
import pytest

from ai_service.config import AIServiceSettings
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.location_resolver import resolve_verified_location
from ai_service.main import create_app
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.pdf_reporter import generate_incident_pdf_bytes
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.prompts import PROMPT_REGISTRY
from ai_service.prompts.v1_5 import (
    REVIEW_CATEGORY_GUIDANCE,
    select_review_category,
    select_v15_depth_target,
)
from ai_service.report_store import PDFReportStore, sanitize_report_filename
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import resolve_scoring_policy, score_feature_bundle
from ai_service.validator import validate_and_assemble_response


def _make_req(
    *,
    incident_id: str = "inc-p26-001",
    event_type: str = "perimeter_loitering",
    duration_sec: float = 5.0,
    confidence: float = 0.83,
    camera_id: str = "cam-gate-01",
    zone_id: str = "zone-north-gate",
    metadata: dict[str, Any] | None = None,
    camera_context: dict[str, Any] | None = None,
) -> AIAnalyzeRequest:
    return AIAnalyzeRequest(
        incident_id=incident_id,
        event_ids=["evt-p26-001"],
        event_id="evt-p26-001",
        camera_id=camera_id,
        zone_id=zone_id,
        event_type=event_type,
        timestamp=datetime(2026, 12, 30, 12, 30, 0, tzinfo=timezone.utc),
        duration_sec=duration_sec,
        confidence=confidence,
        evidence_uri="s3://synthetic/ev-p26-001.mp4",
        evidence_sha256="a" * 64,
        metadata=metadata or {},
        camera_context=camera_context or {},
    )


def _score(req: AIAnalyzeRequest, policy_ver: str = "phase24f-combined-v1", camera_location_map: dict[str, Any] | None = None, **kwargs: Any):
    pol = resolve_scoring_policy(policy_ver)
    bundle = build_features_from_ai_request(req, **kwargs)
    loc = resolve_verified_location(req, camera_location_map=camera_location_map)
    loc_conflict = loc.get("location_status") == "conflicting"
    return score_feature_bundle(bundle, policy=pol, location_conflict=loc_conflict), bundle, loc


def test_v15_registered_and_v14_preserved() -> None:
    assert "v1.4" in PROMPT_REGISTRY
    assert "v1.5" in PROMPT_REGISTRY
    assert PROMPT_REGISTRY["v1.4"].version == "v1.4"
    assert PROMPT_REGISTRY["v1.5"].version == "v1.5"
    assert len(REVIEW_CATEGORY_GUIDANCE) == 7


@pytest.mark.parametrize(
    "kwargs,expected",
    [
        (dict(human_review_required=False, human_review_triggers=[], threat_score=17.25, is_future_emergency=False, observations_available=True), "routine_monitoring"),
        (dict(human_review_required=True, human_review_triggers=[], threat_score=0.0, is_future_emergency=False, observations_available=False), "missing_critical_observations"),
        (dict(human_review_required=True, human_review_triggers=["location_conflict_requires_verification", "reported_event_requires_verification"], threat_score=39.0, is_future_emergency=False, observations_available=True), "location_conflict_resolution"),
        (dict(human_review_required=True, human_review_triggers=["reported_congestion_or_obstruction"], threat_score=44.0, is_future_emergency=False, observations_available=True), "reported_operational_hazards"),
        (dict(human_review_required=True, human_review_triggers=["low_cv_detection_confidence", "reported_event_requires_verification"], threat_score=39.29, is_future_emergency=False, observations_available=True), "detection_uncertainty"),
        (dict(human_review_required=True, human_review_triggers=["high_threat_score"], threat_score=74.5, is_future_emergency=False, observations_available=True), "higher_priority_operator_assessment"),
        (dict(human_review_required=True, human_review_triggers=["reported_event_requires_verification"], threat_score=39.02, is_future_emergency=False, observations_available=True), "access_authorization_verification"),
        (dict(human_review_required=True, human_review_triggers=["missing_crowd_measurement"], threat_score=22.0, is_future_emergency=False, observations_available=True), "missing_critical_observations"),
    ],
)
def test_select_review_category_mappings(kwargs: dict[str, Any], expected: str) -> None:
    assert select_review_category(**kwargs) == expected


def test_v15_depth_targets_are_adaptive() -> None:
    r_words, r_tok = select_v15_depth_target(threat_score=17.25, human_review_required=False, observations_available=True)
    h_words, h_tok = select_v15_depth_target(threat_score=75.0, human_review_required=True, observations_available=True)
    assert r_tok <= h_tok
    assert r_words != h_words


def test_v15_prompt_builder_injects_category_and_hides_opaque_ids() -> None:
    req = _make_req(incident_id="SECRET-OPAQUE-INC-999", event_type="zone_intrusion", duration_sec=4.0, confidence=0.36)
    sr, bundle, loc = _score(req)
    assert sr.human_review_required is True
    built = build_grounded_prompt(
        req,
        prompt_version="v1.5",
        cv_observations_available=True,
        cv_observations=[ev.to_dict() for ev in bundle.events],
        scoring_summary={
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
            "missing_referenced_event_count": 0,
            "score_breakdown": [],
        },
        verified_location=loc,
    )
    assert built.version == "v1.5"
    assert '"review_category":"detection_uncertainty"' in built.user_prompt
    assert "calibrated_area_status" not in built.user_prompt
    assert "SECRET-OPAQUE-INC-999" not in built.user_prompt
    assert "evt-p26-001" not in built.user_prompt


def test_v15_validator_blocks_review_mode_contradictions() -> None:
    # HR=False must reject Detection uncertainty review: / Access verification: / Mandatory verification:
    req_routine = _make_req(event_type="perimeter_loitering", duration_sec=5.0, confidence=0.83)
    sr_r, bundle_r, loc_r = _score(req_routine)
    assert sr_r.human_review_required is False
    bad_raw = json.dumps({
        "summary": "Brief perimeter loitering was reported at the source camera for 5.0 seconds with 83% detection confidence.",
        "explanation": "A brief presence may reflect ordinary passage near the boundary without sustained dwell.",
        "recommended_review": "Access verification: check the access schedule at the source camera.",
    })
    out = validate_and_assemble_response(
        req_routine,
        sr_r,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        llm_narrative_raw=bad_raw,
        observations_available=True,
        allowed_duration_values=(5.0,),
        verified_location=loc_r,
        preserve_deterministic_score=True,
    )
    assert out.used_narrative_fallback is True
    assert "REVIEW_MODE_CONTRADICTION" in (out.grounding_result.violations if out.grounding_result else [])

    # HR=True must reject Routine monitoring:
    req_hr = _make_req(event_type="zone_intrusion", duration_sec=2.0, confidence=0.79)
    sr_h, _, loc_h = _score(req_hr)
    assert sr_h.human_review_required is True
    bad_hr = json.dumps({
        "summary": "A brief zone intrusion was reported at the source camera for 2.0 seconds with 79% detection confidence.",
        "explanation": "A brief boundary crossing may be temporary passage, though authorization cannot be assumed.",
        "recommended_review": "Routine monitoring: no further review needed at the source camera.",
    })
    out_h = validate_and_assemble_response(
        req_hr,
        sr_h,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        llm_narrative_raw=bad_hr,
        observations_available=True,
        allowed_duration_values=(2.0,),
        verified_location=loc_h,
        preserve_deterministic_score=True,
    )
    assert out_h.used_narrative_fallback is True
    assert "OPTIONAL_WHEN_HR_TRUE" in (out_h.grounding_result.violations if out_h.grounding_result else [])


def test_pdf_routine_incident_is_concise_one_page_with_limitations_and_audit_ref() -> None:
    req = _make_req(
        incident_id="inc-<script>&\"xss\"",
        event_type="perimeter_loitering",
        duration_sec=5.0,
        confidence=0.83,
    )
    sr, _, loc = _score(req)
    assert sr.human_review_required is False
    resp = validate_and_assemble_response(
        req,
        sr,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        llm_narrative_raw=json.dumps({
            "summary": "Brief perimeter loitering was reported at the source camera for 5.0 seconds with 83% detection confidence.",
            "explanation": "A 5.0-second presence near a boundary may reflect ordinary passage or a brief pause; sustained dwell was not reported. With no mandatory review trigger active, routine monitoring is appropriate.",
            "recommended_review": "Routine monitoring: retain in normal camera monitoring and review recorded footage only if recurring activity is noticed.",
        }),
        observations_available=True,
        allowed_duration_values=(5.0,),
        verified_location=loc,
        preserve_deterministic_score=True,
    ).response
    pdf_bytes = generate_incident_pdf_bytes(
        resp,
        sr,
        verified_location=loc,
        event_timestamp_iso="2026-12-30T12:30:00+00:00",
        duration_sec=5.0,
        evidence_uri=req.evidence_uri,
        evidence_sha256=req.evidence_sha256,
        is_synthetic=True,
    )
    assert pdf_bytes.startswith(b"%PDF-")
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == 1
    p1_text = reader.pages[0].extract_text() or ""
    assert "ROUTINE MONITORING" in p1_text
    assert "AI-assisted incident assessment" in p1_text
    assert "OFFICIAL DECISION SUPPORT" not in p1_text.upper()
    assert "SYNTHETIC TEST DATA" in p1_text
    assert "<script>" in p1_text  # rendered as literal escaped text, never parsed/dropped
    # Zero alphabetical section prefixes!
    for prefix in ("E. EXECUTIVE", "F. OBSERVED", "G. LOCATION", "H. POTENTIAL", "I. RECOMMENDED", "J. EVIDENCE", "K. TECHNICAL", "L. AUDIT"):
        assert prefix not in p1_text.upper()
    for hdr in (
        "INCIDENT INTELLIGENCE REPORT",
        "THREAT SCORE (REVIEW PRIORITY)",
        "DETECTION CONFIDENCE",
        "DURATION",
        "INTELLIGENCE BRIEFING",
        "INCIDENT BRIEFING",
        "SURROUNDING ASSESSMENT",
        "RECOMMENDED ACTION",
        "EVIDENCE REFERENCE",
        "INCIDENT TIMELINE",
        "VERIFICATION STATUS",
        "LOCATION REFERENCE",
        "EVIDENCE LIMITATIONS",
    ):
        assert hdr in p1_text.upper()
    # Technical identifiers, formulas, hashes, diagnostics, & raw URIs MUST be absent from main report!
    for forbidden in (
        "WEIGHT COVERAGE",
        "qwen3:4b",
        "v1.5",
        "phase24f-combined-v1",
        "sha256:",
        "s3://",
        "ZONE_LOITERING",
        "BRIEF_DURATION",
        "ZONE_CONFIG_MISSING",
        "REVIEW REASON:",
    ):
        assert forbidden not in p1_text
    assert "UTC" in p1_text and "IST" in p1_text
    assert "Reference recorded (availability not verified by AI service)" in " ".join(p1_text.split())


def test_pdf_evidence_timeline_and_verification_blocks_honest() -> None:
    req = _make_req(
        incident_id="inc-evid-001",
        event_type="restricted_area_presence",
        duration_sec=35.0,
        confidence=0.91,
        metadata={"multi_camera_confirmation": True, "supporting_camera_ids": ["cam-2"]},
    )
    sr, _, loc = _score(
        req,
        zone_risk_map={"zone-north-gate": ("restricted", 0.9)},
    )
    resp = validate_and_assemble_response(
        req,
        sr,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        llm_narrative_raw=json.dumps({
            "summary": "Restricted area presence was reported at the source camera for 35.0 seconds with 91% detection confidence.",
            "explanation": "A 35.0-second presence may indicate authorized work or unscheduled access.",
            "recommended_review": "Access verification: check approved access schedules at the source camera.",
        }),
        observations_available=True,
        allowed_duration_values=(35.0,),
        verified_location=loc,
        preserve_deterministic_score=True,
    ).response
    pdf_bytes = generate_incident_pdf_bytes(
        resp,
        sr,
        verified_location=loc,
        event_timestamp_iso="2026-12-30T12:30:00+00:00",
        last_observed_timestamp_iso="2026-12-30T12:30:35+00:00",
        duration_sec=35.0,
        event_ids=["evt-p26-001"],
        evidence_uri="s3://synthetic/ev-p26-001.mp4",
        evidence_sha256="abcdef123456" + "0" * 52,
        is_synthetic=True,
    )
    p1_flat = " ".join((PdfReader(io.BytesIO(pdf_bytes)).pages[0].extract_text() or "").split())
    p3_flat = " ".join((PdfReader(io.BytesIO(pdf_bytes)).pages[-1].extract_text() or "").split())
    assert "evt-p26-001" in p1_flat
    assert "Reference recorded (availability not verified by AI service)" in p1_flat
    assert "s3://synthetic/ev-p26-001.mp4" not in p1_flat
    assert "sha256:" not in p1_flat
    assert "2026-12-30 12:30 UTC (2026-12-30 18:00 IST)" in p1_flat
    assert "CV-reported: observations provided" in p1_flat
    # Full raw storage URI and evidence hash preserved strictly in Technical Appendix!
    assert "s3://synthetic/ev-p26-001.mp4" in p3_flat
    assert "sha256:abcdef123456" in p3_flat

    # Midnight rollover: UTC date vs IST date MUST both appear explicitly!
    pdf_rollover = generate_incident_pdf_bytes(
        resp,
        sr,
        verified_location=loc,
        event_timestamp_iso="2027-01-01T20:21:00+00:00",
        duration_sec=35.0,
        evidence_uri="s3://synthetic/ev-p26-001.mp4",
        evidence_retrieval_verified=True,
        is_synthetic=True,
    )
    pr_flat = " ".join((PdfReader(io.BytesIO(pdf_rollover)).pages[0].extract_text() or "").split())
    assert "2027-01-01 20:21 UTC (2027-01-02 01:51 IST)" in pr_flat
    assert "Available via authorized access" in pr_flat

    # Missing evidence_uri/last_observed MUST say Not provided (never fabricate!)
    pdf_missing_meta = generate_incident_pdf_bytes(resp, sr, verified_location=loc, duration_sec=35.0, is_synthetic=True)
    pm_flat = " ".join((PdfReader(io.BytesIO(pdf_missing_meta)).pages[0].extract_text() or "").split())
    assert "Evidence record: Not provided" in pm_flat
    assert "Last observed: Not provided" in pm_flat


def test_pdf_missing_observations_expands_with_appendix_and_page1_limitations() -> None:
    req = AIAnalyzeRequest(
        incident_id="inc-missing-obs",
        event_ids=["evt-miss-001"],
        osint_context=[],
        camera_context={},
    )
    sr, _, loc = _score(req)
    assert sr.human_review_required is True
    resp = validate_and_assemble_response(
        req,
        sr,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        observations_available=False,
        verified_location=loc,
        preserve_deterministic_score=True,
    ).response
    pdf_bytes = generate_incident_pdf_bytes(resp, sr, verified_location=loc, is_synthetic=True)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == 3
    p1_flat = " ".join((reader.pages[0].extract_text() or "").split())
    p2_flat = " ".join((reader.pages[1].extract_text() or "").split())
    p3_flat = " ".join((reader.pages[2].extract_text() or "").split())
    assert "PRIORITY ASSESSMENT" in p1_flat
    assert "SURROUNDING ASSESSMENT" in p1_flat
    assert "Review reason:" in p1_flat
    assert "Essential CV observations are missing" in p1_flat
    assert "Evidence Limitations" in p1_flat
    assert "OPERATIONAL INTELLIGENCE ANNEX" in p2_flat.upper()
    assert "TECHNICAL SCORING BREAKDOWN" in p3_flat
    assert "AUDIT INFORMATION & DIAGNOSTICS" in p3_flat


def test_pdf_fallback_hides_internal_codes_from_executive_page() -> None:
    req = _make_req(
        incident_id="inc-fallback-clean",
        event_type="zone_intrusion",
        duration_sec=2.0,
        confidence=0.79,
    )
    sr, _, loc = _score(req)
    resp = validate_and_assemble_response(
        req,
        sr,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        llm_narrative_raw=json.dumps({
            "summary": "Zone intrusion was reported at the source camera for 2.0 seconds with 79% detection confidence.",
            "explanation": "The duration is below typical thresholds for unauthorized entry.",
            "recommended_review": "Access verification: review the source camera footage.",
        }),
        observations_available=True,
        allowed_duration_values=(2.0,),
        verified_location=loc,
        preserve_deterministic_score=True,
    ).response
    assert "AI_NARRATIVE_FALLBACK" in resp.reason_codes
    pdf_bytes = generate_incident_pdf_bytes(resp, sr, verified_location=loc, duration_sec=2.0, is_synthetic=True)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == 2
    p1 = reader.pages[0].extract_text() or ""
    p2 = reader.pages[1].extract_text() or ""
    # Clean readable executive page — ZERO raw fallback diagnostic codes!
    assert "FABRICATED_THRESHOLD" not in p1
    assert "AI_NARRATIVE_FALLBACK" not in p1
    assert "Automated narrative fallback" not in p1
    assert "Deterministic priority=" not in p1
    assert "39.02 / 100" in p1
    # Diagnostic codes preserved strictly in Technical Appendix Page 2!
    assert "FABRICATED_THRESHOLD" in p2
    assert "AI_NARRATIVE_FALLBACK" in p2
    assert "Deterministic fallback" in p2


def test_pdf_validator_fallback_on_low_score_event_has_no_review_contradiction() -> None:
    """When score_result.HR=False but validator forces HR=True on fallback, PDF must agree with HR=True."""
    req = _make_req(incident_id="inc-fb-low", event_type="perimeter_loitering", duration_sec=5.0, confidence=0.83)
    sr, _, loc = _score(req)
    assert sr.human_review_required is False
    resp = validate_and_assemble_response(
        req,
        sr,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        llm_narrative_raw=json.dumps({
            "summary": "Brief perimeter loitering was reported at the source camera for 5.0 seconds with 83% detection confidence.",
            "explanation": "Duration is below typical thresholds.",
            "recommended_review": "Routine monitoring: keep under observation.",
        }),
        observations_available=True,
        allowed_duration_values=(5.0,),
        verified_location=loc,
        preserve_deterministic_score=True,
    ).response
    assert resp.human_review_required is True
    pdf_bytes = generate_incident_pdf_bytes(resp, sr, verified_location=loc, duration_sec=5.0, is_synthetic=True)
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == 2
    p1 = reader.pages[0].extract_text() or ""
    assert "VERIFICATION REQUIRED" in p1
    assert "No mandatory review trigger fired" not in p1
    assert "Routine monitoring:" not in p1
    assert "Operator verification:" in p1
    assert "Narrative fallback verification" in p1


def test_pdf_distinguishes_camera_gps_and_location_conflict() -> None:
    req = _make_req(
        incident_id="inc-loc-conflict",
        event_type="zone_intrusion",
        duration_sec=4.0,
        confidence=0.81,
        zone_id="zone-north-gate",
        camera_context={"zone_id": "zone-east-loading"},
    )
    cam_map = {
        "cam-gate-01": {
            "camera_name": "North Gate Cam",
            "zone_id": "zone-north-gate",
            "latitude": 19.076,
            "longitude": 72.8777,
        }
    }
    sr, _, loc = _score(req, camera_location_map=cam_map)
    assert loc["location_status"] == "conflicting"
    resp = validate_and_assemble_response(
        req,
        sr,
        osint_bundle=wrap_osint_context([]),
        model_name="qwen3:4b",
        system_prompt_version="v1.5",
        observations_available=True,
        allowed_duration_values=(4.0,),
        verified_location=loc,
        error_reason_code="AI_SERVICE_TIMEOUT",
        preserve_deterministic_score=True,
    ).response
    pdf_bytes = generate_incident_pdf_bytes(resp, sr, verified_location=loc, duration_sec=4.0)
    txt = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf_bytes)).pages)
    assert "VERIFICATION REQUIRED" in txt
    assert "Unresolved" in txt or "CONFLICT" in txt.upper()
    assert "19.076" in txt or "conflict" in txt.lower()


def test_pdf_report_store_atomic_idempotent_and_traversal_proof(tmp_path: Path) -> None:
    store = PDFReportStore(tmp_path / "reports")
    assert ".." not in sanitize_report_filename("../../etc/passwd")
    assert "/" not in sanitize_report_filename("a/b/c")
    assert "\\" not in sanitize_report_filename("a\\b\\c")

    with pytest.raises(ValueError):
        store.save_report(
            incident_id="bad",
            pdf_bytes=b"NOT_A_PDF",
            model_name="m",
            prompt_version="v1.5",
            policy_version="p",
        )

    fake_pdf = b"%PDF-1.4\n%test\n%%EOF"
    meta1 = store.save_report(
        incident_id="../../etc/passwd",
        pdf_bytes=fake_pdf,
        model_name="qwen3:4b",
        prompt_version="v1.5",
        policy_version="phase24f-combined-v1",
        response_json={"incident_id": "../../etc/passwd"},
    )
    meta2 = store.save_report(
        incident_id="../../etc/passwd",
        pdf_bytes=fake_pdf,
        model_name="qwen3:4b",
        prompt_version="v1.5",
        policy_version="phase24f-combined-v1",
    )
    assert meta1["pdf_sha256"] == meta2["pdf_sha256"]
    saved_path = store.get_report_path("../../etc/passwd")
    assert saved_path is not None
    assert saved_path.resolve().is_relative_to((tmp_path / "reports").resolve())


def test_main_async_pdf_hook_contract_and_failure_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = PDFReportStore(tmp_path / "api_reports")
    cfg = AIServiceSettings(
        AI_SYSTEM_PROMPT_VERSION="v1.5",
        AI_SCORING_POLICY_VERSION="phase24f-combined-v1",
        OLLAMA_MODEL="",
        OLLAMA_WARMUP_ON_STARTUP=False,
        AI_PDF_ENABLED=True,
        AI_PDF_REPORTS_DIR=str(tmp_path / "api_reports"),
    )
    app = create_app(settings=cfg, report_store=store)
    expected_keys = set(AIAnalyzeResponse.model_fields.keys())
    with TestClient(app) as client:
        h = client.get("/health").json()
        assert h["pdf_enabled"] is True
        assert h["prompt_version"] == "v1.5"
        assert str(tmp_path) not in json.dumps(h)

        r = client.post("/analyze", json=_make_req(incident_id="inc-api-pdf-1").model_dump(mode="json"))
        assert r.status_code == 200
        body = r.json()
        assert set(body.keys()) == expected_keys
        assert len(body) == 10
        assert "%PDF-" not in json.dumps(body)

        # Wait briefly for background PDF task completion
        import time
        for _ in range(40):
            if app.state.pdf_metrics["completed"] >= 1:
                break
            time.sleep(0.05)
        assert app.state.pdf_metrics["completed"] == 1
        assert app.state.pdf_metrics["failed"] == 0

        pdf_resp = client.get("/reports/inc-api-pdf-1.pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content.startswith(b"%PDF-")
        meta_file = tmp_path / "api_reports" / "inc-api-pdf-1.meta.json"
        meta_data = json.loads(meta_file.read_text(encoding="utf-8"))
        assert meta_data["audit_record"] is not None
        assert "contributions" in meta_data["audit_record"]

        # Failure isolation: crashing save_report MUST NOT break /analyze!
        def _boom(**_: Any):
            raise OSError("simulated disk full")

        monkeypatch.setattr(store, "save_report", _boom)
        r2 = client.post("/analyze", json=_make_req(incident_id="inc-api-pdf-fail").model_dump(mode="json"))
        assert r2.status_code == 200
        assert set(r2.json().keys()) == expected_keys
        for _ in range(40):
            if app.state.pdf_metrics["failed"] >= 1:
                break
            time.sleep(0.05)
        assert app.state.pdf_metrics["failed"] == 1
        assert client.get("/reports/inc-api-pdf-fail.pdf").status_code == 404
