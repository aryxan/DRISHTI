"""Operational behavioral feature builder for DRISHTI /ai_service (Phase 4C).

Strictly separates:
1. **Operational behavioral features** (``OperationalBehavioralFeatures``), derived
   exclusively from validated canonical ``CVEventIn`` observations and explicit
   operator configuration.
2. **Historical / offline macro research context** (``OfflineContextFeatures``),
   kept strictly outside individual event scoring and dangerousness inference.

Key guarantees:
- Zero changes to canonical external schemas (``CVEventIn``, ``AIAnalyzeRequest``,
  ``AIAnalyzeResponse``, ``OSINTContextItem``).
- Never infers ``event_type``, ``duration_sec``, ``confidence``, or actions from
  opaque ``event_ids``.
- Never fabricates missing CV observations or assumes unconfirmed metadata keys.
- Preserves strict distinction between ``cv_detection_confidence`` (raw
  uncalibrated detector score), AI output ``confidence``, ``statistical_anomaly_score``
  (rarity relative to baseline), and deterministic ``threat_score`` (Phase 5).
- Raw ``track_count`` alone is NOT ``crowd_density`` (requires calibrated zone area).
- Distinct ``camera_id``s alone are NOT ``multi_camera_confirmation`` (requires
  verified FOV overlap and temporal alignment).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
import math
from typing import Any, Literal

from ai_service.schemas import (
    AIAnalyzeRequest,
    CVEventIn,
    LOW_CONFIDENCE_THRESHOLD,
)

FeatureStatus = Literal[
    "available",
    "derived",
    "unavailable",
    "pending_config",
    "excluded_context_only",
]

# Provisional allowlist derived from README.md and Phase 3 fixtures.
# Must be updated once Diamond freezes the official CV event_type taxonomy.
PROVISIONAL_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "perimeter_loitering",
        "perimeter_proximity",
        "zone_breach",
        "zone_intrusion",
        "intrusion",
        "crowd_density",
        "abandoned_object",
        "restricted_area_presenc",
        "restricted_area_presence",
        "provisional_crowd_clustering",
    }
)

ALL_12_INTERNAL_FEATURES: tuple[str, ...] = (
    "event_type",
    "duration_sec",
    "detection_confidence",
    "zone_risk",
    "crowd_density",
    "vehicle_present",
    "multi_camera_confirmation",
    "anomaly_score",
    "historical_crime_rate",
    "historical_severity_rate",
    "shooting_rate",
    "lighting_risk",
)

# Default normalization cap for duration_sec (feature scaling only — NOT a scoring weight).
DEFAULT_DURATION_NORM_CAP_SEC: float = 300.0
DEFAULT_CORROBORATION_WINDOW_SEC: float = 60.0

# Explicit historical/offline macro research features kept isolated from runtime scoring.
OFFLINE_CONTEXT_ONLY_FEATURES: tuple[str, ...] = (
    "historical_crime_rate",
    "historical_severity_rate",
    "shooting_rate",
)


@dataclass(frozen=True)
class OfflineContextFeatures:
    """Macro historical research metrics — NEVER used for individual event scoring."""

    historical_crime_rate: float | None = None
    historical_severity_rate: float | None = None
    shooting_rate: float | None = None
    source_dataset: str | None = None
    scope_warning: str = (
        "CONTEXT_ONLY: Historical aggregate statistics must NEVER be attached to "
        "unrelated live cameras, individual events, or dangerousness scoring."
    )


@dataclass(frozen=True)
class OperationalBehavioralFeatures:
    """Validated operational feature vector derived from one canonical CVEventIn.

    Note: ``cv_detection_confidence`` is an uncalibrated detector score from the
    CV pipeline — distinct from AI output ``confidence``, ``statistical_anomaly_score``,
    and ``threat_score`` (which are NOT computed in Phase 4C).
    """

    event_id: str
    camera_id: str
    zone_id: str
    timestamp_iso: str
    event_type: str
    event_type_known: bool
    duration_sec: float
    duration_norm_0_1: float
    cv_detection_confidence: float
    low_cv_confidence_flag: bool
    zone_risk_tier: str | None
    zone_risk_score: float | None
    crowd_density_proxy: float | None
    vehicle_present: bool | None
    multi_camera_confirmation: bool | None
    corroborating_camera_ids: tuple[str, ...]
    lighting_risk_proxy: float | None
    statistical_anomaly_score: float | None
    feature_status: dict[str, FeatureStatus]
    missing_fields: tuple[str, ...]
    warnings: tuple[str, ...]
    reported_track_count: int | None = None
    reported_obstruction: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize internal feature vector cleanly (not an external API payload)."""
        return {
            "event_id": self.event_id,
            "camera_id": self.camera_id,
            "zone_id": self.zone_id,
            "timestamp": self.timestamp_iso,
            "event_type": self.event_type,
            "event_type_known": self.event_type_known,
            "duration_sec": self.duration_sec,
            "duration_norm_0_1": self.duration_norm_0_1,
            "cv_detection_confidence": self.cv_detection_confidence,
            "low_cv_confidence_flag": self.low_cv_confidence_flag,
            "zone_risk_tier": self.zone_risk_tier,
            "zone_risk_score": self.zone_risk_score,
            "crowd_density_proxy": self.crowd_density_proxy,
            "reported_track_count": self.reported_track_count,
            "vehicle_present": self.vehicle_present,
            "multi_camera_confirmation": self.multi_camera_confirmation,
            "corroborating_camera_ids": list(self.corroborating_camera_ids),
            "lighting_risk_proxy": self.lighting_risk_proxy,
            "statistical_anomaly_score": self.statistical_anomaly_score,
            "feature_status": dict(self.feature_status),
            "missing_fields": list(self.missing_fields),
            "warnings": list(self.warnings),
        }


