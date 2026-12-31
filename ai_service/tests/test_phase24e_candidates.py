"""Phase 24E unit tests: offline candidate policies, duration curves, safety invariants,
frozen holdout integrity, and production provisional-v0.2 immutability.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ai_service.experiments.phase24e.policies import (
    duration_norm_event_specific,
    get_candidate_specs,
    score_bundle_offline,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY

P24E_DIR = Path(__file__).resolve().parents[1] / "experiments" / "phase24e"


def test_production_policy_unchanged() -> None:
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"
    assert DEFAULT_PROVISIONAL_POLICY.weight_event_type == 30.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_duration == 25.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_zone_risk == 20.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_multi_camera == 15.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_lighting_context == 5.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_crowd_density == 5.0


def test_event_specific_duration_curves_properties() -> None:
    # Brief loitering stays low while prolonged dwell differentiates 120s vs 180s
    assert duration_norm_event_specific("perimeter_loitering", 5.0) < 0.05
    assert duration_norm_event_specific("perimeter_loitering", 180.0) > duration_norm_event_specific("perimeter_loitering", 120.0)
    # Fast-onset intrusion > brief loitering
    assert duration_norm_event_specific("zone_intrusion", 5.0) > duration_norm_event_specific("perimeter_loitering", 5.0)
    # Crowd density observation caps at 0.60 (never treats long low-density crowd as max threat)
    assert duration_norm_event_specific("crowd_density", 180.0) == 0.60
    assert duration_norm_event_specific("crowd_density", 600.0) == 0.60
    # Abandoned object ramps gradually to 240s
    assert duration_norm_event_specific("abandoned_object", 10.0) < 0.15
    assert duration_norm_event_specific("abandoned_object", 240.0) == 1.0


def test_combined_24e_fixes_ordering_conflict_and_conf_cliff() -> None:
    specs = get_candidate_specs()
    z_ctrl = {"z": ("controlled", 0.6)}
    l_std = {"dusk": 0.5}

    def _req(eid: str, et: str, dur: float, conf: float, meta: dict | None = None) -> dict:
        return {
            "incident_id": f"inc-{eid}", "event_ids": [eid], "event_id": eid,
            "camera_id": "c", "zone_id": "z", "event_type": et,
            "timestamp": "2027-01-01T00:00:00Z", "duration_sec": dur, "confidence": conf,
            "evidence_uri": "local://test", "evidence_sha256": "a" * 64, "metadata": meta or {},
            "osint_context": [], "camera_context": {}, "requested_output": [],
        }

    # Ordering fix without blanket inflation
    b_loit = build_features_from_ai_request(_req("1", "perimeter_loitering", 45.0, 0.92, {"lighting": "dusk"}), zone_risk_map=z_ctrl, lighting_risk_map=l_std)
    b_abnd = build_features_from_ai_request(_req("2", "abandoned_object", 45.0, 0.92, {"lighting": "dusk"}), zone_risk_map=z_ctrl, lighting_risk_map=l_std)
    b_rest = build_features_from_ai_request(_req("3", "restricted_area_presence", 45.0, 0.92, {"lighting": "dusk"}), zone_risk_map=z_ctrl, lighting_risk_map=l_std)
    r_loit = score_bundle_offline(b_loit, specs["cand_combined_24e"])
    r_abnd = score_bundle_offline(b_abnd, specs["cand_combined_24e"])
    r_rest = score_bundle_offline(b_rest, specs["cand_combined_24e"])
    assert r_abnd.threat_score > r_loit.threat_score
    assert r_rest.threat_score > r_loit.threat_score

    # Location conflict gates HR=True in combined_24e
    assert score_bundle_offline(b_loit, specs["cand_combined_24e"], location_conflict=True).human_review_required is True
    # No hidden 0.90 conf cliff in unconfigured zone
    b_unc = build_features_from_ai_request(_req("4", "perimeter_loitering", 15.0, 0.65))
    r_unc_base = score_bundle_offline(b_unc, specs["baseline_v0_2"])
    r_unc_24e = score_bundle_offline(b_unc, specs["cand_combined_24e"])
    assert r_unc_base.analysis_confidence == 0.585 and r_unc_base.human_review_required is True
    assert r_unc_24e.analysis_confidence == 0.65 and r_unc_24e.human_review_required is False
    # Duplicate invariance
    ev = _req("5", "perimeter_loitering", 30.0, 0.9)
    b_one = build_features_from_cv_events([{k: ev[k] for k in ("event_id", "camera_id", "event_type", "timestamp", "zone_id", "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata")}], incident_id="i", zone_risk_map=z_ctrl)
    b_dup = build_features_from_cv_events([{k: ev[k] for k in ("event_id", "camera_id", "event_type", "timestamp", "zone_id", "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata")}] * 2, incident_id="i", zone_risk_map=z_ctrl)
    assert score_bundle_offline(b_one, specs["cand_combined_24e"]).threat_score == score_bundle_offline(b_dup, specs["cand_combined_24e"]).threat_score


def test_frozen_holdout_manifest_hash_matches() -> None:
    manifest = json.loads((P24E_DIR / "frozen_unseen_holdout_manifest.json").read_text(encoding="utf-8"))
    raw = (P24E_DIR / "frozen_unseen_holdout_120.jsonl").read_text(encoding="utf-8")
    assert manifest["count"] == 120
    assert hashlib.sha256(raw.encode("utf-8")).hexdigest() == manifest["sha256"]
