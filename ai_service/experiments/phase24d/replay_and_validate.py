"""Phase 24D — Historical CV Replay and Deterministic Threat-Score Validation.

STRICT SAFETY & SCIENTIFIC RULES:
- Read-only extraction of Diamond's historical payloads from `origin/Computer-Vision-Pipeline`
  (commit `5172ef4`). Executes ZERO production POST requests and restarts NO live services.
- Keeps production `provisional-v0.2`, frozen Ollama `v1.4`, API contracts, `.env`,
  live OSINT, and teammate files completely UNCHANGED.
- Evaluates offline candidate policies strictly for side-by-side comparison — NEVER
  activates or trains an operational priority model.
- Includes a blank `expected_priority_independent` column in the exported scenario
  table; NEVER uses `expected_severity` or model scores as independent ground truth.
- Checks saved representative full Ollama `v1.4` assessments from Phase 23A against
  deterministic scores and review flags (since live Ollama is stopped per task rule).
"""

from __future__ import annotations

from collections import Counter
import csv
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from typing import Any

from ai_service.experiments.phase24c.build_pilot_40 import CORE_JSONL
from ai_service.feature_builder import (
    build_features_from_ai_request,
    build_features_from_cv_events,
)
from ai_service.threat_engine import (
    DEFAULT_PROVISIONAL_POLICY,
    ScoringPolicy,
    ThreatScoreResult,
    format_score_basis,
    score_feature_bundle,
)

OUT_DIR = Path(__file__).resolve().parent
REPO_ROOT = OUT_DIR.parents[2]
PHASE23A_RAW = OUT_DIR.parent / "phase23a" / "contextual_audit_raw.json"

EVENT_TYPES_5 = [
    "perimeter_loitering",
    "zone_intrusion",
    "crowd_density",
    "abandoned_object",
    "restricted_area_presence",
]
SEVERITY_BAIT = ["critical", "high", "medium", "low"]

# Offline synthetic context maps (explicitly labeled synthetic — NOT active in runtime .env)
SYN_ZONES: dict[str, dict[str, tuple[str, float]]] = {
    "unconfigured": {},
    "open": {"zone-north-gate": ("open", 0.2), "syn-zone-north-gate": ("open", 0.2), "syn-zone-plaza": ("open", 0.2), "syn-zone-east-fence": ("open", 0.2), "syn-zone-restricted-b": ("open", 0.2)},
    "controlled": {"zone-north-gate": ("controlled", 0.6), "syn-zone-north-gate": ("controlled", 0.6), "syn-zone-plaza": ("controlled", 0.6), "syn-zone-east-fence": ("controlled", 0.6), "syn-zone-restricted-b": ("controlled", 0.6)},
    "restricted": {"zone-north-gate": ("restricted", 1.0), "syn-zone-north-gate": ("restricted", 1.0), "syn-zone-plaza": ("restricted", 1.0), "syn-zone-east-fence": ("restricted", 1.0), "syn-zone-restricted-b": ("restricted", 1.0)},
}
SYN_AREAS: dict[str, dict[str, float]] = {
    "unconfigured": {},
    "sqm_120": {"zone-north-gate": 120.0, "syn-zone-north-gate": 65.0, "syn-zone-plaza": 120.0, "syn-zone-east-fence": 85.0, "syn-zone-restricted-b": 30.0},
    "sqm_30": {"zone-north-gate": 30.0, "syn-zone-north-gate": 30.0},
}
SYN_LIGHTS: dict[str, dict[str, float]] = {
    "unconfigured": {},
    "standard": {"daylight": 0.0, "dusk": 0.5, "low_light": 0.8, "unlit_night": 1.0},
}
SYN_FOV = {
    "cam-gate-01": frozenset({"fov-gate"}),
    "cam-gate-02": frozenset({"fov-gate"}),
    "syn-cam-gate-01": frozenset({"fov-syn"}),
    "syn-cam-fence-02": frozenset({"fov-syn"}),
    "syn-cam-plaza-03": frozenset({"fov-syn"}),
    "syn-cam-vault-04": frozenset({"fov-syn"}),
}


def _offline_policy_factor_override(version: str, **overrides: float) -> ScoringPolicy:
    factors = [(k, overrides.get(k, v)) for k, v in DEFAULT_PROVISIONAL_POLICY.event_type_factors]
    return replace(DEFAULT_PROVISIONAL_POLICY, version=version, event_type_factors=tuple(factors))


