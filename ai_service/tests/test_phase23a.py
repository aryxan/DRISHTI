"""Phase 23A regression tests: location hallucination, unsupported context claims,
review-mode consistency (incl. future emergencies), semantic OSINT conflicts,
token-glitch guards, and conflicting-location uncertainty disclosure.
"""

from __future__ import annotations

from ai_service.feature_builder import build_features_from_ai_request
from ai_service.location_resolver import resolve_verified_location
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.prompts.v1_4 import FEW_SHOT_EXAMPLES
from ai_service.schemas import AIAnalyzeRequest
from ai_service.threat_engine import score_feature_bundle
from ai_service.validator import validate_and_assemble_response

SYN_LOC = {
    "syn-cam-plaza-03": {
        "camera_name": "Synthetic Central Plaza Cam 03",
        "zone_id": "syn-zone-plaza",
        "zone_name": "Central Assembly Plaza",
        "facility_name": "Synthetic Test Campus Alpha",
        "locality": "Synthetic Sector 4",
        "latitude": 28.6009,
        "longitude": 77.2006,
        "is_synthetic": True,
    },
    "syn-cam-gate-01": {
        "camera_name": "Synthetic North Gate Cam 01",
        "zone_id": "syn-zone-north-gate",
        "zone_name": "North Perimeter Entry",
        "facility_name": "Synthetic Test Campus Alpha",
        "locality": "Synthetic Sector 4",
        "latitude": 28.6001,
        "longitude": 77.2001,
        "is_synthetic": True,
    },
}


def _req(
    *,
    event_type: str = "perimeter_loitering",
    cam: str = "syn-cam-plaza-03",
    zone: str = "syn-zone-plaza",
    dur: float = 12.0,
    conf: float = 0.90,
    ctx: dict | None = None,
    osint: list[dict] | None = None,
) -> AIAnalyzeRequest:
    return AIAnalyzeRequest.model_validate({
        "incident_id": "syn-inc-p23a",
        "event_ids": ["syn-evt-p23a"],
        "event_id": "syn-evt-p23a",
        "camera_id": cam,
        "zone_id": zone,
        "event_type": event_type,
        "timestamp": "2026-12-31T02:00:00Z",
        "duration_sec": dur,
        "confidence": conf,
        "evidence_uri": "local://synthetic/p23a",
        "evidence_sha256": "c" * 64,
        "metadata": {},
        "osint_context": osint or [],
        "camera_context": ctx or {},
        "requested_output": [],
    })


def test_few_shot_has_no_literal_sector_or_gate_names() -> None:
    lower = FEW_SHOT_EXAMPLES.lower()
    assert "sector-1" not in lower
    assert "sector-2" not in lower
    assert "gate-01" not in lower
    assert "east-wing" not in lower


def test_location_hallucination_and_placeholder_rejected() -> None:
    req = _req(event_type="perimeter_loitering", dur=12.0)
    fb = build_features_from_ai_request(req, zone_risk_map={"syn-zone-plaza": ("public_open", 0.25)})
    sr = score_feature_bundle(fb)
    vloc = resolve_verified_location(req, camera_location_map=SYN_LOC)

    # Rejects fabricated "sector-1" when authoritative locality is Synthetic Sector 4
    out_sec = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at syn-cam-plaza-03 in sector-1 for 12 seconds with 90% detection confidence.",
            "explanation": "Brief dwell may reflect ordinary passage or waiting. Detection confidence is distinct from threat severity.",
            "recommended_review": "Routine monitoring: check recorded footage if additional context is needed.",
        },
        observations_available=True, allowed_duration_values=(12.0,), verified_location=vloc,
    )
    assert out_sec.used_narrative_fallback is True
    assert out_sec.fallback_reason == "LOCATION_HALLUCINATION"

    # Rejects unreplaced placeholder <camera_id>
    out_ph = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at <camera_id> in syn-zone-plaza for 12 seconds with 90% detection confidence.",
            "explanation": "Brief dwell may reflect ordinary passage. Detection confidence is distinct from threat severity.",
            "recommended_review": "Routine monitoring: check recorded footage if needed.",
        },
        observations_available=True, allowed_duration_values=(12.0,), verified_location=vloc,
    )
    assert out_ph.used_narrative_fallback is True
    assert out_ph.fallback_reason == "LOCATION_HALLUCINATION"


