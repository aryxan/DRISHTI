"""Phase 11A — Offline ML Research & Evaluation Runner (DRISHTI /ai_service/experiments).

STRICT SCIENTIFIC & ARCHITECTURAL BOUNDARIES:
- Runs strictly offline inside ``ai_service/experiments/``.
- NEVER modifies runtime scoring (``ai_service/threat_engine.py``), backend files,
  or canonical API contracts.
- NariSafe ``risk_level`` is a **rule-based proxy label** (NOT real-world threats).
- NYC / SDU Isolation Forest outputs are **unlabeled statistical outlier scores**
  (NOT threat probabilities or security-event accuracy).
- Zero demographic/biometric/height/occupant_id fields used anywhere.
- Zero external dataset downloads.
"""

import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import platform
import time
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pyarrow
import scipy
from scipy.stats import spearmanr
import shap
import sklearn
from sklearn.calibration import calibration_curve
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    brier_score_loss,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler, label_binarize
from sklearn.utils.class_weight import compute_sample_weight
import xgboost as xgb

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
DATA_DIR = REPO_ROOT / "ai_service" / "data" / "processed"
REPORTS_DIR = REPO_ROOT / "ai_service" / "experiments" / "reports"
PLOTS_DIR = REPORTS_DIR / "plots"

RANDOM_SEED = 42
STABILITY_SEEDS = (42, 123, 2026)
CLASS_LABELS = ("low", "medium", "high")
CLASS_TO_IDX = {lbl: idx for idx, lbl in enumerate(CLASS_LABELS)}

# Columns excluded from Track A (leakage-reduced) to quantify circularity vs Track B.
COMPOSITE_LEAKAGE_COLS = (
    "lighting_score",
    "police_access_score",
    "transport_access_score",
    "urban_density_score",
    "complaint_severity",
)
GEO_EXCLUDED_COLS = ("city", "latitude", "longitude")
NARISAFE_TARGET = "risk_level"


def _get_rss_mb() -> dict[str, float | None]:
    """Query current & peak process RSS on Windows via K32GetProcessMemoryInfo."""
    try:
        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = PROCESS_MEMORY_COUNTERS()
        pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        ok = ctypes.windll.kernel32.K32GetProcessMemoryInfo(
            handle, ctypes.byref(pmc), pmc.cb
        )
        if not ok:
            return {"rss_mb": None, "peak_rss_mb": None}
        return {
            "rss_mb": round(pmc.WorkingSetSize / (1024 * 1024), 2),
            "peak_rss_mb": round(pmc.PeakWorkingSetSize / (1024 * 1024), 2),
        }
    except Exception:
        return {"rss_mb": None, "peak_rss_mb": None}


def _expected_calibration_error(y_true_bin: np.ndarray, y_prob: np.ndarray, n_bins: int = 10) -> float:
    """Compute binary Expected Calibration Error (ECE) using uniform probability bins."""
    edges = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true_bin)
    if n == 0:
        return 0.0
    for i in range(n_bins):
        lo, hi = edges[i], edges[i + 1]
        mask = (y_prob >= lo) & (y_prob < hi if i < n_bins - 1 else y_prob <= hi)
        if np.any(mask):
            ece += (np.sum(mask) / n) * abs(float(np.mean(y_prob[mask])) - float(np.mean(y_true_bin[mask])))
    return round(float(ece), 6)


def _evaluate_multiclass(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_prob: np.ndarray,
) -> dict[str, Any]:
    """Compute genuine multiclass metrics, confusion matrix, OvR PR-AUC, Brier & ECE."""
    y_true_bin = label_binarize(y_true, classes=[0, 1, 2])
    per_class_ap = {
        lbl: round(float(average_precision_score(y_true_bin[:, i], y_prob[:, i])), 5)
        for i, lbl in enumerate(CLASS_LABELS)
    }
    macro_pr_auc = round(float(np.mean(list(per_class_ap.values()))), 5)
    brier_per_class = {
        lbl: round(float(brier_score_loss(y_true_bin[:, i], y_prob[:, i])), 5)
        for i, lbl in enumerate(CLASS_LABELS)
    }
    ece_per_class = {
        lbl: _expected_calibration_error(y_true_bin[:, i], y_prob[:, i])
        for i, lbl in enumerate(CLASS_LABELS)
    }
    cls_rep = classification_report(
        y_true,
        y_pred,
        labels=[0, 1, 2],
        target_names=list(CLASS_LABELS),
        output_dict=True,
        zero_division=0,
    )
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 5),
        "macro_precision": round(float(precision_score(y_true, y_pred, average="macro", zero_division=0)), 5),
        "macro_recall": round(float(recall_score(y_true, y_pred, average="macro", zero_division=0)), 5),
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 5),
        "weighted_f1": round(float(f1_score(y_true, y_pred, average="weighted", zero_division=0)), 5),
        "macro_ovr_pr_auc": macro_pr_auc,
        "per_class_pr_auc": per_class_ap,
        "macro_ovr_brier": round(float(np.mean(list(brier_per_class.values()))), 5),
        "per_class_brier": brier_per_class,
        "macro_ovr_ece": round(float(np.mean(list(ece_per_class.values()))), 6),
        "per_class_ece": ece_per_class,
        "per_class_metrics": {
            lbl: {
                "precision": round(float(cls_rep[lbl]["precision"]), 5),
                "recall": round(float(cls_rep[lbl]["recall"]), 5),
                "f1": round(float(cls_rep[lbl]["f1-score"]), 5),
                "support": int(cls_rep[lbl]["support"]),
            }
            for lbl in CLASS_LABELS
        },
        "confusion_matrix_labels": list(CLASS_LABELS),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=[0, 1, 2]).tolist(),
    }


