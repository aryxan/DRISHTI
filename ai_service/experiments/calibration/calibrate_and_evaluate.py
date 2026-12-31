"""Phase 21 — Calibration, Sensitivity Analysis & Constrained Optimization Evaluator.

SCIENTIFIC INTEGRITY RULES:
- Never modifies production weights in ai_service/threat_engine.py.
- Never fabricates human-review labels.
- When independent human annotations are absent, ranking agreement, recall,
  missed mandatory reviews, and false-alert metrics are explicitly reported
  as N/A (NOT estimated from synthetic expectations or baseline outputs).
- When real annotations are supplied via --annotations <csv>, constrained
  optimization runs ONLY on the grouped 'dev' split and is evaluated against
  the untouched 'held_out_test' split.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize
from scipy.stats import kendalltau, spearmanr

from ai_service.experiments.calibration.build_eval_dataset import (
    AREA_MAPS,
    LIGHT_MAPS,
    OUT_DIR,
    ZONE_MAPS,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, ScoringPolicy, score_feature_bundle

WEIGHT_FIELDS = (
    "weight_event_type",
    "weight_duration",
    "weight_zone_risk",
    "weight_multi_camera",
    "weight_lighting_context",
    "weight_crowd_density",
)
# Safe positive bounds keeping every component non-zero and total == 100.0
WEIGHT_BOUNDS = {
    "weight_event_type": (10.0, 50.0),
    "weight_duration": (10.0, 40.0),
    "weight_zone_risk": (5.0, 35.0),
    "weight_multi_camera": (5.0, 25.0),
    "weight_lighting_context": (2.0, 15.0),
    "weight_crowd_density": (2.0, 15.0),
}


def load_eval_cases(dataset_path: Path) -> list[dict[str, Any]]:
    cases = [
        json.loads(line)
        for line in dataset_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    ids = [c["case_id"] for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate case_id detected in evaluation dataset.")
    dev_g = {c["scenario_group_id"] for c in cases if c["split"] == "dev"}
    test_g = {c["scenario_group_id"] for c in cases if c["split"] == "held_out_test"}
    if dev_g & test_g:
        raise ValueError(f"Group leakage between dev and held_out_test: {sorted(dev_g & test_g)}")
    return cases


def load_annotations(csv_path: Path, valid_case_ids: set[str]) -> dict[str, dict[str, Any]]:
    """Validate and load independently assigned reviewer annotations."""
    loaded: dict[str, dict[str, Any]] = {}
    with csv_path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            cid = (row.get("case_id") or "").strip()
            tier_raw = (row.get("priority_tier_0_to_3") or "").strip()
            hr_raw = (row.get("mandatory_human_review_label") or "").strip().lower()
            rev_id = (row.get("reviewer_id") or "").strip()
            if not tier_raw and not hr_raw:
                continue  # blank/unannotated row
            if cid not in valid_case_ids:
                raise ValueError(f"Unknown case_id in annotations: '{cid}'.")
            if not rev_id:
                raise ValueError(f"Missing reviewer_id for annotated case '{cid}'.")
            tier = int(tier_raw)
            if tier not in (0, 1, 2, 3):
                raise ValueError(f"Invalid priority_tier_0_to_3={tier} for case '{cid}'.")
            if hr_raw not in ("true", "false"):
                raise ValueError(f"Invalid mandatory_human_review_label='{hr_raw}' for case '{cid}'.")
            loaded[cid] = {
                "reviewer_id": rev_id,
                "priority_tier": tier,
                "mandatory_review": hr_raw == "true",
                "evidence_sufficient": (row.get("evidence_sufficient") or "").strip().lower() == "true",
            }
    return loaded


def _policy_from_weights(weights: list[float] | np.ndarray, version: str = "candidate") -> ScoringPolicy:
    # Ensure exact sum == 100.0 after rounding
    rounded = [round(float(w), 4) for w in weights]
    rounded[-1] = round(100.0 - sum(rounded[:-1]), 4)
    kwargs = dict(zip(WEIGHT_FIELDS, rounded))
    return replace(DEFAULT_PROVISIONAL_POLICY, version=version, **kwargs)


def score_cases(cases: list[dict[str, Any]], policy: ScoringPolicy) -> list[dict[str, Any]]:
    outputs = []
    for c in cases:
        cc = c["context_config"]
        zmap = ZONE_MAPS[cc["zone_key"]]
        amap = AREA_MAPS[cc["area_key"]]
        lmap = LIGHT_MAPS[cc["light_key"]]
        if c["input_mode"] == "cv_batch":
            bundle = build_features_from_cv_events(
                c["cv_events"],
                incident_id=f"inc-{c['case_id']}",
                zone_risk_map=zmap,
                zone_area_sqm_map=amap,
                lighting_risk_map=lmap,
            )
        else:
            bundle = build_features_from_ai_request(
                c["request_payload"],
                zone_risk_map=zmap,
                zone_area_sqm_map=amap,
                lighting_risk_map=lmap,
            )
        sr = score_feature_bundle(bundle, policy=policy)
        outputs.append({
            "case_id": c["case_id"],
            "split": c["split"],
            "category": c["category"],
            "threat_score": sr.threat_score,
            "completeness": sr.analysis_completeness_score,
            "analysis_confidence": sr.analysis_confidence,
            "human_review_required": sr.human_review_required,
            "reason_codes": list(sr.reason_codes),
            "triggers": list(sr.human_review_triggers),
            "observations_available": bundle.observations_available,
        })
    return outputs


def sensitivity_analysis(cases: list[dict[str, Any]], base_outputs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One-at-a-time weight perturbation (+50% / -50%, renormalized to sum 100)."""
    base_vec = np.array([getattr(DEFAULT_PROVISIONAL_POLICY, k) for k in WEIGHT_FIELDS], dtype=float)
    base_scores = np.array([o["threat_score"] for o in base_outputs], dtype=float)
    results = []
    for idx, field in enumerate(WEIGHT_FIELDS):
        for mult_label, mult in (("-50%", 0.5), ("+50%", 1.5)):
            pert = base_vec.copy()
            pert[idx] = pert[idx] * mult
            pert = pert / pert.sum() * 100.0
            pol = _policy_from_weights(pert, version=f"sens-{field}-{mult_label}")
            out = score_cases(cases, pol)
            p_scores = np.array([o["threat_score"] for o in out], dtype=float)
            rho = float(spearmanr(base_scores, p_scores).statistic)
            delta_mean = float(np.mean(p_scores - base_scores))
            max_abs_delta = float(np.max(np.abs(p_scores - base_scores)))
            hr_changed = sum(1 for a, b in zip(base_outputs, out) if a["human_review_required"] != b["human_review_required"])
            results.append({
                "weight_field": field,
                "perturbation": mult_label,
                "new_weight": round(float(pert[idx]), 2),
                "mean_score_delta": round(delta_mean, 3),
                "max_abs_score_delta": round(max_abs_delta, 3),
                "spearman_vs_baseline": round(rho, 4),
                "hr_flags_changed": hr_changed,
            })
    return results