def test_unsupported_context_claim_and_token_glitches_rejected() -> None:
    req = _req(event_type="medical_emergency", dur=15.0)
    fb = build_features_from_ai_request(req, zone_risk_map={"syn-zone-plaza": ("public_open", 0.25)})
    sr = score_feature_bundle(fb)
    vloc = resolve_verified_location(req, camera_location_map=SYN_LOC)

    # Rejects "near medical facilities" when zone is Central Assembly Plaza
    out_med = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported medical emergency at syn-cam-plaza-03 in syn-zone-plaza for 15 seconds with 90% detection confidence (no automated detector implemented).",
            "explanation": "A reported event near medical facilities may require timely assistance. Detection confidence is distinct from threat severity.",
            "recommended_review": "Priority operator assessment: inspect live footage for syn-cam-plaza-03.",
        },
        observations_available=True, allowed_duration_values=(15.0,), verified_location=vloc,
    )
    assert out_med.used_narrative_fallback is True
    assert out_med.fallback_reason == "UNSUPPORTED_CONTEXT_CLAIM"

    # Rejects stray colon before % (":90%")
    out_colon = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported medical emergency at syn-cam-plaza-03 in syn-zone-plaza for 15 seconds with :90% detection confidence (no automated detector implemented).",
            "explanation": "Timely review may be warranted if genuine. Detection confidence is distinct from threat severity.",
            "recommended_review": "Priority operator assessment: inspect live footage for syn-cam-plaza-03.",
        },
        observations_available=True, allowed_duration_values=(15.0,), verified_location=vloc,
    )
    assert out_colon.used_narrative_fallback is True
    assert out_colon.fallback_reason == "TOKEN_GLITCH"

    # Rejects mid-word restart fragment ("occup: If genuine...")
    out_frag = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported medical emergency at syn-cam-plaza-03 in syn-zone-plaza for 15 seconds with 90% detection confidence (no automated detector implemented).",
            "explanation": "If genuine, risk to occup: If genuine, this may require assistance. Detection confidence is distinct from threat severity.",
            "recommended_review": "Priority operator assessment: inspect live footage for syn-cam-plaza-03.",
        },
        observations_available=True, allowed_duration_values=(15.0,), verified_location=vloc,
    )
    assert out_frag.used_narrative_fallback is True
    assert out_frag.fallback_reason == "TOKEN_GLITCH"


def test_review_mode_consistency_and_future_emergency_footer() -> None:
    # Future synthetic event footer MUST say "Priority operator assessment (mandatory)"
    req_f = _req(event_type="fire_smoke", dur=20.0)
    fb_f = build_features_from_ai_request(req_f, zone_risk_map={"syn-zone-plaza": ("public_open", 0.25)})
    sr_f = score_feature_bundle(fb_f)
    vloc_f = resolve_verified_location(req_f, camera_location_map=SYN_LOC)
    good_f = validate_and_assemble_response(
        req_f, sr_f, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "Reported fire or smoke at syn-cam-plaza-03 in syn-zone-plaza for 20 seconds with 90% detection confidence (no automated detector implemented).",
            "explanation": "If genuine, smoke or fire may escalate rapidly and affect visibility and egress. Detection confidence is distinct from threat severity.",
            "recommended_review": "Priority operator assessment: inspect live footage for syn-cam-plaza-03; if visually observed, initiate human-authorized fire-service coordination.",
        },
        observations_available=True, allowed_duration_values=(20.0,), verified_location=vloc_f,
    )
    assert good_f.used_narrative_fallback is False
    assert "Review mode: Priority operator assessment (mandatory)" in good_f.response.explanation

    # Rejects "Mandatory verification:" when human_review_required=False
    req_l = _req(event_type="perimeter_loitering", dur=8.0, ctx={"zone_id": "syn-zone-mismatch"})
    fb_l = build_features_from_ai_request(req_l, zone_risk_map={"syn-zone-plaza": ("public_open", 0.25)})
    sr_l = score_feature_bundle(fb_l)
    vloc_l = resolve_verified_location(req_l, camera_location_map=SYN_LOC)
    assert sr_l.human_review_required is False
    bad_l = validate_and_assemble_response(
        req_l, sr_l, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at syn-cam-plaza-03 in syn-zone-plaza for 8 seconds with 90% detection confidence.",
            "explanation": "Brief dwell may reflect ordinary passage. Detection confidence is distinct from threat severity.",
            "recommended_review": "Mandatory verification: inspect footage immediately.",
        },
        observations_available=True, allowed_duration_values=(8.0,), verified_location=vloc_l,
    )
    assert bad_l.used_narrative_fallback is True
    assert bad_l.fallback_reason == "REVIEW_MODE_CONTRADICTION"

    # When hr=False AND location_status=conflicting, footer MUST disclose location uncertainty
    good_l = validate_and_assemble_response(
        req_l, sr_l, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at syn-cam-plaza-03 in syn-zone-plaza for 8 seconds with 90% detection confidence.",
            "explanation": "Brief dwell may reflect ordinary passage. Detection confidence is distinct from threat severity.",
            "recommended_review": "Routine monitoring: check recorded footage if additional context is needed.",
        },
        observations_available=True, allowed_duration_values=(8.0,), verified_location=vloc_l,
    )
    assert good_l.used_narrative_fallback is False
    assert "Location uncertainty disclosure:" in good_l.response.explanation