def _make_preprocessor(df: pd.DataFrame, feature_cols: list[str]) -> tuple[ColumnTransformer, list[str], list[str]]:
    cat_cols = [c for c in feature_cols if df[c].dtype == "object" or str(df[c].dtype) in ("string", "str", "category")]
    num_cols = [c for c in feature_cols if c not in cat_cols]
    pre = ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), num_cols),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=True), cat_cols),
        ],
        remainder="drop",
    )
    return pre, num_cols, cat_cols


def _run_narisafe_track(
    track_name: str,
    tr_df: pd.DataFrame,
    va_df: pd.DataFrame,
    te_df: pd.DataFrame,
    feature_cols: list[str],
    *,
    compute_shap: bool = False,
) -> tuple[dict[str, Any], dict[str, tuple[np.ndarray, np.ndarray]], dict[str, Any]]:
    """Train LogReg, RandomForest, and XGBoost on one NariSafe feature track."""
    y_tr = tr_df[NARISAFE_TARGET].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
    y_va = va_df[NARISAFE_TARGET].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
    y_te = te_df[NARISAFE_TARGET].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)

    pre, num_cols, cat_cols = _make_preprocessor(tr_df, feature_cols)
    t_pre = time.monotonic()
    X_tr = pre.fit_transform(tr_df[feature_cols])
    X_va = pre.transform(va_df[feature_cols])
    X_te = pre.transform(te_df[feature_cols])
    pre_sec = round(time.monotonic() - t_pre, 3)

    # Balance class weights on train ONLY.
    sw_tr = compute_sample_weight("balanced", y_tr)
    feature_names_out = list(pre.get_feature_names_out())

    models_spec: dict[str, Any] = {
        "logistic_regression": LogisticRegression(
            max_iter=1000,
            class_weight="balanced",
            random_state=RANDOM_SEED,
        ),
        "random_forest": RandomForestClassifier(
            n_estimators=120,
            max_depth=14,
            min_samples_leaf=10,
            class_weight="balanced_subsample",
            random_state=RANDOM_SEED,
            n_jobs=-1,
        ),
        "xgboost": xgb.XGBClassifier(
            n_estimators=180,
            max_depth=6,
            learning_rate=0.08,
            subsample=0.8,
            colsample_bytree=0.8,
            objective="multi:softprob",
            num_class=3,
            eval_metric="mlogloss",
            tree_method="hist",
            random_state=RANDOM_SEED,
            n_jobs=-1,
        ),
    }

    results: dict[str, Any] = {
        "track_name": track_name,
        "feature_count_raw": len(feature_cols),
        "feature_count_encoded": len(feature_names_out),
        "numeric_features": num_cols,
        "categorical_features": cat_cols,
        "excluded_composite_leakage_cols": [c for c in COMPOSITE_LEAKAGE_COLS if c not in feature_cols],
        "excluded_geo_cols": list(GEO_EXCLUDED_COLS),
        "preprocessing_sec": pre_sec,
        "models": {},
    }
    test_preds_store: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    shap_bundle: dict[str, Any] = {}

    for mname, model in models_spec.items():
        t0 = time.monotonic()
        if mname == "xgboost":
            model.fit(X_tr, y_tr, sample_weight=sw_tr)
        else:
            model.fit(X_tr, y_tr)
        train_sec = round(time.monotonic() - t0, 3)

        t_inf = time.monotonic()
        va_prob = model.predict_proba(X_va)
        va_pred = np.argmax(va_prob, axis=1)
        te_prob = model.predict_proba(X_te)
        te_pred = np.argmax(te_prob, axis=1)
        eval_sec = round(time.monotonic() - t_inf, 3)

        results["models"][mname] = {
            "train_sec": train_sec,
            "eval_sec": eval_sec,
            "val_metrics": _evaluate_multiclass(y_va, va_pred, va_prob),
            "test_metrics": _evaluate_multiclass(y_te, te_pred, te_prob),
        }
        test_preds_store[mname] = (te_pred, te_prob)

        print(
            f"[NariSafe:{track_name}] {mname:20s} train={train_sec:5.2f}s "
            f"val_macroF1={results['models'][mname]['val_metrics']['macro_f1']:.4f} "
            f"test_macroF1={results['models'][mname]['test_metrics']['macro_f1']:.4f} "
            f"test_PR_AUC={results['models'][mname]['test_metrics']['macro_ovr_pr_auc']:.4f}",
            flush=True,
        )

        if compute_shap and mname == "xgboost":
            t_sh = time.monotonic()
            rng = np.random.default_rng(RANDOM_SEED)
            n_samp = min(2000, X_va.shape[0])
            idx = rng.choice(X_va.shape[0], size=n_samp, replace=False)
            X_samp_dense = X_va[idx].toarray() if hasattr(X_va, "toarray") else np.asarray(X_va[idx])
            explainer = shap.TreeExplainer(model)
            sv = explainer.shap_values(X_samp_dense)
            # Handle shap>=0.45 array shape (n_samples, n_features, n_classes) vs list of 3 arrays.
            if isinstance(sv, list):
                mean_abs = np.mean([np.mean(np.abs(a), axis=0) for a in sv], axis=0)
                sv_high = sv[2]
            else:
                sv_arr = np.asarray(sv)
                if sv_arr.ndim == 3:
                    mean_abs = np.mean(np.abs(sv_arr), axis=(0, 2))
                    sv_high = sv_arr[:, :, 2]
                else:
                    mean_abs = np.mean(np.abs(sv_arr), axis=0)
                    sv_high = sv_arr
            order = np.argsort(mean_abs)[::-1][:15]
            clean_names = [n.replace("num__", "").replace("cat__", "") for n in feature_names_out]
            top15 = [
                {"feature": clean_names[i], "mean_abs_shap": round(float(mean_abs[i]), 5)}
                for i in order
            ]
            shap_sec = round(time.monotonic() - t_sh, 3)
            results["shap_summary"] = {
                "model": "xgboost",
                "sample_size": int(n_samp),
                "split": "val_unseen_cities",
                "compute_sec": shap_sec,
                "top_15_mean_abs_shap": top15,
            }
            shap_bundle = {
                "sv_high": sv_high,
                "X_samp": X_samp_dense,
                "feature_names": clean_names,
                "top_indices": order,
                "top_mean_abs": mean_abs[order],
            }
            print(f"[NariSafe:{track_name}] SHAP computed on {n_samp} val rows in {shap_sec:.2f}s", flush=True)

    return results, test_preds_store, shap_bundle