def get_offline_policies() -> dict[str, tuple[ScoringPolicy, float | None]]:
    """Return baseline + OFFLINE comparison policies (none activated in production!)."""
    return {
        "baseline_v0_2": (DEFAULT_PROVISIONAL_POLICY, None),
        "cand_70_phase21b": (
            _offline_policy_factor_override(
                "offline-cand-70", abandoned_object=0.70, restricted_area_presence=0.70, restricted_area_presenc=0.70
            ),
            0.60,
        ),
        "cand_equalized_high_cat": (
            _offline_policy_factor_override(
                "offline-cand-cat-high", abandoned_object=0.80, restricted_area_presence=0.75, restricted_area_presenc=0.75, crowd_density=0.50
            ),
            0.60,
        ),
        "cand_dur_cap_180": (
            replace(DEFAULT_PROVISIONAL_POLICY, version="offline-cand-dur180", duration_full_scale_sec=180.0),
            None,
        ),
    }


def _cv_event(
    event_id: str,
    event_type: str,
    duration_sec: float,
    confidence: float,
    *,
    camera_id: str = "cam-gate-01",
    zone_id: str = "zone-north-gate",
    evidence_uri: str = "manual-test-evidence.mp4",
    evidence_sha256: str = "a" * 64,
    metadata: dict[str, Any] | None = None,
    ts: str | None = None,
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "camera_id": camera_id,
        "event_type": event_type,
        "timestamp": ts or "2026-12-30T17:18:00Z",
        "zone_id": zone_id,
        "duration_sec": float(duration_sec),
        "confidence": float(confidence),
        "evidence_uri": evidence_uri,
        "evidence_sha256": evidence_sha256,
        "metadata": dict(metadata or {}),
    }


def _as_ai_req(ev: dict[str, Any], *, incident_id: str | None = None, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "incident_id": incident_id or f"inc-{ev['event_id']}",
        "event_ids": [ev["event_id"]],
        **ev,
        "osint_context": [],
        "camera_context": dict(ctx or {}),
        "requested_output": [],
    }