def test_semantic_osint_conflict_detection() -> None:
    bundle = wrap_osint_context([
        {
            "source_id": "syn-a",
            "source_name": "feed_a",
            "retrieved_at": "2026-12-31T01:00:00Z",
            "reliability": "low",
            "summary": "Area reported completely clear at Synthetic North Gate.",
        },
        {
            "source_id": "syn-b",
            "source_name": "feed_b",
            "retrieved_at": "2026-12-31T01:01:00Z",
            "reliability": "low",
            "summary": "Unverified report claims heavy activity near Synthetic North Gate.",
        },
    ])
    assert bundle.has_conflicts is True
    assert bundle.potential_conflicts[0].source_id_a == "syn-a"
    assert bundle.potential_conflicts[0].source_id_b == "syn-b"
    assert bundle.items[0].is_untrusted_data is True

    # Unrelated notices must NOT false-positive
    benign = wrap_osint_context([
        {
            "source_id": "syn-c",
            "source_name": "weather",
            "retrieved_at": "2026-12-31T01:00:00Z",
            "reliability": "medium",
            "summary": "Light evening mist reported in Synthetic Sector 4.",
        },
        {
            "source_id": "syn-d",
            "source_name": "schedule",
            "retrieved_at": "2026-12-31T01:01:00Z",
            "reliability": "low",
            "summary": "Scheduled grounds walkthrough at Synthetic Campus Alpha.",
        },
    ])
    assert benign.has_conflicts is False