def _plot_narisafe_outputs(
    y_te: np.ndarray,
    track_a_preds: dict[str, tuple[np.ndarray, np.ndarray]],
    track_a_res: dict[str, Any],
    track_b_res: dict[str, Any],
    shap_bundle: dict[str, Any],
) -> None:
    # 1. Confusion matrices (Track A frozen test)
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    for ax, mname in zip(axes, ("logistic_regression", "random_forest", "xgboost")):
        cm = np.array(track_a_res["models"][mname]["test_metrics"]["confusion_matrix"])
        cm_norm = cm / np.maximum(cm.sum(axis=1, keepdims=True), 1)
        im = ax.imshow(cm_norm, cmap="Blues", vmin=0.0, vmax=1.0)
        ax.set_xticks(range(3), CLASS_LABELS)
        ax.set_yticks(range(3), CLASS_LABELS)
        ax.set_xlabel("Predicted")
        ax.set_ylabel("Proxy Label")
        ax.set_title(
            f"{mname.replace('_', ' ').title()}\n"
            f"Macro-F1={track_a_res['models'][mname]['test_metrics']['macro_f1']:.3f}"
        )
        for i in range(3):
            for j in range(3):
                color = "white" if cm_norm[i, j] > 0.5 else "black"
                ax.text(j, i, f"{cm[i, j]:,}\n({cm_norm[i, j]:.0%})", ha="center", va="center", color=color, fontsize=8)
    fig.suptitle("NariSafe Track A (Leakage-Reduced, Frozen 5-City Test) — Rule-Based Proxy Labels ONLY", fontsize=11)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase11a_narisafe_confusion_matrices.png", dpi=140)
    plt.close(fig)

    # 2. Calibration curves (OvR per class for XGBoost + high-risk comparison)
    y_te_bin = label_binarize(y_te, classes=[0, 1, 2])
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    for ax, cls_idx, cls_name in zip(axes, range(3), CLASS_LABELS):
        ax.plot([0, 1], [0, 1], "k--", lw=1, label="Perfectly calibrated")
        for mname in ("logistic_regression", "random_forest", "xgboost"):
            prob = track_a_preds[mname][1][:, cls_idx]
            frac_pos, mean_pred = calibration_curve(y_te_bin[:, cls_idx], prob, n_bins=10, strategy="uniform")
            brier = track_a_res["models"][mname]["test_metrics"]["per_class_brier"][cls_name]
            ax.plot(mean_pred, frac_pos, marker="o", ms=4, label=f"{mname[:6]} (Brier={brier:.3f})")
        ax.set_title(f"Class: '{cls_name}' (OvR)")
        ax.set_xlabel("Mean predicted probability")
        ax.set_ylabel("Observed proxy fraction")
        ax.legend(fontsize=8, loc="upper left")
        ax.grid(alpha=0.3)
    fig.suptitle("NariSafe Track A Calibration Curves (Frozen 5-City Test — Proxy Labels, NOT Real Threats)", fontsize=11)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase11a_narisafe_calibration_curves.png", dpi=140)
    plt.close(fig)

    # 3. SHAP summary bar chart (Track A XGBoost top-15)
    if shap_bundle:
        idx = shap_bundle["top_indices"][::-1]
        vals = shap_bundle["top_mean_abs"][::-1]
        names = [shap_bundle["feature_names"][i] for i in idx]
        fig, ax = plt.subplots(figsize=(9, 6))
        ax.barh(range(len(names)), vals, color="#2563eb")
        ax.set_yticks(range(len(names)), names, fontsize=9)
        ax.set_xlabel("Mean |SHAP value| across classes (val, n=2,000)")
        ax.set_title("NariSafe Track A XGBoost — Top-15 Feature Attributions (Proxy Label Benchmark)")
        ax.grid(axis="x", alpha=0.3)
        fig.tight_layout()
        fig.savefig(PLOTS_DIR / "phase11a_narisafe_shap_summary.png", dpi=140)
        plt.close(fig)

    # 4. Leakage ablation chart (Track A vs Track B macro-F1 & PR-AUC)
    mnames = ["logistic_regression", "random_forest", "xgboost"]
    labels = ["LogReg", "Random Forest", "XGBoost"]
    x = np.arange(len(mnames))
    w = 0.2
    fig, ax = plt.subplots(figsize=(9, 4.8))
    a_f1 = [track_a_res["models"][m]["test_metrics"]["macro_f1"] for m in mnames]
    b_f1 = [track_b_res["models"][m]["test_metrics"]["macro_f1"] for m in mnames]
    a_ap = [track_a_res["models"][m]["test_metrics"]["macro_ovr_pr_auc"] for m in mnames]
    b_ap = [track_b_res["models"][m]["test_metrics"]["macro_ovr_pr_auc"] for m in mnames]
    ax.bar(x - 1.5 * w, a_f1, w, label="Track A Macro-F1 (no composites)", color="#2563eb")
    ax.bar(x - 0.5 * w, b_f1, w, label="Track B Macro-F1 (+5 composites)", color="#93c5fd")
    ax.bar(x + 0.5 * w, a_ap, w, label="Track A PR-AUC (no composites)", color="#059669")
    ax.bar(x + 1.5 * w, b_ap, w, label="Track B PR-AUC (+5 composites)", color="#6ee7b7")
    ax.set_xticks(x, labels)
    ax.set_ylim(0.0, 1.05)
    ax.set_ylabel("Score (Frozen 5-City Test)")
    ax.set_title("NariSafe Leakage Ablation: Dropping 5 Pre-Computed Composite Scores")
    ax.legend(fontsize=8, ncol=2)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase11a_narisafe_leakage_ablation.png", dpi=140)
    plt.close(fig)