@dataclass(frozen=True)
class IncidentFeatureBundle:
    """Feature bundle for one incident/request (operational features only)."""

    incident_id: str | None
    event_ids: tuple[str, ...]
    observations_available: bool
    events: tuple[OperationalBehavioralFeatures, ...]
    feature_status: dict[str, FeatureStatus]
    missing_observation_event_ids: tuple[str, ...]
    offline_context_excluded: Literal[True]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "incident_id": self.incident_id,
            "event_ids": list(self.event_ids),
            "observations_available": self.observations_available,
            "events": [e.to_dict() for e in self.events],
            "feature_status": dict(self.feature_status),
            "missing_observation_event_ids": list(self.missing_observation_event_ids),
            "offline_context_excluded": True,
            "warnings": list(self.warnings),
        }


def _extract_optional_track_count(metadata: Mapping[str, Any]) -> int | None:
    """Extract non-negative integer track_count only if explicitly present."""
    raw = metadata.get("track_count")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    if raw < 0 or (isinstance(raw, float) and (not math.isfinite(raw) or not raw.is_integer())):
        return None
    return int(raw)


def _extract_optional_vehicle_present(metadata: Mapping[str, Any]) -> bool | None:
    """Extract vehicle_present strictly if explicitly provided as a bool."""
    raw = metadata.get("vehicle_present")
    return raw if isinstance(raw, bool) else None


def _extract_optional_obstruction(metadata: Mapping[str, Any]) -> bool | None:
    """Extract explicit obstruction/congestion bool only (NEVER inferred from track_count)."""
    explicit = [
        metadata.get(key)
        for key in ("egress_blocked", "obstruction_reported", "verified_congestion")
        if isinstance(metadata.get(key), bool)
    ]
    if not explicit:
        return None
    return any(explicit)


def _extract_optional_lighting_proxy(
    metadata: Mapping[str, Any],
    lighting_risk_map: Mapping[str, float] | None,
) -> float | None:
    """Map explicit metadata.lighting string via operator table only (no guessing)."""
    raw = metadata.get("lighting")
    if not isinstance(raw, str) or not lighting_risk_map:
        return None
    score = lighting_risk_map.get(raw.strip().lower())
    if score is None or not (0.0 <= float(score) <= 1.0):
        return None
    return float(score)