def evaluate_against_labels(outputs: list[dict[str, Any]], annotations: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Compute genuine ranking & human-review metrics on labeled cases only."""
    paired = [(o, annotations[o["case_id"]]) for o in outputs if o["case_id"] in annotations]
    if not paired:
        return {"status": "N/A_NO_LABELS", "n_labeled": 0}
    scores = np.array([o["threat_score"] for o, _ in paired], dtype=float)
    tiers = np.array([lbl["priority_tier"] for _, lbl in paired], dtype=float)
    y_true_hr = np.array([lbl["mandatory_review"] for _, lbl in paired], dtype=bool)
    y_pred_hr = np.array([o["human_review_required"] for o, _ in paired], dtype=bool)

    rho = float(spearmanr(scores, tiers).statistic) if len(np.unique(tiers)) > 1 else None
    tau = float(kendalltau(scores, tiers).statistic) if len(np.unique(tiers)) > 1 else None

    tp = int(np.sum(y_true_hr & y_pred_hr))
    fn = int(np.sum(y_true_hr & ~y_pred_hr))
    fp = int(np.sum(~y_true_hr & y_pred_hr))
    tn = int(np.sum(~y_true_hr & ~y_pred_hr))
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    f1 = (2 * precision * recall / (precision + recall)) if (precision is not None and recall is not None and (precision + recall) > 0) else None
    return {
        "status": "OK",
        "n_labeled": len(paired),
        "spearman_rho": round(rho, 4) if rho is not None else None,
        "kendall_tau": round(tau, 4) if tau is not None else None,
        "review_tp": tp,
        "missed_mandatory_reviews_fn": fn,
        "false_alerts_fp": fp,
        "review_tn": tn,
        "review_recall": round(recall, 4) if recall is not None else None,
        "review_precision": round(precision, 4) if precision is not None else None,
        "review_f1": round(f1, 4) if f1 is not None else None,
    }


def optimize_weights_constrained(
    dev_cases: list[dict[str, Any]],
    annotations: dict[str, dict[str, Any]],
) -> tuple[ScoringPolicy, dict[str, Any]]:
    """Optimize weights ONLY on grouped dev split with sum=100 & positive bounds."""
    labeled_dev = [c for c in dev_cases if c["case_id"] in annotations]
    if len(labeled_dev) < 10:
        raise ValueError("Need at least 10 independently labeled dev cases for constrained optimization.")
    tiers = np.array([annotations[c["case_id"]]["priority_tier"] / 3.0 for c in labeled_dev], dtype=float)
    x0 = np.array([getattr(DEFAULT_PROVISIONAL_POLICY, k) for k in WEIGHT_FIELDS], dtype=float)
    bounds = [WEIGHT_BOUNDS[k] for k in WEIGHT_FIELDS]
    constraints = [{"type": "eq", "fun": lambda w: float(np.sum(w) - 100.0)}]

    def loss(w: np.ndarray) -> float:
        pol = _policy_from_weights(w, version="opt-dev")
        outs = score_cases(labeled_dev, pol)
        preds = np.array([o["threat_score"] / 100.0 for o in outs], dtype=float)
        # Squared error to normalized tier + mild L2 regularization toward baseline
        reg = 1e-4 * float(np.sum((w - x0) ** 2))
        return float(np.mean((preds - tiers) ** 2)) + reg

    res = minimize(loss, x0, method="SLSQP", bounds=bounds, constraints=constraints, options={"maxiter": 60})
    cand = _policy_from_weights(res.x, version="constrained-candidate-v0.1")
    return cand, {"optimizer_success": bool(res.success), "optimizer_message": str(res.message), "final_loss": round(float(res.fun), 6)}


def generate_plots(cases: list[dict[str, Any]], base_outputs: list[dict[str, Any]], sens: list[dict[str, Any]], plots_dir: Path) -> list[str]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plots_dir.mkdir(parents=True, exist_ok=True)
    created: list[str] = []

    # 1. Baseline score distribution by event category
    by_cat: dict[str, list[float]] = {}
    for o in base_outputs:
        by_cat.setdefault(o["category"], []).append(o["threat_score"])
    cats = sorted(by_cat.keys())
    fig, ax = plt.subplots(figsize=(10, 5.2))
    ax.boxplot([by_cat[k] for k in cats], tick_labels=cats, orientation="vertical")
    ax.axhline(70.0, color="#c0392b", linestyle="--", linewidth=1.2, label="Mandatory review threshold (70.0)")
    ax.set_ylabel("Baseline review-priority score (0-100, uncalibrated)")
    ax.set_title("Phase 21: Baseline provisional-v0.2 Score Distribution (200 Synthetic Cases)")
    ax.tick_params(axis="x", rotation=28)
    ax.legend(loc="upper right")
    fig.tight_layout()
    p1 = plots_dir / "baseline_score_distribution_by_event.png"
    fig.savefig(p1, dpi=140)
    plt.close(fig)
    created.append(str(p1))

    # 2. Weight sensitivity tornado (max |delta| and Spearman rank stability)
    fields = list(WEIGHT_FIELDS)
    minus_d = [next(r["mean_score_delta"] for r in sens if r["weight_field"] == f and r["perturbation"] == "-50%") for f in fields]
    plus_d = [next(r["mean_score_delta"] for r in sens if r["weight_field"] == f and r["perturbation"] == "+50%") for f in fields]
    y = np.arange(len(fields))
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    ax.barh(y - 0.18, minus_d, height=0.34, label="-50% weight (renormalized)", color="#2980b9")
    ax.barh(y + 0.18, plus_d, height=0.34, label="+50% weight (renormalized)", color="#e67e22")
    ax.axvline(0, color="#333333", linewidth=0.9)
    ax.set_yticks(y)
    ax.set_yticklabels([f.replace("weight_", "") for f in fields])
    ax.set_xlabel("Mean score delta vs baseline provisional-v0.2")
    ax.set_title("Phase 21: One-at-a-Time Weight Sensitivity (Sum Fixed to 100.0)")
    ax.legend(loc="best")
    fig.tight_layout()
    p2 = plots_dir / "weight_sensitivity_tornado.png"
    fig.savefig(p2, dpi=140)
    plt.close(fig)
    created.append(str(p2))

    # 3. Completeness vs baseline score
    comp = [o["completeness"] * 100.0 for o in base_outputs]
    scores = [o["threat_score"] for o in base_outputs]
    hr_colors = ["#c0392b" if o["human_review_required"] else "#27ae60" for o in base_outputs]
    fig, ax = plt.subplots(figsize=(8.8, 5.0))
    ax.scatter(comp, scores, c=hr_colors, alpha=0.72, edgecolors="none", s=40)
    ax.axhline(70.0, color="#c0392b", linestyle="--", linewidth=1.0, label="Score >= 70 review gate")
    ax.set_xlabel("Observed scoring-weight coverage (%)")
    ax.set_ylabel("Baseline review-priority score (0-100)")
    ax.set_title("Phase 21: Context Coverage vs Review Priority (Red=HR Required, Green=Optional)")
    ax.legend(loc="upper left")
    fig.tight_layout()
    p3 = plots_dir / "completeness_vs_score_coverage.png"
    fig.savefig(p3, dpi=140)
    plt.close(fig)
    created.append(str(p3))

    # 4. Review policy breakdown by split & category
    fig, ax = plt.subplots(figsize=(10, 5.0))
    hr_true = [sum(1 for o in base_outputs if o["category"] == k and o["human_review_required"]) for k in cats]
    hr_false = [sum(1 for o in base_outputs if o["category"] == k and not o["human_review_required"]) for k in cats]
    x = np.arange(len(cats))
    ax.bar(x, hr_true, label="human_review_required=True", color="#c0392b")
    ax.bar(x, hr_false, bottom=hr_true, label="human_review_required=False", color="#27ae60")
    ax.set_xticks(x)
    ax.set_xticklabels(cats, rotation=28, ha="right")
    ax.set_ylabel("Number of evaluation cases")
    ax.set_title("Phase 21: Baseline Mandatory Human-Review Flags by Category (200 Cases)")
    ax.set_ylim(0, max(hr_true[i] + hr_false[i] for i in range(len(cats))) * 1.18)
    ax.legend(loc="upper center", ncol=2, frameon=True)
    fig.tight_layout()
    p4 = plots_dir / "review_policy_breakdown.png"
    fig.savefig(p4, dpi=140)
    plt.close(fig)
    created.append(str(p4))

    return created


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", type=Path, default=OUT_DIR / "eval_dataset_200.jsonl")
    p.add_argument("--annotations", type=Path, default=None)
    p.add_argument("--out", type=Path, default=OUT_DIR / "phase21_evaluation_summary.json")
    p.add_argument("--plots-dir", type=Path, default=OUT_DIR / "plots")
    p.add_argument("--no-plots", action="store_true")
    args = p.parse_args()

    cases = load_eval_cases(args.dataset)
    base_outputs = score_cases(cases, DEFAULT_PROVISIONAL_POLICY)
    sens = sensitivity_analysis(cases, base_outputs)

    # Verify mandatory safety overrides on ALL 200 cases
    safety_failures = []
    for o in base_outputs:
        if o["threat_score"] >= 70.0 and not o["human_review_required"]:
            safety_failures.append((o["case_id"], "score>=70_without_hr"))
        if o["analysis_confidence"] < 0.6 and not o["human_review_required"]:
            safety_failures.append((o["case_id"], "conf<0.6_without_hr"))
        if not o["observations_available"] and not o["human_review_required"]:
            safety_failures.append((o["case_id"], "missing_obs_without_hr"))

    scores_arr = np.array([o["threat_score"] for o in base_outputs], dtype=float)
    cov_arr = np.array([o["completeness"] for o in base_outputs], dtype=float)
    report: dict[str, Any] = {
        "phase": "21",
        "baseline_policy_version": DEFAULT_PROVISIONAL_POLICY.version,
        "baseline_weights": {k: getattr(DEFAULT_PROVISIONAL_POLICY, k) for k in WEIGHT_FIELDS},
        "total_cases": len(cases),
        "splits": dict(Counter(c["split"] for c in cases)),
        "origins": dict(Counter(c["data_origin"] for c in cases)),
        "categories": dict(Counter(c["category"] for c in cases)),
        "baseline_score_stats": {
            "min": round(float(np.min(scores_arr)), 2),
            "median": round(float(np.median(scores_arr)), 2),
            "mean": round(float(np.mean(scores_arr)), 2),
            "max": round(float(np.max(scores_arr)), 2),
            "count_ge_70": int(np.sum(scores_arr >= 70.0)),
            "count_hr_true": sum(1 for o in base_outputs if o["human_review_required"]),
            "count_hr_false": sum(1 for o in base_outputs if not o["human_review_required"]),
            "mean_coverage_pct": round(float(np.mean(cov_arr) * 100.0), 1),
        },
        "safety_override_failures": safety_failures,
        "sensitivity_analysis": sens,
        "human_review_evaluation": {
            "status": "N/A_AWAITING_INDEPENDENT_HUMAN_LABELS",
            "labeled_count": 0,
            "spearman_rho": None,
            "kendall_tau": None,
            "review_recall": None,
            "missed_mandatory_reviews_fn": None,
            "false_alerts_fp": None,
            "note": "No ground-truth severity labels fabricated. Pass --annotations <filled.csv> once independent reviewers complete reviewer_annotation_template.csv.",
        },
        "constrained_optimization": {
            "status": "SKIPPED_NO_HUMAN_LABELS",
            "note": "Refusing to fit operational weights without independently reviewed dev-split labels.",
        },
        "plots": [],
    }

    if args.annotations is not None and args.annotations.exists():
        ann = load_annotations(args.annotations, {c["case_id"] for c in cases})
        if ann:
            dev_cases = [c for c in cases if c["split"] == "dev"]
            test_cases = [c for c in cases if c["split"] == "held_out_test"]
            base_dev = [o for o in base_outputs if o["split"] == "dev"]
            base_test = [o for o in base_outputs if o["split"] == "held_out_test"]
            report["human_review_evaluation"] = {
                "status": "EVALUATED_ON_SUPPLIED_ANNOTATIONS",
                "labeled_count": len(ann),
                "dev": evaluate_against_labels(base_dev, ann),
                "held_out_test": evaluate_against_labels(base_test, ann),
            }
            if sum(1 for c in dev_cases if c["case_id"] in ann) >= 10:
                cand_pol, opt_meta = optimize_weights_constrained(dev_cases, ann)
                cand_test = score_cases(test_cases, cand_pol)
                report["constrained_optimization"] = {
                    "status": "EVALUATED_CANDIDATE_NOT_DEPLOYED",
                    "optimizer": opt_meta,
                    "candidate_weights": {k: getattr(cand_pol, k) for k in WEIGHT_FIELDS},
                    "held_out_test_metrics": evaluate_against_labels(cand_test, ann),
                }

    if not args.no_plots:
        report["plots"] = generate_plots(cases, base_outputs, sens, args.plots_dir)

    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