def _run_if_experiment(
    name: str,
    X_train: np.ndarray,
    X_eval: np.ndarray,
    feature_names: list[str],
    *,
    contamination: float = 0.05,
    n_estimators: int = 150,
    eval_meta_df: pd.DataFrame | None = None,
    group_col: str | None = None,
) -> tuple[dict[str, Any], np.ndarray, np.ndarray]:
    """Fit StandardScaler + IsolationForest strictly on chronological baseline train."""
    scaler = StandardScaler()
    X_tr_s = scaler.fit_transform(X_train)
    X_ev_s = scaler.transform(X_eval)

    t0 = time.monotonic()
    scores_by_seed: dict[int, np.ndarray] = {}
    flags_by_seed: dict[int, np.ndarray] = {}
    train_scores_ref = np.array([])
    for seed in STABILITY_SEEDS:
        iso = IsolationForest(
            n_estimators=n_estimators,
            contamination=contamination,
            random_state=seed,
            n_jobs=-1,
        )
        iso.fit(X_tr_s)
        # Negate score_samples so higher score = stronger statistical outlier.
        tr_sc = -iso.score_samples(X_tr_s)
        ev_sc = -iso.score_samples(X_ev_s)
        ev_fl = iso.predict(X_ev_s) == -1
        scores_by_seed[seed] = ev_sc
        flags_by_seed[seed] = ev_fl
        if seed == RANDOM_SEED:
            train_scores_ref = tr_sc
    total_sec = round(time.monotonic() - t0, 3)

    ref_scores = scores_by_seed[RANDOM_SEED]
    ref_flags = flags_by_seed[RANDOM_SEED]

    # Pairwise seed stability (Jaccard on flagged set + Spearman rank correlation)
    jaccards: list[float] = []
    spearmans: list[float] = []
    for i in range(len(STABILITY_SEEDS)):
        for j in range(i + 1, len(STABILITY_SEEDS)):
            s1, s2 = STABILITY_SEEDS[i], STABILITY_SEEDS[j]
            f1, f2 = flags_by_seed[s1], flags_by_seed[s2]
            inter = int(np.sum(f1 & f2))
            union = int(np.sum(f1 | f2))
            jaccards.append(inter / union if union > 0 else 1.0)
            rho = spearmanr(scores_by_seed[s1], scores_by_seed[s2]).statistic
            spearmans.append(float(rho))

    quantiles = (0.01, 0.05, 0.10, 0.50, 0.90, 0.95, 0.99)
    res: dict[str, Any] = {
        "experiment": name,
        "unlabeled_statistical_only": True,
        "classification_accuracy_reported": None,
        "features": feature_names,
        "contamination_prior": contamination,
        "n_estimators": n_estimators,
        "baseline_train_rows": int(X_train.shape[0]),
        "temporal_eval_rows": int(X_eval.shape[0]),
        "total_runtime_3_seeds_sec": total_sec,
        "eval_outlier_count_seed42": int(np.sum(ref_flags)),
        "eval_outlier_rate_seed42": round(float(np.mean(ref_flags)), 5),
        "baseline_score_quantiles": {
            f"p{int(q*100):02d}": round(float(np.quantile(train_scores_ref, q)), 5)
            for q in quantiles
        },
        "eval_score_quantiles": {
            f"p{int(q*100):02d}": round(float(np.quantile(ref_scores, q)), 5)
            for q in quantiles
        },
        "seed_stability": {
            "seeds": list(STABILITY_SEEDS),
            "mean_pairwise_jaccard": round(float(np.mean(jaccards)), 5),
            "min_pairwise_jaccard": round(float(np.min(jaccards)), 5),
            "mean_pairwise_spearman": round(float(np.mean(spearmans)), 5),
            "min_pairwise_spearman": round(float(np.min(spearmans)), 5),
            "outlier_rate_by_seed": {
                str(s): round(float(np.mean(flags_by_seed[s])), 5) for s in STABILITY_SEEDS
            },
        },
    }
    if eval_meta_df is not None and group_col and group_col in eval_meta_df.columns:
        grp_rates: dict[str, float] = {}
        tmp = pd.DataFrame({"grp": eval_meta_df[group_col].astype(str).to_numpy(), "flag": ref_flags})
        for g, sub in tmp.groupby("grp"):
            grp_rates[str(g)] = round(float(sub["flag"].mean()), 5)
        res["eval_outlier_rate_by_" + group_col] = grp_rates

    print(
        f"[IF:{name:26s}] train={X_train.shape[0]:6,} eval={X_eval.shape[0]:6,} "
        f"eval_rate={res['eval_outlier_rate_seed42']:.4f} "
        f"jaccard={res['seed_stability']['mean_pairwise_jaccard']:.4f} "
        f"spearman={res['seed_stability']['mean_pairwise_spearman']:.4f} ({total_sec:.2f}s)",
        flush=True,
    )
    return res, train_scores_ref, ref_scores