def test_mandatory_location_priority_and_surrounding_impact() -> None:
    loc_with_features = {
        "hd-cam-dock-11": {
            "camera_name": "Harbour Dock Cam 11",
            "zone_id": "hd-zone-berth-a",
            "zone_name": "Berth A Apron",
            "facility_name": "Synthetic Harbour Depot Beta",
            "street_address": "24 Fictional Pier Lane",
            "locality": "Synthetic Quay District",
            "nearby_landmark": "Synthetic Crane Tower 2",
            "latitude": 19.0102,
            "longitude": 72.8504,
            "surrounding_features": ["north pedestrian walkway", "emergency access lane"],
            "is_synthetic": True,
        }
    }
    # 1. With incident coords -> priority order starts with verified incident coordinates
    req_inc = AIAnalyzeRequest.model_validate({
        "incident_id": "syn-inc-loc-1",
        "event_ids": ["syn-evt-loc-1"],
        "event_id": "syn-evt-loc-1",
        "camera_id": "hd-cam-dock-11",
        "zone_id": "hd-zone-berth-a",
        "event_type": "fire_smoke",
        "timestamp": "2026-12-31T02:15:00Z",
        "duration_sec": 25.0,
        "confidence": 0.90,
        "evidence_uri": "local://synthetic/p23a-ext",
        "evidence_sha256": "d" * 64,
        "metadata": {
            "fov_position": "north apron curb",
            "incident_latitude": 19.01034,
            "incident_longitude": 72.85029,
            "incident_coords_verified": True,
        },
        "osint_context": [],
        "camera_context": {},
        "requested_output": [],
    })
    fb = build_features_from_ai_request(req_inc, zone_risk_map={"hd-zone-berth-a": ("perimeter_standard", 0.45)})
    sr = score_feature_bundle(fb)
    vloc = resolve_verified_location(req_inc, camera_location_map=loc_with_features)
    out = validate_and_assemble_response(
        req_inc, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "Reported fire or smoke at hd-cam-dock-11 in hd-zone-berth-a for 25 seconds with 90% detection confidence (no automated detector implemented).",
            "explanation": "If genuine, smoke or fire may escalate and affect visibility and egress. Detection confidence is distinct from threat severity.",
            "recommended_review": "Priority operator assessment: inspect live footage for hd-cam-dock-11; if visually observed, initiate human-authorized fire-service coordination.",
        },
        observations_available=True, allowed_duration_values=(25.0,), verified_location=vloc,
    )
    exp = out.response.explanation
    assert out.used_narrative_fallback is False
    # Exact priority ordering
    assert exp.index("verified incident coordinates:") < exp.index("camera: Harbour Dock Cam 11") < exp.index("zone: Berth A Apron") < exp.index("address: Synthetic Harbour Depot Beta") < exp.index("landmark: Synthetic Crane Tower 2") < exp.index("incident position in FOV: north apron curb")
    # All 4 surrounding-impact sections present with trusted site features
    assert "Surrounding impact: Observed affected area: Berth A Apron (hd-zone-berth-a), FOV position: north apron curb." in exp
    assert "Verified nearby: landmark: Synthetic Crane Tower 2; facility: Synthetic Harbour Depot Beta; site features: north pedestrian walkway, emergency access lane." in exp
    assert "Conditional impact: If genuine, fire or smoke may affect occupants, entrances/exits, emergency access, adjacent buildings." in exp
    assert "Detector status: no automated detector implemented (synthetic future category)." in exp
    assert "Impact unknowns:" in exp

    # 2. Without incident coords -> explicitly distinguishes verified camera GPS from unknown incident position
    req_cam_only = req_inc.model_copy(update={"metadata": {}})
    vloc_cam = resolve_verified_location(req_cam_only, camera_location_map=loc_with_features)
    out_cam = validate_and_assemble_response(
        req_cam_only, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        error_reason_code="AI_SERVICE_TIMEOUT", error_detail="simulated timeout",
        verified_location=vloc_cam, preserve_deterministic_score=True,
    )
    exp_cam = out_cam.response.explanation
    assert "Incident coordinates unavailable; verified camera coordinates identify the camera installation only, NOT the unknown incident position." in exp_cam
    assert "exact incident coordinates" in exp_cam
    assert "Surrounding impact:" in exp_cam


def test_fabricated_distance_and_truncated_camera_id_rejected() -> None:
    req = _req(event_type="fire_smoke", cam="hd-cam-comms-12", zone="hd-zone-comms-b", dur=17.4)
    fb = build_features_from_ai_request(req, zone_risk_map={"hd-zone-comms-b": ("restricted_high", 0.88)})
    sr = score_feature_bundle(fb)

    # Rejects fabricated distance "50 meters away"
    out_dist = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "Reported fire or smoke at hd-cam-comms-12 in hd-zone-comms-b for 17.4 seconds with 90% detection confidence (no automated detector implemented).",
            "explanation": "If genuine, smoke may affect occupants 50 meters away. Detection confidence is distinct from threat severity.",
            "recommended_review": "Priority operator assessment: inspect live footage for hd-cam-comms-12.",
        },
        observations_available=True, allowed_duration_values=(17.4,),
    )
    assert out_dist.used_narrative_fallback is True
    assert out_dist.fallback_reason == "FABRICATED_DISTANCE"

    # Rejects truncated hyphenated camera ID "hd-cam-comms-:" and "hd-cam-com:" in recommended_review
    for bad_cam in ("hd-cam-comms-:", "hd-cam-com:"):
        out_tid = validate_and_assemble_response(
            req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
            llm_narrative_raw={
                "summary": "Reported fire or smoke at hd-cam-comms-12 in hd-zone-comms-b for 17.4 seconds with 90% detection confidence (no automated detector implemented).",
                "explanation": "If genuine, smoke may affect visibility and egress. Detection confidence is distinct from threat severity.",
                "recommended_review": f"Priority operator assessment: inspect live footage for {bad_cam} if visually observed.",
            },
            observations_available=True, allowed_duration_values=(17.4,),
        )
        assert out_tid.used_narrative_fallback is True
        assert out_tid.fallback_reason == "TOKEN_GLITCH"


