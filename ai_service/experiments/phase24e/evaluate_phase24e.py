"""Phase 24E — Comprehensive Offline Candidate Threat-Scoring Evaluation.

Evaluates 6 versioned offline policies across:
1. Diamond's 20 active historical manual CV test payloads (`MODEL-TEST-001..020`)
2. Phase 24D's 118 replayed scenarios
3. Phase 24C's 40 annotation pilot scenarios
4. Phase 21A's 600-case synthetic suite + 26 ordering constraints
5. Phase 21B's 240-case unseen suite + 8 ordering constraints
6. Phase 23's 1,500-case synthetic suite (including 354 location-conflict cases)
7. NEW paired controlled CV scenarios (12 sparse-vs-enriched pairs)
8. NEW frozen unseen 120-case holdout subset (RNG seed 20270101, SHA-256 hashed BEFORE scoring!)

Plus:
- Determinism & duplicate-event invariance across all 6 candidates
- Mandatory safety-invariant checks across all 6 candidates
- 3 matplotlib diagnostic plots saved to `plots/`
- Strict disclaimer: SYNTHETIC VALIDATION ONLY — 0 real human labels collected;
  production `provisional-v0.2` and Ollama `v1.4` remain completely unchanged!
"""

from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import random
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from scipy.stats import kendalltau, spearmanr