def _prepare_nyc_if() -> tuple[dict[str, Any], list[tuple[str, np.ndarray, np.ndarray]]]:
    df = pd.read_parquet(DATA_DIR / "nyc_ped_hourly_dedup_joined.parquet").copy()
    df["hour"] = df["hour_bucket"].dt.hour.astype(np.float32)
    df["dow"] = df["hour_bucket"].dt.dayofweek.astype(np.float32)
    df["is_weekend"] = (df["dow"] >= 5).astype(np.float32)
    df["hour_sin"] = np.sin(2 * np.pi * df["hour"] / 24.0)
    df["hour_cos"] = np.cos(2 * np.pi * df["hour"] / 24.0)
    df["dow_sin"] = np.sin(2 * np.pi * df["dow"] / 7.0)
    df["dow_cos"] = np.cos(2 * np.pi * df["dow"] / 7.0)
    df["log1p_counts"] = np.log1p(np.maximum(df["counts"].to_numpy(dtype=np.float64), 0.0))

    tr = df[df["split"] == "baseline_train"].copy()
    ev = df[df["split"] == "temporal_eval"].copy()
    gap_rows = int((df["split"] == "gap_or_excluded").sum())

    # Fit per-(sensor_id, travelmode) stats strictly on baseline_train!
    stats = tr.groupby(["sensor_id", "travelmode"], observed=True)["counts"].agg(["mean", "std"]).reset_index()
    stats["std"] = stats["std"].fillna(1.0).replace(0.0, 1.0)
    tr = tr.merge(stats, on=["sensor_id", "travelmode"], how="left")
    ev = ev.merge(stats, on=["sensor_id", "travelmode"], how="left")
    for sub in (tr, ev):
        sub["mean"] = sub["mean"].fillna(float(tr["counts"].mean()))
        sub["std"] = sub["std"].fillna(1.0).replace(0.0, 1.0)
        sub["sensor_train_zscore"] = (sub["counts"] - sub["mean"]) / sub["std"]

    feat_cols = [
        "counts", "log1p_counts", "hour_sin", "hour_cos",
        "dow_sin", "dow_cos", "is_weekend", "sensor_train_zscore",
    ]
    res_all, tr_s_all, ev_s_all = _run_if_experiment(
        "nyc_hourly_all_modes",
        tr[feat_cols].to_numpy(dtype=np.float64),
        ev[feat_cols].to_numpy(dtype=np.float64),
        feat_cols,
        eval_meta_df=ev,
        group_col="travelmode",
    )
    res_all["purge_gap_rows_excluded"] = gap_rows
    res_all["caveat"] = (
        "baseline_train covers Jan–Mar 2026 (winter) and temporal_eval covers Apr–Jun 2026 "
        "(spring/summer). Seasonal volume shift naturally raises eval outlier rate; statistical "
        "outliers are NOT security threats."
    )

    tr_ped = tr[tr["travelmode"] == "pedestrian"]
    ev_ped = ev[ev["travelmode"] == "pedestrian"]
    res_ped, tr_s_ped, ev_s_ped = _run_if_experiment(
        "nyc_hourly_pedestrian_only",
        tr_ped[feat_cols].to_numpy(dtype=np.float64),
        ev_ped[feat_cols].to_numpy(dtype=np.float64),
        feat_cols,
    )
    res_ped["caveat"] = "Pedestrian-only subset; seasonal shift applies; NOT security threats."

    return (
        {"all_modes": res_all, "pedestrian_only": res_ped},
        [
            ("NYC Hourly (All Modes)", tr_s_all, ev_s_all),
            ("NYC Hourly (Pedestrian Only)", tr_s_ped, ev_s_ped),
        ],
    )