def _build_single_event_features(
    event: CVEventIn,
    *,
    allowed_event_types: frozenset[str],
    duration_norm_cap_sec: float,
    zone_risk_map: Mapping[str, tuple[str, float]] | None,
    zone_area_sqm_map: Mapping[str, float] | None,
    lighting_risk_map: Mapping[str, float] | None,
    corroborating_camera_ids: tuple[str, ...],
    multi_cam_evaluated: bool,
) -> OperationalBehavioralFeatures:
    """Construct validated operational features for one canonical CVEventIn."""
    warnings: list[str] = []
    missing: list[str] = []
    status: dict[str, FeatureStatus] = {
        "historical_crime_rate": "excluded_context_only",
        "historical_severity_rate": "excluded_context_only",
        "shooting_rate": "excluded_context_only",
    }

    # 1. event_type (provisional allowlist check; never crash on unseen labels)
    event_type_known = event.event_type in allowed_event_types
    status["event_type"] = "available"
    if not event_type_known:
        warnings.append(
            f"Provisional event_type '{event.event_type}' is not in the configured allowlist; "
            "human review recommended."
        )

    # 2. duration_sec (objective elapsed duration + bounded [0, 1] scaled copy)
    duration_sec = float(event.duration_sec)
    duration_norm = round(min(1.0, max(0.0, duration_sec / duration_norm_cap_sec)), 6)
    status["duration_sec"] = "available"

    # 3. detection_confidence (uncalibrated CV detector score — NOT threat prob!)
    cv_conf = float(event.confidence)
    low_cv_conf = cv_conf < LOW_CONFIDENCE_THRESHOLD
    status["detection_confidence"] = "available"
    if low_cv_conf:
        warnings.append(
            f"CV detection_confidence ({cv_conf:.3f}) is below "
            f"{LOW_CONFIDENCE_THRESHOLD}; human review required."
        )

    # 4. zone_risk (explicit operator-configured lookup only; never assumed safe)
    zone_risk_tier: str | None = None
    zone_risk_score: float | None = None
    if zone_risk_map and event.zone_id in zone_risk_map:
        tier, score = zone_risk_map[event.zone_id]
        if not (0.0 <= float(score) <= 1.0):
            raise ValueError(f"zone_risk_map score for '{event.zone_id}' must be within [0.0, 1.0].")
        zone_risk_tier = str(tier)
        zone_risk_score = float(score)
        status["zone_risk"] = "available"
    else:
        status["zone_risk"] = "pending_config"
        missing.append("zone_risk")

    # 5. crowd_density (requires BOTH explicit track_count AND calibrated zone area)
    track_count = _extract_optional_track_count(event.metadata)
    zone_area = zone_area_sqm_map.get(event.zone_id) if zone_area_sqm_map else None
    crowd_density_proxy: float | None = None
    if track_count is not None and zone_area is not None and zone_area > 0:
        crowd_density_proxy = round(track_count / float(zone_area), 6)
        status["crowd_density"] = "derived"
        warnings.append(
            "crowd_density_proxy assumes uniform visibility; occlusion/FOV overlap not modeled."
        )
    else:
        status["crowd_density"] = "unavailable"
        missing.append("crowd_density")
        if track_count is not None and (zone_area is None or zone_area <= 0):
            warnings.append(
                "metadata.track_count present without calibrated zone_area_sqm; "
                "raw track_count is NOT treated as crowd_density."
            )

    # 6. vehicle_present (strictly opt-in metadata; never assumed False)
    vehicle_present = _extract_optional_vehicle_present(event.metadata)
    reported_obstruction = _extract_optional_obstruction(event.metadata)
    if vehicle_present is not None:
        status["vehicle_present"] = "available"
    else:
        status["vehicle_present"] = "unavailable"
        missing.append("vehicle_present")

    # 7. multi_camera_confirmation (FOV overlap + time-window alignment required)
    multi_cam_confirm: bool | None = None
    if multi_cam_evaluated:
        multi_cam_confirm = len(corroborating_camera_ids) > 0
        status["multi_camera_confirmation"] = "derived"
    else:
        status["multi_camera_confirmation"] = "unavailable"
        missing.append("multi_camera_confirmation")

    # 8. anomaly_score (always unavailable until approved real baseline exists)
    status["anomaly_score"] = "unavailable"
    missing.append("anomaly_score")

    # 9. lighting_risk (explicit metadata.lighting + operator map only)
    lighting_risk_proxy = _extract_optional_lighting_proxy(event.metadata, lighting_risk_map)
    if lighting_risk_proxy is not None:
        status["lighting_risk"] = "derived"
    else:
        status["lighting_risk"] = "unavailable"
        missing.append("lighting_risk")

    return OperationalBehavioralFeatures(
        event_id=event.event_id,
        camera_id=event.camera_id,
        zone_id=event.zone_id,
        timestamp_iso=event.timestamp.isoformat(),
        event_type=event.event_type,
        event_type_known=event_type_known,
        duration_sec=duration_sec,
        duration_norm_0_1=duration_norm,
        cv_detection_confidence=cv_conf,
        low_cv_confidence_flag=low_cv_conf,
        zone_risk_tier=zone_risk_tier,
        zone_risk_score=zone_risk_score,
        crowd_density_proxy=crowd_density_proxy,
        vehicle_present=vehicle_present,
        multi_camera_confirmation=multi_cam_confirm,
        corroborating_camera_ids=corroborating_camera_ids,
        lighting_risk_proxy=lighting_risk_proxy,
        statistical_anomaly_score=None,
        feature_status=status,
        missing_fields=tuple(missing),
        warnings=tuple(warnings),
        reported_track_count=track_count,
        reported_obstruction=reported_obstruction,
    )


