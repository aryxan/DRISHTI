"""Verified incident location resolver for DRISHTI /ai_service (Phase 22A/22B + 23).

STRICT FACTUALITY & PRIVACY GUARANTEES:
- NEVER fabricates addresses, landmarks, facility names, or coordinates.
- Strictly separates **camera installed location & camera GPS** from
  **incident position in FOV** and **independently verified incident GPS**.
- NEVER equates camera GPS coordinates with incident GPS coordinates.
- NEVER treats pixel coordinates as geographic latitude/longitude.
- Explicitly flags missing, invalid, partial, or conflicting location data
  across event payload, camera_context, approved config, and related cameras.
- Does NOT modify external API schemas or add public JSON fields.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import math
from typing import Any

from ai_service.schemas import AIAnalyzeRequest


def _clean_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _parse_coord(value: Any, *, min_val: float, max_val: float) -> tuple[float | None, bool]:
    """Return (coord_or_none, is_invalid_flag); rejects bool, NaN, Inf, out-of-range."""
    if value is None:
        return None, False
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, True
    f = float(value)
    if not math.isfinite(f) or not (min_val <= f <= max_val):
        return None, True
    return round(f, 6), False


def _extract_coord_pair(
    source: Mapping[str, Any],
    lat_key: str,
    lon_key: str,
    label_prefix: str,
    invalid_fields: list[str],
) -> tuple[float | None, float | None, bool]:
    lat_v, lat_bad = _parse_coord(source.get(lat_key), min_val=-90.0, max_val=90.0)
    lon_v, lon_bad = _parse_coord(source.get(lon_key), min_val=-180.0, max_val=180.0)
    if lat_bad:
        invalid_fields.append(lat_key if not label_prefix else f"{label_prefix}_{lat_key}")
    if lon_bad:
        invalid_fields.append(lon_key if not label_prefix else f"{label_prefix}_{lon_key}")
    valid = (lat_v is not None and lon_v is not None and not lat_bad and not lon_bad)
    if (lat_v is not None) != (lon_v is not None):
        invalid_fields.append("incomplete_coordinates" if not label_prefix else f"incomplete_{label_prefix}_coordinates")
        return None, None, False
    return (lat_v if valid else None), (lon_v if valid else None), valid


def resolve_verified_location(
    request: AIAnalyzeRequest,
    *,
    camera_location_map: Mapping[str, Mapping[str, Any]] | None = None,
    selected_observation: Mapping[str, Any] | None = None,
    all_observations: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Resolve strictly verified location metadata with explicit provenance & conflicts."""
    cam_ctx = request.camera_context if isinstance(request.camera_context, Mapping) else {}
    obs = selected_observation if isinstance(selected_observation, Mapping) else {}
    meta = request.metadata if isinstance(request.metadata, Mapping) else {}

    conflicts: list[str] = []
    invalid_fields: list[str] = []

    obs_cam = _clean_str(obs.get("camera_id"))
    top_cam = _clean_str(request.camera_id)
    ctx_cam = _clean_str(cam_ctx.get("camera_id"))
    cam_candidates = {c for c in (obs_cam, top_cam, ctx_cam) if c is not None}
    if len(cam_candidates) > 1:
        conflicts.append(f"camera_id mismatch across inputs: {sorted(cam_candidates)}")
    camera_id = obs_cam or top_cam or (ctx_cam if not conflicts else None)

    obs_zone = _clean_str(obs.get("zone_id"))
    top_zone = _clean_str(request.zone_id)
    ctx_zone = _clean_str(cam_ctx.get("zone_id"))
    zone_candidates = {z for z in (obs_zone, top_zone, ctx_zone) if z is not None}
    if len(zone_candidates) > 1:
        conflicts.append(f"zone_id mismatch across inputs: {sorted(zone_candidates)}")
    zone_id = obs_zone or top_zone or (ctx_zone if len(zone_candidates) <= 1 else None)

    # Approved operator-configured camera location registry (local config only; default empty).
    approved_entry: Mapping[str, Any] = {}
    if camera_id and camera_location_map and camera_id in camera_location_map:
        raw_entry = camera_location_map[camera_id]
        if isinstance(raw_entry, Mapping):
            approved_entry = raw_entry
            cfg_zone = _clean_str(approved_entry.get("zone_id"))
            if cfg_zone and zone_id and cfg_zone != zone_id:
                conflicts.append(
                    f"approved camera registry zone_id '{cfg_zone}' conflicts with event zone_id '{zone_id}'"
                )

    def _pick_verified(field: str) -> str | None:
        return _clean_str(approved_entry.get(field))

    camera_name = _pick_verified("camera_name")
    zone_name = _pick_verified("zone_name")
    facility_name = _pick_verified("facility_name")
    locality = _pick_verified("locality")
    street_address = _pick_verified("street_address")
    nearby_landmark = _pick_verified("nearby_landmark")
    is_synthetic_loc = bool(approved_entry.get("is_synthetic", False))

    # Camera installation coordinates (strictly distinct from incident coordinates!)
    cam_lat, cam_lon, cam_coords_valid = _extract_coord_pair(
        approved_entry, "latitude", "longitude", "", invalid_fields
    )

    # Detect conflicting camera coordinates if metadata explicitly supplies camera_latitude/camera_longitude
    if "camera_latitude" in meta or "camera_longitude" in meta:
        m_clat, m_clon, m_cvalid = _extract_coord_pair(meta, "camera_latitude", "camera_longitude", "camera", invalid_fields)
        if m_cvalid and cam_coords_valid and (
            abs((m_clat or 0.0) - (cam_lat or 0.0)) > 0.0005
            or abs((m_clon or 0.0) - (cam_lon or 0.0)) > 0.0005
        ):
            conflicts.append(
                f"camera coordinates conflict between registry ({cam_lat}, {cam_lon}) and metadata ({m_clat}, {m_clon})"
            )

    # Independently verified incident coordinates (NEVER copied from camera GPS or pixel coords!)
    inc_lat = inc_lon = None
    inc_coords_valid = False
    if meta.get("incident_coords_verified") is True and ("incident_latitude" in meta or "incident_longitude" in meta):
        inc_lat, inc_lon, inc_coords_valid = _extract_coord_pair(
            meta, "incident_latitude", "incident_longitude", "incident", invalid_fields
        )
    elif "incident_latitude" in meta or "incident_longitude" in meta:
        # Unverified incident GPS is validated for range/type but not promoted as verified incident coords
        _, _, _ = _extract_coord_pair(meta, "incident_latitude", "incident_longitude", "incident", invalid_fields)

    # Incident position within camera FOV is STRICTLY distinct from camera installed location.
    fov_pos = _clean_str(meta.get("fov_position") or meta.get("zone_subregion"))
    timestamp_iso = (
        _clean_str(obs.get("timestamp"))
        or (request.timestamp.isoformat() if request.timestamp is not None else None)
    )

    # Multiple related cameras (when verified multi-camera batch is supplied)
    related_cameras: list[str] = []
    if all_observations:
        seen_cams: set[str] = set()
        for other in all_observations:
            oc = _clean_str(other.get("camera_id"))
            if oc and oc != camera_id and oc not in seen_cams:
                seen_cams.add(oc)
                oname = None
                if camera_location_map and oc in camera_location_map:
                    oname = _clean_str(camera_location_map[oc].get("camera_name"))
                related_cameras.append(f"{oname} ({oc})" if oname else oc)

    installed_parts: list[str] = []
    if camera_name and camera_id:
        installed_parts.append(f"{camera_name} ({camera_id})")
    elif camera_id:
        installed_parts.append(camera_id)
    if zone_name and zone_id:
        installed_parts.append(f"{zone_name} ({zone_id})")
    elif zone_id:
        installed_parts.append(zone_id)
    for extra in (facility_name, street_address, locality):
        if extra:
            installed_parts.append(extra)
    if nearby_landmark:
        installed_parts.append(f"near {nearby_landmark}")
    if cam_coords_valid:
        installed_parts.append(f"coords {cam_lat}, {cam_lon}")

    if not camera_id and not zone_id:
        status = "missing"
    elif conflicts:
        status = "conflicting"
    elif invalid_fields:
        status = "partial_invalid"
    elif facility_name or street_address or locality or cam_coords_valid:
        status = "verified_full" if (facility_name and (street_address or locality) and cam_coords_valid) else "verified_partial"
    else:
        status = "id_only_no_geo_config"

    out: dict[str, Any] = {
        "location_status": status,
        "camera_installed_location": ", ".join(installed_parts) if installed_parts else "unavailable",
        "incident_position_in_fov": fov_pos or "not reported (camera installed location only)",
        "location_provenance": (
            "synthetic_approved_config"
            if (approved_entry and is_synthetic_loc)
            else ("approved_camera_config" if approved_entry else ("event_ids_only" if camera_id or zone_id else "unavailable"))
        ),
    }
    if camera_id:
        out["camera_id"] = camera_id
    if camera_name:
        out["camera_name"] = camera_name
    if zone_id:
        out["zone_id"] = zone_id
    if zone_name:
        out["zone_name"] = zone_name
    if facility_name:
        out["facility_name"] = facility_name
    if locality:
        out["locality"] = locality
    if street_address:
        out["street_address"] = street_address
    if nearby_landmark:
        out["nearby_landmark"] = nearby_landmark
    if cam_coords_valid:
        out["latitude"] = cam_lat
        out["longitude"] = cam_lon
        out["camera_coordinates_note"] = "camera installation coordinates (NOT exact incident GPS)"
    if inc_coords_valid:
        out["incident_latitude"] = inc_lat
        out["incident_longitude"] = inc_lon
    raw_surrounding = approved_entry.get("surrounding_features")
    surrounding_features: list[str] = []
    if isinstance(raw_surrounding, Sequence) and not isinstance(raw_surrounding, (str, bytes)):
        for sf in raw_surrounding:
            cleaned_sf = _clean_str(sf)
            if cleaned_sf and cleaned_sf not in surrounding_features:
                surrounding_features.append(cleaned_sf)

    if related_cameras:
        out["related_cameras"] = sorted(related_cameras)
    if surrounding_features:
        out["surrounding_features"] = surrounding_features
    raw_fc = approved_entry.get("facility_classification")
    if isinstance(raw_fc, str) and raw_fc.strip():
        out["facility_classification"] = raw_fc.strip().lower()
    if timestamp_iso:
        out["incident_timestamp"] = timestamp_iso
    if conflicts:
        out["location_conflicts"] = conflicts
    if invalid_fields:
        out["invalid_location_fields"] = invalid_fields
    return out
