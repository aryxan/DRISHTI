"""Operational intelligence analysis & experimental emergency templates for DRISHTI PDFs.

Provides deterministic, strictly grounded national-security decision-support structure
WITHOUT altering Phase 24F scoring, LLM prompts, API contracts, or mandatory review rules.

Hard guarantees:
- NEVER infers malicious intent, terrorism, criminal affiliation, or national-security
  significance from ordinary movement or isolated CV detections.
- Evaluates critical-infrastructure relevance ONLY from approved facility classifications
  in trusted site configuration (never guesses or fabricates sensitive installations).
- Separates 4 epistemic tiers: confirmed facts, CV-reported observations, analytical
  assessments, and conditional consequences.
- Marks all 6 future emergency-reporting templates explicitly EXPERIMENTAL until verified
  CV detectors and validated scoring policies exist.
- Never fabricates casualties, damage, surrounding activities, coordinates, or timestamps.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from ai_service.schemas import AIAnalyzeResponse
from ai_service.threat_engine import ThreatScoreResult

OperationalTier = Literal[
    "Routine monitoring",
    "Localized incident verification",
    "Potentially significant incident",
]

APPROVED_FACILITY_CLASSIFICATIONS: dict[str, str] = {
    "critical_infrastructure": "Approved critical infrastructure facility",
    "essential_services": "Approved essential-services facility",
    "restricted_facility": "Approved restricted-access facility",
    "public_access": "Approved public-access facility",
    "commercial": "Approved commercial facility",
}

# Six experimental future emergency-reporting templates (NOT active production detectors/scoring).
EXPERIMENTAL_EMERGENCY_TEMPLATES: dict[str, dict[str, Any]] = {
    "fire_smoke": {
        "label": "Fire / Smoke",
        "experimental": True,
        "detector_status": "Experimental fixture — no verified automated CV detector or validated scoring active.",
        "operational_significance": (
            "Reported fire or smoke indicators represent a potential life-safety and service-continuity hazard "
            "if visually confirmed. Smoke/thermal cues cannot distinguish false alarms (steam, dust, glare) from active combustion."
        ),
        "domain_impacts": {
            "public_safety": "Potential life-safety risk if active fire or smoke is visually confirmed; no casualties reported.",
            "essential_service_continuity": "Conditional disruption to facility utilities/operations if smoke or heat reaches equipment.",
            "facility_operations": "Potential localized evacuation or shutdown pending human-authorized fire-safety review.",
            "pedestrian_and_traffic_movement": "Potential route diversion around affected bays or exits if verified.",
            "emergency_access_and_egress": "Verify clear fire-lane access and unobstructed emergency exits.",
            "nearby_infrastructure": "Assess adjacent registered structures only if verified spread is reported; none fabricated.",
        },
        "recommended_procedure": (
            "Human-authorized coordination: verify live camera footage immediately; if visually confirmed, coordinate "
            "with facility fire-safety officers and fire-and-rescue services under approved emergency SOP."
        ),
        "gaps": (
            "Live visual confirmation of flame/smoke vs steam/dust",
            "On-site fire alarm panel or thermal sensor corroboration",
            "Occupancy and egress clearance inside the affected zone",
        ),
    },
    "medical_emergency": {
        "label": "Medical Emergency",
        "experimental": True,
        "detector_status": "Experimental fixture — no verified automated CV detector or validated scoring active.",
        "operational_significance": (
            "A reported medical-distress signal warrants prompt visual verification to distinguish an individual "
            "requiring assistance from resting, bending, or occlusion. No medical diagnosis can be inferred from video metadata."
        ),
        "domain_impacts": {
            "public_safety": "Potential individual health/safety need if visually confirmed; no injury severity inferred.",
            "essential_service_continuity": "Unavailable (typically localized unless blocking critical control stations).",
            "facility_operations": "Possible localized area clearing to support responder access.",
            "pedestrian_and_traffic_movement": "Maintain clear walking path for medical responders if verified.",
            "emergency_access_and_egress": "Verify unobstructed stretcher/ambulance access to the nearest entrance.",
            "nearby_infrastructure": "Unavailable (not reported).",
        },
        "recommended_procedure": (
            "Human-authorized coordination: inspect live camera footage; if assistance appears needed, alert designated "
            "first-aid/medical responders per approved facility protocol (do not infer diagnosis or identity)."
        ),
        "gaps": (
            "Live visual check of posture/responsiveness without assuming medical cause",
            "Exact room/corridor location for responder routing",
            "Confirmation of whether on-site personnel are already assisting",
        ),
    },
    "vehicle_accident": {
        "label": "Vehicle Accident",
        "experimental": True,
        "detector_status": "Experimental fixture — no verified automated CV detector or validated scoring active.",
        "operational_significance": (
            "A reported vehicle collision or abrupt stoppage may affect roadway safety, pedestrian crossings, "
            "or facility entry gates if visually confirmed. Damage and injuries cannot be inferred from event label alone."
        ),
        "domain_impacts": {
            "public_safety": "Potential occupant/pedestrian safety risk if collision is verified; no casualties reported.",
            "essential_service_continuity": "Conditional delivery or access delay if affecting primary service gates.",
            "facility_operations": "Potential gate/lane closure pending security and traffic verification.",
            "pedestrian_and_traffic_movement": "Potential queuing or lane blockage around the reported zone.",
            "emergency_access_and_egress": "Verify primary emergency vehicle lanes remain passable.",
            "nearby_infrastructure": "Check only approved nearby gates, barriers, or utilities if visually implicated.",
        },
        "recommended_procedure": (
            "Human-authorized coordination: review source and adjacent traffic-camera feeds; if collision is confirmed, "
            "follow approved traffic-control, security, and emergency-medical coordination procedures."
        ),
        "gaps": (
            "Visual confirmation of collision vs stationary/parked vehicle",
            "Status of pedestrian walkways and gate barriers",
            "Whether emergency lane clearance is affected",
        ),
    },
    "physical_altercation": {
        "label": "Physical Altercation",
        "experimental": True,
        "detector_status": "Experimental fixture — no verified automated CV detector or validated scoring active.",
        "operational_significance": (
            "A reported physical altercation requires visual verification to separate playful/crowded motion from "
            "actual conflict. Do not infer weapons, criminal intent, or individual roles from automated labels."
        ),
        "domain_impacts": {
            "public_safety": "Potential localized safety concern if conflict is visually verified; no injuries reported.",
            "essential_service_continuity": "Unavailable (localized unless occurring near critical control access points).",
            "facility_operations": "Potential security attendance under approved de-escalation policy.",
            "pedestrian_and_traffic_movement": "Bystanders may divert around the area if incident persists.",
            "emergency_access_and_egress": "Check whether exits or corridors remain unobstructed.",
            "nearby_infrastructure": "Unavailable (not reported).",
        },
        "recommended_procedure": (
            "Human-authorized coordination: inspect live video feed to verify active conflict; if confirmed, coordinate "
            "trained facility security assessment (and medical assistance if required) per approved protocol."
        ),
        "gaps": (
            "Visual confirmation of active altercation vs benign close interaction",
            "Duration/persistence and whether individuals have dispersed",
            "Exact zone position to guide safe human-authorized attendance",
        ),
    },
    "crowd_congestion": {
        "label": "Crowd Congestion",
        "experimental": True,
        "detector_status": "Experimental fixture — no verified automated CV detector or validated scoring active.",
        "operational_significance": (
            "Reported crowd congestion matters operationally when pedestrian flow stalls near bottlenecks or exits. "
            "Crowd size alone does not establish dangerousness without calibrated area and flow observations."
        ),
        "domain_impacts": {
            "public_safety": "Conditional crush/trampling concern only if severe obstruction and density persist.",
            "essential_service_continuity": "Potential shift-change or access-checkpoint delay if sustained.",
            "facility_operations": "Possible manual flow management if exits or corridors slow.",
            "pedestrian_and_traffic_movement": "Potential localized pedestrian queuing and slower egress.",
            "emergency_access_and_egress": "Prioritize visual check of doorway, stairwell, and emergency-lane clearance.",
            "nearby_infrastructure": "Verify registered adjacent lobbies or transit gates only if configured.",
        },
        "recommended_procedure": (
            "Human-authorized coordination: inspect live footage for flow movement and egress clearance; if congestion "
            "is confirmed, follow approved crowd-safety and egress-management procedures."
        ),
        "gaps": (
            "Calibrated floor area and verified movement speed/direction",
            "Confirmation of whether egress doors are open and unobstructed",
            "Adjacent-camera feed showing whether queuing is dispersing or growing",
        ),
    },
    "infrastructure_hazard": {
        "label": "Infrastructure Hazard",
        "experimental": True,
        "detector_status": "Experimental fixture — no verified automated CV detector or validated scoring active.",
        "operational_significance": (
            "A reported infrastructure hazard (e.g., obstruction, debris, water, barrier failure) warrants inspection "
            "to distinguish benign maintenance activity from an unscheduled physical hazard. No structural cause is inferred."
        ),
        "domain_impacts": {
            "public_safety": "Potential slip/trip/obstruction risk if an unscheduled hazard is verified.",
            "essential_service_continuity": "Conditional disruption only if approved critical utilities are collocated.",
            "facility_operations": "Possible temporary area cordoning by authorized maintenance personnel.",
            "pedestrian_and_traffic_movement": "Potential lane or walkway detour around the reported spot.",
            "emergency_access_and_egress": "Confirm debris/obstruction does not block emergency routes.",
            "nearby_infrastructure": "Assess only approved registered utilities or structures; none fabricated.",
        },
        "recommended_procedure": (
            "Human-authorized coordination: visually inspect the reported area and cross-check scheduled maintenance logs; "
            "if unscheduled, notify authorized facilities/engineering staff per SOP."
        ),
        "gaps": (
            "Confirmation against scheduled maintenance or work orders",
            "Visual check of exact affected surface/equipment",
            "Whether power/water/access utilities are actually affected",
        ),
    },
}


@dataclass(frozen=True)
class OperationalIntelligenceAssessment:
    """Grounded, deterministic operational intelligence annex structure."""

    operational_tier: OperationalTier
    is_experimental: bool
    experimental_banner: str | None
    executive_significance: str
    critical_infra_relevance: str
    facility_classification_verified: bool
    domain_impacts: dict[str, str]
    confirmed_facts: tuple[str, ...]
    cv_reported_observations: tuple[str, ...]
    analytical_assessments: tuple[str, ...]
    conditional_consequences: tuple[str, ...]
    progression_status: str
    corroboration_summary: str
    intelligence_gaps: tuple[str, ...]
    authorized_procedure_note: str
    include_intelligence_annex: bool


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts or not ts.strip():
        return None
    try:
        dt = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _assess_progression(
    *,
    duration_sec: float | None,
    event_timestamp_iso: str | None,
    last_observed_timestamp_iso: str | None,
    event_count: int,
    obs_available: bool,
) -> str:
    if not obs_available:
        return "Unavailable — no validated temporal observations supplied; persistence and resolution cannot be assessed."
    t1 = _parse_iso(event_timestamp_iso)
    t2 = _parse_iso(last_observed_timestamp_iso)
    bits: list[str] = []
    if duration_sec is not None:
        if duration_sec < 30.0:
            bits.append(f"Brief single reported window ({duration_sec:g} s)")
        elif duration_sec < 120.0:
            bits.append(f"Moderate reported window ({duration_sec:g} s)")
        else:
            bits.append(f"Extended reported window ({duration_sec:g} s)")
    if t1 and t2 and t2 > t1:
        span = (t2 - t1).total_seconds()
        bits.append(f"observed across {span:g} s ({event_count} unique event(s))")
        bits.append("ongoing persistence/resolution remains unconfirmed without a later clear observation")
    else:
        bits.append("single-timestamp snapshot (update/end timestamp not provided)")
        bits.append("progression and resolution cannot be confirmed from available records")
    return "; ".join(bits) + "."


def _determine_tier(
    *,
    response: AIAnalyzeResponse,
    score_result: ThreatScoreResult,
    is_experimental: bool,
    facility_class_key: str | None,
    obs_available: bool,
) -> OperationalTier:
    """Map strictly from validated policy outputs & approved site config (no invented tiers!)."""
    if not response.human_review_required:
        return "Routine monitoring"
    trigs = set(score_result.human_review_triggers)
    if (
        is_experimental
        or response.threat_score >= 70.0
        or ("reported_congestion_or_obstruction" in trigs and "elevated_crowd_density_proxy" in trigs)
        or (facility_class_key == "critical_infrastructure" and response.threat_score >= 50.0)
        or (not obs_available)
    ):
        return "Potentially significant incident"
    return "Localized incident verification"


def build_operational_intelligence(
    response: AIAnalyzeResponse,
    score_result: ThreatScoreResult,
    *,
    verified_location: dict[str, Any] | None = None,
    event_type_raw: str | None = None,
    duration_sec: float | None = None,
    event_timestamp_iso: str | None = None,
    last_observed_timestamp_iso: str | None = None,
    obs_available: bool = True,
    is_fallback: bool = False,
    evidence_sha256: str | None = None,
) -> OperationalIntelligenceAssessment:
    """Construct a complete, strictly grounded operational intelligence assessment."""
    loc = verified_location or {}
    ev_key = (event_type_raw or "").strip().lower()
    exp_tpl = EXPERIMENTAL_EMERGENCY_TEMPLATES.get(ev_key)
    is_experimental = exp_tpl is not None

    raw_fc = str(loc.get("facility_classification") or "").strip().lower()
    fc_verified = raw_fc in APPROVED_FACILITY_CLASSIFICATIONS
    fc_key = raw_fc if fc_verified else None

    tier = _determine_tier(
        response=response,
        score_result=score_result,
        is_experimental=is_experimental,
        facility_class_key=fc_key,
        obs_available=obs_available,
    )

    trigs = set(score_result.human_review_triggers)
    mc_c = next((c for c in score_result.contributions if c.feature == "multi_camera_confirmation"), None)
    has_corrob = bool(mc_c is not None and mc_c.available and mc_c.raw_value)
    cd_c = next((c for c in score_result.contributions if c.feature == "crowd_density"), None)
    has_density = bool(cd_c is not None and cd_c.available)
    zr_c = next((c for c in score_result.contributions if c.feature == "zone_risk"), None)
    has_zone_risk = bool(zr_c is not None and zr_c.available)
    loc_conflict = loc.get("location_status") == "conflicting"
    has_obstruction = "reported_congestion_or_obstruction" in trigs

    # Critical-infrastructure relevance (ONLY from approved facility classification!)
    if fc_verified and fc_key is not None:
        fc_label = APPROVED_FACILITY_CLASSIFICATIONS[fc_key]
        fac_name = loc.get("facility_name") or "approved site"
        if fc_key == "critical_infrastructure":
            crit_rel = (
                f"{fc_label} ({fac_name}). Any verified disruption or unauthorized access warrants timely "
                "attention under approved continuity protocols. Isolated CV detections alone do not establish malicious intent or national-security significance."
            )
        elif fc_key == "essential_services":
            crit_rel = (
                f"{fc_label} ({fac_name}). Evaluate whether reported activity could affect service continuity if verified."
            )
        else:
            crit_rel = f"{fc_label} ({fac_name}). Not classified as critical infrastructure in approved site data."
    else:
        crit_rel = (
            "Unclassified / not configured in approved site registry. Critical-infrastructure relevance cannot be "
            "evaluated without approved facility classification (no sensitive installations inferred)."
        )

    # Executive operational significance (strictly neutral, no intent inference!)
    if exp_tpl is not None:
        exec_sig = exp_tpl["operational_significance"]
        exp_banner = (
            f"EXPERIMENTAL EMERGENCY TEMPLATE ({exp_tpl['label'].upper()}) — "
            "UNVALIDATED CV DETECTOR & SCORING; NOT FOR PRODUCTION ESCALATION"
        )
    elif not obs_available:
        exec_sig = (
            "Validated CV observations were unavailable, so operational significance cannot be assessed. "
            "Missing observations never imply routine or safe conditions."
        )
        exp_banner = None
    elif tier == "Routine monitoring":
        exec_sig = (
            "Isolated brief CV observation with no mandatory review triggers active. "
            "Ordinary movement or waiting cannot be distinguished from anomaly without further recurrence; "
            "no national-security significance is inferred."
        )
        exp_banner = None
    elif tier == "Potentially significant incident":
        exec_sig = (
            "Elevated operational attention is warranted due to validated policy triggers "
            f"(review-priority index {response.threat_score:g}/100"
            + ("; reported obstruction" if has_obstruction else "")
            + ("; approved critical-infrastructure classification" if fc_key == "critical_infrastructure" else "")
            + "). Verification is required before characterizing actual impact; this assessment does not infer hostile intent."
        )
        exp_banner = None
    else:
        exec_sig = (
            "Localized verification is warranted under approved rules to clarify reported activity, "
            "sensor confidence, location accuracy, or missing zone context. "
            "An isolated CV detection does not establish unauthorized intent, criminal affiliation, or broader threat."
        )
        exp_banner = None

    # 6-Domain Operational Impact Assessment (honest, never fabricated!)
    if exp_tpl is not None:
        domain_impacts = dict(exp_tpl["domain_impacts"])
    elif not obs_available:
        domain_impacts = {
            "public_safety": "Unavailable (missing CV observations; not assumed safe).",
            "essential_service_continuity": "Unavailable (missing CV and facility classification data).",
            "facility_operations": "Unavailable (missing CV observations).",
            "pedestrian_and_traffic_movement": "Unavailable (missing CV observations).",
            "emergency_access_and_egress": "Unavailable (missing CV observations).",
            "nearby_infrastructure": "Unavailable (no verified site configuration).",
        }
    else:
        domain_impacts = {
            "public_safety": (
                "Conditional concern if reported obstruction/high density persists — verify visually; no injuries reported."
                if has_obstruction or "elevated_crowd_density_proxy" in trigs
                else "No direct life-safety impact reported in CV metadata; unavailable observations are not assumed safe."
            ),
            "essential_service_continuity": (
                f"Assess continuity at {loc.get('facility_name') or 'this site'} only if activity is verified."
                if fc_key in {"critical_infrastructure", "essential_services"}
                else "Unavailable (no approved critical-service classification configured)."
            ),
            "facility_operations": (
                "Potential localized access-control check pending visual verification against approved schedules."
                if ev_key in {"zone_intrusion", "zone_breach", "intrusion", "restricted_area_presence", "restricted_area_presenc"}
                else (
                    "Potential localized walkway/reception check pending ownership inspection."
                    if ev_key == "abandoned_object"
                    else "Routine facility monitoring; no operational disruption reported."
                )
            ),
            "pedestrian_and_traffic_movement": (
                "Explicit obstruction or elevated calibrated density reported; verify live pedestrian flow."
                if has_obstruction or (ev_key == "crowd_density" and has_density)
                else "No traffic or pedestrian disruption reported; unmonitored adjacent movement unavailable."
            ),
            "emergency_access_and_egress": (
                "Reported egress obstruction requires direct visual check of exit clearance."
                if has_obstruction
                else "No egress blockage reported in metadata; direct camera check applies only if incident persists."
            ),
            "nearby_infrastructure": (
                "Approved nearby context: "
                + ", ".join(str(x) for x in (loc.get("facility_name"), loc.get("nearby_landmark")) if x)
                + "; off-camera impact unavailable."
                if (loc.get("facility_name") or loc.get("nearby_landmark"))
                else "Unavailable (no nearby infrastructure registered; not fabricated)."
            ),
        }

    # 4-Tier Epistemic Separation
    confirmed: list[str] = []
    if loc.get("camera_id"):
        confirmed.append(f"Registered/supplied camera identifier: {loc['camera_id']}.")
    if fc_verified and fc_key is not None:
        confirmed.append(f"Approved facility classification: {APPROVED_FACILITY_CLASSIFICATIONS[fc_key]}.")
    if has_zone_risk and zr_c is not None:
        confirmed.append(f"Approved zone risk tier configured: {zr_c.raw_value}.")
    if evidence_sha256:
        confirmed.append(f"Evidence digest supplied (sha256:{evidence_sha256[:12]}…).")
    if not confirmed:
        confirmed.append("No operator-approved site registry facts were supplied beyond request metadata.")

    cv_obs: list[str] = []
    if obs_available:
        cv_obs.append(
            f"Event reported as '{ev_key or 'unspecified'}'"
            + (f" for {duration_sec:g} s" if duration_sec is not None else "")
            + (
                f" at {score_result.cv_detection_confidence * 100:.0f}% uncalibrated detector confidence."
                if score_result.cv_detection_confidence is not None
                else "."
            )
        )
        if has_density and cd_c is not None:
            cv_obs.append(f"Measured crowd density: {cd_c.raw_value} tracks/sqm (calibrated area supplied).")
        if has_obstruction:
            cv_obs.append("Explicit egress obstruction/congestion flag reported in CV metadata.")
    else:
        cv_obs.append("No validated CV event observations were supplied.")

    analytical: list[str] = [
        f"Operational classification: {tier} (policy {score_result.policy_version}, priority index {response.threat_score:g}/100, uncalibrated).",
    ]
    if is_fallback:
        analytical.append("LLM narrative did not pass validation; deterministic structured assessment substituted.")
    if tier == "Routine monitoring":
        analytical.append("No mandatory review trigger fired; ordinary activity cannot be ruled out or confirmed.")
    else:
        analytical.append("Human review required strictly by deterministic policy triggers — not by inferred intent.")

    conditional: list[str] = []
    if has_obstruction or "elevated_crowd_density_proxy" in trigs:
        conditional.append("If obstruction or elevated density persists, pedestrian circulation and emergency egress may be affected.")
    elif ev_key in {"zone_intrusion", "zone_breach", "intrusion", "restricted_area_presence", "restricted_area_presenc"}:
        conditional.append("If visually unscheduled/unauthorized, boundary presence may affect zone access control.")
    elif ev_key == "abandoned_object":
        conditional.append("If confirmed unattended in a travel path, the object may impede movement pending designated inspection.")
    elif is_experimental and exp_tpl is not None:
        conditional.append("If visually confirmed, follow authorized emergency SOP; do not act solely on unvalidated labels.")
    else:
        conditional.append("If activity recurs or persists, reassessment against approved zone rules may be warranted.")

    # Corroboration & conflict summary
    if loc_conflict:
        corrob = (
            "Conflicting location metadata detected ("
            + "; ".join(loc.get("location_conflicts", []))
            + "). Independent corroboration: "
            + ("multi-camera verified." if has_corrob else "none (single-camera / unavailable).")
        )
    elif has_corrob:
        corrob = "Independently corroborated via verified multi-camera confirmation (temporal/FOV alignment reported)."
    else:
        corrob = "Single-camera report only — independent multi-camera corroboration unavailable."

    # Top intelligence gaps
    gaps: list[str] = []
    if exp_tpl is not None:
        gaps.extend(exp_tpl["gaps"])
    if not obs_available:
        gaps.append("Complete validated CV event payload (event type, duration, confidence, camera, zone)")
    if loc_conflict:
        gaps.append("Resolution of conflicting camera/zone/coordinate metadata")
    if not ("incident_latitude" in loc and "incident_longitude" in loc):
        gaps.append("Exact incident coordinates within camera field of view")
    if not has_zone_risk and obs_available:
        gaps.append("Approved zone risk tier and facility classification from site registry")
    if "low_cv_detection_confidence" in trigs:
        gaps.append("Visual confirmation of low-confidence detection (<60%) against source clip")
    if ev_key == "crowd_density" and not has_density:
        gaps.append("Calibrated zone floor area (sqm) to interpret raw track count")
    if not has_corrob and obs_available:
        gaps.append("Adjacent-camera footage or independent corroboration")
    if not last_observed_timestamp_iso and obs_available:
        gaps.append("Subsequent update/end timestamp to confirm persistence or resolution")
    # Deduplicate preserving order
    dedup_gaps = tuple(dict.fromkeys(gaps))[:6]

    if exp_tpl is not None:
        proc_note = exp_tpl["recommended_procedure"]
    else:
        proc_note = (
            "Follow approved facility SOPs and access-control procedures. AI provides decision support only — "
            "no autonomous dispatch, quarantine, alarm activation, or identity enforcement is performed."
        )

    # Dynamic expansion: add dedicated Operational Intelligence Annex page ONLY when complexity warrants it!
    include_annex = bool(
        is_experimental
        or tier == "Potentially significant incident"
        or fc_key in {"critical_infrastructure", "essential_services"}
        or loc_conflict
        or has_obstruction
    )

    return OperationalIntelligenceAssessment(
        operational_tier=tier,
        is_experimental=is_experimental,
        experimental_banner=exp_banner,
        executive_significance=exec_sig,
        critical_infra_relevance=crit_rel,
        facility_classification_verified=fc_verified,
        domain_impacts=domain_impacts,
        confirmed_facts=tuple(confirmed),
        cv_reported_observations=tuple(cv_obs),
        analytical_assessments=tuple(analytical),
        conditional_consequences=tuple(conditional),
        progression_status=_assess_progression(
            duration_sec=duration_sec,
            event_timestamp_iso=event_timestamp_iso,
            last_observed_timestamp_iso=last_observed_timestamp_iso,
            event_count=score_result.deduplicated_event_count,
            obs_available=obs_available,
        ),
        corroboration_summary=corrob,
        intelligence_gaps=dedup_gaps,
        authorized_procedure_note=proc_note,
        include_intelligence_annex=include_annex,
    )
