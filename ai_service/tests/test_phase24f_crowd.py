"""Phase 24F unit tests: crowd-density x duration interaction, missing-area uncertainty,
frozen holdout integrity, safety invariants, and production provisional-v0.2 immutability.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ai_service.experiments.phase24f.policies_24f import (
    crowd_density_component_24f,
    get_crowd_weight_max,
    score_cand_combined_24f,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY

P24F_DIR = Path(__file__).resolve().parents[1] / "experiments" / "phase24f"


def _req(eid: str, et: str, dur: float, conf: float, meta: dict) -> dict:
    return {
        "incident_id": f"inc-{eid}", "event_ids": [eid], "event_id": eid,
        "camera_id": "cam-1", "zone_id": "z-1", "event_type": et,
        "timestamp": "2027-01-01T00:00:00Z", "duration_sec": dur, "confidence": conf,
        "evidence_uri": "local://test", "evidence_sha256": "a" * 64, "metadata": meta,
        "osint_context": [], "camera_context": {}, "requested_output": [],
    }


def test_production_policy_unchanged_and_crowd_budget_sums_to_100() -> None:
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"
    assert sum(get_crowd_weight_max().values()) == 100.0


def test_crowd_density_inversion_resolved_and_missing_area_preserved() -> None:
    z_open = {"z-1": ("open", 0.2)}
    a_65 = {"z-1": 65.0}
    l_std = {"daylight": 0.0, "dusk": 0.5}

    b_low = build_features_from_ai_request(_req("low", "crowd_density", 180.0, 0.92, {"track_count": 6, "lighting": "daylight"}), zone_risk_map=z_open, zone_area_sqm_map=a_65, lighting_risk_map=l_std)
    b_hi = build_features_from_ai_request(_req("hi", "crowd_density", 60.0, 0.92, {"track_count": 110, "lighting": "dusk"}), zone_risk_map=z_open, zone_area_sqm_map=a_65, lighting_risk_map=l_std)
    b_miss = build_features_from_ai_request(_req("miss", "crowd_density", 60.0, 0.92, {"track_count": 50, "lighting": "daylight"}), zone_risk_map=z_open, lighting_risk_map=l_std)

    r_low = score_cand_combined_24f(b_low)
    r_hi = score_cand_combined_24f(b_hi)
    r_miss = score_cand_combined_24f(b_miss)

    assert r_low.threat_score == 18.34 and r_low.human_review_required is False
    assert r_hi.threat_score == 39.73 and r_hi.human_review_required is True
    assert r_hi.threat_score > r_low.threat_score + 20.0
    # Missing calibrated area MUST stay missing, NOT renormalized, and force HR=True!
    assert "crowd_density" in r_miss.missing_features
    assert r_miss.contributions["crowd_density"] == 0.0
    assert r_miss.human_review_required is True
    assert r_miss.threat_score < r_hi.threat_score

    # Verified obstruction flag forces mandatory review
    b_mod = build_features_from_ai_request(_req("mod", "crowd_density", 60.0, 0.92, {"track_count": 45, "lighting": "dusk"}), zone_risk_map=z_open, zone_area_sqm_map=a_65, lighting_risk_map=l_std)
    assert score_cand_combined_24f(b_mod, congestion_or_obstruction_reported=True).human_review_required is True

    # Missing area duration stays capped at 5.0 pts
    dp, denp, avail = crowd_density_component_24f(duration_sec=300.0, crowd_density_proxy=None)
    assert dp == 5.0 and denp == 0.0 and avail is False


def test_24f_duplicate_invariance_and_holdout_hash() -> None:
    z_open = {"z-1": ("open", 0.2)}
    ev = _req("d1", "crowd_density", 60.0, 0.92, {"track_count": 110})
    raw_ev = {k: ev[k] for k in ("event_id", "camera_id", "event_type", "timestamp", "zone_id", "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata")}
    b1 = build_features_from_cv_events([raw_ev], incident_id="i", zone_risk_map=z_open, zone_area_sqm_map={"z-1": 65.0})
    b2 = build_features_from_cv_events([raw_ev, raw_ev], incident_id="i", zone_risk_map=z_open, zone_area_sqm_map={"z-1": 65.0})
    assert score_cand_combined_24f(b1).threat_score == score_cand_combined_24f(b2).threat_score

    manifest = json.loads((P24F_DIR / "frozen_holdout_160_manifest.json").read_text(encoding="utf-8"))
    raw_txt = (P24F_DIR / "frozen_holdout_160.jsonl").read_text(encoding="utf-8")
    assert manifest["holdout_count"] == 160
    assert hashlib.sha256(raw_txt.encode("utf-8")).hexdigest() == manifest["holdout_sha256"]
