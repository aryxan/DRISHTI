"""Phase 24E — Offline candidate scoring policies (NONE activated in production!).

STRICT SAFETY RULES:
- Does NOT modify `ai_service/threat_engine.py` or `DEFAULT_PROVISIONAL_POLICY`.
- Preserves the 30 / 25 / 20 / 15 / 5 / 5 weight budget across every candidate.
- NEVER renormalizes missing features to inflate scores.
- Preserves every existing mandatory human-review safety gate.
- All category factors and duration curves are explicitly PROVISIONAL and
  UNCALIBRATED pending independent blinded human annotations (Phase 24C).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ai_service.feature_builder import IncidentFeatureBundle, OperationalBehavioralFeatures
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, ScoringPolicy, score_feature_bundle


@dataclass(frozen=True)
class CandidatePolicySpec:
    name: str
    version: str
    description: str
    event_factors: dict[str, float]
    duration_mode: str  # "uniform_120" | "event_specific_v1"
    dwell_gate_min_zone_risk: float | None = None
    gate_abandoned_missing_zone: bool = False
    gate_location_conflict: bool = False
    gate_sparse_extended_coverage_lt: float | None = None
    remove_missing_zone_conf_penalty: bool = False


def get_candidate_specs() -> dict[str, CandidatePolicySpec]:
    base_factors = dict(DEFAULT_PROVISIONAL_POLICY.event_type_factors)
    cat_v1 = dict(base_factors)
    cat_v1.update({
        "abandoned_object": 0.70,
        "restricted_area_presence": 0.70,
        "restricted_area_presenc": 0.70,
        "perimeter_loitering": 0.55,
    })
    c70 = dict(base_factors)
    c70.update({
        "abandoned_object": 0.70,
        "restricted_area_presence": 0.70,
        "restricted_area_presenc": 0.70,
    })
    return {
        "baseline_v0_2": CandidatePolicySpec(
            name="baseline_v0_2",
            version="provisional-v0.2",
            description="Unchanged production baseline (30/25/20/15/5/5, uniform 120s duration, 0.90 missing-zone conf penalty).",
            event_factors=base_factors,
            duration_mode="uniform_120",
        ),
        "cand_combined_70": CandidatePolicySpec(
            name="cand_combined_70",
            version="phase21b-combined-70",
            description="Phase 21B candidate: abandoned/restricted=0.70 + prolonged-dwell gate (zone_risk>=0.60, dur>=60s).",
            event_factors=c70,
            duration_mode="uniform_120",
            dwell_gate_min_zone_risk=0.60,
        ),
        "cand_category_factors_v1": CandidatePolicySpec(
            name="cand_category_factors_v1",
            version="phase24e-cat-balanced-v1",
            description="Rebalanced contextual ordering without blanket inflation: intr=1.00, abnd/rest=0.70, loit=0.55, crowd=0.40.",
            event_factors=cat_v1,
            duration_mode="uniform_120",
        ),
        "cand_event_duration_v1": CandidatePolicySpec(
            name="cand_event_duration_v1",
            version="phase24e-event-duration-v1",
            description="Baseline factors + event-specific provisional duration curves (dwell vs persistence vs unattended vs sustained crowd).",
            event_factors=base_factors,
            duration_mode="event_specific_v1",
        ),
        "cand_uncertainty_review_v1": CandidatePolicySpec(
            name="cand_uncertainty_review_v1",
            version="phase24e-uncertainty-review-v1",
            description="Baseline scores (NO renormalization) + removes 0.90 conf cliff + adds location-conflict, abandoned missing-zone, sensitive-zone dwell & sparse-extended review gates.",
            event_factors=base_factors,
            duration_mode="uniform_120",
            dwell_gate_min_zone_risk=0.60,
            gate_abandoned_missing_zone=True,
            gate_location_conflict=True,
            gate_sparse_extended_coverage_lt=0.60,
            remove_missing_zone_conf_penalty=True,
        ),
        "cand_combined_24e": CandidatePolicySpec(
            name="cand_combined_24e",
            version="phase24e-combined-v1",
            description="Combined justified refinements: balanced category factors + event-specific duration curves + uncertainty-aware review gates (NO score renormalization).",
            event_factors=cat_v1,
            duration_mode="event_specific_v1",
            dwell_gate_min_zone_risk=0.60,
            gate_abandoned_missing_zone=True,
            gate_location_conflict=True,
            gate_sparse_extended_coverage_lt=0.60,
            remove_missing_zone_conf_penalty=True,
        ),
    }


def duration_norm_event_specific(event_type: str, duration_sec: float) -> float:
    """Provisional event-specific duration normalizer in [0.0, 1.0].

    Clearly distinguishes dwell duration, boundary-crossing persistence,
    unattended-object duration, and sustained crowd observation (capped at 0.60).
    """
    d = max(0.0, float(duration_sec))
    if event_type in ("zone_intrusion", "zone_breach", "intrusion"):
        # Fast-onset breach persistence: brief crossing is already meaningful.
        return min(1.0, 0.35 + 0.65 * (d / 120.0))
    if event_type == "abandoned_object":
        # Delayed ramp: <=15s stays low (owner may step aside briefly); caps at 240s.
        if d <= 15.0:
            return 0.15 * (d / 15.0)
        return min(1.0, 0.15 + 0.85 * ((d - 15.0) / 225.0))
    if event_type in ("restricted_area_presence", "restricted_area_presenc"):
        # Presence itself matters early and escalates smoothly up to 120s.
        return min(1.0, 0.20 + 0.80 * (d / 120.0))
    if event_type == "perimeter_loitering":
        # Dwell duration: brief pause (<=10s) stays gentle; smooth ramp up to 180s.
        if d <= 10.0:
            return 0.06 * (d / 10.0)
        return min(1.0, 0.06 + 0.94 * ((d - 10.0) / 170.0))
    if event_type in ("crowd_density", "provisional_crowd_clustering"):
        # Observation persistence capped at 0.60 (15/25 pts max) so long low-density
        # plaza presence is NOT scored as increasingly dangerous.
        return min(0.60, 0.60 * (d / 180.0))
    # Unknown / future categories keep neutral conservative linear cap 120s
    return min(1.0, d / 120.0)


@dataclass(frozen=True)
class OfflineScoreOutcome:
    policy_version: str
    threat_score: float
    analysis_confidence: float
    evidence_coverage: float
    human_review_required: bool
    reason_codes: tuple[str, ...]
    hr_triggers: tuple[str, ...]
    contributions: dict[str, float]
    missing_features: tuple[str, ...]


def score_bundle_offline(
    bundle: IncidentFeatureBundle,
    spec: CandidatePolicySpec,
    *,
    location_conflict: bool = False,
) -> OfflineScoreOutcome:
    """Evaluate any Phase 24E offline candidate policy deterministically."""
    # Exact production shortcut for baseline_v0_2 to guarantee 100% parity!
    if spec.name == "baseline_v0_2":
        r = score_feature_bundle(bundle, policy=DEFAULT_PROVISIONAL_POLICY)
        return OfflineScoreOutcome(
            policy_version=r.policy_version,
            threat_score=r.threat_score,
            analysis_confidence=r.analysis_confidence,
            evidence_coverage=r.analysis_completeness_score,
            human_review_required=r.human_review_required,
            reason_codes=r.reason_codes,
            hr_triggers=r.human_review_triggers,
            contributions={c.feature: c.weighted_points for c in r.contributions},
            missing_features=r.missing_features,
        )

    if not bundle.observations_available or not bundle.events:
        return OfflineScoreOutcome(
            policy_version=spec.version,
            threat_score=0.0,
            analysis_confidence=0.0,
            evidence_coverage=0.0,
            human_review_required=True,
            reason_codes=("MISSING_CV_OBSERVATIONS",),
            hr_triggers=("missing_essential_cv_observations",),
            contributions={},
            missing_features=(
                "event_type", "duration_sec", "detection_confidence",
                "zone_risk", "crowd_density", "multi_camera_confirmation", "lighting_risk",
            ),
        )

    # Deduplicate by event_id preserving first occurrence (same as production!)
    seen: set[str] = set()
    uniq: list[OperationalBehavioralFeatures] = []
    dup_ids: list[str] = []
    for ev in bundle.events:
        if ev.event_id in seen:
            dup_ids.append(ev.event_id)
            continue
        seen.add(ev.event_id)
        uniq.append(ev)

    policy = DEFAULT_PROVISIONAL_POLICY

    def _score_one(ev: OperationalBehavioralFeatures) -> tuple[float, float, float, dict[str, float], list[str], list[str], list[str]]:
        rcs: list[str] = []
        trigs: list[str] = []
        miss: list[str] = []
        pts: dict[str, float] = {}

        # 1. event_type (30 max)
        if ev.event_type in spec.event_factors:
            et_n = spec.event_factors[ev.event_type]
            rc_map = {
                "zone_breach": "ZONE_BREACH", "zone_intrusion": "ZONE_BREACH", "intrusion": "ZONE_BREACH",
                "restricted_area_presenc": "RESTRICTED_AREA_PRESENCE", "restricted_area_presence": "RESTRICTED_AREA_PRESENCE",
                "abandoned_object": "ABANDONED_OBJECT_REPORTED", "crowd_density": "CROWD_DENSITY_REPORTED",
                "perimeter_loitering": "ZONE_LOITERING", "perimeter_proximity": "PERIMETER_PROXIMITY",
                "provisional_crowd_clustering": "CROWD_CLUSTERING",
            }
            if ev.event_type in rc_map:
                rcs.append(rc_map[ev.event_type])
        else:
            et_n = policy.unknown_event_type_factor
            rcs.append("UNKNOWN_EVENT_TYPE")
            trigs.append("unknown_event_type")
        pts["event_type"] = round(et_n * policy.weight_event_type, 2)

        # 2. duration_sec (25 max)
        if spec.duration_mode == "event_specific_v1":
            dur_n = duration_norm_event_specific(ev.event_type, ev.duration_sec)
        else:
            dur_n = min(1.0, max(0.0, ev.duration_sec / policy.duration_full_scale_sec))
        pts["duration_sec"] = round(dur_n * policy.weight_duration, 2)
        if ev.duration_sec >= policy.extended_duration_threshold_sec:
            rcs.append("EXTENDED_DURATION")
        elif ev.duration_sec < policy.brief_duration_threshold_sec:
            rcs.append("BRIEF_DURATION")

        # 3. zone_risk (20 max — never renormalized!)
        if ev.zone_risk_score is not None:
            zr_n = min(1.0, max(0.0, float(ev.zone_risk_score)))
            pts["zone_risk"] = round(zr_n * policy.weight_zone_risk, 2)
            rcs.append("ZONE_SENSITIVITY_APPLIED")
            avail_w = 55.0 + 20.0
        else:
            miss.append("zone_risk")
            rcs.append("ZONE_CONFIG_MISSING")
            pts["zone_risk"] = 0.0
            avail_w = 55.0
            req_set = {
                "zone_breach", "zone_intrusion", "intrusion", "restricted_area_presenc",
                "restricted_area_presence", "crowd_density", "provisional_crowd_clustering",
            }
            if spec.gate_abandoned_missing_zone:
                req_set.add("abandoned_object")
            if ev.event_type in req_set or (
                ev.event_type == "perimeter_loitering" and ev.duration_sec >= policy.extended_duration_threshold_sec
            ):
                trigs.append("missing_zone_config")

        # 4. multi_camera_confirmation (15 max)
        if ev.multi_camera_confirmation is True:
            pts["multi_camera_confirmation"] = round(policy.weight_multi_camera, 2)
            rcs.append("MULTI_CAM_CORROBORATED")
            avail_w += 15.0
        elif ev.multi_camera_confirmation is False:
            pts["multi_camera_confirmation"] = 0.0
            avail_w += 15.0
        else:
            miss.append("multi_camera_confirmation")
            pts["multi_camera_confirmation"] = 0.0

        # 5. lighting_risk (5 max)
        if ev.lighting_risk_proxy is not None:
            lr_n = min(1.0, max(0.0, float(ev.lighting_risk_proxy)))
            pts["lighting_risk"] = round(lr_n * policy.weight_lighting_context, 2)
            if lr_n >= 0.6:
                rcs.append("LOW_LIGHT_CONTEXT")
            avail_w += 5.0
        else:
            miss.append("lighting_risk")
            pts["lighting_risk"] = 0.0

        # 6. crowd_density (5 max)
        if ev.crowd_density_proxy is not None:
            cd_n = min(1.0, max(0.0, float(ev.crowd_density_proxy) / policy.density_full_scale_persons_per_sqm))
            pts["crowd_density"] = round(cd_n * policy.weight_crowd_density, 2)
            if cd_n >= 0.6:
                rcs.append("HIGH_DENSITY_CONTEXT")
                if ev.event_type in {"crowd_density", "provisional_crowd_clustering"}:
                    trigs.append("elevated_crowd_density_proxy")
            avail_w += 5.0
        else:
            miss.append("crowd_density")
            pts["crowd_density"] = 0.0

        # Existing mandatory category & crowd-measurement gates preserved!
        if ev.event_type in {
            "zone_breach", "zone_intrusion", "intrusion", "restricted_area_presenc",
            "restricted_area_presence", "abandoned_object",
        }:
            rcs.append("REPORTED_EVENT_REVIEW")
            trigs.append("reported_event_requires_verification")
        if ev.event_type in {"crowd_density", "provisional_crowd_clustering"} and ev.crowd_density_proxy is None:
            rcs.append("CROWD_MEASUREMENT_MISSING")
            trigs.append("missing_crowd_measurement")

        # Candidate prolonged-dwell sensitive-zone rule
        if (
            spec.dwell_gate_min_zone_risk is not None
            and ev.event_type == "perimeter_loitering"
            and ev.duration_sec >= policy.extended_duration_threshold_sec
            and ev.zone_risk_score is not None
            and ev.zone_risk_score >= spec.dwell_gate_min_zone_risk
        ):
            rcs.append("PROLONGED_DWELL_SENSITIVE_ZONE")
            trigs.append("prolonged_dwell_sensitive_zone")

        cov = round(min(1.0, max(0.0, avail_w / 100.0)), 4)

        # Candidate sparse extended-event uncertainty gate (without renormalizing score!)
        if (
            spec.gate_sparse_extended_coverage_lt is not None
            and cov < spec.gate_sparse_extended_coverage_lt
            and ev.duration_sec >= policy.extended_duration_threshold_sec
        ):
            rcs.append("SPARSE_CONTEXT_EXTENDED_EVENT")
            trigs.append("sparse_context_extended_event")

        total = round(min(100.0, max(0.0, sum(pts.values()))), 2)

        # Analysis confidence handling
        ac = float(ev.cv_detection_confidence)
        if not spec.remove_missing_zone_conf_penalty and ev.zone_risk_score is None:
            ac *= policy.missing_zone_config_conf_penalty
        ac = round(min(1.0, max(0.0, ac)), 4)

        if ev.cv_detection_confidence < policy.low_confidence_threshold:
            rcs.append("LOW_CV_CONFIDENCE")
            trigs.append("low_cv_detection_confidence")
        if ac < policy.low_confidence_threshold:
            trigs.append("low_analysis_confidence")
        if total >= policy.high_risk_threshold:
            rcs.append("HIGH_REVIEW_PRIORITY")
            trigs.append("score_at_or_above_high_risk_threshold")

        return total, ac, cov, pts, rcs, miss, trigs

    scored = [(ev, _score_one(ev)) for ev in uniq]
    best_ev, (total, ac, cov, pts, rcs, miss, trigs) = max(
        scored,
        key=lambda p: (p[1][0], -ord(p[0].event_id[0]) if p[0].event_id else 0, p[0].event_id),
    )

    # Propagate mandatory review across ALL unique events in batch (safety invariant!)
    _prop = frozenset({
        "LOW_CV_CONFIDENCE", "UNKNOWN_EVENT_TYPE", "REPORTED_EVENT_REVIEW",
        "CROWD_MEASUREMENT_MISSING", "HIGH_DENSITY_CONTEXT", "ZONE_CONFIG_MISSING",
        "HIGH_REVIEW_PRIORITY", "PROLONGED_DWELL_SENSITIVE_ZONE", "SPARSE_CONTEXT_EXTENDED_EVENT",
    })
    for oev, ores in scored:
        if oev.event_id == best_ev.event_id:
            continue
        if ores[6]:
            trigs.extend(ores[6])
            rcs.append("ADDITIONAL_EVENT_REVIEW_REQUIRED")
            for rc in ores[4]:
                if rc in _prop:
                    rcs.append(rc)

    if bundle.missing_observation_event_ids:
        rcs.append("MISSING_EVENT_OBSERVATIONS")
        trigs.append("missing_referenced_event_observations")
    if dup_ids:
        rcs.append("DUPLICATE_EVENT_ID_DEDUPED")
    if spec.gate_location_conflict and location_conflict:
        rcs.append("LOCATION_CONFLICT_DETECTED")
        trigs.append("location_conflict_requires_verification")

    dedup_rcs = tuple(dict.fromkeys(rcs))
    dedup_trigs = tuple(dict.fromkeys(trigs))
    return OfflineScoreOutcome(
        policy_version=spec.version,
        threat_score=total,
        analysis_confidence=ac,
        evidence_coverage=cov,
        human_review_required=len(dedup_trigs) > 0,
        reason_codes=dedup_rcs,
        hr_triggers=dedup_trigs,
        contributions=pts,
        missing_features=tuple(miss),
    )
