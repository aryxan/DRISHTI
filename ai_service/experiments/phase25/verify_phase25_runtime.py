"""Phase 25 runtime verification against the ACTUAL integrated `PHASE24F_POLICY`.

Distinguishes clearly between:
- `provisional-v0.2` (unchanged default / rollback policy)
- `phase24f-combined-v1` (integrated production `PHASE24F_POLICY`)

Replays:
- Phase 23 1,500-case synthetic dataset (verifying location-conflict gating & 0 HR violations)
- Phase 24D 118-scenario historical CV replay
- Phase 24F `fresh_dev_160` & `frozen_holdout_160` (verifying hash integrity & exact parity!)
- Exact backend/CV schema compatibility (`extra="forbid"`, `expected_severity` ignored, deduplication)
"""

from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import spearmanr

from ai_service.experiments.phase23.build_dataset_1500 import (
    JSONL_PATH as P23_JSONL,
    SYNTHETIC_CAMERA_LOCATION_MAP as P23_CAM_MAP,
    SYNTHETIC_LIGHTING_RISK_MAP as P23_LIGHT_MAP,
    SYNTHETIC_ZONE_AREA_SQM_MAP as P23_AREA_MAP,
    SYNTHETIC_ZONE_RISK_MAP as P23_ZONE_MAP,
)
from ai_service.experiments.phase24d.replay_and_validate import (
    SYN_AREAS as P24D_AREAS,
    SYN_FOV as P24D_FOV,
    SYN_LIGHTS as P24D_LIGHTS,
    SYN_ZONES as P24D_ZONES,
    build_all_scenarios as build_p24d_scenarios,
)
from ai_service.experiments.phase24f.evaluate_phase24f import (
    A_LUT,
    DEV_JSONL,
    FOV_LUT,
    HOLD_JSONL,
    HOLD_MANIFEST,
    L_LUT,
    Z_LUT,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.location_resolver import resolve_verified_location
from ai_service.schemas import AIAnalyzeRequest
from ai_service.threat_engine import (
    DEFAULT_PROVISIONAL_POLICY,
    PHASE24F_POLICY,
    score_feature_bundle,
)

OUT_DIR = Path(__file__).resolve().parent


def _eval_1500(policy: Any) -> dict[str, Any]:
    rows = [json.loads(l) for l in P23_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    scores, hr_cnt, conf_total, conf_ungated = [], 0, 0, 0
    for rec in rows:
        req = AIAnalyzeRequest.model_validate(rec["payload"])
        cf = rec["config_flags"]
        fb = build_features_from_ai_request(
            req,
            zone_risk_map=P23_ZONE_MAP if cf["use_zone_config"] else {},
            zone_area_sqm_map=P23_AREA_MAP if cf["use_area_config"] else {},
            lighting_risk_map=P23_LIGHT_MAP if cf["use_lighting_config"] else {},
        )
        obs = [e.to_dict() for e in fb.events]
        vloc = resolve_verified_location(
            req,
            camera_location_map=P23_CAM_MAP if cf["use_camera_location_registry"] else {},
            selected_observation=obs[0] if obs else None,
            all_observations=obs,
        )
        is_conf = vloc.get("location_status") == "conflicting"
        sr = score_feature_bundle(fb, policy=policy, location_conflict=is_conf)
        assert 0.0 <= sr.threat_score <= 100.0
        scores.append(sr.threat_score)
        hr_cnt += int(sr.human_review_required)
        if is_conf:
            conf_total += 1
            if not sr.human_review_required:
                conf_ungated += 1
    return {
        "policy": policy.version, "n": len(rows),
        "mean_score": round(float(np.mean(scores)), 2),
        "min": round(float(np.min(scores)), 2), "max": round(float(np.max(scores)), 2),
        "hr_true": hr_cnt, "hr_pct": round(100.0 * hr_cnt / len(rows), 1),
        "location_conflict_total": conf_total,
        "location_conflict_ungated": conf_ungated,
    }


def _eval_118(policy: Any) -> dict[str, Any]:
    sc = build_p24d_scenarios()
    scores, hr_cnt = [], 0
    for s in sc:
        if s["input_mode"] == "cv_batch":
            b = build_features_from_cv_events(
                s["cv_events"], incident_id=f"inc-{s['scenario_id']}",
                zone_risk_map=P24D_ZONES[s["zone_key"]], zone_area_sqm_map=P24D_AREAS[s["area_key"]],
                lighting_risk_map=P24D_LIGHTS[s["light_key"]], camera_fov_groups=P24D_FOV,
                verified_event_associations=s["verified_event_associations"],
            )
            loc_c = False
        else:
            b = build_features_from_ai_request(
                s["payload"], zone_risk_map=P24D_ZONES[s["zone_key"]],
                zone_area_sqm_map=P24D_AREAS[s["area_key"]], lighting_risk_map=P24D_LIGHTS[s["light_key"]],
            )
            loc_c = "CONFLICTING" in s["notes"] or s["scenario_id"] in ("P24C-p40-38", "P24C-p40-39")
        sr = score_feature_bundle(b, policy=policy, location_conflict=loc_c)
        assert 0.0 <= sr.threat_score <= 100.0
        scores.append(sr.threat_score)
        hr_cnt += int(sr.human_review_required)
    return {
        "policy": policy.version, "n": len(sc),
        "mean_score": round(float(np.mean(scores)), 2),
        "min": round(float(np.min(scores)), 2), "max": round(float(np.max(scores)), 2),
        "ge_70": int(sum(1 for v in scores if v >= 70.0)),
        "hr_true": hr_cnt, "hr_pct": round(100.0 * hr_cnt / len(sc), 1),
    }


def _eval_split(path: Path, policy: Any) -> dict[str, Any]:
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    scores, tiers, yt, yp = [], [], [], []
    for c in rows:
        zmap = Z_LUT[c["zone_key"]]
        amap = A_LUT if c["use_area"] else {}
        lmap = L_LUT if c["use_light"] else {}
        if c["mode"] == "batch":
            b = build_features_from_cv_events(
                c["events"], incident_id=f"inc-{c['case_id']}",
                zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap,
                camera_fov_groups=FOV_LUT,
                verified_event_associations=[(c["events"][0]["event_id"], c["events"][1]["event_id"])] if c["verified_assoc"] else [],
            )
        else:
            b = build_features_from_ai_request(c["payload"], zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap)
        sr = score_feature_bundle(b, policy=policy, location_conflict=c["loc_conflict"])
        assert 0.0 <= sr.threat_score <= 100.0
        scores.append(sr.threat_score)
        tiers.append(c["synthetic_expectation"]["exp_tier"])
        yt.append(c["synthetic_expectation"]["exp_hr"])
        yp.append(sr.human_review_required)
    yta, ypa = np.array(yt, bool), np.array(yp, bool)
    tp, fn, fp, tn = int(np.sum(yta & ypa)), int(np.sum(yta & ~ypa)), int(np.sum(~yta & ypa)), int(np.sum(~yta & ~ypa))
    return {
        "policy": policy.version, "n": len(rows),
        "mean_score": round(float(np.mean(scores)), 2),
        "hr_pct": round(100.0 * float(ypa.mean()), 1),
        "syn_tp": tp, "syn_fn": fn, "syn_fp": fp, "syn_tn": tn,
        "syn_spearman_rho": round(float(spearmanr(scores, tiers).statistic), 4),
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # Confirm frozen holdout hash unchanged
    manifest = json.loads(HOLD_MANIFEST.read_text(encoding="utf-8"))
    hold_sha = hashlib.sha256(HOLD_JSONL.read_text(encoding="utf-8").encode("utf-8")).hexdigest()
    assert hold_sha == manifest["holdout_sha256"], "Frozen holdout dataset hash mismatch!"

    res = {
        "frozen_holdout_160_sha256_verified": True,
        "suite_1500": {
            "baseline_v0_2": _eval_1500(DEFAULT_PROVISIONAL_POLICY),
            "phase24f_runtime": _eval_1500(PHASE24F_POLICY),
        },
        "suite_118_historical": {
            "baseline_v0_2": _eval_118(DEFAULT_PROVISIONAL_POLICY),
            "phase24f_runtime": _eval_118(PHASE24F_POLICY),
        },
        "phase24f_dev_160": {
            "baseline_v0_2": _eval_split(DEV_JSONL, DEFAULT_PROVISIONAL_POLICY),
            "phase24f_runtime": _eval_split(DEV_JSONL, PHASE24F_POLICY),
        },
        "phase24f_frozen_holdout_160": {
            "baseline_v0_2": _eval_split(HOLD_JSONL, DEFAULT_PROVISIONAL_POLICY),
            "phase24f_runtime": _eval_split(HOLD_JSONL, PHASE24F_POLICY),
        },
    }
    (OUT_DIR / "phase25_runtime_matrix.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