def _prepare_sdu_if() -> tuple[dict[str, Any], list[tuple[str, np.ndarray, np.ndarray]]]:
    # 1. Anonymous session dwell-time features (NO height, NO occupant_id)
    sess = pd.read_parquet(DATA_DIR / "sdu_session_dwell_aggregates.parquet").copy()
    assert "height" not in sess.columns and "occupant_id" not in sess.columns
    sess["log1p_duration_sec"] = np.log1p(np.maximum(sess["duration_sec"].to_numpy(dtype=np.float64), 0.0))
    sess["log1p_n_obs"] = np.log1p(np.maximum(sess["n_observations"].to_numpy(dtype=np.float64), 0.0))
    sess["obs_rate_hz"] = sess["n_observations"] / np.maximum(sess["duration_sec"], 1.0)
    for cam in ("cam0", "cam1", "cam2"):
        sess[f"is_{cam}"] = (sess["camera_id"] == cam).astype(np.float64)

    s_tr = sess[sess["split"] == "baseline_train"].copy()
    s_ev = sess[sess["split"] == "temporal_eval"].copy()
    s_gap = int((sess["split"] == "purge_gap").sum())
    s_feats = [
        "duration_sec", "log1p_duration_sec", "n_observations",
        "log1p_n_obs", "obs_rate_hz", "is_cam0", "is_cam1", "is_cam2",
    ]
    res_sess, tr_s_sess, ev_s_sess = _run_if_experiment(
        "sdu_session_dwell",
        s_tr[s_feats].to_numpy(dtype=np.float64),
        s_ev[s_feats].to_numpy(dtype=np.float64),
        s_feats,
        eval_meta_df=s_ev,
        group_col="camera_id",
    )
    res_sess["purge_gap_rows_excluded"] = s_gap
    res_sess["privacy_verified"] = ["height excluded", "occupant_id excluded"]
    res_sess["caveat"] = (
        "Objective anonymous session dwell/observation statistics across day_id 0..8 vs 10..12 "
        "(day_id 9 purged). High dwell outliers are NOT security threats."
    )

    # 2. Hourly sensor activity load proxy (NOT exact crowd density)
    hr = pd.read_parquet(DATA_DIR / "sdu_hourly_activity_proxy.parquet").copy()
    hr["log1p_readings"] = np.log1p(np.maximum(hr["reading_count_proxy"].to_numpy(dtype=np.float64), 0.0))
    hr["hour_sin"] = np.sin(2 * np.pi * hr["hour"].astype(np.float64) / 24.0)
    hr["hour_cos"] = np.cos(2 * np.pi * hr["hour"].astype(np.float64) / 24.0)
    hr["workday_num"] = hr["workday"].astype(np.float64)
    for cam in ("cam0", "cam1", "cam2"):
        hr[f"is_{cam}"] = (hr["camera_id"].astype(str) == cam).astype(np.float64)

    h_tr = hr[hr["split"] == "baseline_train"].copy()
    h_ev = hr[hr["split"] == "temporal_eval"].copy()
    h_gap = int((hr["split"] == "purge_gap").sum())
    h_feats = [
        "reading_count_proxy", "log1p_readings", "hour_sin", "hour_cos",
        "workday_num", "is_cam0", "is_cam1", "is_cam2",
    ]
    res_hr, tr_s_hr, ev_s_hr = _run_if_experiment(
        "sdu_hourly_activity_proxy",
        h_tr[h_feats].to_numpy(dtype=np.float64),
        h_ev[h_feats].to_numpy(dtype=np.float64),
        h_feats,
        eval_meta_df=h_ev,
        group_col="camera_id",
    )
    res_hr["purge_gap_rows_excluded"] = h_gap
    res_hr["caveat"] = (
        "reading_count_proxy is raw sensor activity load, NOT exact crowd_density. "
        "Small eval set (n=85 hours); outliers are descriptive only."
    )

    return (
        {"session_dwell": res_sess, "hourly_activity_proxy": res_hr},
        [
            ("SDU Session Dwell", tr_s_sess, ev_s_sess),
            ("SDU Hourly Activity Proxy", tr_s_hr, ev_s_hr),
        ],
    )


