"""Phase 21B — Offline evaluation of alternative event-type factors & prolonged-dwell rules.

STRICT SAFETY RULES:
- Preserves production DEFAULT_PROVISIONAL_POLICY in ai_service/threat_engine.py UNCHANGED.
- Retains all six scoring weights at 30.0 / 25.0 / 20.0 / 15.0 / 5.0 / 5.0.
- Evaluates candidates on BOTH:
  1. Phase 21A's 600-case synthetic suite + 26 ordering constraints.
  2. A fresh UNSEEN 240-case synthetic suite (new RNG seed 20261231, zero overlap).
- All results are labeled SYNTHETIC_VALIDATION_ONLY — NOT real-world accuracy.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from scipy.stats import kendalltau, spearmanr

from ai_service.experiments.phase21a.build_synthetic_600 import (
    AREA_MAPS as P21A_AREA_MAPS,
    LIGHT_MAPS as P21A_LIGHT_MAPS,
    ZONE_MAPS as P21A_ZONE_MAPS,
    _independent_expectation,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, ScoringPolicy, score_feature_bundle

OUT_DIR = Path(__file__).resolve().parent
P21A_DIR = OUT_DIR.parent / "phase21a"

UNSEEN_ZONES: dict[str, dict[str, tuple[str, float]]] = {
    "none": {},
    "open_0_2": {"zone-u-a": ("open", 0.2), "zone-u-b": ("open", 0.2)},
    "ctrl_0_6": {"zone-u-a": ("controlled", 0.6), "zone-u-b": ("controlled", 0.6)},
    "rest_1_0": {"zone-u-a": ("restricted", 1.0), "zone-u-b": ("restricted", 1.0)},
}
UNSEEN_AREAS: dict[str, dict[str, float]] = {
    "none": {},
    "sqm_12": {"zone-u-a": 12.0, "zone-u-b": 12.0},
    "sqm_30": {"zone-u-a": 30.0, "zone-u-b": 30.0},
}
UNSEEN_LIGHTS: dict[str, dict[str, float]] = {
    "none": {},
    "daylight": {"daylight": 0.0},
    "dim": {"dim": 0.6},
    "low_light": {"low_light": 1.0},
}
UNSEEN_FOV = {
    "cam-u-10": frozenset({"fov-south"}),
    "cam-u-20": frozenset({"fov-south"}),
}


def build_fresh_unseen_240() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate 240 completely unseen synthetic test cases (seed=20261231)."""
    rng = random.Random(20261231)
    cases: list[dict[str, Any]] = []
    all_5 = [
        "perimeter_loitering",
        "zone_intrusion",
        "crowd_density",
        "abandoned_object",
        "restricted_area_presenc",
    ]
    zkeys = ["none", "open_0_2", "ctrl_0_6", "rest_1_0"]
    akeys = ["none", "sqm_12", "sqm_30"]
    lkeys = ["none", "daylight", "dim", "low_light"]
    tracks = [1, 3, 8, 16, 28, 44]
    durs = [3.0, 9.0, 22.0, 40.0, 62.0, 88.0, 118.0, 160.0]
    confs = [0.35, 0.52, 0.64, 0.79, 0.89, 0.96]

    def _ev(eid: str, et: str, dur: float, conf: float, cam: str, meta: dict[str, Any], offset: int = 0) -> dict[str, Any]:
        ts = datetime(2026, 12, 31, 9, 0, 0, tzinfo=timezone.utc) + timedelta(seconds=offset)
        return {
            "event_id": eid,
            "camera_id": cam,
            "zone_id": "zone-u-a",
            "event_type": et,
            "timestamp": ts.isoformat().replace("+00:00", "Z"),
            "duration_sec": dur,
            "confidence": conf,
            "evidence_uri": f"local://synthetic-phase21b-unseen/{eid}",
            "evidence_sha256": "c" * 64,
            "metadata": meta,
        }

    # 200 across the 5 canonical types (40 each)
    for et in all_5:
        for i in range(40):
            cid = f"p21b-unseen-{et[:5]}-{i+1:02d}"
            dur = durs[rng.randrange(len(durs))]
            conf = confs[rng.randrange(len(confs))]
            zkey = zkeys[(i + rng.randrange(2)) % 4]
            akey = akeys[rng.randrange(len(akeys))]
            lkey = lkeys[rng.randrange(len(lkeys))]
            tc = tracks[rng.randrange(len(tracks))]
            cmode = ["none", "evaluated_false", "verified_true"][i % 3]
            meta = {"track_count": tc}
            if lkey != "none":
                meta["lighting"] = lkey
            # Map unseen area keys to P21A equivalents strictly for independent expectation density calc
            exp_area_map = {"none": "none", "sqm_12": "sqm_10", "sqm_30": "sqm_25"}
            exp = _independent_expectation(
                category=et, event_type=et, duration_sec=dur, cv_conf=conf,
                zone_key=zkey, area_key=exp_area_map[akey], track_count=tc,
                corroborated_mode=cmode, light_key=lkey,
            )
            if cmode == "none":
                ev1 = _ev(f"evt-{cid}", et, dur, conf, "cam-u-10", meta)
                cases.append({
                    "case_id": cid, "category": et, "input_mode": "ai_request", "corroborated_mode": cmode,
                    "request_payload": {
                        "incident_id": f"inc-{cid}", "event_ids": [ev1["event_id"]], **ev1,
                        "osint_context": [], "camera_context": {}, "requested_output": [],
                    },
                    "context_config": {"zone_key": zkey, "area_key": akey, "light_key": lkey},
                    "independent_expectation": exp,
                })
            else:
                ev1 = _ev(f"evt-{cid}-a", et, dur, conf, "cam-u-10", meta, 0)
                ev2 = _ev(f"evt-{cid}-b", et, dur, conf, "cam-u-20", meta, 10)
                cases.append({
                    "case_id": cid, "category": et, "input_mode": "cv_batch", "corroborated_mode": cmode,
                    "cv_events": [ev1, ev2],
                    "camera_fov_groups": {k: sorted(v) for k, v in UNSEEN_FOV.items()},
                    "verified_event_associations": [[ev1["event_id"], ev2["event_id"]]] if cmode == "verified_true" else [],
                    "context_config": {"zone_key": zkey, "area_key": akey, "light_key": lkey},
                    "independent_expectation": exp,
                })

    # 20 targeted prolonged-dwell perimeter_loitering in configured sensitive zones (ctrl_0_6 / rest_1_0)
    for i in range(20):
        cid = f"p21b-dwell-{i+1:02d}"
        dur = 62.0 + i * 4.5
        conf = 0.72 + (i % 5) * 0.06
        zkey = "ctrl_0_6" if i < 14 else "rest_1_0"
        lkey = ["daylight", "dim", "low_light"][i % 3]
        meta = {"track_count": 1 + (i % 3), "lighting": lkey}
        ev1 = _ev(f"evt-{cid}", "perimeter_loitering", round(dur, 1), round(conf, 2), "cam-u-10", meta)
        exp = _independent_expectation(
            category="prolonged_dwell_probe", event_type="perimeter_loitering",
            duration_sec=dur, cv_conf=conf, zone_key=zkey, area_key="sqm_25",
            track_count=meta["track_count"], corroborated_mode="none", light_key=lkey,
        )
        cases.append({
            "case_id": cid, "category": "prolonged_dwell_probe", "input_mode": "ai_request",
            "corroborated_mode": "none",
            "request_payload": {
                "incident_id": f"inc-{cid}", "event_ids": [ev1["event_id"]], **ev1,
                "osint_context": [], "camera_context": {}, "requested_output": [],
            },
            "context_config": {"zone_key": zkey, "area_key": "sqm_30", "light_key": lkey},
            "independent_expectation": exp,
        })

    # 10 matched same-context ordering probes + 10 ordinary daytime open activity
    for i, et in enumerate(all_5):
        for tag, dur in (("short", 15.0), ("long", 95.0)):
            cid = f"p21b-pair-{et[:5]}-{tag}"
            meta = {"track_count": 4, "lighting": "dim"}
            ev1 = _ev(f"evt-{cid}", et, dur, 0.91, "cam-u-10", meta)
            exp = _independent_expectation(
                category="ordering_probe", event_type=et, duration_sec=dur, cv_conf=0.91,
                zone_key="ctrl_0_6", area_key="sqm_25", track_count=4, corroborated_mode="none", light_key="dim",
            )
            cases.append({
                "case_id": cid, "category": "ordering_probe", "input_mode": "ai_request",
                "corroborated_mode": "none",
                "request_payload": {
                    "incident_id": f"inc-{cid}", "event_ids": [ev1["event_id"]], **ev1,
                    "osint_context": [], "camera_context": {}, "requested_output": [],
                },
                "context_config": {"zone_key": "ctrl_0_6", "area_key": "sqm_30", "light_key": "dim"},
                "independent_expectation": exp,
            })

    for i in range(10):
        cid = f"p21b-routine-{i+1:02d}"
        et = "perimeter_loitering" if i % 2 == 0 else "crowd_density"
        dur = 3.0 + (i % 4) * 2.0
        tc = 1 if et == "perimeter_loitering" else 3
        meta = {"track_count": tc, "lighting": "daylight"}
        ev1 = _ev(f"evt-{cid}", et, dur, 0.93, "cam-u-10", meta)
        exp = _independent_expectation(
            category="ordinary_activity", event_type=et, duration_sec=dur, cv_conf=0.93,
            zone_key="open_0_2", area_key="sqm_25", track_count=tc, corroborated_mode="none", light_key="daylight",
        )
        cases.append({
            "case_id": cid, "category": "ordinary_activity", "input_mode": "ai_request",
            "corroborated_mode": "none",
            "request_payload": {
                "incident_id": f"inc-{cid}", "event_ids": [ev1["event_id"]], **ev1,
                "osint_context": [], "camera_context": {}, "requested_output": [],
            },
            "context_config": {"zone_key": "open_0_2", "area_key": "sqm_30", "light_key": "daylight"},
            "independent_expectation": exp,
        })

    assert len(cases) == 240, f"Expected 240 unseen cases, got {len(cases)}"
    constraints = [
        {"id": "unseen_abandoned_gte_loit_long", "op": "gte", "lhs": "p21b-pair-aband-long", "rhs": "p21b-pair-perim-long"},
        {"id": "unseen_restricted_gte_loit_long", "op": "gte", "lhs": "p21b-pair-restr-long", "rhs": "p21b-pair-perim-long"},
        {"id": "unseen_intrusion_gt_loit_long", "op": "gt", "lhs": "p21b-pair-zone_-long", "rhs": "p21b-pair-perim-long"},
        {"id": "unseen_long_gt_short_loit", "op": "gt", "lhs": "p21b-pair-perim-long", "rhs": "p21b-pair-perim-short"},
        {"id": "unseen_long_gt_short_aband", "op": "gt", "lhs": "p21b-pair-aband-long", "rhs": "p21b-pair-aband-short"},
        {"id": "unseen_long_gt_short_restr", "op": "gt", "lhs": "p21b-pair-restr-long", "rhs": "p21b-pair-restr-short"},
        {"id": "unseen_long_gt_short_intr", "op": "gt", "lhs": "p21b-pair-zone_-long", "rhs": "p21b-pair-zone_-short"},
        {"id": "unseen_long_gt_short_crowd", "op": "gt", "lhs": "p21b-pair-crowd-long", "rhs": "p21b-pair-crowd-short"},
    ]
    return cases, constraints