def _find_corroborating_cameras(
    idx: int,
    events: Sequence[CVEventIn],
    *,
    camera_fov_groups: Mapping[str, frozenset[str]],
    verified_event_associations: frozenset[frozenset[str]],
    window_sec: float,
) -> tuple[str, ...]:
    """Find distinct cameras with verified event association, FOV overlap, and time sync.

    Overlapping FOV and timestamps alone are NOT sufficient for corroboration;
    the pair ``{target.event_id, other.event_id}`` must appear in
    ``verified_event_associations`` (confirmed by an upstream correlator/operator).
    """
    target = events[idx]
    target_groups = camera_fov_groups.get(target.camera_id)
    if not target_groups:
        return ()

    matched: set[str] = set()
    for j, other in enumerate(events):
        if j == idx or other.camera_id == target.camera_id:
            continue
        if frozenset((target.event_id, other.event_id)) not in verified_event_associations:
            continue
        other_groups = camera_fov_groups.get(other.camera_id)
        if not other_groups or not (target_groups & other_groups):
            continue
        delta = abs((other.timestamp - target.timestamp).total_seconds())
        if delta <= window_sec:
            matched.add(other.camera_id)
    return tuple(sorted(matched))


def build_features_from_cv_event(
    event: CVEventIn | dict[str, Any],
    *,
    incident_id: str | None = None,
    allowed_event_types: frozenset[str] = PROVISIONAL_EVENT_TYPES,
    duration_norm_cap_sec: float = DEFAULT_DURATION_NORM_CAP_SEC,
    zone_risk_map: Mapping[str, tuple[str, float]] | None = None,
    zone_area_sqm_map: Mapping[str, float] | None = None,
    lighting_risk_map: Mapping[str, float] | None = None,
) -> OperationalBehavioralFeatures:
    """Validate one canonical ``CVEventIn`` and build operational features."""
    if duration_norm_cap_sec <= 0:
        raise ValueError("duration_norm_cap_sec must be > 0.")
    validated = CVEventIn.model_validate(event.model_dump() if isinstance(event, CVEventIn) else event)
    return _build_single_event_features(
        validated,
        allowed_event_types=allowed_event_types,
        duration_norm_cap_sec=duration_norm_cap_sec,
        zone_risk_map=zone_risk_map,
        zone_area_sqm_map=zone_area_sqm_map,
        lighting_risk_map=lighting_risk_map,
        corroborating_camera_ids=(),
        multi_cam_evaluated=False,
    )