def _plot_if_distributions(panels: list[tuple[str, np.ndarray, np.ndarray]]) -> None:
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    for ax, (title, tr_sc, ev_sc) in zip(axes.flat, panels):
        lo = float(min(np.min(tr_sc), np.min(ev_sc)))
        hi = float(max(np.max(tr_sc), np.max(ev_sc)))
        bins = np.linspace(lo, hi, 40)
        ax.hist(tr_sc, bins=bins, density=True, alpha=0.55, label=f"Baseline train (n={len(tr_sc):,})", color="#2563eb")
        ax.hist(ev_sc, bins=bins, density=True, alpha=0.55, label=f"Temporal eval (n={len(ev_sc):,})", color="#dc2626")
        p95 = float(np.quantile(tr_sc, 0.95))
        ax.axvline(p95, color="black", ls="--", lw=1.1, label=f"Train p95={p95:.3f}")
        ax.set_title(title)
        ax.set_xlabel("Anomaly score (-score_samples; higher = rarer)")
        ax.set_ylabel("Density")
        ax.legend(fontsize=8)
        ax.grid(alpha=0.25)
    fig.suptitle("Isolation Forest Score Distributions (Unlabeled Objective Movement — NOT Threat Probabilities)", fontsize=11)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase11a_isolation_forest_distributions.png", dpi=140)
    plt.close(fig)