def _make_factor_policy(version: str, *, abandoned: float, restricted: float) -> ScoringPolicy:
    factors = []
    for k, v in DEFAULT_PROVISIONAL_POLICY.event_type_factors:
        if k == "abandoned_object":
            factors.append((k, abandoned))
        elif k in ("restricted_area_presenc", "restricted_area_presence"):
            factors.append((k, restricted))
        else:
            factors.append((k, v))
    return replace(DEFAULT_PROVISIONAL_POLICY, version=version, event_type_factors=tuple(factors))


def eval_policy_on_suite(
    cases: list[dict[str, Any]],
    constraints: list[dict[str, Any]],
    policy: ScoringPolicy,
    *,
    dwell_gate_min_zone_risk: float | None,
    zmaps: dict,
    amaps: dict,
    lmaps: dict,
) -> dict[str, Any]:
    outs = []
    for c in cases:
        cc = c["context_config"]
        zmap, amap, lmap = zmaps[cc["zone_key"]], amaps[cc["area_key"]], lmaps[cc["light_key"]]
        if c["input_mode"] == "cv_batch":
            fov = {k: frozenset(v) for k, v in c["camera_fov_groups"].items()} if c.get("camera_fov_groups") is not None else None
            assoc = [tuple(p) for p in c["verified_event_associations"]] if c.get("verified_event_associations") is not None else None
            bundle = build_features_from_cv_events(
                c["cv_events"], incident_id=f"inc-{c['case_id']}",
                zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap,
                camera_fov_groups=fov, verified_event_associations=assoc,
            )
        else:
            bundle = build_features_from_ai_request(
                c["request_payload"], zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap,
            )
        sr = score_feature_bundle(bundle, policy=policy)
        hr = sr.human_review_required
        # Offline simulation of configurable prolonged-dwell review rule for approved sensitive zones
        if dwell_gate_min_zone_risk is not None and bundle.observations_available:
            for ev in bundle.events:
                if (
                    ev.event_type == "perimeter_loitering"
                    and ev.duration_sec >= policy.extended_duration_threshold_sec
                    and ev.zone_risk_score is not None
                    and ev.zone_risk_score >= dwell_gate_min_zone_risk
                ):
                    hr = True
                    break
        outs.append({
            "case_id": c["case_id"],
            "score": sr.threat_score,
            "hr": hr,
            "exp_hr": c["independent_expectation"]["expected_mandatory_review"],
            "exp_tier": c["independent_expectation"]["expected_priority_tier"],
        })

    by_id = {o["case_id"]: o["score"] for o in outs}
    con_pass = 0
    con_fails = []
    for con in constraints:
        lv, rv = by_id[con["lhs"]], by_id[con["rhs"]]
        ok = (lv > rv) if con["op"] == "gt" else ((lv >= rv) if con["op"] == "gte" else abs(lv - rv) < 1e-6)
        if ok:
            con_pass += 1
        else:
            con_fails.append(con["id"])

    scores = np.array([o["score"] for o in outs], dtype=float)
    tiers = np.array([o["exp_tier"] for o in outs], dtype=float)
    yt = np.array([o["exp_hr"] for o in outs], dtype=bool)
    yp = np.array([o["hr"] for o in outs], dtype=bool)
    tp, fn, fp, tn = int(np.sum(yt & yp)), int(np.sum(yt & ~yp)), int(np.sum(~yt & yp)), int(np.sum(~yt & ~yp))
    rec = tp / (tp + fn) if (tp + fn) else None
    prec = tp / (tp + fp) if (tp + fp) else None
    f1 = (2 * prec * rec / (prec + rec)) if (prec and rec) else None

    return {
        "n": len(outs),
        "mean_score": round(float(np.mean(scores)), 2),
        "count_ge_70": int(np.sum(scores >= 70.0)),
        "spearman_rho": round(float(spearmanr(scores, tiers).statistic), 4),
        "kendall_tau": round(float(kendalltau(scores, tiers).statistic), 4),
        "tp": tp, "fn": fn, "fp": fp, "tn": tn,
        "recall": round(rec, 4) if rec is not None else None,
        "precision": round(prec, 4) if prec is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
        "constraints_passed": con_pass,
        "constraints_total": len(constraints),
        "failed_constraints": con_fails,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p21a_cases = [json.loads(l) for l in (P21A_DIR / "synthetic_600_cases.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    p21a_cons = json.loads((P21A_DIR / "ordering_constraints.json").read_text(encoding="utf-8"))
    unseen_cases, unseen_cons = build_fresh_unseen_240()

    # Save fresh unseen dataset for full reproducibility
    (OUT_DIR / "unseen_240_cases.jsonl").write_text(
        "\n".join(json.dumps(c, separators=(",", ":")) for c in unseen_cases) + "\n", encoding="utf-8"
    )

    candidates = [
        ("baseline_v0.2", DEFAULT_PROVISIONAL_POLICY, None),
        ("cand_equal_65", _make_factor_policy("cand_equal_65", abandoned=0.65, restricted=0.65), None),
        ("cand_ordered_70", _make_factor_policy("cand_ordered_70", abandoned=0.70, restricted=0.70), None),
        ("cand_dwell_gate_only", DEFAULT_PROVISIONAL_POLICY, 0.6),
        ("cand_combined_65", _make_factor_policy("cand_combined_65", abandoned=0.65, restricted=0.65), 0.6),
        ("cand_combined_70", _make_factor_policy("cand_combined_70", abandoned=0.70, restricted=0.70), 0.6),
    ]

    results = []
    for name, pol, dwell_thr in candidates:
        r600 = eval_policy_on_suite(p21a_cases, p21a_cons, pol, dwell_gate_min_zone_risk=dwell_thr, zmaps=P21A_ZONE_MAPS, amaps=P21A_AREA_MAPS, lmaps=P21A_LIGHT_MAPS)
        r240 = eval_policy_on_suite(unseen_cases, unseen_cons, pol, dwell_gate_min_zone_risk=dwell_thr, zmaps=UNSEEN_ZONES, amaps=UNSEEN_AREAS, lmaps=UNSEEN_LIGHTS)
        results.append({
            "name": name,
            "abandoned_factor": pol.event_type_factor_map["abandoned_object"],
            "restricted_factor": pol.event_type_factor_map["restricted_area_presenc"],
            "loitering_factor": pol.event_type_factor_map["perimeter_loitering"],
            "dwell_gate_min_zone_risk": dwell_thr,
            "suite_600": r600,
            "unseen_240": r240,
        })

    # Plots
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    pdir = OUT_DIR / "plots"
    pdir.mkdir(parents=True, exist_ok=True)

    names = [r["name"] for r in results]
    x = np.arange(len(names))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.6, 4.8))
    ax1.bar(x - 0.18, [r["suite_600"]["spearman_rho"] for r in results], width=0.34, label="600-case suite", color="#2c3e50")
    ax1.bar(x + 0.18, [r["unseen_240"]["spearman_rho"] for r in results], width=0.34, label="Unseen 240 suite", color="#2980b9")
    ax1.set_xticks(x); ax1.set_xticklabels(names, rotation=24, ha="right"); ax1.set_ylim(0.5, 0.90)
    ax1.set_ylabel("Spearman ρ (synthetic expectations)"); ax1.set_title("Ranking Agreement")
    ax1.legend(loc="upper center", ncol=2, frameon=True)

    ax2.bar(x - 0.18, [r["suite_600"]["fn"] for r in results], width=0.34, label="600-case FN", color="#c0392b")
    ax2.bar(x + 0.18, [r["unseen_240"]["fn"] for r in results], width=0.34, label="Unseen 240 FN", color="#e67e22")
    ax2.set_xticks(x); ax2.set_xticklabels(names, rotation=24, ha="right")
    ax2.set_ylabel("Missed expected reviews (FN)"); ax2.set_title("Prolonged-Dwell Review Gate Impact")
    ax2.legend(loc="upper right", frameon=True)
    fig.suptitle("Phase 21B [SYNTHETIC]: Offline Candidate Factor & Dwell-Gate Comparison", fontsize=12)
    fig.tight_layout()
    p1 = pdir / "policy_comparison_600_and_unseen240.png"
    fig.savefig(p1, dpi=140)
    plt.close(fig)

    summary = {
        "phase": "21B_OFFLINE_CANDIDATES",
        "disclaimer": "SYNTHETIC VALIDATION ONLY — production DEFAULT_PROVISIONAL_POLICY unchanged.",
        "weights_retained": "30.0 / 25.0 / 20.0 / 15.0 / 5.0 / 5.0 (unchanged)",
        "unseen_240_categories": dict(Counter(c["category"] for c in unseen_cases)),
        "candidates": results,
        "plots": [str(p1)],
    }
    (OUT_DIR / "phase21b_candidate_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