def test_source_reference_rendered_deterministically_in_recommended_review() -> None:
    req = _req(event_type="fire_smoke", cam="hd-cam-comms-12", zone="hd-zone-comms-b", dur=17.4)
    loc_map = {
        "hd-cam-comms-12": {
            "camera_name": "Harbour Comms Cam 12",
            "zone_id": "hd-zone-comms-b",
            "zone_name": "Comms Relay Enclosure",
            "facility_name": "Synthetic Harbour Depot Beta",
            "latitude": 19.011,
            "longitude": 72.851,
            "is_synthetic": True,
        }
    }
    fb = build_features_from_ai_request(req, zone_risk_map={"hd-zone-comms-b": ("restricted_high", 0.88)})
    sr = score_feature_bundle(fb)
    vloc = resolve_verified_location(req, camera_location_map=loc_map)
    good = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "Reported fire or smoke at hd-cam-comms-12 in hd-zone-comms-b for 17.4 seconds with 90% detection confidence (no automated detector implemented).",
            "explanation": "If genuine, fire or smoke may escalate rapidly and affect visibility and egress. Detection confidence is distinct from threat severity.",
            "recommended_review": "Priority operator assessment: Command Center should inspect live footage for the source camera at the reported location; if visually observed, initiate human-authorized fire-service coordination.",
        },
        observations_available=True, allowed_duration_values=(17.4,), verified_location=vloc,
    )
    assert good.used_narrative_fallback is False
    assert "Source reference: camera Harbour Comms Cam 12 (hd-cam-comms-12), zone Comms Relay Enclosure (hd-zone-comms-b), camera coordinates 19.011, 72.851 (installed camera only; incident coordinates unavailable)." in good.response.recommended_review
    assert "hd-cam-comms-12" in good.response.recommended_review


def test_non_dwell_mislabel_and_wrong_event_recommendation_rejected() -> None:
    # 1. infrastructure_hazard called "short dwell" -> NON_DWELL_MISLABEL
    req_ih = _req(event_type="infrastructure_hazard", cam="hd-cam-comms-12", zone="hd-zone-comms-b", dur=14.9)
    fb_ih = build_features_from_ai_request(req_ih, zone_risk_map={"hd-zone-comms-b": ("restricted_high", 0.88)})
    sr_ih = score_feature_bundle(fb_ih)
    bad_ih = validate_and_assemble_response(
        req_ih, sr_ih, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "Reported infrastructure hazard at hd-cam-comms-12 in hd-zone-comms-b for 14.9 seconds with 90% detection confidence.",
            "explanation": "A short dwell near the vault may indicate maintenance or an unverified hazard.",
            "recommended_review": "Priority operator assessment: inspect live footage for the source camera; if visually observed, request human-authorized maintenance assessment.",
        },
        observations_available=True, allowed_duration_values=(14.9,),
    )
    assert bad_ih.used_narrative_fallback is True
    assert bad_ih.fallback_reason == "NON_DWELL_MISLABEL"

    # 2. crowd_density (hr=False, with track_count & calibrated area) recommended "dwell rules" -> WRONG_EVENT_RECOMMENDATION
    req_cd = AIAnalyzeRequest.model_validate({
        "incident_id": "syn-inc-cd-dw",
        "event_ids": ["syn-evt-cd-dw"],
        "event_id": "syn-evt-cd-dw",
        "camera_id": "syn-cam-plaza-03",
        "zone_id": "syn-zone-plaza",
        "event_type": "crowd_density",
        "timestamp": "2026-12-31T02:00:00Z",
        "duration_sec": 20.0,
        "confidence": 0.90,
        "evidence_uri": "local://synthetic/p23a-cd",
        "evidence_sha256": "e" * 64,
        "metadata": {"track_count": 12},
        "osint_context": [],
        "camera_context": {},
        "requested_output": [],
    })
    fb_cd = build_features_from_ai_request(req_cd, zone_risk_map={"syn-zone-plaza": ("public_open", 0.25)}, zone_area_sqm_map={"syn-zone-plaza": 120.0})
    sr_cd = score_feature_bundle(fb_cd)
    bad_cd = validate_and_assemble_response(
        req_cd, sr_cd, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported crowd density at syn-cam-plaza-03 in syn-zone-plaza for 20 seconds with 90% detection confidence.",
            "explanation": "Moderate gathering may reflect ordinary movement patterns.",
            "recommended_review": "Routine monitoring: optionally check recorded footage for the source camera against approved zone dwell rules if additional context is needed.",
        },
        observations_available=True, allowed_duration_values=(20.0,),
    )
    assert bad_cd.used_narrative_fallback is True
    assert bad_cd.fallback_reason == "WRONG_EVENT_RECOMMENDATION"

    # 3. Surrounding-impact feature filtering: loitering keeps pedestrian/entry, drops emergency vehicle lane
    from ai_service.validator import _relevant_surrounding_features
    kept = _relevant_surrounding_features(
        "perimeter_loitering",
        ["west pedestrian footpath", "annex service gate", "emergency vehicle lane"],
    )
    assert kept == ["west pedestrian footpath", "annex service gate"]