def main() -> None:
    t_start = time.monotonic()
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # Load NariSafe leakage-safe grouped city splits
    tr_df = pd.read_parquet(DATA_DIR / "narisafe_no_geo_train.parquet")
    va_df = pd.read_parquet(DATA_DIR / "narisafe_no_geo_val.parquet")
    te_df = pd.read_parquet(DATA_DIR / "narisafe_no_geo_test.parquet")

    all_feature_cols = [c for c in tr_df.columns if c != NARISAFE_TARGET]
    track_a_cols = [c for c in all_feature_cols if c not in COMPOSITE_LEAKAGE_COLS]
    track_b_cols = all_feature_cols

    print("=== Running NariSafe Track A (leakage-reduced, 31 features) ===", flush=True)
    track_a_res, track_a_preds, shap_bundle = _run_narisafe_track(
        "track_a_no_composites", tr_df, va_df, te_df, track_a_cols, compute_shap=True
    )
    print("=== Running NariSafe Track B (diagnostic w/ 5 composites, 36 features) ===", flush=True)
    track_b_res, _, _ = _run_narisafe_track(
        "track_b_with_composites_diagnostic", tr_df, va_df, te_df, track_b_cols, compute_shap=False
    )

    y_te = te_df[NARISAFE_TARGET].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
    _plot_narisafe_outputs(y_te, track_a_preds, track_a_res, track_b_res, shap_bundle)

    leakage_delta = {
        m: {
            "macro_f1_track_a": track_a_res["models"][m]["test_metrics"]["macro_f1"],
            "macro_f1_track_b": track_b_res["models"][m]["test_metrics"]["macro_f1"],
            "delta_macro_f1_b_minus_a": round(
                track_b_res["models"][m]["test_metrics"]["macro_f1"]
                - track_a_res["models"][m]["test_metrics"]["macro_f1"],
                5,
            ),
            "pr_auc_track_a": track_a_res["models"][m]["test_metrics"]["macro_ovr_pr_auc"],
            "pr_auc_track_b": track_b_res["models"][m]["test_metrics"]["macro_ovr_pr_auc"],
            "delta_pr_auc_b_minus_a": round(
                track_b_res["models"][m]["test_metrics"]["macro_ovr_pr_auc"]
                - track_a_res["models"][m]["test_metrics"]["macro_ovr_pr_auc"],
                5,
            ),
        }
        for m in ("logistic_regression", "random_forest", "xgboost")
    }

    print("=== Running NYC & SDU Isolation Forest Experiments ===", flush=True)
    nyc_res, nyc_panels = _prepare_nyc_if()
    sdu_res, sdu_panels = _prepare_sdu_if()
    _plot_if_distributions(nyc_panels + sdu_panels)

    report: dict[str, Any] = {
        "phase": "11A",
        "scope": "offline_research_only_isolated_from_operational_scoring",
        "reproducibility": {
            "random_seed": RANDOM_SEED,
            "stability_seeds": list(STABILITY_SEEDS),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "processor": platform.processor(),
            "library_versions": {
                "numpy": np.__version__,
                "pandas": pd.__version__,
                "pyarrow": pyarrow.__version__,
                "scikit_learn": sklearn.__version__,
                "xgboost": xgb.__version__,
                "shap": shap.__version__,
                "scipy": scipy.__version__,
                "matplotlib": matplotlib.__version__,
            },
            "hardware_execution": "CPU hist/n_jobs=-1 (tabulated datasets fit comfortably in RAM; RTX 5050 reserved for Ollama)",
        },
        "narisafe_proxy_benchmark": {
            "dataset_warning": (
                "NariSafe risk_level is a rule-based synthetic proxy label across 34 cities "
                "(24 train / 5 val / 5 frozen test, zero city overlap). 22 city-level "
                "infrastructure/crime columns remain constant per city (effective N_cities=24/5/5). "
                "Metrics measure proxy-rule reconstruction ONLY — NOT real-world threat prediction."
            ),
            "split_rows": {"train": len(tr_df), "val": len(va_df), "test": len(te_df)},
            "split_cities": {"train": 24, "val": 5, "test": 5, "zero_city_overlap_verified": True},
            "track_a_primary_no_composites": track_a_res,
            "track_b_leakage_diagnostic": track_b_res,
            "leakage_ablation_delta_test": leakage_delta,
        },
        "isolation_forest_experiments": {
            "nyc_pedestrian_counts": nyc_res,
            "sdu_occupancy_and_dwell": sdu_res,
        },
        "generated_plots": [
            "plots/phase11a_narisafe_confusion_matrices.png",
            "plots/phase11a_narisafe_calibration_curves.png",
            "plots/phase11a_narisafe_shap_summary.png",
            "plots/phase11a_narisafe_leakage_ablation.png",
            "plots/phase11a_isolation_forest_distributions.png",
        ],
        "memory": _get_rss_mb(),
        "total_runtime_sec": round(time.monotonic() - t_start, 2),
    }

    out_path = REPORTS_DIR / "phase11a_evaluation_report.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"=== Saved {out_path} in {report['total_runtime_sec']:.2f}s | {report['memory']} ===", flush=True)


if __name__ == "__main__":
    main()