def build_features_from_cv_events(
    events: Sequence[CVEventIn | dict[str, Any]],
    *,
    incident_id: str | None = None,
    allowed_event_types: frozenset[str] = PROVISIONAL_EVENT_TYPES,
    duration_norm_cap_sec: float = DEFAULT_DURATION_NORM_CAP_SEC,
    zone_risk_map: Mapping[str, tuple[str, float]] | None = None,
    zone_area_sqm_map: Mapping[str, float] | None = None,
    lighting_risk_map: Mapping[str, float] | None = None,
    camera_fov_groups: Mapping[str, frozenset[str]] | None = None,
    verified_event_associations: Sequence[tuple[str, str]] | None = None,
    corroboration_window_sec: float = DEFAULT_CORROBORATION_WINDOW_SEC,
) -> IncidentFeatureBundle:
    """Build operational feature vectors for a batch of canonical ``CVEventIn`` records.

    ``multi_camera_confirmation`` is computed ONLY when ALL THREE hold:
    1. Explicit ``verified_event_associations`` confirm the two event IDs refer
       to the same incident/observation.
    2. Explicit ``camera_fov_groups`` confirm overlapping camera fields of view.
    3. Event timestamps fall within ``corroboration_window_sec``.

    Overlapping FOV and timestamps alone never confirm corroboration.
    """
    if duration_norm_cap_sec <= 0:
        raise ValueError("duration_norm_cap_sec must be > 0.")
    if corroboration_window_sec < 0:
        raise ValueError("corroboration_window_sec must be >= 0.")

    validated = [
        CVEventIn.model_validate(ev.model_dump() if isinstance(ev, CVEventIn) else ev)
        for ev in events
    ]
    if not validated:
        status: dict[str, FeatureStatus] = {
            name: ("excluded_context_only" if name in OFFLINE_CONTEXT_ONLY_FEATURES else "unavailable")
            for name in ALL_12_INTERNAL_FEATURES
        }
        return IncidentFeatureBundle(
            incident_id=incident_id,
            event_ids=(),
            observations_available=False,
            events=(),
            feature_status=status,
            missing_observation_event_ids=(),
            offline_context_excluded=True,
            warnings=("No CVEventIn observations provided.",),
        )

    assoc_set: frozenset[frozenset[str]] = frozenset(
        frozenset((a, b)) for a, b in (verified_event_associations or ()) if a != b
    )
    multi_cam_evaluated = (
        camera_fov_groups is not None
        and verified_event_associations is not None
        and len(validated) > 1
    )
    built: list[OperationalBehavioralFeatures] = []
    warnings: list[str] = []

    if len(validated) > 1 and not multi_cam_evaluated:
        warnings.append(
            "Multiple events provided without both verified camera_fov_groups and "
            "verified_event_associations; multi_camera_confirmation left unavailable "
            "(overlapping FOV/timestamps alone do not confirm corroboration)."
        )

    for idx, ev in enumerate(validated):
        corr = (
            _find_corroborating_cameras(
                idx,
                validated,
                camera_fov_groups=camera_fov_groups,
                verified_event_associations=assoc_set,
                window_sec=corroboration_window_sec,
            )
            if multi_cam_evaluated and camera_fov_groups is not None
            else ()
        )
        built.append(
            _build_single_event_features(
                ev,
                allowed_event_types=allowed_event_types,
                duration_norm_cap_sec=duration_norm_cap_sec,
                zone_risk_map=zone_risk_map,
                zone_area_sqm_map=zone_area_sqm_map,
                lighting_risk_map=lighting_risk_map,
                corroborating_camera_ids=corr,
                multi_cam_evaluated=multi_cam_evaluated,
            )
        )

    # Roll up bundle-level status conservatively.
    bundle_status: dict[str, FeatureStatus] = {}
    for feat in ALL_12_INTERNAL_FEATURES:
        if feat in OFFLINE_CONTEXT_ONLY_FEATURES:
            bundle_status[feat] = "excluded_context_only"
        else:
            vals = {b.feature_status[feat] for b in built}
            if "available" in vals:
                bundle_status[feat] = "available"
            elif "derived" in vals:
                bundle_status[feat] = "derived"
            elif "pending_config" in vals:
                bundle_status[feat] = "pending_config"
            else:
                bundle_status[feat] = "unavailable"

    return IncidentFeatureBundle(
        incident_id=incident_id,
        event_ids=tuple(ev.event_id for ev in validated),
        observations_available=True,
        events=tuple(built),
        feature_status=bundle_status,
        missing_observation_event_ids=(),
        offline_context_excluded=True,
        warnings=tuple(warnings),
    )


