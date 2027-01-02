"""Deterministic, explainable weighted incident-review scoring engine (Phase 5).

IMPORTANT SCIENTIFIC & OPERATIONAL CAVEATS:
- The score (``0.0..100.0``) represents **operational incident-review priority**,
  NOT the probability that a person is dangerous or intends to commit a crime.
- All rules and weights in ``DEFAULT_PROVISIONAL_POLICY`` (``provisional-v0.2``)
  are **provisional and uncalibrated** pending team/facility approval and
  real-world CV event validation.
- Historical crime rates, shooting rates, demographic data, and unrelated
  geographic statistics are **strictly excluded** from operational scoring.
- ``cv_detection_confidence`` (raw uncalibrated detector score),
  ``analysis_confidence`` (data-completeness/quality heuristic mapped to
  ``AIAnalyzeResponse.confidence``), and ``threat_score`` (review priority) are
  kept strictly distinct.
- Local LLM narrative outputs (``LLMNarrativeOutput``) can **never** modify
  ``threat_score``, ``analysis_confidence``, ``reason_codes``, or
  ``human_review_required``.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ai_service.feature_builder import (
    IncidentFeatureBundle,
    OperationalBehavioralFeatures,
)
from ai_service.schemas import (
    HIGH_RISK_THREAT_THRESHOLD,
    LOW_CONFIDENCE_THRESHOLD,
)

PROVISIONAL_POLICY_VERSION = "provisional-v0.2"
PHASE24F_POLICY_VERSION = "phase24f-combined-v1"
_CROWD_EVENTS = frozenset({"crowd_density", "provisional_crowd_clustering"})


def duration_norm_event_specific(event_type: str, duration_sec: float) -> float:
    """Provisional event-specific duration normalizer in [0.0, 1.0] (Phase 24E/24F)."""
    d = max(0.0, float(duration_sec))
    if event_type in {"zone_intrusion", "zone_breach", "intrusion"}:
        return min(1.0, 0.35 + 0.65 * (d / 120.0))
    if event_type == "abandoned_object":
        if d <= 15.0:
            return 0.15 * (d / 15.0)
        return min(1.0, 0.15 + 0.85 * ((d - 15.0) / 225.0))
    if event_type in {"restricted_area_presence", "restricted_area_presenc"}:
        return min(1.0, 0.20 + 0.80 * (d / 120.0))
    if event_type == "perimeter_loitering":
        if d <= 10.0:
            return 0.06 * (d / 10.0)
        return min(1.0, 0.06 + 0.94 * ((d - 10.0) / 170.0))
    if event_type in _CROWD_EVENTS:
        return min(0.60, 0.60 * (d / 180.0))
    return min(1.0, d / 120.0)


def crowd_density_component_24f(
    *,
    duration_sec: float,
    crowd_density_proxy: float | None,
    density_full_scale: float = 2.0,
) -> tuple[float, float, float | None, float | None, bool]:
    """Reallocated crowd budget (duration=10 + crowd_density=20 = 30 pts, zero renormalization).

    Returns ``(dur_pts, den_pts, dur_norm, den_norm, density_available)``.
    """
    d = max(0.0, float(duration_sec))
    d_time = min(1.0, d / 120.0)
    if crowd_density_proxy is None:
        return round(10.0 * d_time * 0.50, 2), 0.0, round(d_time * 0.50, 4), None, False
    d_norm = min(1.0, max(0.0, float(crowd_density_proxy) / density_full_scale))
    dur_norm = d_time * (0.10 + 0.90 * d_norm)
    return round(10.0 * dur_norm, 2), round(20.0 * d_norm, 2), round(dur_norm, 4), round(d_norm, 4), True


@dataclass(frozen=True)
class ScoringPolicy:
    """Versioned, configurable provisional scoring policy (max total = 100.0 pts)."""

    version: str = PROVISIONAL_POLICY_VERSION
    # Additive component budgets (must sum to 100.0)
    weight_event_type: float = 30.0
    weight_duration: float = 25.0
    weight_zone_risk: float = 20.0
    weight_multi_camera: float = 15.0
    weight_lighting_context: float = 5.0
    weight_crowd_density: float = 5.0
    # Normalization constants (provisional, uncalibrated)
    duration_full_scale_sec: float = 120.0
    extended_duration_threshold_sec: float = 60.0
    brief_duration_threshold_sec: float = 10.0
    density_full_scale_persons_per_sqm: float = 2.0
    # Provisional event-type severity multipliers in [0.0, 1.0]
    event_type_factors: tuple[tuple[str, float], ...] = (
        ("zone_breach", 1.0),
        # Equivalent reported breach labels; retain the original event string.
        ("zone_intrusion", 1.0),
        ("intrusion", 1.0),
        # Presence and object reports keep a neutral provisional review baseline
        # until team-approved severity rules are available.
        ("restricted_area_presenc", 0.50),
        ("restricted_area_presence", 0.50),
        ("abandoned_object", 0.50),
        ("crowd_density", 0.40),
        ("perimeter_loitering", 0.65),
        ("perimeter_proximity", 0.45),
        ("provisional_crowd_clustering", 0.40),
    )
    # Conservative review baseline for unseen/unknown event types (never 0.0 / "safe")
    unknown_event_type_factor: float = 0.50
    # Mandatory human-review thresholds (aligned with backend app/config.py)
    high_risk_threshold: float = HIGH_RISK_THREAT_THRESHOLD
    low_confidence_threshold: float = LOW_CONFIDENCE_THRESHOLD
    # Policy toggles
    force_review_on_missing_zone_config: bool = False
    # Completeness penalty factors for provisional analysis_confidence heuristic
    missing_zone_config_conf_penalty: float = 0.90
    # Phase 24E/24F opt-in refinements (all OFF by default so provisional-v0.2 is unchanged)
    duration_mode: str = "uniform_120"  # "uniform_120" | "event_specific_24f"
    crowd_budget_mode: str = "standard"  # "standard" | "density_duration_24f"
    dwell_gate_min_zone_risk: float | None = None
    gate_abandoned_missing_zone: bool = False
    gate_location_conflict: bool = False
    gate_sparse_extended_coverage_lt: float | None = None
    remove_missing_zone_conf_penalty: bool = False

    def __post_init__(self) -> None:
        total = (
            self.weight_event_type
            + self.weight_duration
            + self.weight_zone_risk
            + self.weight_multi_camera
            + self.weight_lighting_context
            + self.weight_crowd_density
        )
        if abs(total - 100.0) > 1e-6:
            raise ValueError(f"ScoringPolicy weights must sum to 100.0; got {total}.")
        if self.duration_full_scale_sec <= 0:
            raise ValueError("duration_full_scale_sec must be > 0.")
        if self.density_full_scale_persons_per_sqm <= 0:
            raise ValueError("density_full_scale_persons_per_sqm must be > 0.")
        if not (0.0 <= self.unknown_event_type_factor <= 1.0):
            raise ValueError("unknown_event_type_factor must be in [0.0, 1.0].")
        for label, factor in self.event_type_factors:
            if not (0.0 <= factor <= 1.0):
                raise ValueError(f"Event factor for '{label}' must be in [0.0, 1.0].")

    @property
    def event_type_factor_map(self) -> Mapping[str, float]:
        return dict(self.event_type_factors)


DEFAULT_PROVISIONAL_POLICY = ScoringPolicy()

PHASE24F_POLICY = ScoringPolicy(
    version=PHASE24F_POLICY_VERSION,
    event_type_factors=(
        ("zone_breach", 1.0),
        ("zone_intrusion", 1.0),
        ("intrusion", 1.0),
        ("restricted_area_presenc", 0.70),
        ("restricted_area_presence", 0.70),
        ("abandoned_object", 0.70),
        ("crowd_density", 0.40),
        ("perimeter_loitering", 0.55),
        ("perimeter_proximity", 0.45),
        ("provisional_crowd_clustering", 0.40),
    ),
    duration_mode="event_specific_24f",
    crowd_budget_mode="density_duration_24f",
    dwell_gate_min_zone_risk=0.60,
    gate_abandoned_missing_zone=True,
    gate_location_conflict=True,
    gate_sparse_extended_coverage_lt=0.60,
    remove_missing_zone_conf_penalty=True,
)

POLICY_REGISTRY: dict[str, ScoringPolicy] = {
    PROVISIONAL_POLICY_VERSION: DEFAULT_PROVISIONAL_POLICY,
    PHASE24F_POLICY_VERSION: PHASE24F_POLICY,
}


def resolve_scoring_policy(version: str | None = None) -> ScoringPolicy:
    """Resolve a registered deterministic scoring policy version (fail closed on unknown)."""
    key = (version or PROVISIONAL_POLICY_VERSION).strip()
    if key not in POLICY_REGISTRY:
        raise ValueError(
            f"Unsupported AI_SCORING_POLICY_VERSION='{key}'. "
            f"Supported: {sorted(POLICY_REGISTRY.keys())}."
        )
    return POLICY_REGISTRY[key]

_EVENT_REASON_CODES: dict[str, str] = {
    "zone_breach": "ZONE_BREACH",
    "zone_intrusion": "ZONE_BREACH",
    "intrusion": "ZONE_BREACH",
    "restricted_area_presenc": "RESTRICTED_AREA_PRESENCE",
    "restricted_area_presence": "RESTRICTED_AREA_PRESENCE",
    "abandoned_object": "ABANDONED_OBJECT_REPORTED",
    "crowd_density": "CROWD_DENSITY_REPORTED",
    "perimeter_loitering": "ZONE_LOITERING",
    "perimeter_proximity": "PERIMETER_PROXIMITY",
    "provisional_crowd_clustering": "CROWD_CLUSTERING",
}


@dataclass(frozen=True)
class FeatureContribution:
    """Transparent per-feature contribution entry explaining the total score."""

    feature: str
    raw_value: Any
    normalized_value: float | None
    weight_max: float
    weighted_points: float
    available: bool
    note: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "feature": self.feature,
            "raw_value": self.raw_value,
            "normalized_value": self.normalized_value,
            "weight_max": self.weight_max,
            "weighted_points": self.weighted_points,
            "available": self.available,
            "note": self.note,
        }


@dataclass(frozen=True)
class ThreatScoreResult:
    """Immutable deterministic scoring output (never mutated by an LLM)."""

    policy_version: str
    threat_score: float
    analysis_confidence: float
    analysis_completeness_score: float
    cv_detection_confidence: float | None
    human_review_required: bool
    reason_codes: tuple[str, ...]
    contributions: tuple[FeatureContribution, ...]
    missing_features: tuple[str, ...]
    human_review_triggers: tuple[str, ...]
    deduplicated_event_count: int
    duplicate_event_ids: tuple[str, ...]
    selected_event_id: str | None
    is_calibrated_probability: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "policy_version": self.policy_version,
            "threat_score": self.threat_score,
            "analysis_confidence": self.analysis_confidence,
            "analysis_completeness_score": self.analysis_completeness_score,
            "cv_detection_confidence": self.cv_detection_confidence,
            "human_review_required": self.human_review_required,
            "reason_codes": list(self.reason_codes),
            "contributions": [c.to_dict() for c in self.contributions],
            "missing_features": list(self.missing_features),
            "human_review_triggers": list(self.human_review_triggers),
            "deduplicated_event_count": self.deduplicated_event_count,
            "duplicate_event_ids": list(self.duplicate_event_ids),
            "selected_event_id": self.selected_event_id,
            "is_calibrated_probability": self.is_calibrated_probability,
            "warnings": list(self.warnings),
        }


def _score_single_event(
    fv: OperationalBehavioralFeatures,
    policy: ScoringPolicy,
) -> tuple[
    float,
    float,
    float,
    list[FeatureContribution],
    list[str],
    list[str],
    list[str],
    list[str],
]:
    """Compute exact additive score & explanation for one validated feature vector."""
    contributions: list[FeatureContribution] = []
    reason_codes: list[str] = []
    missing: list[str] = []
    triggers: list[str] = []
    warnings: list[str] = list(fv.warnings)

    factor_map = policy.event_type_factor_map

    # 1. event_type base contribution
    if fv.event_type in factor_map:
        et_norm = factor_map[fv.event_type]
        et_pts = round(et_norm * policy.weight_event_type, 2)
        rc = _EVENT_REASON_CODES.get(fv.event_type)
        if rc:
            reason_codes.append(rc)
        et_note = f"Provisional factor {et_norm:.2f} for event_type='{fv.event_type}'."
    else:
        et_norm = policy.unknown_event_type_factor
        et_pts = round(et_norm * policy.weight_event_type, 2)
        reason_codes.append("UNKNOWN_EVENT_TYPE")
        triggers.append("unknown_event_type")
        et_note = (
            f"Unrecognized event_type='{fv.event_type}'; applied conservative review "
            f"baseline ({et_norm:.2f}) and forced human review."
        )
    contributions.append(
        FeatureContribution(
            feature="event_type",
            raw_value=fv.event_type,
            normalized_value=round(et_norm, 4),
            weight_max=policy.weight_event_type,
            weighted_points=et_pts,
            available=True,
            note=et_note,
        )
    )

    # 2. duration_sec contribution (standard uniform or Phase 24F event-specific / crowd-interaction)
    is_crowd_24f = (
        policy.crowd_budget_mode == "density_duration_24f" and fv.event_type in _CROWD_EVENTS
    )
    crowd_24f_tuple: tuple[float, float, float | None, float | None, bool] | None = None
    if is_crowd_24f:
        crowd_24f_tuple = crowd_density_component_24f(
            duration_sec=fv.duration_sec,
            crowd_density_proxy=fv.crowd_density_proxy,
            density_full_scale=policy.density_full_scale_persons_per_sqm,
        )
        dur_pts, _, dur_norm_val, _, _ = crowd_24f_tuple
        dur_norm = dur_norm_val if dur_norm_val is not None else 0.0
        dur_wmax = 10.0
        dur_note = (
            "Density-modulated duration (max 10.0 pts) preserving uncertainty when calibrated area is unavailable."
        )
    elif policy.duration_mode == "event_specific_24f":
        dur_norm = duration_norm_event_specific(fv.event_type, fv.duration_sec)
        dur_wmax = policy.weight_duration
        dur_pts = round(dur_norm * dur_wmax, 2)
        dur_note = f"Provisional event-specific duration curve for event_type='{fv.event_type}'."
    else:
        dur_norm = min(1.0, max(0.0, fv.duration_sec / policy.duration_full_scale_sec))
        dur_wmax = policy.weight_duration
        dur_pts = round(dur_norm * dur_wmax, 2)
        dur_note = f"Linearly scaled against provisional cap {policy.duration_full_scale_sec}s."
    if fv.duration_sec >= policy.extended_duration_threshold_sec:
        reason_codes.append("EXTENDED_DURATION")
    elif fv.duration_sec < policy.brief_duration_threshold_sec:
        reason_codes.append("BRIEF_DURATION")
    contributions.append(
        FeatureContribution(
            feature="duration_sec",
            raw_value=fv.duration_sec,
            normalized_value=round(dur_norm, 4),
            weight_max=dur_wmax,
            weighted_points=dur_pts,
            available=True,
            note=dur_note,
        )
    )

    # 3. zone_risk contribution (never assumes unconfigured zone is safe)
    if fv.zone_risk_score is not None:
        zr_norm = min(1.0, max(0.0, float(fv.zone_risk_score)))
        zr_pts = round(zr_norm * policy.weight_zone_risk, 2)
        reason_codes.append("ZONE_SENSITIVITY_APPLIED")
        contributions.append(
            FeatureContribution(
                feature="zone_risk",
                raw_value=fv.zone_risk_tier or fv.zone_risk_score,
                normalized_value=round(zr_norm, 4),
                weight_max=policy.weight_zone_risk,
                weighted_points=zr_pts,
                available=True,
                note="Explicit operator-configured zone sensitivity.",
            )
        )
    else:
        missing.append("zone_risk")
        reason_codes.append("ZONE_CONFIG_MISSING")
        missing_zone_req = {
            "zone_breach", "zone_intrusion", "intrusion", "restricted_area_presenc", "restricted_area_presence",
            "crowd_density", "provisional_crowd_clustering",
        }
        if policy.gate_abandoned_missing_zone:
            missing_zone_req.add("abandoned_object")
        if policy.force_review_on_missing_zone_config or fv.event_type in missing_zone_req or (
            fv.event_type == "perimeter_loitering" and fv.duration_sec >= policy.extended_duration_threshold_sec
        ):
            triggers.append("missing_zone_config")
        contributions.append(
            FeatureContribution(
                feature="zone_risk",
                raw_value=None,
                normalized_value=None,
                weight_max=policy.weight_zone_risk,
                weighted_points=0.0,
                available=False,
                note="Unconfigured zone_risk; contributes 0.0 pts (NOT assumed safe).",
            )
        )

    # 4. multi_camera_confirmation (verified event association + FOV overlap + time sync required)
    if fv.multi_camera_confirmation is True:
        mc_pts = round(policy.weight_multi_camera, 2)
        reason_codes.append("MULTI_CAM_CORROBORATED")
        contributions.append(
            FeatureContribution(
                feature="multi_camera_confirmation",
                raw_value=list(fv.corroborating_camera_ids),
                normalized_value=1.0,
                weight_max=policy.weight_multi_camera,
                weighted_points=mc_pts,
                available=True,
                note="Verified event association + overlapping FOV + time-window corroboration.",
            )
        )
    elif fv.multi_camera_confirmation is False:
        contributions.append(
            FeatureContribution(
                feature="multi_camera_confirmation",
                raw_value=False,
                normalized_value=0.0,
                weight_max=policy.weight_multi_camera,
                weighted_points=0.0,
                available=True,
                note="Evaluated against verified event associations and FOV groups; no corroborating camera.",
            )
        )
    else:
        missing.append("multi_camera_confirmation")
        contributions.append(
            FeatureContribution(
                feature="multi_camera_confirmation",
                raw_value=None,
                normalized_value=None,
                weight_max=policy.weight_multi_camera,
                weighted_points=0.0,
                available=False,
                note="Unavailable (missing verified event associations/FOV map or single event).",
            )
        )

    # 5. lighting_risk contextual modifier (explicit proxy only)
    if fv.lighting_risk_proxy is not None:
        lr_norm = min(1.0, max(0.0, float(fv.lighting_risk_proxy)))
        lr_pts = round(lr_norm * policy.weight_lighting_context, 2)
        if lr_norm >= 0.6:
            reason_codes.append("LOW_LIGHT_CONTEXT")
        contributions.append(
            FeatureContribution(
                feature="lighting_risk",
                raw_value=fv.lighting_risk_proxy,
                normalized_value=round(lr_norm, 4),
                weight_max=policy.weight_lighting_context,
                weighted_points=lr_pts,
                available=True,
                note="Explicit operator-mapped lighting context proxy.",
            )
        )
    else:
        missing.append("lighting_risk")
        contributions.append(
            FeatureContribution(
                feature="lighting_risk",
                raw_value=None,
                normalized_value=None,
                weight_max=policy.weight_lighting_context,
                weighted_points=0.0,
                available=False,
                note="Unavailable; no lighting proxy provided.",
            )
        )

    # 6. crowd_density contextual modifier (requires calibrated area + track_count)
    cd_wmax = 20.0 if is_crowd_24f else policy.weight_crowd_density
    if fv.crowd_density_proxy is not None:
        if crowd_24f_tuple is not None:
            _, cd_pts, _, cd_norm_opt, _ = crowd_24f_tuple
            cd_norm = cd_norm_opt if cd_norm_opt is not None else 0.0
        else:
            cd_norm = min(1.0, max(0.0, float(fv.crowd_density_proxy) / policy.density_full_scale_persons_per_sqm))
            cd_pts = round(cd_norm * cd_wmax, 2)
        if cd_norm >= 0.6:
            reason_codes.append("HIGH_DENSITY_CONTEXT")
            if fv.event_type in _CROWD_EVENTS:
                triggers.append("elevated_crowd_density_proxy")
        contributions.append(
            FeatureContribution(
                feature="crowd_density",
                raw_value=fv.crowd_density_proxy,
                normalized_value=round(cd_norm, 4),
                weight_max=cd_wmax,
                weighted_points=cd_pts,
                available=True,
                note="Approximate occupancy/area proxy (occlusion not modeled).",
            )
        )
    else:
        missing.append("crowd_density")
        contributions.append(
            FeatureContribution(
                feature="crowd_density",
                raw_value=None,
                normalized_value=None,
                weight_max=cd_wmax,
                weighted_points=0.0,
                available=False,
                note="Unavailable (raw track_count alone is NOT crowd density).",
            )
        )

    # Situation-specific review gates, independent of detector confidence.
    if fv.event_type in {
        "zone_breach", "zone_intrusion", "intrusion", "restricted_area_presenc",
        "restricted_area_presence", "abandoned_object",
    }:
        reason_codes.append("REPORTED_EVENT_REVIEW")
        triggers.append("reported_event_requires_verification")
    if fv.event_type in _CROWD_EVENTS and fv.crowd_density_proxy is None:
        reason_codes.append("CROWD_MEASUREMENT_MISSING")
        triggers.append("missing_crowd_measurement")
    if is_crowd_24f and fv.reported_obstruction is True:
        reason_codes.append("CONGESTION_OBSTRUCTION_REPORTED")
        triggers.append("reported_congestion_or_obstruction")
    if (
        policy.dwell_gate_min_zone_risk is not None
        and fv.event_type == "perimeter_loitering"
        and fv.duration_sec >= policy.extended_duration_threshold_sec
        and fv.zone_risk_score is not None
        and fv.zone_risk_score >= policy.dwell_gate_min_zone_risk
    ):
        reason_codes.append("PROLONGED_DWELL_SENSITIVE_ZONE")
        triggers.append("prolonged_dwell_sensitive_zone")

    # Note: historical_crime_rate, historical_severity_rate, shooting_rate,
    # demographics, and LLM outputs are strictly excluded from scoring.
    total_score = round(
        min(100.0, max(0.0, sum(c.weighted_points for c in contributions))),
        2,
    )

    # Distinct analysis_completeness_score = fraction of policy weight backed by observed signals.
    available_weight = sum(c.weight_max for c in contributions if c.available)
    completeness_score = round(min(1.0, max(0.0, available_weight / 100.0)), 4)

    if (
        policy.gate_sparse_extended_coverage_lt is not None
        and completeness_score < policy.gate_sparse_extended_coverage_lt
        and fv.duration_sec >= policy.extended_duration_threshold_sec
    ):
        reason_codes.append("SPARSE_CONTEXT_EXTENDED_EVENT")
        triggers.append("sparse_context_extended_event")

    # Separate analysis_confidence heuristic (data-quality / completeness, NOT threat prob!)
    analysis_conf = float(fv.cv_detection_confidence)
    if not policy.remove_missing_zone_conf_penalty and fv.zone_risk_score is None:
        analysis_conf *= policy.missing_zone_config_conf_penalty
    analysis_conf = round(min(1.0, max(0.0, analysis_conf)), 4)

    if fv.cv_detection_confidence < policy.low_confidence_threshold:
        reason_codes.append("LOW_CV_CONFIDENCE")
        triggers.append("low_cv_detection_confidence")
    if analysis_conf < policy.low_confidence_threshold:
        triggers.append("low_analysis_confidence")
    if total_score >= policy.high_risk_threshold:
        reason_codes.append("HIGH_REVIEW_PRIORITY")
        triggers.append("score_at_or_above_high_risk_threshold")

    return (
        total_score,
        analysis_conf,
        completeness_score,
        contributions,
        reason_codes,
        missing,
        triggers,
        warnings,
    )


def score_feature_bundle(
    bundle: IncidentFeatureBundle,
    *,
    policy: ScoringPolicy = DEFAULT_PROVISIONAL_POLICY,
    location_conflict: bool = False,
) -> ThreatScoreResult:
    """Deterministically score an ``IncidentFeatureBundle`` (0.0..100.0).

    - Deduplicates repeated ``event_id`` entries so replays never inflate scores.
    - Forces ``human_review_required=True`` when CV observations are missing,
      scores >= 70.0, confidence < 0.6, or ``event_type`` is unrecognized.
    - When multiple unique events exist, selects the highest-priority event
      deterministically (tie-broken by ``event_id``) for exact additive
      explainability without summing duplicate risk across overlapping frames.
    """
    if not bundle.observations_available or not bundle.events:
        return ThreatScoreResult(
            policy_version=policy.version,
            threat_score=0.0,
            analysis_confidence=0.0,
            analysis_completeness_score=0.0,
            cv_detection_confidence=None,
            human_review_required=True,
            reason_codes=("MISSING_CV_OBSERVATIONS",),
            contributions=(),
            missing_features=(
                "event_type",
                "duration_sec",
                "detection_confidence",
                "zone_risk",
                "crowd_density",
                "multi_camera_confirmation",
                "lighting_risk",
            ),
            human_review_triggers=("missing_essential_cv_observations",),
            deduplicated_event_count=0,
            duplicate_event_ids=(),
            selected_event_id=None,
            is_calibrated_probability=False,
            warnings=(
                "Score 0.0 reflects MISSING CV OBSERVATIONS, NOT confirmed safety. "
                "Human review is mandatory.",
                *bundle.warnings,
            ),
        )

    # Deduplicate strictly by event_id (preserving first occurrence).
    seen: set[str] = set()
    unique_events: list[OperationalBehavioralFeatures] = []
    dup_ids: list[str] = []
    for ev in bundle.events:
        if ev.event_id in seen:
            dup_ids.append(ev.event_id)
            continue
        seen.add(ev.event_id)
        unique_events.append(ev)

    scored = [
        (ev, _score_single_event(ev, policy))
        for ev in unique_events
    ]
    # Deterministic selection: highest threat_score, tie-break by event_id ASC.
    best_ev, (
        score,
        analysis_conf,
        completeness_score,
        contributions,
        reason_codes,
        missing,
        triggers,
        warnings,
    ) = max(scored, key=lambda pair: (pair[1][0], -ord(pair[0].event_id[0]) if pair[0].event_id else 0, pair[0].event_id))

    # Preserve mandatory review triggers and key review reason codes across ALL
    # unique events in a batch — never let a higher-scoring event erase review
    # requirements from another valid event. Scores are NOT summed.
    _propagated_codes = frozenset(
        {
            "LOW_CV_CONFIDENCE",
            "UNKNOWN_EVENT_TYPE",
            "REPORTED_EVENT_REVIEW",
            "CROWD_MEASUREMENT_MISSING",
            "HIGH_DENSITY_CONTEXT",
            "ZONE_CONFIG_MISSING",
            "HIGH_REVIEW_PRIORITY",
            "PROLONGED_DWELL_SENSITIVE_ZONE",
            "SPARSE_CONTEXT_EXTENDED_EVENT",
            "CONGESTION_OBSTRUCTION_REPORTED",
        }
    )
    for other_ev, other_res in scored:
        if other_ev.event_id == best_ev.event_id:
            continue
        other_codes, _, other_triggers, _ = other_res[4], other_res[5], other_res[6], other_res[7]
        if other_triggers:
            triggers.extend(other_triggers)
            reason_codes.append("ADDITIONAL_EVENT_REVIEW_REQUIRED")
            for rc in other_codes:
                if rc in _propagated_codes:
                    reason_codes.append(rc)
            warnings.append(
                f"Non-selected event '{other_ev.event_id}' requires mandatory human review "
                f"({', '.join(dict.fromkeys(other_triggers))})."
            )

    if bundle.missing_observation_event_ids:
        reason_codes.append("MISSING_EVENT_OBSERVATIONS")
        triggers.append("missing_referenced_event_observations")
        warnings.append(
            f"Missing forwarded CV observations for referenced event_id(s): "
            f"{list(bundle.missing_observation_event_ids)}. Human review is mandatory."
        )

    if dup_ids:
        reason_codes.append("DUPLICATE_EVENT_ID_DEDUPED")
        warnings.append(
            f"Deduplicated {len(dup_ids)} duplicate event_id(s) before scoring."
        )
    if policy.gate_location_conflict and location_conflict:
        reason_codes.append("LOCATION_CONFLICT_DETECTED")
        triggers.append("location_conflict_requires_verification")
        warnings.append(
            "Conflicting camera, zone, or coordinate metadata detected; mandatory human review required."
        )

    # Deduplicate reason codes / triggers preserving deterministic order.
    dedup_codes = tuple(dict.fromkeys(reason_codes))
    dedup_triggers = tuple(dict.fromkeys(triggers))
    human_review = len(dedup_triggers) > 0

    return ThreatScoreResult(
        policy_version=policy.version,
        threat_score=score,
        analysis_confidence=analysis_conf,
        analysis_completeness_score=completeness_score,
        cv_detection_confidence=best_ev.cv_detection_confidence,
        human_review_required=human_review,
        reason_codes=dedup_codes,
        contributions=tuple(contributions),
        missing_features=tuple(missing),
        human_review_triggers=dedup_triggers,
        deduplicated_event_count=len(unique_events),
        duplicate_event_ids=tuple(dup_ids),
        selected_event_id=best_ev.event_id,
        is_calibrated_probability=False,
        warnings=tuple(dict.fromkeys(warnings)),
    )


def score_invalid_analysis(
    reason_code: str = "AI_INVALID_SCHEMA",
    *,
    policy: ScoringPolicy = DEFAULT_PROVISIONAL_POLICY,
    detail: str = "Invalid or unavailable AI/feature analysis; human review required.",
) -> ThreatScoreResult:
    """Safe deterministic result for invalid/failed analysis (never treated as safe)."""
    return ThreatScoreResult(
        policy_version=policy.version,
        threat_score=0.0,
        analysis_confidence=0.0,
        analysis_completeness_score=0.0,
        cv_detection_confidence=None,
        human_review_required=True,
        reason_codes=(reason_code,),
        contributions=(),
        missing_features=("all_observations",),
        human_review_triggers=("invalid_or_unavailable_analysis",),
        deduplicated_event_count=0,
        duplicate_event_ids=(),
        selected_event_id=None,
        is_calibrated_probability=False,
        warnings=(f"{detail} Score 0.0 does NOT mean confirmed safe.",),
    )


def format_score_basis(result: ThreatScoreResult) -> str:
    """Readable, deterministic calculation; no LLM-generated numbers or raw IDs."""
    if not result.contributions:
        return "Incident priority cannot be assessed from missing or invalid observations; the numeric value is not evidence of safety."
    labels = {
        "event_type": "event type", "duration_sec": "duration",
        "zone_risk": "zone sensitivity", "multi_camera_confirmation": "camera corroboration",
        "lighting_risk": "lighting context", "crowd_density": "crowd density",
    }
    observed = [
        f"{labels.get(c.feature, 'factor')} {c.weighted_points:g}/{c.weight_max:g}"
        for c in result.contributions if c.available
    ]
    unavailable = [labels.get(c.feature, "factor") for c in result.contributions if not c.available]
    text = (f"Review-priority calculation ({result.policy_version}): "
            + ", ".join(observed) + f" = {result.threat_score:g}/100. "
            + f"Observed scoring-weight coverage: {result.analysis_completeness_score:.0%}.")
    if unavailable:
        text += " Unavailable factors: " + ", ".join(unavailable) + "; not assumed safe."
    if result.human_review_required:
        text += " Human verification is required."
    return text


def combine_score_with_llm_narrative(
    score_result: ThreatScoreResult,
    narrative: Any,
    *,
    incident_id: str,
    model_name: str,
    system_prompt_version: str,
) -> dict[str, Any]:
    """Assemble canonical 10-field AIAnalyzeResponse dict without letting LLM alter scores.

    The LLM supplies ONLY ``summary``, ``explanation``, and ``recommended_review``.
    ``threat_score``, ``confidence``, ``reason_codes``, and ``human_review_required``
    are copied strictly from the immutable deterministic ``ThreatScoreResult``.
    """
    raw = narrative.model_dump() if hasattr(narrative, "model_dump") else dict(narrative)
    allowed_keys = {"summary", "explanation", "recommended_review"}
    extra_keys = sorted(set(raw.keys()) - allowed_keys)
    missing_keys = sorted(allowed_keys - set(raw.keys()))
    if extra_keys:
        raise ValueError(
            f"LLM narrative attempted to supply forbidden field(s): {extra_keys}."
        )
    if missing_keys:
        raise ValueError(
            f"LLM narrative missing required field(s): {missing_keys}."
        )
    for key in allowed_keys:
        val = raw[key]
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"LLM narrative field '{key}' must be a non-empty string.")
    return {
        "incident_id": incident_id,
        "model_name": model_name,
        "system_prompt_version": system_prompt_version,
        "summary": raw["summary"],
        "explanation": (raw["explanation"] + " " + format_score_basis(score_result)
                        if system_prompt_version in {"v1.2", "v1.3", "v1.4", "v1.5"} else raw["explanation"]),
        "recommended_review": raw["recommended_review"],
        "threat_score": score_result.threat_score,
        "confidence": score_result.analysis_confidence,
        "reason_codes": list(score_result.reason_codes),
        "human_review_required": score_result.human_review_required,
    }
