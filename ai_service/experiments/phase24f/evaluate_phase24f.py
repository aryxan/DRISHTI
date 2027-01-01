"""Phase 24F — Crowd-density interaction validation, historical replay & 320-case eval.

Produces:
- `fresh_dev_160.jsonl` (seed 20270201) + `frozen_holdout_160.jsonl` (seed 20270202,
  SHA-256 hashed BEFORE scoring — zero tuning against holdout!).
- Full 118-scenario Phase 24D comparison CSV/JSON across `provisional-v0.2`,
  `cand_combined_24e`, and `cand_combined_24f`.
- Detailed crowd-density root-cause & deep-dive comparison.
- Synthetic TP/FN/FP/TN counts, review workload, ordering consistency & 3 plots.

STRICT DISCLAIMER: All expected priorities/review flags below are SYNTHETIC
EXPECTATIONS derived independently from scenario specs — NOT real human ground
truth and NOT real-world accuracy. Production `provisional-v0.2` unchanged!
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

from ai_service.experiments.phase24d.replay_and_validate import (
    SYN_AREAS as P24D_AREAS,
    SYN_FOV as P24D_FOV,
    SYN_LIGHTS as P24D_LIGHTS,
    SYN_ZONES as P24D_ZONES,
    build_all_scenarios as build_p24d_scenarios,
)
from ai_service.experiments.phase24e.policies import get_candidate_specs, score_bundle_offline
from ai_service.experiments.phase24f.policies_24f import (
    crowd_density_component_24f,
    score_cand_combined_24f,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events

OUT_DIR = Path(__file__).resolve().parent
PLOTS_DIR = OUT_DIR / "plots"
DEV_JSONL = OUT_DIR / "fresh_dev_160.jsonl"
HOLD_JSONL = OUT_DIR / "frozen_holdout_160.jsonl"
HOLD_MANIFEST = OUT_DIR / "frozen_holdout_160_manifest.json"

CORE_5 = [
    "perimeter_loitering",
    "zone_intrusion",
    "crowd_density",
    "abandoned_object",
    "restricted_area_presence",
]

Z_LUT = {
    "unconfigured": {},
    "open": {"zone-north-gate": ("open", 0.2)},
    "controlled": {"zone-north-gate": ("controlled", 0.6)},
    "restricted": {"zone-north-gate": ("restricted", 1.0)},
}
A_LUT = {"zone-north-gate": 65.0}
L_LUT = {"daylight": 0.0, "dusk": 0.5, "low_light": 0.8, "unlit_night": 1.0}
FOV_LUT = {"cam-gate-01": frozenset({"fov-g"}), "cam-gate-02": frozenset({"fov-g"})}


def _mk_ev(eid: str, et: str, dur: float, conf: float, *, cam: str = "cam-gate-01", meta: dict[str, Any] | None = None, ts: str = "2027-01-01T00:00:00Z") -> dict[str, Any]:
    return {
        "event_id": eid, "camera_id": cam, "event_type": et, "timestamp": ts,
        "zone_id": "zone-north-gate", "duration_sec": float(dur), "confidence": float(conf),
        "evidence_uri": f"local://synthetic/phase24f/{eid}", "evidence_sha256": "f" * 64,
        "metadata": dict(meta or {}),
    }


def _mk_req(ev: dict[str, Any], *, ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "incident_id": f"inc-{ev['event_id']}", "event_ids": [ev["event_id"]], **ev,
        "osint_context": [], "camera_context": dict(ctx or {}), "requested_output": [],
    }


def _synthetic_expectation(
    *,
    et: str | None,
    dur: float,
    conf: float,
    zk: str,
    use_area: bool,
    tc: int,
    corrob: str,
    lk: str,
    loc_conflict: bool,
    obstruction: bool,
) -> dict[str, Any]:
    """Independent scenario-spec expectation (SYNTHETIC ONLY — never human ground truth!)."""
    if et is None:
        return {"exp_hr": True, "exp_tier": 3}
    density = (tc / 65.0) if (et == "crowd_density" and use_area) else None
    exp_hr = (
        conf < 0.60
        or loc_conflict
        or et in ("zone_intrusion", "abandoned_object", "restricted_area_presence")
        or (et == "crowd_density" and (density is None or density >= 1.2 or obstruction or zk == "unconfigured"))
        or (et == "perimeter_loitering" and dur >= 60.0 and zk in ("controlled", "restricted", "unconfigured"))
    )
    # Ordinal operational priority tier (0=routine, 1=low, 2=moderate, 3=high)
    z_val = {"unconfigured": 1, "open": 0, "controlled": 1, "restricted": 2}[zk]
    if et == "zone_intrusion":
        tier = 3 if (dur >= 45 or z_val == 2 or corrob == "verified") else 2
    elif et in ("abandoned_object", "restricted_area_presence"):
        tier = 3 if (dur >= 90 and z_val >= 1) else (2 if dur >= 30 else 1)
    elif et == "crowd_density":
        if obstruction or (density is not None and density >= 1.5 and dur >= 60):
            tier = 3
        elif density is not None and density >= 1.2:
            tier = 2
        elif density is None:
            tier = 1
        else:
            tier = 0 if density < 0.3 else 1
    else:  # perimeter_loitering
        if dur >= 90 and z_val == 2 and corrob == "verified":
            tier = 3
        elif dur >= 60 and z_val >= 1:
            tier = 2
        elif dur >= 20:
            tier = 1
        else:
            tier = 0
    return {"exp_hr": bool(exp_hr), "exp_tier": int(tier)}


def _build_split_160(seed: int, prefix: str, base_dt: datetime) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed)
    cases: list[dict[str, Any]] = []
    z_opts = ["unconfigured", "open", "controlled", "restricted"]
    l_opts = ["none", "daylight", "dusk", "low_light", "unlit_night"]
    durs = [4.0, 9.0, 18.0, 35.0, 55.0, 65.0, 95.0, 130.0, 185.0, 240.0]
    confs = [0.35, 0.56, 0.65, 0.79, 0.89, 0.96]

    # 130 stratified random cases (26 each of 5 canonical categories; includes ~10% loc_conflict)
    for i in range(130):
        et = CORE_5[i % 5]
        zk = z_opts[rng.randrange(len(z_opts))]
        lk = l_opts[rng.randrange(len(l_opts))]
        dur = durs[rng.randrange(len(durs))]
        conf = confs[rng.randrange(len(confs))]
        use_area = rng.random() < 0.70
        if et == "crowd_density":
            tc = rng.choice([5, 10, 25, 48, 80, 110, 145, 180])
            obstruction = rng.random() < 0.15
        else:
            tc = rng.choice([1, 2, 3])
            obstruction = False
        corrob = rng.choice(["single", "unverified", "verified"])
        loc_conflict = rng.random() < 0.10
        meta: dict[str, Any] = {"track_count": tc}
        if lk != "none":
            meta["lighting"] = lk
        if obstruction:
            meta["egress_blocked"] = True
        ctx = {"zone_id": "zone-conflict-24f"} if loc_conflict else {}
        ts = (base_dt + timedelta(minutes=i * 2)).isoformat().replace("+00:00", "Z")
        eid = f"{prefix}-{i+1:03d}"
        exp = _synthetic_expectation(et=et, dur=dur, conf=conf, zk=zk, use_area=use_area, tc=tc, corrob=corrob, lk=lk, loc_conflict=loc_conflict, obstruction=obstruction)
        if corrob == "single":
            cases.append({
                "case_id": eid, "mode": "req", "event_type": et, "payload": _mk_req(_mk_ev(eid, et, dur, conf, meta=meta, ts=ts), ctx=ctx),
                "zone_key": zk, "use_area": use_area, "use_light": lk != "none", "loc_conflict": loc_conflict,
                "obstruction": obstruction, "synthetic_expectation": exp, "data_origin": f"synthetic_{prefix}",
            })
        else:
            ev1 = _mk_ev(eid + "-a", et, dur, conf, meta=meta, ts=ts)
            ev2 = _mk_ev(eid + "-b", et, dur, conf, cam="cam-gate-02", meta=meta, ts=ts)
            cases.append({
                "case_id": eid, "mode": "batch", "event_type": et, "events": [ev1, ev2],
                "verified_assoc": corrob == "verified", "zone_key": zk, "use_area": use_area,
                "use_light": lk != "none", "loc_conflict": loc_conflict, "obstruction": obstruction,
                "synthetic_expectation": exp, "data_origin": f"synthetic_{prefix}",
            })

    # 6 missing-CV-observation cases
    for i in range(6):
        eid = f"{prefix}-miss-{i+1:02d}"
        cases.append({
            "case_id": eid, "mode": "req", "event_type": "unavailable",
            "payload": {"incident_id": f"inc-{eid}", "event_ids": [eid], "osint_context": [], "camera_context": {}, "requested_output": []},
            "zone_key": "unconfigured", "use_area": False, "use_light": False, "loc_conflict": False,
            "obstruction": False, "synthetic_expectation": {"exp_hr": True, "exp_tier": 3}, "data_origin": f"synthetic_{prefix}",
        })

    # 24 structured ordering probes (6 pairs across crowd, category, duration, corroboration)
    def _probe(eid: str, et: str, dur: float, conf: float, zk: str, use_area: bool, tc: int, lk: str = "dusk", corrob: str = "single", obstruction: bool = False) -> None:
        meta = {"track_count": tc, "lighting": lk}
        if obstruction:
            meta["egress_blocked"] = True
        exp = _synthetic_expectation(et=et, dur=dur, conf=conf, zk=zk, use_area=use_area, tc=tc, corrob=corrob, lk=lk, loc_conflict=False, obstruction=obstruction)
        if corrob == "single":
            cases.append({
                "case_id": eid, "mode": "req", "event_type": et, "payload": _mk_req(_mk_ev(eid, et, dur, conf, meta=meta)),
                "zone_key": zk, "use_area": use_area, "use_light": True, "loc_conflict": False,
                "obstruction": obstruction, "synthetic_expectation": exp, "data_origin": f"synthetic_{prefix}_probe",
            })
        else:
            ev1 = _mk_ev(eid + "-a", et, dur, conf, meta=meta)
            ev2 = _mk_ev(eid + "-b", et, dur, conf, cam="cam-gate-02", meta=meta)
            cases.append({
                "case_id": eid, "mode": "batch", "event_type": et, "events": [ev1, ev2],
                "verified_assoc": True, "zone_key": zk, "use_area": use_area, "use_light": True,
                "loc_conflict": False, "obstruction": obstruction, "synthetic_expectation": exp,
                "data_origin": f"synthetic_{prefix}_probe",
            })

    # Crowd density probes (key Phase 24F check!)
    _probe(f"{prefix}-prb-crwd-long-low", "crowd_density", 180.0, 0.92, "open", True, 6, lk="daylight")
    _probe(f"{prefix}-prb-crwd-mod-high", "crowd_density", 60.0, 0.92, "open", True, 110, lk="dusk")
    _probe(f"{prefix}-prb-crwd-sust-high", "crowd_density", 180.0, 0.92, "open", True, 110, lk="dusk")
    _probe(f"{prefix}-prb-crwd-brief-mod", "crowd_density", 15.0, 0.92, "open", True, 45, lk="daylight")
    _probe(f"{prefix}-prb-crwd-noarea-50", "crowd_density", 60.0, 0.92, "open", False, 50, lk="daylight")
    _probe(f"{prefix}-prb-crwd-rest-corr", "crowd_density", 180.0, 0.93, "restricted", True, 110, lk="unlit_night", corrob="verified", obstruction=True)

    # Category ordering at 45s & 110s controlled dusk
    for tag, dur in (("45", 45.0), ("110", 110.0)):
        for et in CORE_5:
            _probe(f"{prefix}-prb-cat{tag}-{et[:4]}", et, dur, 0.91, "controlled", True, 4 if et == "crowd_density" else 2)

    # Duration & corroboration probes (8 more -> 6 + 10 + 8 = 24)
    _probe(f"{prefix}-prb-loit-5s", "perimeter_loitering", 5.0, 0.92, "controlled", True, 1)
    _probe(f"{prefix}-prb-loit-120s", "perimeter_loitering", 120.0, 0.92, "controlled", True, 1)
    _probe(f"{prefix}-prb-loit-180s", "perimeter_loitering", 180.0, 0.92, "controlled", True, 1)
    _probe(f"{prefix}-prb-abnd-10s", "abandoned_object", 10.0, 0.92, "controlled", True, 1)
    _probe(f"{prefix}-prb-abnd-200s", "abandoned_object", 200.0, 0.92, "controlled", True, 1)
    _probe(f"{prefix}-prb-intr-5s", "zone_intrusion", 5.0, 0.92, "open", True, 1, lk="daylight")
    _probe(f"{prefix}-prb-intr-single", "zone_intrusion", 60.0, 0.91, "controlled", True, 1)
    _probe(f"{prefix}-prb-intr-corr", "zone_intrusion", 60.0, 0.91, "controlled", True, 1, corrob="verified")

    assert len(cases) == 160, f"Expected 160 cases, got {len(cases)}"
    constraints = [
        {"id": "crowd_mod_high_gt_long_low", "op": "gt", "lhs": f"{prefix}-prb-crwd-mod-high", "rhs": f"{prefix}-prb-crwd-long-low"},
        {"id": "crowd_sust_high_gt_mod_high", "op": "gt", "lhs": f"{prefix}-prb-crwd-sust-high", "rhs": f"{prefix}-prb-crwd-mod-high"},
        {"id": "crowd_rest_corr_ge_70_gt_sust", "op": "gt", "lhs": f"{prefix}-prb-crwd-rest-corr", "rhs": f"{prefix}-prb-crwd-sust-high"},
        {"id": "crowd_noarea_50_lt_mod_high", "op": "lt", "lhs": f"{prefix}-prb-crwd-noarea-50", "rhs": f"{prefix}-prb-crwd-mod-high"},
        {"id": "cat45_intr_gt_loit", "op": "gt", "lhs": f"{prefix}-prb-cat45-zone", "rhs": f"{prefix}-prb-cat45-peri"},
        {"id": "cat45_abnd_gte_loit", "op": "gte", "lhs": f"{prefix}-prb-cat45-aban", "rhs": f"{prefix}-prb-cat45-peri"},
        {"id": "cat45_rest_gte_loit", "op": "gte", "lhs": f"{prefix}-prb-cat45-rest", "rhs": f"{prefix}-prb-cat45-peri"},
        {"id": "cat110_intr_gt_loit", "op": "gt", "lhs": f"{prefix}-prb-cat110-zone", "rhs": f"{prefix}-prb-cat110-peri"},
        {"id": "cat110_abnd_gte_loit", "op": "gte", "lhs": f"{prefix}-prb-cat110-aban", "rhs": f"{prefix}-prb-cat110-peri"},
        {"id": "cat110_rest_gte_loit", "op": "gte", "lhs": f"{prefix}-prb-cat110-rest", "rhs": f"{prefix}-prb-cat110-peri"},
        {"id": "loit_120_gt_5", "op": "gt", "lhs": f"{prefix}-prb-loit-120s", "rhs": f"{prefix}-prb-loit-5s"},
        {"id": "loit_180_gt_120", "op": "gt", "lhs": f"{prefix}-prb-loit-180s", "rhs": f"{prefix}-prb-loit-120s"},
        {"id": "abnd_200_gt_10", "op": "gt", "lhs": f"{prefix}-prb-abnd-200s", "rhs": f"{prefix}-prb-abnd-10s"},
        {"id": "intr_5s_gt_loit_5s", "op": "gt", "lhs": f"{prefix}-prb-intr-5s", "rhs": f"{prefix}-prb-loit-5s"},
        {"id": "intr_corr_gt_single", "op": "gt", "lhs": f"{prefix}-prb-intr-corr", "rhs": f"{prefix}-prb-intr-single"},
    ]
    return cases, constraints


def _score_any(bundle: Any, pol: str, *, loc_conflict: bool = False, obstruction: bool = False) -> Any:
    specs = get_candidate_specs()
    if pol == "cand_combined_24f":
        return score_cand_combined_24f(bundle, location_conflict=loc_conflict, congestion_or_obstruction_reported=obstruction)
    return score_bundle_offline(bundle, specs[pol], location_conflict=loc_conflict)


def _eval_split(cases: list[dict[str, Any]], constraints: list[dict[str, Any]], pol: str) -> dict[str, Any]:
    scores, tiers, yt, yp = [], [], [], []
    by_id: dict[str, float] = {}
    per_cat: dict[str, list[tuple[float, bool]]] = {}
    for c in cases:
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
        out = _score_any(b, pol, loc_conflict=c["loc_conflict"], obstruction=c["obstruction"])
        by_id[c["case_id"]] = out.threat_score
        scores.append(out.threat_score)
        tiers.append(c["synthetic_expectation"]["exp_tier"])
        yt.append(c["synthetic_expectation"]["exp_hr"])
        yp.append(out.human_review_required)
        per_cat.setdefault(c["event_type"], []).append((out.threat_score, out.human_review_required))

    cpass, cfails = 0, []
    for con in constraints:
        lv, rv = by_id[con["lhs"]], by_id[con["rhs"]]
        ok = (lv > rv) if con["op"] == "gt" else ((lv >= rv) if con["op"] == "gte" else (lv < rv))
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
        "hr_true_count": int(ypa.sum()),
        "hr_true_pct": round(100.0 * float(ypa.mean()), 1),
        "synthetic_tp": tp, "synthetic_fn": fn, "synthetic_fp": fp, "synthetic_tn": tn,
        "synthetic_recall": rec, "synthetic_precision": prec,
        "synthetic_spearman_rho": round(float(spearmanr(sa, ta).statistic), 4),
        "synthetic_kendall_tau": round(float(kendalltau(sa, ta).statistic), 4),
        "constraints_passed": cpass, "constraints_total": len(constraints), "failed_constraints": cfails,
        "per_event": {
            k: {
                "count": len(v),
                "mean_score": round(float(np.mean([x[0] for x in v])), 2),
                "hr_pct": round(100.0 * float(np.mean([x[1] for x in v])), 1),
            }
            for k, v in sorted(per_cat.items())
        },
    }


def _make_plots(hold_eval: dict[str, Any], p24d_rows: list[dict[str, Any]]) -> list[str]:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    paths: list[str] = []

    # Plot 1: Crowd-density score across duration (0..200s) for sparse (0.09) vs high (1.69 p/m2)
    ds = np.linspace(5, 200, 196)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.4), sharey=True)
    for ax, dens, ttl in ((ax1, 0.09, "Ordinary Low Density (0.09 p/m², open daylight)"), (ax2, 1.69, "High Density (1.69 p/m², open dusk)")):
        light_pts = 0.0 if dens < 0.5 else 2.5
        base = 12.0 + 25.0 * np.minimum(1.0, ds / 120.0) + 4.0 + light_pts + 5.0 * min(1.0, dens / 2.0)
        c24e = 12.0 + 25.0 * np.minimum(0.60, 0.60 * ds / 180.0) + 4.0 + light_pts + 5.0 * min(1.0, dens / 2.0)
        c24f = np.array([12.0 + sum(crowd_density_component_24f(duration_sec=float(d), crowd_density_proxy=dens)[:2]) + 4.0 + light_pts for d in ds])
        ax.plot(ds, base, "--", lw=2.0, color="#7f8c8d", label="provisional-v0.2")
        ax.plot(ds, c24e, "-.", lw=2.0, color="#e67e22", label="cand_combined_24e")
        ax.plot(ds, c24f, "-", lw=2.4, color="#1f77b4", label="cand_combined_24f")
        ax.set_title(ttl, fontsize=9.8, fontweight="bold")
        ax.set_xlabel("Duration (seconds)")
        ax.grid(alpha=0.25)
        ax.legend(fontsize=8)
    ax1.set_ylabel("Crowd-Density Review Priority Score (0–100)")
    ax1.set_ylim(0, 56)
    fig.suptitle("Phase 24F — Crowd-Density × Duration Interaction Fix (Provisional, Uncalibrated)", fontsize=11, fontweight="bold")
    p1 = PLOTS_DIR / "phase24f_crowd_density_interaction.png"
    fig.tight_layout()
    fig.savefig(p1, dpi=150)
    plt.close(fig)
    paths.append(str(p1))

    # Plot 2: Phase 24D 118-scenario mean score by category (v0.2 vs 24e vs 24f)
    fig, ax = plt.subplots(figsize=(9.5, 4.6))
    x = np.arange(len(CORE_5))
    w = 0.26
    for idx, (col_key, clr, lbl) in enumerate((("base_score", "#7f8c8d", "provisional-v0.2"), ("c24e_score", "#e67e22", "cand_combined_24e"), ("c24f_score", "#1f77b4", "cand_combined_24f"))):
        means = [float(np.mean([r[col_key] for r in p24d_rows if r["event_type"] == et or (et == "restricted_area_presence" and r["event_type"] == "restricted_area_presenc")])) for et in CORE_5]
        bars = ax.bar(x + (idx - 1) * w, means, width=w, color=clr, label=lbl)
        for b in bars:
            ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.6, f"{b.get_height():.1f}", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(x)
    ax.set_xticklabels([e.replace("_", "\n") for e in CORE_5], fontsize=8.5)
    ax.set_ylim(0, 66)
    ax.set_ylabel("Mean Score (Phase 24D 118-Scenario Replay)")
    ax.set_title("Phase 24F — Historical 118-Scenario Mean Score by Category (Synthetic Validation)", fontsize=11, fontweight="bold")
    ax.grid(axis="y", alpha=0.25)
    ax.legend(fontsize=8.5)
    p2 = PLOTS_DIR / "phase24f_historical_118_by_category.png"
    fig.tight_layout()
    fig.savefig(p2, dpi=150)
    plt.close(fig)
    paths.append(str(p2))

    # Plot 3: Frozen Holdout 160 — ordering constraint pass %, synthetic FN, & HR workload
    pols = ["baseline_v0_2", "cand_combined_24e", "cand_combined_24f"]
    lbls = ["v0.2", "cand_24e", "cand_24f"]
    xp = np.arange(3)
    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(10.8, 3.9))
    ax1.bar(xp, [100.0 * hold_eval[p]["constraints_passed"] / hold_eval[p]["constraints_total"] for p in pols], color=["#7f8c8d", "#e67e22", "#1f77b4"])
    ax1.set_ylim(0, 115); ax1.set_xticks(xp); ax1.set_xticklabels(lbls); ax1.set_title("Ordering Constraints (%)"); ax1.grid(axis="y", alpha=0.25)
    for i, p in enumerate(pols):
        ax1.text(i, 100.0 * hold_eval[p]["constraints_passed"] / hold_eval[p]["constraints_total"] + 2, f"{hold_eval[p]['constraints_passed']}/{hold_eval[p]['constraints_total']}", ha="center", fontsize=8.5)
    ax2.bar(xp, [hold_eval[p]["synthetic_fn"] for p in pols], color=["#7f8c8d", "#e67e22", "#1f77b4"])
    ax2.set_xticks(xp); ax2.set_xticklabels(lbls); ax2.set_title("Missed Reviews (Syn. FN)"); ax2.grid(axis="y", alpha=0.25)
    for i, p in enumerate(pols):
        ax2.text(i, hold_eval[p]["synthetic_fn"] + 0.3, str(hold_eval[p]["synthetic_fn"]), ha="center", fontsize=8.5)
    ax3.bar(xp, [hold_eval[p]["hr_true_pct"] for p in pols], color=["#7f8c8d", "#e67e22", "#1f77b4"])
    ax3.set_ylim(0, 100); ax3.set_xticks(xp); ax3.set_xticklabels(lbls); ax3.set_title("HR Workload (%)"); ax3.grid(axis="y", alpha=0.25)
    for i, p in enumerate(pols):
        ax3.text(i, hold_eval[p]["hr_true_pct"] + 1.5, f"{hold_eval[p]['hr_true_pct']:.1f}%", ha="center", fontsize=8.5)
    fig.suptitle("Phase 24F — Frozen Unseen Holdout (n = 160, Synthetic Expectations Only)", fontsize=11, fontweight="bold")
    p3 = PLOTS_DIR / "phase24f_frozen_holdout_160_summary.png"
    fig.tight_layout()
    fig.savefig(p3, dpi=150)
    plt.close(fig)
    paths.append(str(p3))
    return paths


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dev_160, dev_cons = _build_split_160(20270201, "fdev", datetime(2027, 2, 1, 0, 0, tzinfo=timezone.utc))
    hold_160, hold_cons = _build_split_160(20270202, "fhld", datetime(2027, 3, 1, 0, 0, tzinfo=timezone.utc))

    DEV_JSONL.write_text("\n".join(json.dumps(r) for r in dev_160) + "\n", encoding="utf-8")
    hold_txt = "\n".join(json.dumps(r) for r in hold_160) + "\n"
    hold_sha = hashlib.sha256(hold_txt.encode("utf-8")).hexdigest()
    HOLD_JSONL.write_text(hold_txt, encoding="utf-8")
    HOLD_MANIFEST.write_text(json.dumps({
        "dev_seed": 20270201, "holdout_seed": 20270202,
        "dev_count": len(dev_160), "holdout_count": len(hold_160),
        "holdout_sha256": hold_sha,
        "note": "Frozen and hashed BEFORE evaluating candidates; zero tuning against holdout.",
    }, indent=2), encoding="utf-8")

    # 1. Fresh 320-case eval (dev 160 + frozen holdout 160)
    pols = ["baseline_v0_2", "cand_combined_24e", "cand_combined_24f"]
    dev_eval = {p: _eval_split(dev_160, dev_cons, p) for p in pols}
    hold_eval = {p: _eval_split(hold_160, hold_cons, p) for p in pols}

    # 2. Historical 118-scenario Phase 24D replay
    p24d_sc = build_p24d_scenarios()
    p24d_rows: list[dict[str, Any]] = []
    for s in p24d_sc:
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
        rb = _score_any(b, "baseline_v0_2", loc_conflict=loc_c)
        re = _score_any(b, "cand_combined_24e", loc_conflict=loc_c)
        rf = _score_any(b, "cand_combined_24f", loc_conflict=loc_c)
        p24d_rows.append({
            "scenario_id": s["scenario_id"], "source_group": s["source_group"], "event_type": et,
            "base_score": rb.threat_score, "base_hr": rb.human_review_required,
            "c24e_score": re.threat_score, "c24e_hr": re.human_review_required,
            "c24f_score": rf.threat_score, "c24f_hr": rf.human_review_required,
            "delta_24f_vs_base": round(rf.threat_score - rb.threat_score, 2),
            "delta_24f_vs_24e": round(rf.threat_score - re.threat_score, 2),
            "c24f_contributions": ";".join(f"{k}={v:g}" for k, v in rf.contributions.items()),
            "c24f_triggers": ";".join(rf.hr_triggers),
            "expected_priority_independent": "",
        })

    with (OUT_DIR / "phase24f_118_comparison.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(p24d_rows[0].keys()))
        w.writeheader()
        w.writerows(p24d_rows)

    # 3. Direct crowd-density deep dive (P03 + obstruction + missing area + corroborated)
    crowd_cases = [
        ("ordinary_180s_low_0_09", 180.0, 6, "open", True, "daylight", "single", False),
        ("moderate_60s_0_60", 60.0, 39, "open", True, "daylight", "single", False),
        ("high_60s_1_69", 60.0, 110, "open", True, "dusk", "single", False),
        ("sustained_high_180s_1_69", 180.0, 110, "open", True, "dusk", "single", False),
        ("missing_area_50_tracks", 60.0, 50, "open", False, "daylight", "single", False),
        ("obstruction_reported_60s", 60.0, 45, "open", True, "dusk", "single", True),
        ("restricted_high_180s_corr", 180.0, 110, "restricted", True, "unlit_night", "verified", True),
    ]
    crowd_deep: list[dict[str, Any]] = []
    for cid, dur, tc, zk, use_a, lk, cmode, obs in crowd_cases:
        meta = {"track_count": tc, "lighting": lk}
        if obs:
            meta["egress_blocked"] = True
        if cmode == "verified":
            ev1 = _mk_ev(f"cd-{cid}-a", "crowd_density", dur, 0.92, meta=meta)
            ev2 = _mk_ev(f"cd-{cid}-b", "crowd_density", dur, 0.92, cam="cam-gate-02", meta=meta)
            b = build_features_from_cv_events([ev1, ev2], incident_id=f"inc-{cid}", zone_risk_map=Z_LUT[zk], zone_area_sqm_map=A_LUT if use_a else {}, lighting_risk_map=L_LUT, camera_fov_groups=FOV_LUT, verified_event_associations=[(ev1["event_id"], ev2["event_id"])])
        else:
            b = build_features_from_ai_request(_mk_req(_mk_ev(f"cd-{cid}", "crowd_density", dur, 0.92, meta=meta)), zone_risk_map=Z_LUT[zk], zone_area_sqm_map=A_LUT if use_a else {}, lighting_risk_map=L_LUT)
        rb = _score_any(b, "baseline_v0_2")
        re = _score_any(b, "cand_combined_24e")
        rf = _score_any(b, "cand_combined_24f", obstruction=obs)
        crowd_deep.append({
            "case": cid, "dur": dur, "tracks": tc, "area_sqm": 65.0 if use_a else None,
            "density_p_per_sqm": round(tc / 65.0, 2) if use_a else None, "obstruction": obs,
            "v0_2": {"score": rb.threat_score, "hr": rb.human_review_required},
            "c24e": {"score": re.threat_score, "hr": re.human_review_required},
            "c24f": {"score": rf.threat_score, "hr": rf.human_review_required, "coverage": rf.evidence_coverage, "contribs": rf.contributions, "triggers": list(rf.hr_triggers)},
        })

    # 4. Aggregate Phase 24D 118-scenario stats
    p24d_agg = {}
    for pol, skey, hkey in (("baseline_v0_2", "base_score", "base_hr"), ("cand_combined_24e", "c24e_score", "c24e_hr"), ("cand_combined_24f", "c24f_score", "c24f_hr")):
        vals = [r[skey] for r in p24d_rows]
        hrs = [r[hkey] for r in p24d_rows]
        p24d_agg[pol] = {
            "mean_score": round(float(np.mean(vals)), 2),
            "min": round(float(np.min(vals)), 2), "max": round(float(np.max(vals)), 2),
            "ge_70": int(sum(1 for v in vals if v >= 70.0)),
            "hr_true": int(sum(hrs)), "hr_pct": round(100.0 * float(np.mean(hrs)), 1),
        }

    plot_paths = _make_plots(hold_eval, p24d_rows)
    summary = {
        "disclaimer": "SYNTHETIC VALIDATION ONLY — 0 real human labels collected; production provisional-v0.2 and frozen v1.4 UNCHANGED.",
        "frozen_holdout_160_sha256": hold_sha,
        "crowd_density_deep_dive": crowd_deep,
        "phase24d_118_summary": p24d_agg,
        "fresh_dev_160": dev_eval,
        "frozen_holdout_160": hold_eval,
        "plots": plot_paths,
    }
    (OUT_DIR / "phase24f_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({
        "holdout_sha256": hold_sha,
        "crowd_deep": [{k: v for k, v in d.items() if k != "c24f"} | {"c24f_score": d["c24f"]["score"], "c24f_hr": d["c24f"]["hr"]} for d in crowd_deep],
        "p24d_118": p24d_agg,
        "dev_160_compact": {p: {k: dev_eval[p][k] for k in ("mean_score", "hr_true_pct", "synthetic_fn", "synthetic_fp", "synthetic_spearman_rho", "constraints_passed", "constraints_total")} for p in pols},
        "hold_160_compact": {p: {k: hold_eval[p][k] for k in ("mean_score", "hr_true_pct", "synthetic_fn", "synthetic_fp", "synthetic_spearman_rho", "constraints_passed", "constraints_total")} for p in pols},
    }, indent=2))


if __name__ == "__main__":
    main()