def build_features_from_ai_request(
    request: AIAnalyzeRequest | dict[str, Any],
    *,
    zone_risk_map: Mapping[str, tuple[str, float]] | None = None,
    zone_area_sqm_map: Mapping[str, float] | None = None,
    lighting_risk_map: Mapping[str, float] | None = None,
) -> IncidentFeatureBundle:
    """Adapt an ``AIAnalyzeRequest`` into an ``IncidentFeatureBundle``.

    Extracts and validates canonical ``CVEventIn`` observations from the
    enriched top-level fields (or ``camera_context`` when present) via
    ``build_features_from_cv_events(...)``. Only falls back to
    ``observations_available=False`` when CV observations are genuinely absent;
    never infers event details from opaque ``event_ids``.
    """
    validated = AIAnalyzeRequest.model_validate(
        request.model_dump() if isinstance(request, AIAnalyzeRequest) else request
    )
    dedup_event_ids = tuple(dict.fromkeys(validated.event_ids))
    cam_ctx = validated.camera_context if isinstance(validated.camera_context, Mapping) else {}

    def _pick(field: str) -> Any:
        top_val = getattr(validated, field)
        if top_val is not None:
            return top_val
        return cam_ctx.get(field)

    event_id = _pick("event_id") or (dedup_event_ids[0] if len(dedup_event_ids) == 1 else None)
    camera_id = _pick("camera_id")
    zone_id = _pick("zone_id")
    event_type = _pick("event_type")
    timestamp = _pick("timestamp")
    duration_sec = _pick("duration_sec")
    confidence = _pick("confidence")
    evidence_uri = _pick("evidence_uri")
    evidence_sha256 = _pick("evidence_sha256")
    metadata = (
        validated.metadata
        if validated.metadata
        else (cam_ctx.get("metadata") if isinstance(cam_ctx.get("metadata"), dict) else {})
    )

    required_values = (
        event_id,
        camera_id,
        zone_id,
        event_type,
        timestamp,
        duration_sec,
        confidence,
        evidence_uri,
        evidence_sha256,
    )
    if all(v is not None for v in required_values):
        cv_payload = {
            "event_id": event_id,
            "camera_id": camera_id,
            "zone_id": zone_id,
            "event_type": event_type,
            "timestamp": timestamp,
            "duration_sec": duration_sec,
            "confidence": confidence,
            "evidence_uri": evidence_uri,
            "evidence_sha256": evidence_sha256,
            "metadata": metadata or {},
        }
        bundle = build_features_from_cv_events(
            [cv_payload],
            incident_id=validated.incident_id,
            zone_risk_map=zone_risk_map,
            zone_area_sqm_map=zone_area_sqm_map,
            lighting_risk_map=lighting_risk_map,
        )
        all_requested_ids = tuple(dict.fromkeys((*dedup_event_ids, str(event_id))))
        missing_obs_ids = tuple(eid for eid in dedup_event_ids if eid != str(event_id))
        if missing_obs_ids:
            extra_warning = (
                f"Referenced event_id(s) without forwarded CV observations: {list(missing_obs_ids)}. "
                "Human review is required; no missing event details were fabricated."
            )
            return replace(
                bundle,
                event_ids=all_requested_ids,
                missing_observation_event_ids=missing_obs_ids,
                warnings=(*bundle.warnings, extra_warning),
            )
        return bundle

    status: dict[str, FeatureStatus] = {
        name: ("excluded_context_only" if name in OFFLINE_CONTEXT_ONLY_FEATURES else "unavailable")
        for name in ALL_12_INTERNAL_FEATURES
    }
    warnings = [
        "AIAnalyzeRequest does not carry complete CV observations (event_type, "
        "duration_sec, CV confidence, camera_id, zone_id, evidence_uri, evidence_sha256). "
        "No values were fabricated or inferred from event_ids.",
    ]
    if not validated.camera_context:
        warnings.append("camera_context is empty (no camera_id or zone_id provided).")

    return IncidentFeatureBundle(
        incident_id=validated.incident_id,
        event_ids=dedup_event_ids,
        observations_available=False,
        events=(),
        feature_status=status,
        missing_observation_event_ids=dedup_event_ids,
        offline_context_excluded=True,
        warnings=tuple(warnings),
    )