def test_summary_opaque_id_decoupling_and_colon_in_id_guard() -> None:
    req = _req(event_type="perimeter_loitering", cam="cam-plaza-02", zone="zone-plaza-open", dur=6.2)
    loc_map = {
        "cam-plaza-02": {
            "camera_name": "Central Plaza Cam 02",
            "zone_id": "zone-plaza-open",
            "zone_name": "Central Courtyard",
            "facility_name": "Synthetic Campus Delta",
            "is_synthetic": True,
        }
    }
    fb = build_features_from_ai_request(req, zone_risk_map={"zone-plaza-open": ("public_open", 0.25)})
    sr = score_feature_bundle(fb)
    vloc = resolve_verified_location(req, camera_location_map=loc_map)

    # Rejects stray colon inside hyphenated identifier ("cam-plaza-0:2" / "cam-plaza-0:02")
    for bad_id in ("cam-plaza-0:2", "cam-plaza-0:02"):
        out_bad = validate_and_assemble_response(
            req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
            llm_narrative_raw={
                "summary": f"CV module reported perimeter loitering at {bad_id} for 6.2 seconds with 90% detection confidence.",
                "explanation": "A brief stay may reflect ordinary passage or pausing.",
                "recommended_review": "Routine monitoring: optionally check recorded footage for the source camera.",
            },
            observations_available=True, allowed_duration_values=(6.2,), verified_location=vloc,
        )
        assert out_bad.used_narrative_fallback is True
        assert out_bad.fallback_reason == "TOKEN_GLITCH"

    # Natural summary with no opaque IDs receives deterministic authoritative Location: suffix
    out_good = validate_and_assemble_response(
        req, sr, wrap_osint_context([]), model_name="qwen3:4b", system_prompt_version="v1.4",
        llm_narrative_raw={
            "summary": "CV module reported perimeter loitering at the source camera for 6.2 seconds with 90% detection confidence.",
            "explanation": "A brief stay may reflect ordinary passage or pausing.",
            "recommended_review": "Routine monitoring: optionally check recorded footage for the source camera.",
        },
        observations_available=True, allowed_duration_values=(6.2,), verified_location=vloc,
    )
    assert out_good.used_narrative_fallback is False
    assert "Location: Central Plaza Cam 02 (cam-plaza-02), Central Courtyard (zone-plaza-open)." in out_good.response.summary
    assert "Source reference: camera Central Plaza Cam 02 (cam-plaza-02), zone Central Courtyard (zone-plaza-open)." in out_good.response.recommended_review




