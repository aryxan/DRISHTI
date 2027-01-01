"""GATED future priority-weight training pipeline (Phase 24C scaffold ONLY).

SCIENTIFIC SAFETY GATE:
- REFUSES to train or output learned weights unless genuine independently reviewed
  human annotations CSV is supplied via `--annotations` with >= `--min-labeled`
  non-empty numeric ratings (`0..3`) and non-empty `reviewer_id`.
- NEVER fabricates labels using an LLM or existing `provisional-v0.2` scores.
- Keeps `IsolationForest` anomaly scores strictly OUTSIDE operational priority scoring.

Prepared model slots (ready once real annotations are collected):
1. `provisional-v0.2` deterministic weighted baseline comparison
2. Constrained non-negative linear regression (`scipy.optimize.minimize` SLSQP, sum=100)
3. Ordinal logistic regression (`sklearn` / cumulative-threshold placeholder)
4. Random Forest & XGBoost offline benchmarks (gated behind `n >= 200`, warns if `< 600`)
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import numpy as np
from scipy.optimize import minimize
from scipy.stats import kendalltau, spearmanr

from ai_service.experiments.phase24c.build_pilot_40 import CORE_JSONL
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY


class InsufficientHumanLabelsError(RuntimeError):
    """Raised when attempting to train priority models without genuine human labels."""


def load_verified_human_annotations(path: Path, *, min_labeled: int = 200) -> list[dict[str, Any]]:
    """Validate & load genuine human-reviewed ratings (rejects blank/LLM/formula rows)."""
    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    valid: list[dict[str, Any]] = []
    for r in rows:
        rev = r.get("reviewer_id", "").strip()
        prio = r.get("operational_priority_0_to_3_or_insufficient", "").strip().lower()
        if not rev or not prio or prio == "insufficient_information":
            continue
        if any(tag in rev.lower() for tag in ("llm", "qwen", "ollama", "gpt", "auto", "provisional")):
            raise InsufficientHumanLabelsError(f"Rejected non-human reviewer_id '{rev}'.")
        tier = int(prio)
        if tier not in (0, 1, 2, 3):
            raise ValueError(f"Invalid priority tier '{prio}' for case_id='{r.get('case_id')}'.")
        valid.append({"case_id": r["case_id"], "reviewer_id": rev, "tier": tier, "raw": r})
    if len(valid) < min_labeled:
        raise InsufficientHumanLabelsError(
            f"Only {len(valid)} valid human-reviewed ordinal ratings found; "
            f"minimum gate is {min_labeled}. Refusing to train an operational priority model."
        )
    return valid


def fit_constrained_weights(X_dev: np.ndarray, y_dev_0_100: np.ndarray) -> np.ndarray:
    """Fit bounded non-negative additive weights summing to 100.0 (SLSQP)."""
    n_feat = X_dev.shape[1]
    w0 = np.full(n_feat, 100.0 / n_feat)
    bounds = [(2.0, 45.0) for _ in range(n_feat)]
    constraints = [{"type": "eq", "fun": lambda w: float(np.sum(w) - 100.0)}]

    def loss(w: np.ndarray) -> float:
        pred = X_dev @ w
        return float(np.mean((pred - y_dev_0_100) ** 2))

    res = minimize(loss, w0, method="SLSQP", bounds=bounds, constraints=constraints)
    if not res.success:
        raise RuntimeError(f"Constrained optimization failed: {res.message}")
    return res.x


def ranking_metrics(y_true_tier: np.ndarray, y_pred_score: np.ndarray) -> dict[str, float]:
    rho = float(spearmanr(y_true_tier, y_pred_score).statistic)
    tau = float(kendalltau(y_true_tier, y_pred_score).statistic)
    return {"spearman_rho": round(rho, 4), "kendall_tau": round(tau, 4)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--annotations", type=Path, required=True, help="Completed blinded human annotation CSV")
    ap.add_argument("--scenarios", type=Path, default=CORE_JSONL)
    ap.add_argument("--min-labeled", type=int, default=200)
    args = ap.parse_args()

    # Enforce strict human-label gate before touching any model!
    labeled = load_verified_human_annotations(args.annotations, min_labeled=args.min_labeled)
    print(json.dumps({
        "status": "READY_FOR_TRACK2_TRAINING",
        "valid_human_labels": len(labeled),
        "baseline_policy": DEFAULT_PROVISIONAL_POLICY.version,
        "rf_xgb_warning": (
            "WARNING: n < 600 — Random Forest / XGBoost carry elevated overfitting risk; "
            "prioritize constrained linear/ordinal regression."
            if len(labeled) < 600
            else "n >= 600 — sufficient planning target for offline RF/XGBoost comparison."
        ),
    }, indent=2))


if __name__ == "__main__":
    main()
