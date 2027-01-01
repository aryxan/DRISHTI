"""Phase 24F — Offline candidate policy resolving crowd-density scoring inversion.

STRICT SAFETY RULES:
- Does NOT modify production `ai_service/threat_engine.py` (`provisional-v0.2`) or frozen Ollama `v1.4`.
- Total additive budget strictly sums to `100.0` for EVERY event type.
- NEVER renormalizes missing features into higher scores.
- NEVER infers dangerousness from raw `track_count` or crowd size alone.
- Preserves ALL mandatory safety-review gates and adds explicit review on verified
  congestion/obstruction metadata (if provided) and missing calibrated area.
- All parameters are provisional, uncalibrated heuristics pending real human labels.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from ai_service.experiments.phase24e.policies import (
    OfflineScoreOutcome,
    duration_norm_event_specific,
    get_candidate_specs,
    score_bundle_offline,
)
from ai_service.feature_builder import IncidentFeatureBundle, OperationalBehavioralFeatures
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY

CROWD_EVENTS = frozenset({"crowd_density", "provisional_crowd_clustering"})


def crowd_density_component_24f(
    *,
    duration_sec: float,
    crowd_density_proxy: float | None,
    density_full_scale: float = 2.0,
) -> tuple[float, float, bool]:
    """Return `(duration_pts_max10, density_pts_max20, is_density_available)`.

    Budget reallocation strictly for crowd events (sum = 30.0 pts, identical to
    `duration=25.0 + crowd_density=5.0` in provisional-v0.2):
    - `crowd_density` gets 20.0 pts (4x baseline sensitivity to measured density).
    - `duration_sec` gets 10.0 pts modulated by density:
      - When density IS measured: `10 * min(1, d/120) * (0.10 + 0.90 * d_norm)`
        so long low-density gatherings stay LOW while sustained high-density
        congestion meaningfully escalates!
      - When calibrated area is UNAVAILABLE: `density_pts = 0.0` (MISSING, never
        renormalized!) and `duration_pts = 10 * min(1, d/120) * 0.50` (conservative
        observation persistence, max 5.0 pts, mandatory human review forced!).
    """
    d = max(0.0, float(duration_sec))
    d_time = min(1.0, d / 120.0)
    if crowd_density_proxy is None:
        return round(10.0 * d_time * 0.50, 2), 0.0, False
    d_norm = min(1.0, max(0.0, float(crowd_density_proxy) / density_full_scale))
    dur_pts = round(10.0 * d_time * (0.10 + 0.90 * d_norm), 2)
    den_pts = round(20.0 * d_norm, 2)
    return dur_pts, den_pts, True


def score_cand_combined_24f(
    bundle: IncidentFeatureBundle,
    *,
    location_conflict: bool = False,
    congestion_or_obstruction_reported: bool = False,
) -> OfflineScoreOutcome:
    """Evaluate `phase24f-combined-v1` offline candidate deterministically."""
    base_24e = get_candidate_specs()["cand_combined_24e"]
    if not bundle.observations_available or not bundle.events:
        return score_bundle_offline(bundle, base_24e, location_conflict=location_conflict)

    # Deduplicate strictly by event_id preserving first occurrence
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

    def _score_one(ev: OperationalBehavioralFeatures) -> tuple[float, float, float, dict[str, float], list[str], list[str], list[str], dict[str, float]]:
        # Non-crowd events reuse exact cand_combined_24e logic!
        if ev.event_type not in CROWD_EVENTS:
            single_b = replace(
                bundle,
                observations_available=True,
                events=(ev,),
                missing_observation_event_ids=(),
                warnings=(),
            )
            o = score_bundle_offline(single_b, base_24e, location_conflict=False)
            wmax = {
                "event_type": 30.0, "duration_sec": 25.0, "zone_risk": 20.0,
                "multi_camera_confirmation": 15.0, "lighting_risk": 5.0, "crowd_density": 5.0,
            }
            return o.threat_score, o.analysis_confidence, o.evidence_coverage, dict(o.contributions), list(o.reason_codes), list(o.missing_features), list(o.hr_triggers), wmax

        # Crowd-density event with reallocated density-duration budget (total = 100.0!)
        wmax = {
            "event_type": 30.0, "duration_sec": 10.0, "zone_risk": 20.0,
            "multi_camera_confirmation": 15.0, "lighting_risk": 5.0, "crowd_density": 20.0,
        }
        rcs: list[str] = ["CROWD_DENSITY_REPORTED"]
        trigs: list[str] = []
        miss: list[str] = []
        pts: dict[str, float] = {}

        pts["event_type"] = round(0.40 * 30.0, 2)  # 12.0
        dur_pts, den_pts, den_ok = crowd_density_component_24f(
            duration_sec=ev.duration_sec,
            crowd_density_proxy=ev.crowd_density_proxy,
            density_full_scale=policy.density_full_scale_persons_per_sqm,
        )
        pts["duration_sec"] = dur_pts
        pts["crowd_density"] = den_pts
        if ev.duration_sec >= policy.extended_duration_threshold_sec:
            rcs.append("EXTENDED_DURATION")
        elif ev.duration_sec < policy.brief_duration_threshold_sec:
            rcs.append("BRIEF_DURATION")

        avail_w = 30.0 + 10.0  # event_type + duration
        if den_ok:
            avail_w += 20.0
            d_norm = min(1.0, max(0.0, float(ev.crowd_density_proxy or 0.0) / policy.density_full_scale_persons_per_sqm))
            if d_norm >= 0.6:
                rcs.append("HIGH_DENSITY_CONTEXT")
                trigs.append("elevated_crowd_density_proxy")
        else:
            miss.append("crowd_density")
            rcs.append("CROWD_MEASUREMENT_MISSING")
            trigs.append("missing_crowd_measurement")

        if congestion_or_obstruction_reported:
            rcs.append("CONGESTION_OBSTRUCTION_REPORTED")
            trigs.append("reported_congestion_or_obstruction")

        # zone_risk (20 max)
        if ev.zone_risk_score is not None:
            pts["zone_risk"] = round(min(1.0, max(0.0, float(ev.zone_risk_score))) * 20.0, 2)
            rcs.append("ZONE_SENSITIVITY_APPLIED")
            avail_w += 20.0
        else:
            miss.append("zone_risk")
            rcs.append("ZONE_CONFIG_MISSING")
            pts["zone_risk"] = 0.0
            trigs.append("missing_zone_config")

        # multi_camera_confirmation (15 max)
        if ev.multi_camera_confirmation is True:
            pts["multi_camera_confirmation"] = 15.0
            rcs.append("MULTI_CAM_CORROBORATED")
            avail_w += 15.0
        elif ev.multi_camera_confirmation is False:
            pts["multi_camera_confirmation"] = 0.0
            avail_w += 15.0
        else:
            miss.append("multi_camera_confirmation")
            pts["multi_camera_confirmation"] = 0.0

        # lighting_risk (5 max)
        if ev.lighting_risk_proxy is not None:
            lr_n = min(1.0, max(0.0, float(ev.lighting_risk_proxy)))
            pts["lighting_risk"] = round(lr_n * 5.0, 2)
            if lr_n >= 0.6:
                rcs.append("LOW_LIGHT_CONTEXT")
            avail_w += 5.0
        else:
            miss.append("lighting_risk")
            pts["lighting_risk"] = 0.0

        cov = round(min(1.0, max(0.0, avail_w / 100.0)), 4)
        if cov < 0.60 and ev.duration_sec >= policy.extended_duration_threshold_sec:
            rcs.append("SPARSE_CONTEXT_EXTENDED_EVENT")
            trigs.append("sparse_context_extended_event")

        total = round(min(100.0, max(0.0, sum(pts.values()))), 2)
        ac = round(min(1.0, max(0.0, float(ev.cv_detection_confidence))), 4)
        if ev.cv_detection_confidence < policy.low_confidence_threshold:
            rcs.append("LOW_CV_CONFIDENCE")
            trigs.append("low_cv_detection_confidence")
        if total >= policy.high_risk_threshold:
            rcs.append("HIGH_REVIEW_PRIORITY")
            trigs.append("score_at_or_above_high_risk_threshold")

        return total, ac, cov, pts, rcs, miss, trigs, wmax

    scored = [(ev, _score_one(ev)) for ev in uniq]
    best_ev, (total, ac, cov, pts, rcs, miss, trigs, _) = max(
        scored,
        key=lambda p: (p[1][0], -ord(p[0].event_id[0]) if p[0].event_id else 0, p[0].event_id),
    )

    # Propagate mandatory review across all unique events in batch
    _prop = frozenset({
        "LOW_CV_CONFIDENCE", "UNKNOWN_EVENT_TYPE", "REPORTED_EVENT_REVIEW",
        "CROWD_MEASUREMENT_MISSING", "HIGH_DENSITY_CONTEXT", "ZONE_CONFIG_MISSING",
        "HIGH_REVIEW_PRIORITY", "PROLONGED_DWELL_SENSITIVE_ZONE", "SPARSE_CONTEXT_EXTENDED_EVENT",
        "CONGESTION_OBSTRUCTION_REPORTED",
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
    if location_conflict:
        rcs.append("LOCATION_CONFLICT_DETECTED")
        trigs.append("location_conflict_requires_verification")

    return OfflineScoreOutcome(
        policy_version="phase24f-combined-v1",
        threat_score=total,
        analysis_confidence=ac,
        evidence_coverage=cov,
        human_review_required=len(dict.fromkeys(trigs)) > 0,
        reason_codes=tuple(dict.fromkeys(rcs)),
        hr_triggers=tuple(dict.fromkeys(trigs)),
        contributions=pts,
        missing_features=tuple(miss),
    )


def get_crowd_weight_max() -> dict[str, float]:
    """Transparent per-feature max budgets for `phase24f-combined-v1` crowd events."""
    return {
        "event_type": 30.0,
        "duration_sec": 10.0,
        "zone_risk": 20.0,
        "multi_camera_confirmation": 15.0,
        "lighting_risk": 5.0,
        "crowd_density": 20.0,
    }
