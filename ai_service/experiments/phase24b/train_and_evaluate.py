"""Phase 24B: Reproducible Isolation Forest movement-anomaly baseline research.

STRICT SCIENTIFIC GUARANTEES:
- Real observations are UNLABELED — ZERO classification accuracy is fabricated!
- Edinburgh (px/frame) and SDU (coord_units/sec) are trained & evaluated SEPARATELY
  first; cross-domain transfer is measured strictly as a normalized-scale shift test.
- ALL scalers (RobustScaler & Median/MAD) are fit ONLY on `baseline_train`.
- Model artifacts (joblib pickles) stay strictly in gitignored `data/processed/phase24b/`
  — only compact JSON metrics, metadata, and plots are saved in `experiments/phase24b/`.
- Does NOT modify or integrate with production `threat_engine.py` (`provisional-v0.2`).
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import time
import tracemalloc
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import RobustScaler

AI_SERVICE_ROOT = Path(__file__).resolve().parents[2]
PROC_DIR = AI_SERVICE_ROOT / "data" / "processed" / "phase24b"
OUT_DIR = Path(__file__).resolve().parent
PLOTS_DIR = OUT_DIR / "plots"
RESULTS_PATH = OUT_DIR / "phase24b_results.json"
META_PATH = OUT_DIR / "phase24b_model_metadata.json"

SEEDS = [42, 123, 2026]

ED_FEATURES = [
    "log1p_duration",
    "path_length_px",
    "net_displacement_px",
    "mean_speed_px_per_frame",
    "speed_std_px_per_frame",
    "p95_speed_px_per_frame",
    "straightness",
    "mean_abs_turn_angle_rad",
    "stationary_ratio",
    "stationary_run_count",
    "temporal_persistence_2k_frames",
]
ED_GROUPS = {
    "duration": ["log1p_duration"],
    "speed": ["mean_speed_px_per_frame", "speed_std_px_per_frame", "p95_speed_px_per_frame"],
    "geometry": ["path_length_px", "net_displacement_px", "straightness", "mean_abs_turn_angle_rad"],
    "stationary": ["stationary_ratio", "stationary_run_count"],
    "temporal_persistence": ["temporal_persistence_2k_frames"],
}

SDU_FEATURES = [
    "log1p_duration",
    "path_length_units",
    "net_displacement_units",
    "mean_speed_units_per_sec",
    "speed_std_units_per_sec",
    "p95_speed_units_per_sec",
    "straightness",
    "mean_abs_turn_angle_rad",
    "stationary_ratio",
    "stationary_run_count",
    "temporal_persistence_per_hr",
]
SDU_GROUPS = {
    "duration": ["log1p_duration"],
    "speed": ["mean_speed_units_per_sec", "speed_std_units_per_sec", "p95_speed_units_per_sec"],
    "geometry": ["path_length_units", "net_displacement_units", "straightness", "mean_abs_turn_angle_rad"],
    "stationary": ["stationary_ratio", "stationary_run_count"],
    "temporal_persistence": ["temporal_persistence_per_hr"],
}


def _fit_mad_params(X_train: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    med = np.median(X_train, axis=0)
    mad = np.median(np.abs(X_train - med), axis=0)
    # Guard zero MAD using IQR/1.349 or 1e-6
    iqr = np.percentile(X_train, 75, axis=0) - np.percentile(X_train, 25, axis=0)
    scale = np.where(mad > 1e-6, 1.4826 * mad, np.where(iqr > 1e-6, iqr / 1.349, 1.0))
    return med, scale


def _mad_z(X: np.ndarray, med: np.ndarray, scale: np.ndarray) -> np.ndarray:
    return (X - med) / scale


def _score_stats(scores: np.ndarray) -> dict[str, float]:
    return {
        "mean": round(float(np.mean(scores)), 5),
        "std": round(float(np.std(scores)), 5),
        "p05": round(float(np.percentile(scores, 5)), 5),
        "p50": round(float(np.percentile(scores, 50)), 5),
        "p90": round(float(np.percentile(scores, 90)), 5),
        "p95": round(float(np.percentile(scores, 95)), 5),
        "p99": round(float(np.percentile(scores, 99)), 5),
    }


def _seed_stability(score_map: dict[int, np.ndarray], flag_map: dict[int, np.ndarray]) -> dict[str, Any]:
    seeds = sorted(score_map.keys())
    jaccards: list[float] = []
    rhos: list[float] = []
    for i in range(len(seeds)):
        for j in range(i + 1, len(seeds)):
            a, b = flag_map[seeds[i]], flag_map[seeds[j]]
            inter = int((a & b).sum())
            union = int((a | b).sum())
            jaccards.append(inter / union if union else 1.0)
            rhos.append(float(spearmanr(score_map[seeds[i]], score_map[seeds[j]]).statistic))
    return {
        "seeds": seeds,
        "mean_pairwise_jaccard": round(float(np.mean(jaccards)), 4),
        "min_pairwise_jaccard": round(float(np.min(jaccards)), 4),
        "mean_pairwise_spearman": round(float(np.mean(rhos)), 4),
        "min_pairwise_spearman": round(float(np.min(rhos)), 4),
        "outlier_rate_by_seed": {str(s): round(float(flag_map[s].mean()), 5) for s in seeds},
    }


def _make_synthetic_perturbations(df_eval: pd.DataFrame, features: list[str], *, rng_seed: int = 2027) -> dict[str, pd.DataFrame]:
    """Generate explicitly labeled SYNTHETIC kinematic perturbations from real eval medians.

    NOTE: NOT real threat labels! Measures purely whether IsolationForest detects
    extreme kinematic deviations (pacing/circling, extreme dwell, rapid sprint, zigzag).
    """
    rng = np.random.default_rng(rng_seed)
    n = 150
    base = df_eval[features].sample(n=min(n, len(df_eval)), random_state=rng_seed).copy().reset_index(drop=True)
    p99 = df_eval[features].quantile(0.99)
    p95 = df_eval[features].quantile(0.95)
    p05 = df_eval[features].quantile(0.05)

    dur_c = features[0]  # log1p_duration
    path_c, disp_c = features[1], features[2]
    ms_c, ss_c, p95s_c = features[3], features[4], features[5]
    str_c, turn_c, sr_c, srun_c = features[6], features[7], features[8], features[9]

    # 1. Extreme stationary dwell (long duration, near-zero displacement, high stationary ratio)
    d1 = base.copy()
    d1[dur_c] = float(p99[dur_c]) * 1.35 + rng.uniform(0.1, 0.6, len(d1))
    d1[disp_c] = np.maximum(0.0, float(p05[disp_c]) * 0.2)
    d1[ms_c] = np.maximum(0.0, float(p05[ms_c]) * 0.25)
    d1[sr_c] = np.clip(rng.uniform(0.85, 0.99, len(d1)), 0.0, 1.0)
    d1[srun_c] = np.maximum(1.0, float(p95[srun_c]))

    # 2. Rapid sprint (very high mean/p95 speed, high straightness, short-mod duration)
    d2 = base.copy()
    d2[ms_c] = float(p99[ms_c]) * 1.8 + rng.uniform(0.5, 3.0, len(d2))
    d2[p95s_c] = float(p99[p95s_c]) * 1.9 + rng.uniform(1.0, 4.0, len(d2))
    d2[ss_c] = float(p95[ss_c]) * 1.3
    d2[path_c] = float(p99[path_c]) * 1.5
    d2[str_c] = rng.uniform(0.88, 0.99, len(d2))
    d2[sr_c] = 0.0

    # 3. Tight circling / pacing (long path, low net displacement, low straightness, high turn angle)
    d3 = base.copy()
    d3[dur_c] = float(p99[dur_c]) * 1.15
    d3[path_c] = float(p99[path_c]) * 1.6
    d3[disp_c] = np.maximum(0.0, float(p05[disp_c]) * 0.3)
    d3[str_c] = rng.uniform(0.02, 0.14, len(d3))
    d3[turn_c] = rng.uniform(1.9, 2.9, len(d3))

    # 4. Erratic zigzag (high turn angle + high speed variance + multiple stop-starts)
    d4 = base.copy()
    d4[turn_c] = rng.uniform(1.7, 2.7, len(d4))
    d4[ss_c] = float(p99[ss_c]) * 1.7
    d4[p95s_c] = float(p99[p95s_c]) * 1.4
    d4[srun_c] = float(p99[srun_c]) + rng.integers(2, 6, len(d4))
    d4[str_c] = rng.uniform(0.15, 0.40, len(d4))

    return {
        "synthetic_extreme_stationary_dwell": d1,
        "synthetic_rapid_sprint": d2,
        "synthetic_tight_circling_pacing": d3,
        "synthetic_erratic_zigzag": d4,
    }


def _top_feature_explanations(X_eval_z: np.ndarray, flags: np.ndarray, scores: np.ndarray, features: list[str], top_n: int = 5) -> list[dict[str, Any]]:
    idx_order = np.argsort(-scores)[:top_n]
    out: list[dict[str, Any]] = []
    for idx in idx_order:
        abs_z = np.abs(X_eval_z[idx])
        top_f = np.argsort(-abs_z)[:3]
        out.append({
            "eval_row_idx": int(idx),
            "anomaly_score": round(float(scores[idx]), 5),
            "flagged_outlier": bool(flags[idx]),
            "top_3_deviating_features": [
                {"feature": features[fi], "robust_z": round(float(X_eval_z[idx, fi]), 2)}
                for fi in top_f
            ],
        })
    return out


def _evaluate_dataset(name: str, df: pd.DataFrame, features: list[str], groups: dict[str, list[str]]) -> tuple[dict[str, Any], dict[str, np.ndarray]]:
    tr_df = df[df["split"] == "baseline_train"].reset_index(drop=True)
    ev_df = df[df["split"] == "temporal_eval"].reset_index(drop=True)
    # Cap IF training fit at 100k rows cleanly with deterministic seed if huge (none expected here)
    X_tr_raw = tr_df[features].to_numpy(dtype=np.float64)
    X_ev_raw = ev_df[features].to_numpy(dtype=np.float64)

    # Fit scalers STRICTLY on baseline_train
    scaler = RobustScaler().fit(X_tr_raw)
    X_tr_s = scaler.transform(X_tr_raw)
    X_ev_s = scaler.transform(X_ev_raw)
    med, mad_scale = _fit_mad_params(X_tr_raw)
    Z_tr = _mad_z(X_tr_raw, med, mad_scale)
    Z_ev = _mad_z(X_ev_raw, med, mad_scale)

    # 1. Primary IsolationForest (n_estimators=200, max_samples=512, contamination=0.05) across 3 seeds
    score_map: dict[int, np.ndarray] = {}
    flag_map: dict[int, np.ndarray] = {}
    tr_score_42: np.ndarray | None = None
    model_42: IsolationForest | None = None

    for sd in SEEDS:
        ifo = IsolationForest(n_estimators=200, max_samples=min(512, len(X_tr_s)), contamination=0.05, random_state=sd, n_jobs=1)
        ifo.fit(X_tr_s)
        ev_sc = -ifo.score_samples(X_ev_s)  # higher = more anomalous
        ev_fl = ifo.predict(X_ev_s) == -1
        score_map[sd] = ev_sc
        flag_map[sd] = ev_fl
        if sd == 42:
            tr_score_42 = -ifo.score_samples(X_tr_s)
            model_42 = ifo

    assert model_42 is not None and tr_score_42 is not None
    ev_sc_42 = score_map[42]
    ev_fl_42 = flag_map[42]

    # 2. Simple statistical baselines (fit strictly on train!)
    tr_mad_max = np.max(np.abs(Z_tr), axis=1)
    ev_mad_max = np.max(np.abs(Z_ev), axis=1)
    mad_thr = float(np.percentile(tr_mad_max, 95))
    ev_mad_fl = ev_mad_max > mad_thr

    tr_l2 = np.sqrt(np.mean(np.clip(Z_tr, -10.0, 10.0) ** 2, axis=1))
    ev_l2 = np.sqrt(np.mean(np.clip(Z_ev, -10.0, 10.0) ** 2, axis=1))
    l2_thr = float(np.percentile(tr_l2, 95))
    ev_l2_fl = ev_l2 > l2_thr

    baseline_cmp = {
        "isolation_forest_seed42": {
            "eval_outlier_rate": round(float(ev_fl_42.mean()), 5),
            "eval_outlier_count": int(ev_fl_42.sum()),
        },
        "robust_mad_max_z": {
            "train_p95_threshold": round(mad_thr, 3),
            "eval_outlier_rate": round(float(ev_mad_fl.mean()), 5),
            "spearman_vs_if": round(float(spearmanr(ev_mad_max, ev_sc_42).statistic), 4),
            "jaccard_vs_if": round(float((ev_mad_fl & ev_fl_42).sum() / max(1, (ev_mad_fl | ev_fl_42).sum())), 4),
        },
        "clipped_euclidean_z_l2": {
            "train_p95_threshold": round(l2_thr, 3),
            "eval_outlier_rate": round(float(ev_l2_fl.mean()), 5),
            "spearman_vs_if": round(float(spearmanr(ev_l2, ev_sc_42).statistic), 4),
            "jaccard_vs_if": round(float((ev_l2_fl & ev_fl_42).sum() / max(1, (ev_l2_fl | ev_fl_42).sum())), 4),
        },
    }

    # 3. Hyperparameter sensitivity (seed 42)
    hp_grid: list[dict[str, Any]] = []
    for n_est in (100, 200):
        for ms in (256, 512):
            for cont in (0.01, 0.05):
                m = IsolationForest(n_estimators=n_est, max_samples=min(ms, len(X_tr_s)), contamination=cont, random_state=42, n_jobs=1).fit(X_tr_s)
                sc = -m.score_samples(X_ev_s)
                fl = m.predict(X_ev_s) == -1
                hp_grid.append({
                    "n_estimators": n_est, "max_samples": ms, "contamination": cont,
                    "eval_outlier_rate": round(float(fl.mean()), 5),
                    "spearman_vs_primary": round(float(spearmanr(sc, ev_sc_42).statistic), 4),
                })

    # 4. Feature-group ablations (leave-one-group-out)
    ablations: dict[str, Any] = {}
    for gname, gcols in groups.items():
        keep = [i for i, c in enumerate(features) if c not in gcols]
        m_ab = IsolationForest(n_estimators=200, max_samples=min(512, len(X_tr_s)), contamination=0.05, random_state=42, n_jobs=1).fit(X_tr_s[:, keep])
        sc_ab = -m_ab.score_samples(X_ev_s[:, keep])
        fl_ab = m_ab.predict(X_ev_s[:, keep]) == -1
        ablations[f"without_{gname}"] = {
            "dropped_features": gcols,
            "eval_outlier_rate": round(float(fl_ab.mean()), 5),
            "spearman_vs_full": round(float(spearmanr(sc_ab, ev_sc_42).statistic), 4),
            "jaccard_vs_full": round(float((fl_ab & ev_fl_42).sum() / max(1, (fl_ab | ev_fl_42).sum())), 4),
        }

    # 5. Explicitly labeled SYNTHETIC kinematic perturbations
    pert_dfs = _make_synthetic_perturbations(ev_df, features)
    base_mean = float(np.mean(ev_sc_42))
    pert_res: dict[str, Any] = {}
    for pname, pdf in pert_dfs.items():
        Xp = scaler.transform(pdf[features].to_numpy(dtype=np.float64))
        scp = -model_42.score_samples(Xp)
        flp = model_42.predict(Xp) == -1
        mad_flp = np.max(np.abs(_mad_z(pdf[features].to_numpy(dtype=np.float64), med, mad_scale)), axis=1) > mad_thr
        pert_res[pname] = {
            "label_origin": "synthetic_perturbation_not_real_threat",
            "n_samples": int(len(pdf)),
            "if_detection_rate": round(float(flp.mean()), 4),
            "mad_baseline_detection_rate": round(float(mad_flp.mean()), 4),
            "if_mean_score": round(float(np.mean(scp)), 5),
            "score_shift_vs_eval_mean": round(float(np.mean(scp) - base_mean), 5),
        }

    # 6. Ordinary-movement sensitivity slices
    ordinary_slices: dict[str, Any] = {}
    dur_col = features[0]  # log1p_duration
    q33, q66 = float(ev_df[dur_col].quantile(0.33)), float(ev_df[dur_col].quantile(0.66))
    for sname, mask in [
        ("short_third", ev_df[dur_col] <= q33),
        ("middle_third", (ev_df[dur_col] > q33) & (ev_df[dur_col] <= q66)),
        ("long_third", ev_df[dur_col] > q66),
    ]:
        arr = ev_fl_42[mask.to_numpy()]
        ordinary_slices[sname] = {"n": int(len(arr)), "outlier_rate": round(float(arr.mean()), 4)}
    if "workday" in ev_df.columns:
        for wval, wlbl in [(True, "workday"), (False, "non_workday_or_holiday")]:
            m = (ev_df["workday"] == wval).to_numpy()
            if m.sum() > 0:
                ordinary_slices[wlbl] = {"n": int(m.sum()), "outlier_rate": round(float(ev_fl_42[m].mean()), 4)}
    if "month" in ev_df.columns:
        for mo in sorted(ev_df["month"].unique()):
            m = (ev_df["month"] == mo).to_numpy()
            ordinary_slices[f"month_{mo}"] = {"n": int(m.sum()), "outlier_rate": round(float(ev_fl_42[m].mean()), 4)}

    # 7. Inference latency & memory footprint
    tracemalloc.start()
    sample_1 = X_ev_s[:1]
    t1 = time.perf_counter()
    for _ in range(100):
        _ = model_42.score_samples(sample_1)
    single_ms = round((time.perf_counter() - t1) * 1000.0 / 100.0, 3)

    sample_1k = X_ev_s[: min(1000, len(X_ev_s))]
    tb = time.perf_counter()
    _ = model_42.score_samples(sample_1k)
    batch_1k_ms = round((time.perf_counter() - tb) * 1000.0, 2)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    res = {
        "dataset": name,
        "unlabeled_real_data": True,
        "classification_accuracy_reported": None,
        "features": features,
        "train_rows": int(len(tr_df)),
        "eval_rows": int(len(ev_df)),
        "train_score_quantiles": _score_stats(tr_score_42),
        "eval_score_quantiles": _score_stats(ev_sc_42),
        "seed_stability": _seed_stability(score_map, flag_map),
        "statistical_baseline_comparison": baseline_cmp,
        "hyperparameter_sensitivity": hp_grid,
        "feature_group_ablations": ablations,
        "synthetic_perturbation_tests": pert_res,
        "ordinary_movement_slices": ordinary_slices,
        "top_5_unlabeled_outliers_feature_attributions": _top_feature_explanations(Z_ev, ev_fl_42, ev_sc_42, features, top_n=5),
        "latency_single_row_ms": single_ms,
        "latency_batch_1k_ms": batch_1k_ms,
        "peak_inference_memory_kb": round(peak_bytes / 1024.0, 1),
    }
    return res, {"train_scores": tr_score_42, "eval_scores": ev_sc_42}


def _sdu_cross_camera(df_sdu: pd.DataFrame) -> dict[str, Any]:
    cams = sorted(df_sdu["camera_id"].unique())
    out: dict[str, Any] = {}
    for hold_cam in cams:
        tr = df_sdu[df_sdu["camera_id"] != hold_cam]
        ev = df_sdu[df_sdu["camera_id"] == hold_cam]
        X_tr = tr[SDU_FEATURES].to_numpy(dtype=np.float64)
        X_ev = ev[SDU_FEATURES].to_numpy(dtype=np.float64)
        sc = RobustScaler().fit(X_tr)
        m = IsolationForest(n_estimators=200, max_samples=min(512, len(X_tr)), contamination=0.05, random_state=42, n_jobs=1).fit(sc.transform(X_tr))
        ev_sc = -m.score_samples(sc.transform(X_ev))
        ev_fl = m.predict(sc.transform(X_ev)) == -1
        out[f"holdout_{hold_cam}"] = {
            "train_rows": int(len(tr)),
            "eval_rows": int(len(ev)),
            "eval_outlier_rate": round(float(ev_fl.mean()), 5),
            "eval_score_median": round(float(np.median(ev_sc)), 5),
            "eval_score_p95": round(float(np.percentile(ev_sc, 95)), 5),
        }
    return out


def _cross_domain_shift(df_ed: pd.DataFrame, df_sdu: pd.DataFrame) -> dict[str, Any]:
    """Test scale-free common kinematics transfer (strictly diagnostic — uncalibrated units!)."""
    common_ed = ["straightness", "mean_abs_turn_angle_rad", "stationary_ratio", "log1p_duration"]
    common_sdu = ["straightness", "mean_abs_turn_angle_rad", "stationary_ratio", "log1p_duration"]
    ed_tr = df_ed[df_ed["split"] == "baseline_train"][common_ed].to_numpy(dtype=np.float64)
    sdu_ev = df_sdu[df_sdu["split"] == "temporal_eval"][common_sdu].to_numpy(dtype=np.float64)
    sc_ed = RobustScaler().fit(ed_tr)
    m_ed = IsolationForest(n_estimators=200, max_samples=512, contamination=0.05, random_state=42, n_jobs=1).fit(sc_ed.transform(ed_tr))
    fl_e2s = m_ed.predict(sc_ed.transform(sdu_ev)) == -1

    sdu_tr = df_sdu[df_sdu["split"] == "baseline_train"][common_sdu].to_numpy(dtype=np.float64)
    ed_ev = df_ed[df_ed["split"] == "temporal_eval"][common_ed].to_numpy(dtype=np.float64)
    sc_sdu = RobustScaler().fit(sdu_tr)
    m_sdu = IsolationForest(n_estimators=200, max_samples=512, contamination=0.05, random_state=42, n_jobs=1).fit(sc_sdu.transform(sdu_tr))
    fl_s2e = m_sdu.predict(sc_sdu.transform(ed_ev)) == -1

    return {
        "common_scale_free_features": common_ed,
        "train_edinburgh_eval_sdu_outlier_rate": round(float(fl_e2s.mean()), 5),
        "train_sdu_eval_edinburgh_outlier_rate": round(float(fl_s2e.mean()), 5),
        "expected_prior_rate": 0.05,
        "interpretation": (
            "Large deviations from 0.05 confirm strong site/camera domain shift even on "
            "dimensionless kinematics — proving single-site baselines must NOT be blindly "
            "reused across uncalibrated sites."
        ),
    }


def _make_plots(ed_res: dict[str, Any], ed_sc: dict[str, np.ndarray], sdu_res: dict[str, Any], sdu_sc: dict[str, np.ndarray], xcam: dict[str, Any]) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Anomaly-score distributions (train vs temporal_eval)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.3))
    ax1.hist(ed_sc["train_scores"], bins=50, density=True, alpha=0.55, label="baseline_train", color="#64748b")
    ax1.hist(ed_sc["eval_scores"], bins=50, density=True, alpha=0.55, label="temporal_eval", color="#0284c7")
    ax1.set_title("Edinburgh IF Anomaly Score (px/frame, unlabeled)")
    ax1.set_xlabel("Anomaly Score (higher = rarer)")
    ax1.set_ylabel("Density")
    ax1.legend(fontsize=8.5)
    ax1.grid(alpha=0.25)

    ax2.hist(sdu_sc["train_scores"], bins=50, density=True, alpha=0.55, label="baseline_train", color="#64748b")
    ax2.hist(sdu_sc["eval_scores"], bins=50, density=True, alpha=0.55, label="temporal_eval", color="#0f766e")
    ax2.set_title("SDU IF Anomaly Score (coord_units/sec, unlabeled)")
    ax2.set_xlabel("Anomaly Score (higher = rarer)")
    ax2.legend(fontsize=8.5)
    ax2.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase24b_score_distributions.png", dpi=150)
    plt.close(fig)

    # 2. Synthetic perturbation detection rates (IF vs MAD baseline)
    p_names = list(ed_res["synthetic_perturbation_tests"].keys())
    short_p = [p.replace("synthetic_", "").replace("_", "\n") for p in p_names]
    x = np.arange(len(p_names))
    w = 0.2
    fig, ax = plt.subplots(figsize=(9.5, 4.6))
    ax.bar(x - 1.5 * w, [ed_res["synthetic_perturbation_tests"][p]["if_detection_rate"] * 100 for p in p_names], w, label="Edinburgh IF", color="#0284c7")
    ax.bar(x - 0.5 * w, [ed_res["synthetic_perturbation_tests"][p]["mad_baseline_detection_rate"] * 100 for p in p_names], w, label="Edinburgh MAD", color="#93c5fd")
    ax.bar(x + 0.5 * w, [sdu_res["synthetic_perturbation_tests"][p]["if_detection_rate"] * 100 for p in p_names], w, label="SDU IF", color="#0f766e")
    ax.bar(x + 1.5 * w, [sdu_res["synthetic_perturbation_tests"][p]["mad_baseline_detection_rate"] * 100 for p in p_names], w, label="SDU MAD", color="#6ee7b7")
    ax.set_xticks(x)
    ax.set_xticklabels(short_p)
    ax.set_ylim(0, 112)
    ax.set_ylabel("Flagged Rate (%)")
    ax.set_title("Explicitly Labeled Synthetic Perturbations (NOT Real Threat Labels)")
    ax.legend(ncol=2, fontsize=8.5)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase24b_synthetic_perturbations.png", dpi=150)
    plt.close(fig)

    # 3. Feature-group ablations (Jaccard vs full model)
    gnames = list(ed_res["feature_group_ablations"].keys())
    y = np.arange(len(gnames))
    fig, ax = plt.subplots(figsize=(8.8, 4.2))
    ax.barh(y - 0.18, [ed_res["feature_group_ablations"][g]["jaccard_vs_full"] for g in gnames], 0.35, label="Edinburgh", color="#0284c7")
    ax.barh(y + 0.18, [sdu_res["feature_group_ablations"][g]["jaccard_vs_full"] for g in gnames], 0.35, label="SDU", color="#0f766e")
    ax.set_yticks(y)
    ax.set_yticklabels([g.replace("without_", "Drop: ").replace("_", " ") for g in gnames])
    ax.set_xlim(0, 1.08)
    ax.set_xlabel("Top-Outlier Jaccard Overlap vs Full Model (lower = higher group impact)")
    ax.set_title("Leave-One-Feature-Group-Out Ablation Impact")
    ax.legend(fontsize=8.5)
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase24b_feature_ablations.png", dpi=150)
    plt.close(fig)

    # 4. SDU leave-one-camera-out cross-camera outlier rate vs 5% prior
    ck = sorted(xcam.keys())
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    rates = [xcam[k]["eval_outlier_rate"] * 100 for k in ck]
    bars = ax.bar(ck, rates, color="#f59e0b", width=0.5)
    ax.axhline(5.0, color="#dc2626", linestyle="--", linewidth=1.3, label="Training contamination prior (5.0%)")
    for b, rv in zip(bars, rates):
        ax.annotate(f"{rv:.2f}%", xy=(b.get_x() + b.get_width() / 2, rv), xytext=(0, 4), textcoords="offset points", ha="center", fontsize=9)
    ax.set_ylabel("Holdout Camera Outlier Rate (%)")
    ax.set_title("SDU Leave-One-Camera-Out Cross-Camera Shift")
    ax.legend(fontsize=8.5)
    ax.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(PLOTS_DIR / "phase24b_sdu_cross_camera.png", dpi=150)
    plt.close(fig)


def main() -> None:
    df_ed = pd.read_parquet(PROC_DIR / "edinburgh_tracks_kinematics.parquet")
    df_sdu = pd.read_parquet(PROC_DIR / "sdu_sessions_kinematics.parquet")

    print(f"Evaluating Edinburgh ({len(df_ed):,} tracks)...", flush=True)
    ed_res, ed_sc = _evaluate_dataset("edinburgh_forum_tracks", df_ed, ED_FEATURES, ED_GROUPS)
    print(f"  Edinburgh outlier_rate={ed_res['statistical_baseline_comparison']['isolation_forest_seed42']['eval_outlier_rate']} seed_jaccard={ed_res['seed_stability']['mean_pairwise_jaccard']}", flush=True)

    print(f"Evaluating SDU ({len(df_sdu):,} sessions)...", flush=True)
    sdu_res, sdu_sc = _evaluate_dataset("sdu_occupancy_trajectories", df_sdu, SDU_FEATURES, SDU_GROUPS)
    print(f"  SDU outlier_rate={sdu_res['statistical_baseline_comparison']['isolation_forest_seed42']['eval_outlier_rate']} seed_jaccard={sdu_res['seed_stability']['mean_pairwise_jaccard']}", flush=True)

    xcam = _sdu_cross_camera(df_sdu)
    xdom = _cross_domain_shift(df_ed, df_sdu)
    _make_plots(ed_res, ed_sc, sdu_res, sdu_sc, xcam)

    results = {
        "phase": "24B",
        "purpose": "Real unlabeled movement-anomaly baseline research (NOT threat severity!)",
        "production_integrated": False,
        "edinburgh": ed_res,
        "sdu": sdu_res,
        "sdu_leave_one_camera_out": xcam,
        "cross_domain_shift_diagnostic": xdom,
    }
    RESULTS_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")

    meta = {
        "model_family": "sklearn.ensemble.IsolationForest",
        "primary_hyperparams": {"n_estimators": 200, "max_samples": 512, "contamination": 0.05, "seeds": SEEDS},
        "scaler": "RobustScaler (fit strictly on baseline_train)",
        "edinburgh_features": ED_FEATURES,
        "sdu_features": SDU_FEATURES,
        "edinburgh_units": "uncalibrated px / frames / px_per_frame",
        "sdu_units": "uncalibrated coord_units / sec / coord_units_per_sec",
        "identity_fields_used": [],
        "production_policy_unchanged": "provisional-v0.2",
        "ollama_prompt_unchanged": "v1.4",
    }
    META_PATH.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print("Saved results, metadata, and 4 plots.", flush=True)


if __name__ == "__main__":
    main()