from ai_service.experiments.phase21a.build_synthetic_600 import (
    AREA_MAPS as P21A_AREA_MAPS,
    LIGHT_MAPS as P21A_LIGHT_MAPS,
    ZONE_MAPS as P21A_ZONE_MAPS,
)
from ai_service.experiments.phase21b.evaluate_candidates import (
    UNSEEN_AREAS as P21B_AREAS,
    UNSEEN_LIGHTS as P21B_LIGHTS,
    UNSEEN_ZONES as P21B_ZONES,
)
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
from ai_service.experiments.phase24e.policies import (
    CandidatePolicySpec,
    duration_norm_event_specific,
    get_candidate_specs,
    score_bundle_offline,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.location_resolver import resolve_verified_location
from ai_service.schemas import AIAnalyzeRequest

OUT_DIR = Path(__file__).resolve().parent
PLOTS_DIR = OUT_DIR / "plots"
HOLDOUT_JSONL = OUT_DIR / "frozen_unseen_holdout_120.jsonl"
HOLDOUT_MANIFEST = OUT_DIR / "frozen_unseen_holdout_manifest.json"
REPO_ROOT = OUT_DIR.parents[2]
P21A_JSONL = OUT_DIR.parent / "phase21a" / "synthetic_600_cases.jsonl"
P21A_CON = OUT_DIR.parent / "phase21a" / "ordering_constraints.json"
P21B_JSONL = OUT_DIR.parent / "phase21b" / "unseen_240_cases.jsonl"

CORE_5 = [
    "perimeter_loitering",
    "zone_intrusion",
    "crowd_density",
    "abandoned_object",
    "restricted_area_presence",
]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _mk_ev(eid: str, et: str, dur: float, conf: float, *, cam: str = "cam-gate-01", zone: str = "zone-north-gate", meta: dict[str, Any] | None = None, ts: str = "2027-01-01T00:00:00Z") -> dict[str, Any]:
    return {
        "event_id": eid, "camera_id": cam, "event_type": et, "timestamp": ts,
        "zone_id": zone, "duration_sec": float(dur), "confidence": float(conf),
        "evidence_uri": f"local://synthetic/phase24e/{eid}", "evidence_sha256": "e" * 64,
        "metadata": dict(meta or {}),
    }


def _mk_req(ev: dict[str, Any], *, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "incident_id": f"inc-{ev['event_id']}", "event_ids": [ev["event_id"]], **ev,
        "osint_context": [], "camera_context": dict(ctx or {}), "requested_output": [],
    }


def build_paired_scenarios() -> list[dict[str, Any]]:
    """12 sparse-vs-enriched CV pairs isolating each data-quality improvement."""
    z_ctrl = {"zone-north-gate": ("controlled", 0.6)}
    z_rest = {"zone-north-gate": ("restricted", 1.0)}
    z_open = {"zone-north-gate": ("open", 0.2)}
    a_65 = {"zone-north-gate": 65.0}
    l_std = {"daylight": 0.0, "dusk": 0.5, "low_light": 0.8, "unlit_night": 1.0}
    fov = {"cam-gate-01": frozenset({"fov-g"}), "cam-gate-02": frozenset({"fov-g"})}

    pairs: list[dict[str, Any]] = [
        # Pair 1: Sparse ByteTrack 5s loitering vs corrected 90s dwell in controlled zone
        {"pair_id": "P01_sparse_bt_5s", "pair_group": "P01", "label": "Current sparse ByteTrack 5s (track_count=1, unconfigured)", "mode": "req", "payload": _mk_req(_mk_ev("p01-a", "perimeter_loitering", 5.0, 0.87, meta={"track_count": 1})), "z": {}, "a": {}, "l": {}, "loc_conflict": False},
        {"pair_id": "P01_updated_dwell_90s", "pair_group": "P01", "label": "Updated 90s dwell + corrected track_count=3 + controlled zone", "mode": "req", "payload": _mk_req(_mk_ev("p01-b", "perimeter_loitering", 90.0, 0.87, meta={"track_count": 3, "lighting": "dusk"})), "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 2: Sparse crowd_density (track_count=1!) vs corrected track_count=96 + calibrated 65m2 (1.48 p/m2)
        {"pair_id": "P02_sparse_crowd_noarea", "pair_group": "P02", "label": "Sparse crowd_density (no area, track_count=1)", "mode": "req", "payload": _mk_req(_mk_ev("p02-a", "crowd_density", 45.0, 0.90, meta={"track_count": 1})), "z": {}, "a": {}, "l": {}, "loc_conflict": False},
        {"pair_id": "P02_calibrated_crowd_high", "pair_group": "P02", "label": "Corrected track_count=96 / 65m2 = 1.48 p/m2 + open zone", "mode": "req", "payload": _mk_req(_mk_ev("p02-b", "crowd_density", 45.0, 0.90, meta={"track_count": 96, "lighting": "daylight"})), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 3: Crowd long observation low density vs short observation high density
        {"pair_id": "P03_crowd_long_low", "pair_group": "P03", "label": "Crowd 180s LOW density (6/65 = 0.09 p/m2, daylight)", "mode": "req", "payload": _mk_req(_mk_ev("p03-a", "crowd_density", 180.0, 0.92, meta={"track_count": 6, "lighting": "daylight"})), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": False},
        {"pair_id": "P03_crowd_mod_high", "pair_group": "P03", "label": "Crowd 60s HIGH density (110/65 = 1.69 p/m2, dusk)", "mode": "req", "payload": _mk_req(_mk_ev("p03-b", "crowd_density", 60.0, 0.92, meta={"track_count": 110, "lighting": "dusk"})), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 4: Unconfigured abandoned_object vs verified restricted zone + 180s unattended
        {"pair_id": "P04_abnd_sparse_45s", "pair_group": "P04", "label": "Sparse abandoned_object 45s (unconfigured)", "mode": "req", "payload": _mk_req(_mk_ev("p04-a", "abandoned_object", 45.0, 0.95, meta={"track_count": 1})), "z": {}, "a": {}, "l": {}, "loc_conflict": False},
        {"pair_id": "P04_abnd_verified_180s", "pair_group": "P04", "label": "Abandoned object 180s restricted low_light + verified corroboration", "mode": "batch", "events": [_mk_ev("p04-b1", "abandoned_object", 180.0, 0.95, meta={"track_count": 1, "lighting": "low_light"}), _mk_ev("p04-b2", "abandoned_object", 180.0, 0.95, cam="cam-gate-02", meta={"track_count": 1, "lighting": "low_light"})], "fov": fov, "assoc": [("p04-b1", "p04-b2")], "z": z_rest, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 5: Identical context loitering vs abandoned_object (45s controlled dusk)
        {"pair_id": "P05_loit_45s_ctrl", "pair_group": "P05", "label": "Loitering 45s controlled dusk", "mode": "req", "payload": _mk_req(_mk_ev("p05-a", "perimeter_loitering", 45.0, 0.92, meta={"track_count": 2, "lighting": "dusk"})), "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        {"pair_id": "P05_abnd_45s_ctrl", "pair_group": "P05", "label": "Abandoned object 45s controlled dusk", "mode": "req", "payload": _mk_req(_mk_ev("p05-b", "abandoned_object", 45.0, 0.92, meta={"track_count": 2, "lighting": "dusk"})), "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 6: Identical context loitering vs restricted_area_presence (45s controlled dusk)
        {"pair_id": "P06_loit_45s_ctrl", "pair_group": "P06", "label": "Loitering 45s controlled dusk", "mode": "req", "payload": _mk_req(_mk_ev("p06-a", "perimeter_loitering", 45.0, 0.92, meta={"track_count": 2, "lighting": "dusk"})), "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        {"pair_id": "P06_rest_45s_ctrl", "pair_group": "P06", "label": "Restricted area presence 45s controlled dusk", "mode": "req", "payload": _mk_req(_mk_ev("p06-b", "restricted_area_presence", 45.0, 0.92, meta={"track_count": 2, "lighting": "dusk"})), "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 7: Brief ordinary intrusion vs brief ordinary loitering (5s)
        {"pair_id": "P07_loit_5s_open", "pair_group": "P07", "label": "Brief loitering 5s open daylight", "mode": "req", "payload": _mk_req(_mk_ev("p07-a", "perimeter_loitering", 5.0, 0.93, meta={"track_count": 1, "lighting": "daylight"})), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": False},
        {"pair_id": "P07_intr_5s_open", "pair_group": "P07", "label": "Brief zone_intrusion 5s open daylight", "mode": "req", "payload": _mk_req(_mk_ev("p07-b", "zone_intrusion", 5.0, 0.93, meta={"track_count": 1, "lighting": "daylight"})), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 8: Unverified 2-cam vs verified 2-cam corroboration
        {"pair_id": "P08_unverified_2cam", "pair_group": "P08", "label": "2 cameras unverified association (zone_intrusion 60s)", "mode": "batch", "events": [_mk_ev("p08-a1", "zone_intrusion", 60.0, 0.91, meta={"track_count": 1, "lighting": "low_light"}), _mk_ev("p08-a2", "zone_intrusion", 60.0, 0.91, cam="cam-gate-02", meta={"track_count": 1, "lighting": "low_light"})], "fov": fov, "assoc": [], "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        {"pair_id": "P08_verified_2cam", "pair_group": "P08", "label": "2 cameras verified FOV+time association (zone_intrusion 60s)", "mode": "batch", "events": [_mk_ev("p08-b1", "zone_intrusion", 60.0, 0.91, meta={"track_count": 1, "lighting": "low_light"}), _mk_ev("p08-b2", "zone_intrusion", 60.0, 0.91, cam="cam-gate-02", meta={"track_count": 1, "lighting": "low_light"})], "fov": fov, "assoc": [("p08-b1", "p08-b2")], "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 9: Unconfigured 0.65 conf cliff vs configured 0.65 conf
        {"pair_id": "P09_uncfg_conf_065", "pair_group": "P09", "label": "Unconfigured loitering 15s conf=0.65 (hits 0.90 cliff in v0.2!)", "mode": "req", "payload": _mk_req(_mk_ev("p09-a", "perimeter_loitering", 15.0, 0.65, meta={"track_count": 1})), "z": {}, "a": {}, "l": {}, "loc_conflict": False},
        {"pair_id": "P09_cfg_conf_065", "pair_group": "P09", "label": "Configured open loitering 15s conf=0.65", "mode": "req", "payload": _mk_req(_mk_ev("p09-b", "perimeter_loitering", 15.0, 0.65, meta={"track_count": 1, "lighting": "daylight"})), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 10: Consistent location vs conflicting location loitering
        {"pair_id": "P10_clean_loc_loit", "pair_group": "P10", "label": "Consistent location loitering 25s open daylight", "mode": "req", "payload": _mk_req(_mk_ev("p10-a", "perimeter_loitering", 25.0, 0.90, meta={"track_count": 1, "lighting": "daylight"})), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": False},
        {"pair_id": "P10_conflict_loc_loit", "pair_group": "P10", "label": "CONFLICTING location loitering 25s open daylight", "mode": "req", "payload": _mk_req(_mk_ev("p10-b", "perimeter_loitering", 25.0, 0.90, meta={"track_count": 1, "lighting": "daylight"}), ctx={"zone_id": "zone-mismatch"}), "z": z_open, "a": a_65, "l": l_std, "loc_conflict": True},
        # Pair 11: Loitering 120s vs 180s (tests flat saturation vs smooth ramp!)
        {"pair_id": "P11_loit_120s_ctrl", "pair_group": "P11", "label": "Loitering 120s controlled dusk", "mode": "req", "payload": _mk_req(_mk_ev("p11-a", "perimeter_loitering", 120.0, 0.91, meta={"track_count": 1, "lighting": "dusk"})), "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        {"pair_id": "P11_loit_180s_ctrl", "pair_group": "P11", "label": "Loitering 180s controlled dusk", "mode": "req", "payload": _mk_req(_mk_ev("p11-b", "perimeter_loitering", 180.0, 0.91, meta={"track_count": 1, "lighting": "dusk"})), "z": z_ctrl, "a": a_65, "l": l_std, "loc_conflict": False},
        # Pair 12: Complete missing observations vs partial sparse
        {"pair_id": "P12_missing_all", "pair_group": "P12", "label": "All CV observations missing (opaque event_id only)", "mode": "req", "payload": {"incident_id": "inc-p12-a", "event_ids": ["p12-a"], "osint_context": [], "camera_context": {}, "requested_output": []}, "z": {}, "a": {}, "l": {}, "loc_conflict": False},
        {"pair_id": "P12_sparse_single", "pair_group": "P12", "label": "Sparse single loitering 75s (coverage=55%, extended)", "mode": "req", "payload": _mk_req(_mk_ev("p12-b", "perimeter_loitering", 75.0, 0.88, meta={"track_count": 1})), "z": {}, "a": {}, "l": {}, "loc_conflict": False},
    ]
    return pairs


def build_and_freeze_holdout_120() -> tuple[list[dict[str, Any]], str]:
    """Generate and SHA-256 freeze 120 fresh unseen synthetic cases (seed=20270101)."""
    rng = random.Random(20270101)
    t0 = datetime(2027, 1, 2, 0, 0, 0, tzinfo=timezone.utc)
    z_opts = ["unconfigured", "open", "controlled", "restricted"]
    l_opts = ["none", "daylight", "dusk", "low_light", "unlit_night"]
    durs = [3.5, 8.0, 14.0, 28.0, 45.0, 62.0, 95.0, 125.0, 175.0, 230.0]
    confs = [0.34, 0.56, 0.62, 0.66, 0.78, 0.89, 0.96]
    cases: list[dict[str, Any]] = []

    for i in range(100):
        et = CORE_5[i % 5]
        zk = z_opts[rng.randrange(len(z_opts))]
        lk = l_opts[rng.randrange(len(l_opts))]
        dur = durs[rng.randrange(len(durs))]
        conf = confs[rng.randrange(len(confs))]
        use_area = rng.random() < 0.65
        tc = rng.choice([1, 2, 4, 10, 35, 95, 160]) if et == "crowd_density" else rng.choice([1, 2, 3])
        corrob = rng.choice(["single", "unverified", "verified"])
        loc_conflict = (rng.random() < 0.12)
        meta: dict[str, Any] = {"track_count": tc}
        if lk != "none":
            meta["lighting"] = lk
        ctx = {"zone_id": "zone-conflict-test"} if loc_conflict else {}
        ts = (t0 + timedelta(minutes=i * 3)).isoformat().replace("+00:00", "Z")
        eid = f"hold24e-{i+1:03d}"
        if corrob == "single":
            ev = _mk_ev(eid, et, dur, conf, meta=meta, ts=ts)
            cases.append({
                "case_id": eid, "mode": "req", "payload": _mk_req(ev, ctx=ctx),
                "zone_key": zk, "use_area": use_area, "use_light": lk != "none",
                "loc_conflict": loc_conflict, "data_origin": "synthetic_frozen_holdout",
            })
        else:
            ev1 = _mk_ev(eid + "-a", et, dur, conf, meta=meta, ts=ts)
            ev2 = _mk_ev(eid + "-b", et, dur, conf, cam="cam-gate-02", meta=meta, ts=ts)
            cases.append({
                "case_id": eid, "mode": "batch", "events": [ev1, ev2],
                "verified_assoc": corrob == "verified",
                "zone_key": zk, "use_area": use_area, "use_light": lk != "none",
                "loc_conflict": loc_conflict, "data_origin": "synthetic_frozen_holdout",
            })

    # 20 structured holdout ordering pairs (matched same context across 5 categories x 2 durations x 2 zones)
    for zi, zk in enumerate(("open", "controlled")):
        for di, dur in enumerate((8.0, 110.0)):
            for et in CORE_5:
                eid = f"hold24e-ord-{zk[:4]}-{int(dur)}s-{et[:4]}"
                ev = _mk_ev(eid, et, dur, 0.91, meta={"track_count": 2, "lighting": "dusk"})
                cases.append({
                    "case_id": eid, "mode": "req", "payload": _mk_req(ev),
                    "zone_key": zk, "use_area": True, "use_light": True,
                    "loc_conflict": False, "data_origin": "synthetic_frozen_holdout",
                })

    assert len(cases) == 120
    text = "\n".join(json.dumps(c, ensure_ascii=False) for c in cases) + "\n"
    sha = _sha256_text(text)
    HOLDOUT_JSONL.write_text(text, encoding="utf-8")
    HOLDOUT_MANIFEST.write_text(json.dumps({
        "seed": 20270101, "count": len(cases), "sha256": sha,
        "frozen_note": "Generated and hashed BEFORE evaluating Phase 24E candidates; never tuned against.",
    }, indent=2), encoding="utf-8")
    return cases, sha


def _run_suite_21(path: Path, zmaps: dict, amaps: dict, lmaps: dict, constraints: list[dict[str, Any]], spec: CandidatePolicySpec) -> dict[str, Any]:
    cases = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    scores, tiers, yt, yp = [], [], [], []
    by_id: dict[str, float] = {}
    for c in cases:
        cc = c["context_config"]
        zmap, amap, lmap = zmaps[cc["zone_key"]], amaps[cc["area_key"]], lmaps[cc["light_key"]]
        if c["input_mode"] == "cv_batch":
            fov = {k: frozenset(v) for k, v in c["camera_fov_groups"].items()} if c.get("camera_fov_groups") is not None else None
            assoc = [tuple(p) for p in c["verified_event_associations"]] if c.get("verified_event_associations") is not None else None
            b = build_features_from_cv_events(
                c["cv_events"], incident_id=f"inc-{c['case_id']}",
                zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap,
                camera_fov_groups=fov, verified_event_associations=assoc,
            )
        else:
            b = build_features_from_ai_request(c["request_payload"], zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap)
        out = score_bundle_offline(b, spec, location_conflict=False)
        by_id[c["case_id"]] = out.threat_score
        scores.append(out.threat_score)
        tiers.append(c["independent_expectation"]["expected_priority_tier"])
        yt.append(c["independent_expectation"]["expected_mandatory_review"])
        yp.append(out.human_review_required)

    cpass, cfails = 0, []
    for con in constraints:
        lv, rv = by_id[con["lhs"]], by_id[con["rhs"]]
        ok = (lv > rv) if con["op"] == "gt" else ((lv >= rv) if con["op"] == "gte" else abs(lv - rv) < 1e-6)
        if ok:
            cpass += 1
        else:
            cfails.append(con["id"])

    sa, ta = np.array(scores, float), np.array(tiers, float)
    yta, ypa = np.array(yt, bool), np.array(yp, bool)
    tp, fn, fp, tn = int(np.sum(yta & ypa)), int(np.sum(yta & ~ypa)), int(np.sum(~yta & ypa)), int(np.sum(~yta & ~ypa))
    rec = round(tp / (tp + fn), 4) if (tp + fn) else None
    prec = round(tp / (tp + fp), 4) if (tp + fp) else None
    return {
        "n": len(cases),
        "mean_score": round(float(sa.mean()), 2),
        "p50": round(float(np.median(sa)), 2),
        "p90": round(float(np.percentile(sa, 90)), 2),
        "ge_70": int(np.sum(sa >= 70.0)),
        "hr_true_pct": round(100.0 * float(ypa.mean()), 1),
        "spearman_rho_synthetic": round(float(spearmanr(sa, ta).statistic), 4),
        "kendall_tau_synthetic": round(float(kendalltau(sa, ta).statistic), 4),
        "tp": tp, "fn": fn, "fp": fp, "tn": tn, "recall": rec, "precision": prec,
        "constraints_passed": cpass, "constraints_total": len(constraints), "failed_constraints": cfails,
    }


def _check_determinism_and_safety(spec: CandidatePolicySpec) -> dict[str, Any]:
    """Verify determinism, duplicate invariance & mandatory safety gates for a candidate."""
    ev = _mk_ev("det-1", "perimeter_loitering", 35.0, 0.90, meta={"track_count": 1, "lighting": "daylight"})
    z_open = {"zone-north-gate": ("open", 0.2)}
    l_std = {"daylight": 0.0}
    b1 = build_features_from_cv_events([ev], incident_id="inc-det", zone_risk_map=z_open, lighting_risk_map=l_std)
    b2 = build_features_from_cv_events([ev, ev], incident_id="inc-det", zone_risk_map=z_open, lighting_risk_map=l_std)
    r1 = score_bundle_offline(b1, spec)
    r1_rep = score_bundle_offline(b1, spec)
    r2 = score_bundle_offline(b2, spec)
    det_ok = (r1.threat_score == r1_rep.threat_score) and (r1.human_review_required == r1_rep.human_review_required)
    dup_ok = (r1.threat_score == r2.threat_score) and (r1.human_review_required == r2.human_review_required)

    # Mandatory safety gates
    violations: list[str] = []
    # 1. Missing observations
    bm = build_features_from_ai_request({"incident_id": "m", "event_ids": ["m1"], "osint_context": [], "camera_context": {}, "requested_output": []})
    if not score_bundle_offline(bm, spec).human_review_required:
        violations.append("missing_observations")
    # 2. Low CV confidence
    bl = build_features_from_ai_request(_mk_req(_mk_ev("lc", "perimeter_loitering", 5.0, 0.45)), zone_risk_map=z_open)
    if not score_bundle_offline(bl, spec).human_review_required:
        violations.append("low_cv_confidence")
    # 3. Unknown event type
    bu = build_features_from_ai_request(_mk_req(_mk_ev("uk", "fire_smoke", 15.0, 0.95)), zone_risk_map=z_open)
    if not score_bundle_offline(bu, spec).human_review_required:
        violations.append("unknown_event_type")
    # 4. Lower-score mandatory event inside multi-event batch
    ev_a = _mk_ev("ba", "perimeter_loitering", 120.0, 0.95)
    ev_b = _mk_ev("bb", "abandoned_object", 10.0, 0.95)
    bb = build_features_from_cv_events([ev_a, ev_b], incident_id="inc-b", zone_risk_map=z_open)
    if not score_bundle_offline(bb, spec).human_review_required:
        violations.append("batch_mandatory_review_erased")
    # 5. Score >= 70 mandatory review
    ev_hi = _mk_ev("hi", "zone_intrusion", 120.0, 0.95, meta={"track_count": 100, "lighting": "unlit_night"})
    bh = build_features_from_ai_request(_mk_req(ev_hi), zone_risk_map={"zone-north-gate": ("restricted", 1.0)}, zone_area_sqm_map={"zone-north-gate": 30.0}, lighting_risk_map={"unlit_night": 1.0})
    rh = score_bundle_offline(bh, spec)
    if rh.threat_score >= 70.0 and not rh.human_review_required:
        violations.append("score_ge_70")

    return {"deterministic": det_ok, "duplicate_invariant": dup_ok, "safety_violations": violations}


def _make_plots(p24d_by_pol: dict[str, list[tuple[str, float]]], summary_by_pol: dict[str, dict[str, Any]]) -> list[str]:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []

    # Plot 1: Event-specific duration curves vs uniform 120s
    ds = np.linspace(0, 260, 261)
    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    ax.plot(ds, np.minimum(1.0, ds / 120.0) * 25.0, linestyle="--", linewidth=2.2, color="#333333", label="Baseline uniform linear (120s cap)")
    colors = {
        "zone_intrusion": "#c0392b",
        "restricted_area_presence": "#8e44ad",
        "perimeter_loitering": "#2980b9",
        "abandoned_object": "#d35400",
        "crowd_density": "#27ae60",
    }
    for et, col in colors.items():
        ys = [duration_norm_event_specific(et, float(d)) * 25.0 for d in ds]
        ax.plot(ds, ys, linewidth=2.0, color=col, label=f"24E {et.replace('_', ' ')}")
    ax.set_title("Phase 24E — Duration Contribution Curves (Max 25 pts, Provisional)", fontsize=11, fontweight="bold")
    ax.set_xlabel("Observed Duration (seconds)")
    ax.set_ylabel("Weighted Duration Points (0–25)")
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8.2, loc="lower right")
    p1 = PLOTS_DIR / "phase24e_duration_curves.png"
    fig.tight_layout()
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    paths.append(str(p1))

    # Plot 2: Score distribution by canonical category (baseline vs combined_70 vs combined_24e)
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    x = np.arange(len(CORE_5))
    w = 0.26
    sel_pols = [("baseline_v0_2", "#7f8c8d", "Baseline v0.2"), ("cand_combined_70", "#e67e22", "Phase 21B cand_combined_70"), ("cand_combined_24e", "#1f77b4", "Phase 24E cand_combined_24e")]
    for idx, (pname, col, lbl) in enumerate(sel_pols):
        means = []
        for et in CORE_5:
            vals = [sc for e, sc in p24d_by_pol[pname] if e == et or (et == "restricted_area_presence" and e == "restricted_area_presenc")]
            means.append(float(np.mean(vals)) if vals else 0.0)
        bars = ax.bar(x + (idx - 1) * w, means, width=w, color=col, label=lbl)
        for b in bars:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.6, f"{b.get_height():.1f}", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(x)
    ax.set_xticklabels([e.replace("_", "\n") for e in CORE_5], fontsize=8.5)
    ax.set_ylabel("Mean Threat Score (Phase 24D 118-scenario set)")
    ax.set_title("Phase 24E — Mean Review-Priority Score by Category (Synthetic Validation Only)", fontsize=11, fontweight="bold")
    ax.set_ylim(0, 62)
    ax.grid(axis="y", alpha=0.25)
    ax.legend(fontsize=8.5)
    p2 = PLOTS_DIR / "phase24e_score_distributions_by_category.png"
    fig.tight_layout()
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    paths.append(str(p2))

    # Plot 3: Suite-level constraint pass rate & HR% comparison
    names = list(summary_by_pol.keys())
    short = ["v0.2", "c70", "cat_v1", "dur_v1", "unc_v1", "comb24E"]
    xp = np.arange(len(names))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.3))
    c600 = [100.0 * summary_by_pol[n]["suite_600"]["constraints_passed"] / summary_by_pol[n]["suite_600"]["constraints_total"] for n in names]
    c240 = [100.0 * summary_by_pol[n]["unseen_240"]["constraints_passed"] / summary_by_pol[n]["unseen_240"]["constraints_total"] for n in names]
    chold = [100.0 * summary_by_pol[n]["frozen_holdout_120"]["constraints_passed"] / summary_by_pol[n]["frozen_holdout_120"]["constraints_total"] for n in names]
    ax1.bar(xp - 0.25, c600, width=0.24, label="600-case (26 cons)")
    ax1.bar(xp, c240, width=0.24, label="Unseen 240 (8 cons)")
    ax1.bar(xp + 0.25, chold, width=0.24, label="Frozen 120 (16 cons)")
    ax1.set_xticks(xp)
    ax1.set_xticklabels(short, fontsize=8.5)
    ax1.set_ylim(0, 126)
    ax1.set_ylabel("Ordering Constraints Passed (%)")
    ax1.set_title("Ordering-Constraint Agreement")
    ax1.grid(axis="y", alpha=0.25)
    ax1.legend(fontsize=7.6, loc="upper center", ncol=3, frameon=True)

    hr_p24d = [summary_by_pol[n]["phase24d_118"]["hr_true_pct"] for n in names]
    hr_1500 = [summary_by_pol[n]["phase23_1500"]["hr_true_pct"] for n in names]
    ax2.bar(xp - 0.16, hr_p24d, width=0.31, label="Phase 24D (118)", color="#2c3e50")
    ax2.bar(xp + 0.16, hr_1500, width=0.31, label="Phase 23 (1,500)", color="#16a085")
    ax2.set_xticks(xp)
    ax2.set_xticklabels(short, fontsize=8.5)
    ax2.set_ylim(0, 118)
    ax2.set_ylabel("Mandatory Human Review Rate (%)")
    ax2.set_title("Review Burden Across Suites")
    ax2.grid(axis="y", alpha=0.25)
    ax2.legend(fontsize=7.8, loc="upper center", ncol=2, frameon=True)
    fig.suptitle("Phase 24E — Offline Candidate Policy Comparison (NOT Real-World Accuracy)", fontsize=11, fontweight="bold")
    p3 = PLOTS_DIR / "phase24e_ordering_and_hr_comparison.png"
    fig.tight_layout()
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    paths.append(str(p3))
    return paths


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    specs = get_candidate_specs()

    # Freeze fresh unseen 120-case holdout FIRST (hashed before any scoring!)
    holdout_120, holdout_sha = build_and_freeze_holdout_120()
    p24d_scenarios = build_p24d_scenarios()
    paired = build_paired_scenarios()
    p21a_cons = json.loads(P21A_CON.read_text(encoding="utf-8"))
    if isinstance(p21a_cons, dict):
        p21a_cons = p21a_cons.get("constraints", [])
    p21b_cons = [
        {"id": "unseen_abandoned_gte_loit_long", "op": "gte", "lhs": "p21b-pair-aband-long", "rhs": "p21b-pair-perim-long"},
        {"id": "unseen_restricted_gte_loit_long", "op": "gte", "lhs": "p21b-pair-restr-long", "rhs": "p21b-pair-perim-long"},
        {"id": "unseen_intrusion_gt_loit_long", "op": "gt", "lhs": "p21b-pair-zone_-long", "rhs": "p21b-pair-perim-long"},
        {"id": "unseen_long_gt_short_loit", "op": "gt", "lhs": "p21b-pair-perim-long", "rhs": "p21b-pair-perim-short"},
        {"id": "unseen_long_gt_short_aband", "op": "gt", "lhs": "p21b-pair-aband-long", "rhs": "p21b-pair-aband-short"},
        {"id": "unseen_long_gt_short_restr", "op": "gt", "lhs": "p21b-pair-restr-long", "rhs": "p21b-pair-restr-short"},
        {"id": "unseen_long_gt_short_intr", "op": "gt", "lhs": "p21b-pair-zone_-long", "rhs": "p21b-pair-zone_-short"},
        {"id": "unseen_long_gt_short_crowd", "op": "gt", "lhs": "p21b-pair-crowd-long", "rhs": "p21b-pair-crowd-short"},
    ]
    # 16 holdout ordering constraints on frozen 120
    hold_cons = []
    for zk in ("open", "controlled"):
        for dur in (8, 110):
            hold_cons.append({"id": f"h_{zk}_{dur}_intr_gt_loit", "op": "gt", "lhs": f"hold24e-ord-{zk[:4]}-{dur}s-zone", "rhs": f"hold24e-ord-{zk[:4]}-{dur}s-peri"})
            hold_cons.append({"id": f"h_{zk}_{dur}_abnd_gte_loit", "op": "gte", "lhs": f"hold24e-ord-{zk[:4]}-{dur}s-aban", "rhs": f"hold24e-ord-{zk[:4]}-{dur}s-peri"})
            hold_cons.append({"id": f"h_{zk}_{dur}_rest_gte_loit", "op": "gte", "lhs": f"hold24e-ord-{zk[:4]}-{dur}s-rest", "rhs": f"hold24e-ord-{zk[:4]}-{dur}s-peri"})
            hold_cons.append({"id": f"h_{zk}_{dur}_loit_gt_crowd", "op": "gt", "lhs": f"hold24e-ord-{zk[:4]}-{dur}s-peri", "rhs": f"hold24e-ord-{zk[:4]}-{dur}s-crow"})

    # Pre-parse 1,500 Phase 23 cases once (with location conflict status from real resolver!)
    p23_raw = [json.loads(l) for l in P23_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    p23_bundles = []
    for rec in p23_raw:
        req = AIAnalyzeRequest.model_validate(rec["payload"])
        cf = rec["config_flags"]
        fb = build_features_from_ai_request(
            req,
            zone_risk_map=P23_ZONE_MAP if cf["use_zone_config"] else {},
            zone_area_sqm_map=P23_AREA_MAP if cf["use_area_config"] else {},
            lighting_risk_map=P23_LIGHT_MAP if cf["use_lighting_config"] else {},
        )
        obs = [e.to_dict() for e in fb.events]
        sel = obs[0] if obs else None
        vloc = resolve_verified_location(
            req,
            camera_location_map=P23_CAM_MAP if cf["use_camera_location_registry"] else {},
            selected_observation=sel,
            all_observations=obs,
        )
        p23_bundles.append((rec, fb, vloc.get("location_status") == "conflicting"))

    summary_by_pol: dict[str, dict[str, Any]] = {}
    p24d_by_pol: dict[str, list[tuple[str, float]]] = {}
    paired_rows: list[dict[str, Any]] = []
    p24d_cmp_rows: list[dict[str, Any]] = []

    for pname, spec in specs.items():
        # 1. Determinism & safety checks
        safe = _check_determinism_and_safety(spec)

        # 2. Phase 24D 118 scenarios (includes 20 historical active manual + 40 Phase 24C pilot!)
        sc_118, hr_118, hist20_sc, hist20_hr, p40_sc, p40_hr = [], 0, [], 0, [], 0
        cat_pairs: list[tuple[str, float]] = []
        for s in p24d_scenarios:
            if s["input_mode"] == "cv_batch":
                b = build_features_from_cv_events(
                    s["cv_events"], incident_id=f"inc-{s['scenario_id']}",
                    zone_risk_map=P24D_ZONES[s["zone_key"]], zone_area_sqm_map=P24D_AREAS[s["area_key"]],
                    lighting_risk_map=P24D_LIGHTS[s["light_key"]], camera_fov_groups=P24D_FOV,
                    verified_event_associations=s["verified_event_associations"],
                )
                et = s["cv_events"][0].get("event_type") or "unavailable"
                loc_c = False
            else:
                b = build_features_from_ai_request(
                    s["payload"], zone_risk_map=P24D_ZONES[s["zone_key"]],
                    zone_area_sqm_map=P24D_AREAS[s["area_key"]], lighting_risk_map=P24D_LIGHTS[s["light_key"]],
                )
                et = s["payload"].get("event_type") or "unavailable"
                loc_c = "CONFLICTING" in s["notes"] or s["scenario_id"] in ("P24C-p40-38", "P24C-p40-39")
            out = score_bundle_offline(b, spec, location_conflict=loc_c)
            sc_118.append(out.threat_score)
            hr_118 += int(out.human_review_required)
            cat_pairs.append((et, out.threat_score))
            if s["source_group"] == "historical_manual_suite_c_active":
                hist20_sc.append(out.threat_score)
                hist20_hr += int(out.human_review_required)
            if s["source_group"] == "phase24c_pilot_40":
                p40_sc.append(out.threat_score)
                p40_hr += int(out.human_review_required)
        p24d_by_pol[pname] = cat_pairs

        # 3. Suite 600 & Unseen 240
        r600 = _run_suite_21(P21A_JSONL, P21A_ZONE_MAPS, P21A_AREA_MAPS, P21A_LIGHT_MAPS, p21a_cons, spec)
        r240 = _run_suite_21(P21B_JSONL, P21B_ZONES, P21B_AREAS, P21B_LIGHTS, p21b_cons, spec)

        # 4. Phase 23 1,500 cases (incl. location_conflict HR gating check!)
        p23_scores, p23_hr, loc_conf_hr_false = [], 0, 0
        for _, fb, is_conf in p23_bundles:
            out = score_bundle_offline(fb, spec, location_conflict=is_conf)
            p23_scores.append(out.threat_score)
            p23_hr += int(out.human_review_required)
            if is_conf and not out.human_review_required:
                loc_conf_hr_false += 1

        # 5. Frozen Unseen Holdout 120
        z_lut = {"unconfigured": {}, "open": {"zone-north-gate": ("open", 0.2)}, "controlled": {"zone-north-gate": ("controlled", 0.6)}, "restricted": {"zone-north-gate": ("restricted", 1.0)}}
        a_lut = {"zone-north-gate": 65.0}
        l_lut = {"daylight": 0.0, "dusk": 0.5, "low_light": 0.8, "unlit_night": 1.0}
        fov_lut = {"cam-gate-01": frozenset({"fov-g"}), "cam-gate-02": frozenset({"fov-g"})}
        h_scores, h_hr, h_by_id = [], 0, {}
        for hc in holdout_120:
            if hc["mode"] == "batch":
                b = build_features_from_cv_events(
                    hc["events"], incident_id=f"inc-{hc['case_id']}",
                    zone_risk_map=z_lut[hc["zone_key"]], zone_area_sqm_map=a_lut if hc["use_area"] else {},
                    lighting_risk_map=l_lut if hc["use_light"] else {}, camera_fov_groups=fov_lut,
                    verified_event_associations=[(hc["events"][0]["event_id"], hc["events"][1]["event_id"])] if hc["verified_assoc"] else [],
                )
            else:
                b = build_features_from_ai_request(
                    hc["payload"], zone_risk_map=z_lut[hc["zone_key"]],
                    zone_area_sqm_map=a_lut if hc["use_area"] else {},
                    lighting_risk_map=l_lut if hc["use_light"] else {},
                )
            out = score_bundle_offline(b, spec, location_conflict=hc["loc_conflict"])
            h_scores.append(out.threat_score)
            h_hr += int(out.human_review_required)
            h_by_id[hc["case_id"]] = out.threat_score
        hc_pass, hc_fail = 0, []
        for con in hold_cons:
            lv, rv = h_by_id[con["lhs"]], h_by_id[con["rhs"]]
            ok = (lv > rv) if con["op"] == "gt" else (lv >= rv)
            if ok:
                hc_pass += 1
            else:
                hc_fail.append(con["id"])

        summary_by_pol[pname] = {
            "version": spec.version,
            "description": spec.description,
            "safety": safe,
            "hist_manual_20": {"mean_score": round(float(np.mean(hist20_sc)), 2), "hr_true": hist20_hr, "hr_true_pct": round(100.0 * hist20_hr / 20, 1)},
            "phase24c_pilot_40": {"mean_score": round(float(np.mean(p40_sc)), 2), "hr_true": p40_hr, "hr_true_pct": round(100.0 * p40_hr / 40, 1)},
            "phase24d_118": {"mean_score": round(float(np.mean(sc_118)), 2), "min": round(float(np.min(sc_118)), 2), "max": round(float(np.max(sc_118)), 2), "ge_70": int(sum(1 for v in sc_118 if v >= 70.0)), "hr_true": hr_118, "hr_true_pct": round(100.0 * hr_118 / len(sc_118), 1)},
            "suite_600": r600,
            "unseen_240": r240,
            "phase23_1500": {"n": 1500, "mean_score": round(float(np.mean(p23_scores)), 2), "hr_true": p23_hr, "hr_true_pct": round(100.0 * p23_hr / 1500, 1), "location_conflict_hr_false": loc_conf_hr_false},
            "frozen_holdout_120": {"n": 120, "mean_score": round(float(np.mean(h_scores)), 2), "hr_true": h_hr, "hr_true_pct": round(100.0 * h_hr / 120, 1), "constraints_passed": hc_pass, "constraints_total": len(hold_cons), "failed_constraints": hc_fail},
        }

    # Build paired scenario-level comparison table across ALL 6 candidates
    for ps in paired:
        row: dict[str, Any] = {"pair_id": ps["pair_id"], "pair_group": ps["pair_group"], "label": ps["label"], "expected_priority_independent": ""}
        for pname, spec in specs.items():
            if ps["mode"] == "batch":
                b = build_features_from_cv_events(ps["events"], incident_id=f"inc-{ps['pair_id']}", zone_risk_map=ps["z"], zone_area_sqm_map=ps["a"], lighting_risk_map=ps["l"], camera_fov_groups=ps["fov"], verified_event_associations=ps["assoc"])
            else:
                b = build_features_from_ai_request(ps["payload"], zone_risk_map=ps["z"], zone_area_sqm_map=ps["a"], lighting_risk_map=ps["l"])
            out = score_bundle_offline(b, spec, location_conflict=ps["loc_conflict"])
            row[f"{pname}_score"] = out.threat_score
            row[f"{pname}_ac"] = out.analysis_confidence
            row[f"{pname}_cov"] = out.evidence_coverage
            row[f"{pname}_hr"] = out.human_review_required
        paired_rows.append(row)

    # Save Phase 24D 118-row baseline vs cand_combined_24e CSV table
    for s in p24d_scenarios:
        if s["input_mode"] == "cv_batch":
            b = build_features_from_cv_events(s["cv_events"], incident_id=f"inc-{s['scenario_id']}", zone_risk_map=P24D_ZONES[s["zone_key"]], zone_area_sqm_map=P24D_AREAS[s["area_key"]], lighting_risk_map=P24D_LIGHTS[s["light_key"]], camera_fov_groups=P24D_FOV, verified_event_associations=s["verified_event_associations"])
            loc_c = False
        else:
            b = build_features_from_ai_request(s["payload"], zone_risk_map=P24D_ZONES[s["zone_key"]], zone_area_sqm_map=P24D_AREAS[s["area_key"]], lighting_risk_map=P24D_LIGHTS[s["light_key"]])
            loc_c = "CONFLICTING" in s["notes"] or s["scenario_id"] in ("P24C-p40-38", "P24C-p40-39")
        rb = score_bundle_offline(b, specs["baseline_v0_2"], location_conflict=loc_c)
        rc = score_bundle_offline(b, specs["cand_combined_24e"], location_conflict=loc_c)
        r7 = score_bundle_offline(b, specs["cand_combined_70"], location_conflict=loc_c)
        p24d_cmp_rows.append({
            "scenario_id": s["scenario_id"], "source_group": s["source_group"],
            "baseline_score": rb.threat_score, "baseline_hr": rb.human_review_required, "baseline_ac": rb.analysis_confidence,
            "cand70_score": r7.threat_score, "cand70_hr": r7.human_review_required,
            "cand24e_score": rc.threat_score, "cand24e_hr": rc.human_review_required, "cand24e_ac": rc.analysis_confidence,
            "delta_24e_vs_base": round(rc.threat_score - rb.threat_score, 2),
            "expected_priority_independent": "",
        })

    # Write CSVs & JSON summary
    with (OUT_DIR / "phase24e_paired_comparison.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(paired_rows[0].keys()))
        w.writeheader()
        w.writerows(paired_rows)
    with (OUT_DIR / "phase24e_118_comparison.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(p24d_cmp_rows[0].keys()))
        w.writeheader()
        w.writerows(p24d_cmp_rows)

    plot_paths = _make_plots(p24d_by_pol, summary_by_pol)
    full_summary = {
        "disclaimer": "SYNTHETIC VALIDATION ONLY — 0 real human labels collected; calibration pending Phase 24C annotations. Production provisional-v0.2 and Ollama v1.4 UNCHANGED.",
        "frozen_holdout_sha256": holdout_sha,
        "candidates": summary_by_pol,
        "paired_scenarios": paired_rows,
        "plots": plot_paths,
    }
    (OUT_DIR / "phase24e_summary.json").write_text(json.dumps(full_summary, indent=2), encoding="utf-8")
    print(json.dumps({"frozen_holdout_sha256": holdout_sha, "plots": plot_paths, "candidates": {k: {"600_cons": f"{v['suite_600']['constraints_passed']}/{v['suite_600']['constraints_total']}", "600_rho": v["suite_600"]["spearman_rho_synthetic"], "600_fn": v["suite_600"]["fn"], "240_cons": f"{v['unseen_240']['constraints_passed']}/{v['unseen_240']['constraints_total']}", "240_fn": v["unseen_240"]["fn"], "hold120_cons": f"{v['frozen_holdout_120']['constraints_passed']}/{v['frozen_holdout_120']['constraints_total']}", "hold120_mean": v["frozen_holdout_120"]["mean_score"], "p23_loc_conf_ungated": v["phase23_1500"]["location_conflict_hr_false"], "p24d_hr_pct": v["phase24d_118"]["hr_true_pct"], "p24d_mean": v["phase24d_118"]["mean_score"], "safety_violations": v["safety"]["safety_violations"]} for k, v in summary_by_pol.items()}}, indent=2))


if __name__ == "__main__":
    main()