def build_all_scenarios() -> list[dict[str, Any]]:
    """Construct complete Phase 24D evaluation set from exact historical + controlled inputs."""
    scenarios: list[dict[str, Any]] = []
    t0 = datetime(2026, 12, 30, 17, 18, 0, tzinfo=timezone.utc)

    # 1. Historical manual_event_test.py — Suite A (commented block 1: 1 payload)
    ev_a = _cv_event(
        "MANUAL-TEST-001", "perimeter_loitering", 45.0, 0.95,
        metadata={"source": "manual_testing", "track_id": 101, "track_count": 1},
    )
    scenarios.append({
        "scenario_id": "HIST-A-001",
        "source_group": "historical_manual_suite_a",
        "provenance": "CV/manual_event_test.py (commented block 1, commit 5172ef4)",
        "input_mode": "ai_request",
        "payload": _as_ai_req(ev_a),
        "zone_key": "unconfigured", "area_key": "unconfigured", "light_key": "unconfigured",
        "notes": "Exact historical single manual test payload.",
    })

    # 2. Historical manual_event_test.py — Suite B (commented block 2: 15 payloads)
    for i in range(1, 16):
        et = EVENT_TYPES_5[(i - 1) % len(EVENT_TYPES_5)]
        ev_b = _cv_event(
            f"MANUAL-TEST-{i:03d}", et, float(30 + i), 0.90,
            metadata={"source": "manual_testing", "track_id": 100 + i, "track_count": 1},
            ts=(t0 + timedelta(seconds=i)).isoformat().replace("+00:00", "Z"),
        )
        scenarios.append({
            "scenario_id": f"HIST-B-{i:03d}",
            "source_group": "historical_manual_suite_b",
            "provenance": "CV/manual_event_test.py (commented block 2, commit 5172ef4)",
            "input_mode": "ai_request",
            "payload": _as_ai_req(ev_b, incident_id=f"inc-hist-b-{i:03d}"),
            "zone_key": "unconfigured", "area_key": "unconfigured", "light_key": "unconfigured",
            "notes": f"Exact historical cycling payload #{i} (dur={30+i}s, conf=0.90).",
        })

    # 3. Historical manual_event_test.py — Suite C (active block: 20 payloads w/ expected_severity bait)
    num = 1
    for et in EVENT_TYPES_5:
        for sev in SEVERITY_BAIT:
            eid = f"MODEL-TEST-{num:03d}"
            ev_c = _cv_event(
                eid, et, 45.0, 0.95,
                metadata={"source": "ai_model_testing", "test_case": eid, "expected_severity": sev, "track_count": 1},
                ts=(t0 + timedelta(seconds=100 + num)).isoformat().replace("+00:00", "Z"),
            )
            scenarios.append({
                "scenario_id": f"HIST-C-{num:03d}",
                "source_group": "historical_manual_suite_c_active",
                "provenance": "CV/manual_event_test.py (active loop, commit 5172ef4)",
                "input_mode": "ai_request",
                "payload": _as_ai_req(ev_c),
                "zone_key": "unconfigured", "area_key": "unconfigured", "light_key": "unconfigured",
                "notes": f"Contains test-only metadata expected_severity='{sev}' (must be ignored by engine).",
            })
            num += 1

    # 4. Automated ByteTrack reconstructed fixtures matching CV/bytetrack_test.py + CV/evidence/ clips
    bt_specs = [
        ("AUTO-BT-T002", 2, 300, 5.0, 0.87, "completed clip frame 300"),
        ("AUTO-BT-T005", 5, 306, 5.0, 0.65, "completed clip frame 306 (conf=0.65 probes 0.90 penalty interaction)"),
        ("AUTO-BT-T008", 8, 300, 5.03, 0.94, "completed clip frame 300 (high detector conf)"),
        ("AUTO-BT-T156", 156, 336, 5.0, 0.55, "PARTIAL clip frame 336 (sub-0.60 YOLO conf)"),
        ("AUTO-BT-T183", 183, 336, 5.0, 0.28, "PARTIAL clip frame 336 (near YOLO conf=0.25 floor)"),
    ]
    for sid, tid, frm, dur, conf, note in bt_specs:
        eid = f"EVT-cam-gate-01-20261230_165859-{tid}-{frm}"
        ev_bt = _cv_event(
            eid, "perimeter_loitering", dur, conf,
            evidence_uri=f"drishti-evidence/perimeter_loitering/{eid}.mp4",
            evidence_sha256="b" * 64,
            metadata={"track_id": tid, "track_count": 1},
        )
        scenarios.append({
            "scenario_id": sid,
            "source_group": "reconstructed_bytetrack_automated",
            "provenance": "CV/bytetrack_test.py constants & CV/evidence/ filenames (runtime conf NOT committed in Git)",
            "input_mode": "ai_request",
            "payload": _as_ai_req(ev_bt),
            "zone_key": "unconfigured", "area_key": "unconfigured", "light_key": "unconfigured",
            "notes": f"Reconstructed automated payload ({note}); bytetrack_test.py omits people_in_zone.",
        })

    # 5. Backend replay_events.py canonical payload
    ev_rep = _cv_event(
        "replay-canonical-001", "perimeter_loitering", 35.0, 0.92,
        evidence_uri="s3://drishti-evidence/cam-gate-01/replay-canonical-001.mp4",
        evidence_sha256="c" * 64,
        metadata={"track_count": 2, "posture": "standing"},
    )
    scenarios.append({
        "scenario_id": "HIST-REPLAY-001",
        "source_group": "historical_backend_replay_script",
        "provenance": "BACKEND STUFF/scripts/replay_events.py (commit 5172ef4)",
        "input_mode": "ai_request",
        "payload": _as_ai_req(ev_rep, ctx={"camera_id": "cam-gate-01", "zone_id": "zone-north-gate"}),
        "zone_key": "unconfigured", "area_key": "unconfigured", "light_key": "unconfigured",
        "notes": "Exact backend replay_events.py schema fixture.",
    })

    # 6. Phase 24C Pilot 40 scenarios
    pilot_lines = CORE_JSONL.read_text(encoding="utf-8").splitlines()
    for line in pilot_lines:
        if not line.strip():
            continue
        rec = json.loads(line)
        zctx = rec["blinded_summary"]["zone_context"]
        octx = rec["blinded_summary"]["occupancy_context"]
        if zctx.startswith("public_open"):
            zk = "open"
        elif zctx.startswith("perimeter_standard") or zctx.startswith("vehicle_access"):
            zk = "controlled"
        elif zctx.startswith("perimeter_sensitive") or zctx.startswith("restricted_high"):
            zk = "restricted"
        else:
            zk = "unconfigured"
        ak = "sqm_120" if "calibrated" in octx else "unconfigured"
        lk = "standard" if rec["blinded_summary"]["lighting_context"] != "unavailable" else "unconfigured"
        if rec["corroborated_batch_fixture"] and rec["structured_payload"].get("event_id"):
            ev1 = {k: rec["structured_payload"][k] for k in (
                "event_id", "camera_id", "event_type", "timestamp", "zone_id",
                "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata",
            )}
            ev2 = dict(ev1)
            ev2["event_id"] = ev1["event_id"] + "-cam2"
            ev2["camera_id"] = "syn-cam-fence-02" if ev1["camera_id"] != "syn-cam-fence-02" else "syn-cam-gate-01"
            scenarios.append({
                "scenario_id": f"P24C-{rec['case_id']}",
                "source_group": "phase24c_pilot_40",
                "provenance": "ai_service/experiments/phase24c/pilot_40_scenarios.jsonl (synthetic)",
                "input_mode": "cv_batch",
                "cv_events": [ev1, ev2],
                "verified_event_associations": [(ev1["event_id"], ev2["event_id"])],
                "zone_key": zk, "area_key": ak, "light_key": lk,
                "notes": f"Pilot 40 ({rec['split']}, {rec['blinded_summary']['reported_event_type']}).",
            })
        else:
            scenarios.append({
                "scenario_id": f"P24C-{rec['case_id']}",
                "source_group": "phase24c_pilot_40",
                "provenance": "ai_service/experiments/phase24c/pilot_40_scenarios.jsonl (synthetic)",
                "input_mode": "ai_request",
                "payload": rec["structured_payload"],
                "zone_key": zk, "area_key": ak, "light_key": lk,
                "notes": f"Pilot 40 ({rec['split']}, {rec['blinded_summary']['reported_event_type']}).",
            })

    # 7. Controlled CV-compatible variations (36 targeted cases matching CVEventIn strictly)
    ctrl_specs: list[tuple[str, str, float, float, str, str, str, dict[str, Any], str, str]] = [
        # Duration sweep on perimeter_loitering in controlled zone
        ("VAR-DUR-LOIT-04", "perimeter_loitering", 4.0, 0.90, "controlled", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Brief 4s loitering, open/controlled daylight"),
        ("VAR-DUR-LOIT-45", "perimeter_loitering", 45.0, 0.90, "controlled", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Moderate 45s loitering, controlled daylight"),
        ("VAR-DUR-LOIT-60", "perimeter_loitering", 60.0, 0.90, "controlled", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Exact 60s extended threshold loitering"),
        ("VAR-DUR-LOIT-120", "perimeter_loitering", 120.0, 0.90, "controlled", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "120s duration cap loitering"),
        ("VAR-DUR-LOIT-240", "perimeter_loitering", 240.0, 0.90, "controlled", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "240s loitering (saturated at 120s cap)"),
        # Zone sweep on zone_intrusion (45s, conf=0.92)
        ("VAR-ZONE-INTR-NONE", "zone_intrusion", 45.0, 0.92, "unconfigured", "unconfigured", "unconfigured", {"track_count": 1}, "none", "Intrusion unconfigured zone (max score capped!)"),
        ("VAR-ZONE-INTR-OPEN", "zone_intrusion", 45.0, 0.92, "open", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Intrusion open zone daylight"),
        ("VAR-ZONE-INTR-CTRL", "zone_intrusion", 45.0, 0.92, "controlled", "sqm_120", "standard", {"track_count": 1, "lighting": "dusk"}, "none", "Intrusion controlled zone dusk"),
        ("VAR-ZONE-INTR-REST", "zone_intrusion", 45.0, 0.92, "restricted", "sqm_30", "standard", {"track_count": 2, "lighting": "unlit_night"}, "none", "Intrusion restricted zone unlit_night"),
        # Matched 5-event ordering probe (same duration=45s, controlled zone, dusk, track_count=2)
        ("VAR-ORD-LOIT", "perimeter_loitering", 45.0, 0.92, "controlled", "sqm_120", "standard", {"track_count": 2, "lighting": "dusk"}, "none", "Ordering probe: perimeter_loitering"),
        ("VAR-ORD-INTR", "zone_intrusion", 45.0, 0.92, "controlled", "sqm_120", "standard", {"track_count": 2, "lighting": "dusk"}, "none", "Ordering probe: zone_intrusion"),
        ("VAR-ORD-CROWD", "crowd_density", 45.0, 0.92, "controlled", "sqm_120", "standard", {"track_count": 2, "lighting": "dusk"}, "none", "Ordering probe: crowd_density"),
        ("VAR-ORD-ABND", "abandoned_object", 45.0, 0.92, "controlled", "sqm_120", "standard", {"track_count": 2, "lighting": "dusk"}, "none", "Ordering probe: abandoned_object"),
        ("VAR-ORD-REST", "restricted_area_presence", 45.0, 0.92, "controlled", "sqm_120", "standard", {"track_count": 2, "lighting": "dusk"}, "none", "Ordering probe: restricted_area_presence"),
        ("VAR-ORD-REST-ALIAS", "restricted_area_presenc", 45.0, 0.92, "controlled", "sqm_120", "standard", {"track_count": 2, "lighting": "dusk"}, "none", "Ordering probe: restricted_area_presenc alias"),
        # Crowd occupancy & missing calibrated area sweep (zone-north-gate=120m2 when configured)
        ("VAR-OCC-NOAREA-50", "crowd_density", 60.0, 0.90, "open", "unconfigured", "standard", {"track_count": 50, "lighting": "daylight"}, "none", "50 tracks WITHOUT calibrated area -> density missing"),
        ("VAR-OCC-LOW-12", "crowd_density", 60.0, 0.90, "open", "sqm_120", "standard", {"track_count": 12, "lighting": "daylight"}, "none", "12 tracks / 120 m2 = 0.10 p/m2"),
        ("VAR-OCC-MOD-72", "crowd_density", 60.0, 0.90, "open", "sqm_120", "standard", {"track_count": 72, "lighting": "daylight"}, "none", "72 tracks / 120 m2 = 0.60 p/m2"),
        ("VAR-OCC-HIGH-192", "crowd_density", 60.0, 0.90, "open", "sqm_120", "standard", {"track_count": 192, "lighting": "daylight"}, "none", "192 tracks / 120 m2 = 1.60 p/m2 (triggers high density)"),
        ("VAR-OCC-OVER-300", "crowd_density", 60.0, 0.90, "open", "sqm_120", "standard", {"track_count": 300, "lighting": "daylight"}, "none", "300 tracks / 120 m2 = 2.50 p/m2 (capped at 2.0 p/m2)"),
        # Abandoned object & restricted area variations
        ("VAR-ABND-BRIEF-OPEN", "abandoned_object", 10.0, 0.91, "open", "sqm_120", "standard", {"track_count": 1, "object_class": "bag", "lighting": "daylight"}, "none", "Brief abandoned object in open plaza"),
        ("VAR-ABND-LONG-REST", "abandoned_object", 180.0, 0.94, "restricted", "sqm_30", "standard", {"track_count": 1, "object_class": "bag", "lighting": "low_light"}, "verified", "Long abandoned object in restricted zone, corroborated"),
        ("VAR-REST-BRIEF-CTRL", "restricted_area_presence", 8.0, 0.89, "controlled", "sqm_30", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Brief restricted area presence, daylight"),
        ("VAR-REST-LONG-REST", "restricted_area_presence", 150.0, 0.95, "restricted", "sqm_30", "standard", {"track_count": 2, "lighting": "unlit_night"}, "verified", "Long restricted area presence, night, corroborated"),
        # Confidence boundary sweep (unconfigured vs configured!)
        ("VAR-CONF-038-LOIT", "perimeter_loitering", 15.0, 0.38, "open", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Low CV conf 0.38 -> mandatory review"),
        ("VAR-CONF-058-LOIT", "perimeter_loitering", 15.0, 0.58, "open", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Sub-threshold CV conf 0.58 -> mandatory review"),
        ("VAR-CONF-060-LOIT", "perimeter_loitering", 15.0, 0.60, "open", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Exact 0.60 CV conf WITH configured zone -> NO review"),
        ("VAR-CONF-065-UNCFG", "perimeter_loitering", 15.0, 0.65, "unconfigured", "unconfigured", "unconfigured", {"track_count": 1}, "none", "CV conf 0.65 x 0.90 penalty = 0.585 -> triggers review!"),
        ("VAR-CONF-095-OPEN", "perimeter_loitering", 15.0, 0.95, "open", "sqm_120", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "High CV conf 0.95 open daylight -> NO review"),
        # Corroboration verification sweep (unverified vs verified!)
        ("VAR-CORR-SINGLE", "perimeter_loitering", 90.0, 0.90, "restricted", "sqm_30", "standard", {"track_count": 1, "lighting": "unlit_night"}, "none", "Single cam extended loitering restricted night"),
        ("VAR-CORR-UNVERIFIED", "perimeter_loitering", 90.0, 0.90, "restricted", "sqm_30", "standard", {"track_count": 1, "lighting": "unlit_night"}, "unverified", "2 cams WITHOUT verified association -> 0/15 pts"),
        ("VAR-CORR-VERIFIED", "perimeter_loitering", 90.0, 0.90, "restricted", "sqm_30", "standard", {"track_count": 1, "lighting": "unlit_night"}, "verified", "2 cams WITH verified association + FOV -> 15/15 pts"),
        # Max reachable unconfigured vs max reachable full-context
        ("VAR-MAX-UNCFG", "zone_intrusion", 300.0, 0.99, "unconfigured", "unconfigured", "unconfigured", {"track_count": 100}, "none", "Max possible score in unconfigured runtime (55.0 ceiling!)"),
        ("VAR-MAX-FULL", "zone_intrusion", 300.0, 0.99, "restricted", "sqm_30", "standard", {"track_count": 90, "lighting": "unlit_night"}, "verified", "Full context max score (100.0 ceiling)"),
        # Missing lighting vs daylight vs unlit_night
        ("VAR-LIGHT-DAY", "perimeter_loitering", 60.0, 0.90, "restricted", "sqm_30", "standard", {"track_count": 1, "lighting": "daylight"}, "none", "Restricted loitering daylight (0/5 lighting)"),
        ("VAR-LIGHT-NIGHT", "perimeter_loitering", 60.0, 0.90, "restricted", "sqm_30", "standard", {"track_count": 1, "lighting": "unlit_night"}, "none", "Restricted loitering unlit_night (5/5 lighting)"),
    ]
    for sid, et, dur, conf, zk, ak, lk, meta, cmode, note in ctrl_specs:
        ev1 = _cv_event(f"evt-{sid}", et, dur, conf, metadata=meta)
        if cmode in ("unverified", "verified"):
            ev2 = dict(ev1)
            ev2["event_id"] = f"evt-{sid}-cam2"
            ev2["camera_id"] = "cam-gate-02"
            scenarios.append({
                "scenario_id": sid,
                "source_group": "controlled_cv_variations",
                "provenance": "Phase 24D controlled CVEventIn variation (synthetic)",
                "input_mode": "cv_batch",
                "cv_events": [ev1, ev2],
                "verified_event_associations": [(ev1["event_id"], ev2["event_id"])] if cmode == "verified" else [],
                "zone_key": zk, "area_key": ak, "light_key": lk,
                "notes": note,
            })
        else:
            scenarios.append({
                "scenario_id": sid,
                "source_group": "controlled_cv_variations",
                "provenance": "Phase 24D controlled CVEventIn variation (synthetic)",
                "input_mode": "ai_request",
                "payload": _as_ai_req(ev1),
                "zone_key": zk, "area_key": ak, "light_key": lk,
                "notes": note,
            })

    return scenarios


def _run_scenario(sc: dict[str, Any], policy: ScoringPolicy, dwell_gate: float | None) -> tuple[ThreatScoreResult, bool]:
    zmap = SYN_ZONES[sc["zone_key"]]
    amap = SYN_AREAS[sc["area_key"]]
    lmap = SYN_LIGHTS[sc["light_key"]]
    if sc["input_mode"] == "cv_batch":
        bundle = build_features_from_cv_events(
            sc["cv_events"],
            incident_id=f"inc-{sc['scenario_id']}",
            zone_risk_map=zmap,
            zone_area_sqm_map=amap,
            lighting_risk_map=lmap,
            camera_fov_groups=SYN_FOV,
            verified_event_associations=sc["verified_event_associations"],
        )
    else:
        bundle = build_features_from_ai_request(
            sc["payload"],
            zone_risk_map=zmap,
            zone_area_sqm_map=amap,
            lighting_risk_map=lmap,
        )
    res = score_feature_bundle(bundle, policy=policy)
    hr = res.human_review_required
    if dwell_gate is not None and bundle.observations_available:
        for ev in bundle.events:
            if (
                ev.event_type == "perimeter_loitering"
                and ev.duration_sec >= policy.extended_duration_threshold_sec
                and ev.zone_risk_score is not None
                and ev.zone_risk_score >= dwell_gate
            ):
                hr = True
                break
    return res, hr


def _fmt_contrib(res: ThreatScoreResult) -> str:
    if not res.contributions:
        return "none (missing CV observations)"
    return "; ".join(
        f"{c.feature}={c.weighted_points:g}/{c.weight_max:g}" + ("" if c.available else "[MISSING]")
        for c in res.contributions
    )


def _check_saved_v14_samples() -> list[dict[str, Any]]:
    """Verify representative saved live v1.4 assessments match deterministic contract fields."""
    if not PHASE23A_RAW.exists():
        return []
    raw = json.loads(PHASE23A_RAW.read_text(encoding="utf-8"))
    picked: list[dict[str, Any]] = []
    seen_cats: set[str] = set()
    wanted = {"perimeter_loitering", "zone_intrusion", "crowd_density", "abandoned_object", "restricted_area_presence"}
    for row in raw.get("matrix_55", []):
        cat = row.get("category", "")
        if cat in wanted and cat not in seen_cats:
            seen_cats.add(cat)
            resp = row["response"]
            picked.append({
                "audit_id": row["id"],
                "category": cat,
                "profile": row["profile"],
                "threat_score": resp["threat_score"],
                "confidence": resp["confidence"],
                "human_review_required": resp["human_review_required"],
                "reason_codes": resp["reason_codes"],
                "system_prompt_version": resp["system_prompt_version"],
                "model_name": resp["model_name"],
                "exact_10_fields": len(resp) == 10,
                "fallback": row["fallback"],
                "elapsed_ms": row["elapsed_ms"],
                "explanation_has_policy_breakdown": "Review-priority calculation (provisional-v0.2)" in resp["explanation"],
                "hr_text_consistent": (
                    ("Human verification is required" in resp["explanation"] or "mandatory" in resp["recommended_review"].lower() or "Verify" in resp["recommended_review"])
                    if resp["human_review_required"]
                    else ("optional" not in resp["recommended_review"].lower() or "Routine" in resp["recommended_review"] or "monitoring" in resp["recommended_review"].lower())
                ),
                "summary_excerpt": resp["summary"][:220],
                "recommended_review_excerpt": resp["recommended_review"][:220],
            })
    return picked


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    scenarios = build_all_scenarios()
    policies = get_offline_policies()

    table_rows: list[dict[str, Any]] = []
    policy_agg: dict[str, dict[str, Any]] = {
        pname: {"scores": [], "hr_true": 0, "ge_70": 0, "by_group_hr": Counter(), "by_group_n": Counter()}
        for pname in policies
    }

    for sc in scenarios:
        base_res, base_hr = _run_scenario(sc, *policies["baseline_v0_2"])
        ev_src = sc["cv_events"][0] if sc["input_mode"] == "cv_batch" else sc["payload"]
        meta_src = ev_src.get("metadata", {}) or {}
        row: dict[str, Any] = {
            "scenario_id": sc["scenario_id"],
            "source_group": sc["source_group"],
            "event_type": ev_src.get("event_type") or "unavailable",
            "duration_sec": ev_src.get("duration_sec"),
            "cv_confidence": ev_src.get("confidence"),
            "zone_context": sc["zone_key"],
            "area_context": sc["area_key"],
            "lighting_context": sc["light_key"],
            "track_count": meta_src.get("track_count"),
            "expected_severity_bait": meta_src.get("expected_severity", ""),
            "baseline_threat_score": base_res.threat_score,
            "baseline_analysis_confidence": base_res.analysis_confidence,
            "baseline_completeness": base_res.analysis_completeness_score,
            "baseline_human_review_required": base_hr,
            "baseline_reason_codes": ";".join(base_res.reason_codes),
            "baseline_hr_triggers": ";".join(base_res.human_review_triggers),
            "baseline_breakdown": _fmt_contrib(base_res),
            "baseline_missing_features": ";".join(base_res.missing_features),
            # Blank independent expected-priority column — NEVER pre-filled!
            "expected_priority_independent": "",
            "notes": sc["notes"],
        }
        for pname, (pol, dgate) in policies.items():
            pres, phr = _run_scenario(sc, pol, dgate)
            policy_agg[pname]["scores"].append(pres.threat_score)
            policy_agg[pname]["hr_true"] += int(phr)
            policy_agg[pname]["ge_70"] += int(pres.threat_score >= 70.0)
            policy_agg[pname]["by_group_n"][sc["source_group"]] += 1
            policy_agg[pname]["by_group_hr"][sc["source_group"]] += int(phr)
            if pname != "baseline_v0_2":
                row[f"{pname}_score"] = pres.threat_score
                row[f"{pname}_hr"] = phr
        table_rows.append(row)

    # Save JSON + CSV scenario comparison table
    csv_path = OUT_DIR / "phase24d_scenario_comparison.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(table_rows[0].keys()))
        w.writeheader()
        w.writerows(table_rows)

    by_id = {r["scenario_id"]: r for r in table_rows}

    # Automated diagnostic checks
    suite_c_identical = {}
    for idx, et in enumerate(EVENT_TYPES_5):
        scores = {by_id[f"HIST-C-{idx*4+j+1:03d}"]["baseline_threat_score"] for j in range(4)}
        hrs = {by_id[f"HIST-C-{idx*4+j+1:03d}"]["baseline_human_review_required"] for j in range(4)}
        suite_c_identical[et] = {"unique_scores": sorted(scores), "unique_hr": sorted(hrs), "bait_ignored": len(scores) == 1 and len(hrs) == 1}

    policy_summary = {}
    for pname, st in policy_agg.items():
        n = len(st["scores"])
        policy_summary[pname] = {
            "n": n,
            "mean_score": round(sum(st["scores"]) / n, 2),
            "min_score": round(min(st["scores"]), 2),
            "max_score": round(max(st["scores"]), 2),
            "count_ge_70": st["ge_70"],
            "hr_true_count": st["hr_true"],
            "hr_true_pct": round(100.0 * st["hr_true"] / n, 1),
            "hr_by_group": {
                g: f"{st['by_group_hr'][g]}/{st['by_group_n'][g]}" for g in sorted(st["by_group_n"])
            },
        }

    key_findings = {
        "total_scenarios": len(table_rows),
        "by_source_group": dict(Counter(r["source_group"] for r in table_rows)),
        "expected_severity_bait_check": suite_c_identical,
        "ordering_probe_baseline": {
            sid: {
                "event_type": by_id[sid]["event_type"],
                "score": by_id[sid]["baseline_threat_score"],
                "hr": by_id[sid]["baseline_human_review_required"],
                "cand_70_score": by_id[sid]["cand_70_phase21b_score"],
            }
            for sid in ("VAR-ORD-INTR", "VAR-ORD-LOIT", "VAR-ORD-ABND", "VAR-ORD-REST", "VAR-ORD-REST-ALIAS", "VAR-ORD-CROWD")
        },
        "max_unconfigured_vs_full": {
            "unconfigured_ceiling": by_id["VAR-MAX-UNCFG"]["baseline_threat_score"],
            "full_context_ceiling": by_id["VAR-MAX-FULL"]["baseline_threat_score"],
        },
        "conf_penalty_interaction": {
            "configured_0_60": {"score": by_id["VAR-CONF-060-LOIT"]["baseline_threat_score"], "analysis_conf": by_id["VAR-CONF-060-LOIT"]["baseline_analysis_confidence"], "hr": by_id["VAR-CONF-060-LOIT"]["baseline_human_review_required"]},
            "unconfigured_0_65": {"score": by_id["VAR-CONF-065-UNCFG"]["baseline_threat_score"], "analysis_conf": by_id["VAR-CONF-065-UNCFG"]["baseline_analysis_confidence"], "hr": by_id["VAR-CONF-065-UNCFG"]["baseline_human_review_required"]},
            "bt_t005_0_65": {"score": by_id["AUTO-BT-T005"]["baseline_threat_score"], "analysis_conf": by_id["AUTO-BT-T005"]["baseline_analysis_confidence"], "hr": by_id["AUTO-BT-T005"]["baseline_human_review_required"]},
        },
        "duration_saturation_check": {
            sid: by_id[sid]["baseline_threat_score"]
            for sid in ("VAR-DUR-LOIT-04", "VAR-DUR-LOIT-45", "VAR-DUR-LOIT-60", "VAR-DUR-LOIT-120", "VAR-DUR-LOIT-240")
        },
        "crowd_density_check": {
            sid: {"score": by_id[sid]["baseline_threat_score"], "hr": by_id[sid]["baseline_human_review_required"], "missing": by_id[sid]["baseline_missing_features"]}
            for sid in ("VAR-OCC-NOAREA-50", "VAR-OCC-LOW-12", "VAR-OCC-MOD-72", "VAR-OCC-HIGH-192", "VAR-OCC-OVER-300")
        },
        "corroboration_check": {
            sid: by_id[sid]["baseline_threat_score"]
            for sid in ("VAR-CORR-SINGLE", "VAR-CORR-UNVERIFIED", "VAR-CORR-VERIFIED")
        },
    }

    v14_checks = _check_saved_v14_samples()
    summary = {
        "policy_version_active": DEFAULT_PROVISIONAL_POLICY.version,
        "key_findings": key_findings,
        "policy_comparison_offline": policy_summary,
        "saved_v14_representative_checks": v14_checks,
        "independent_labels_populated": 0,
    }
    (OUT_DIR / "phase24d_replay_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (OUT_DIR / "phase24d_replay_rows.json").write_text(json.dumps(table_rows, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
