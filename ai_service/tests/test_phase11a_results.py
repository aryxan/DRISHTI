"""Automated validation tests for Phase 11A offline ML evaluation report."""

import json
from pathlib import Path

REPORT_PATH = (
    Path(__file__).resolve().parent.parent
    / "experiments"
    / "reports"
    / "phase11a_evaluation_report.json"
)
PLOTS_DIR = Path(__file__).resolve().parent.parent / "experiments" / "reports" / "plots"

COMPOSITE_LEAKAGE_COLS = {
    "lighting_score",
    "police_access_score",
    "transport_access_score",
    "urban_density_score",
    "complaint_severity",
}
GEO_COLS = {"city", "latitude", "longitude"}


def _load_report() -> dict:
    assert REPORT_PATH.exists(), f"Missing Phase 11A report: {REPORT_PATH}"
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def test_narisafe_leakage_isolation_and_grouped_splits() -> None:
    rep = _load_report()
    ns = rep["narisafe_proxy_benchmark"]
    assert ns["split_cities"]["zero_city_overlap_verified"] is True
    assert ns["split_cities"]["train"] == 24
    assert ns["split_cities"]["val"] == 5
    assert ns["split_cities"]["test"] == 5

    track_a = ns["track_a_primary_no_composites"]
    used_a = set(track_a["numeric_features"]) | set(track_a["categorical_features"])
    assert used_a.isdisjoint(COMPOSITE_LEAKAGE_COLS)
    assert used_a.isdisjoint(GEO_COLS)
    assert set(track_a["excluded_composite_leakage_cols"]) == COMPOSITE_LEAKAGE_COLS

    # Confirm all 3 models ran with valid bounded metrics + 3x3 confusion matrices + SHAP
    for mname in ("logistic_regression", "random_forest", "xgboost"):
        m = track_a["models"][mname]
        for split_key in ("val_metrics", "test_metrics"):
            met = m[split_key]
            for k in ("accuracy", "macro_precision", "macro_recall", "macro_f1", "macro_ovr_pr_auc", "macro_ovr_brier", "macro_ovr_ece"):
                assert 0.0 <= met[k] <= 1.0, f"{mname}.{split_key}.{k}={met[k]}"
            cm = met["confusion_matrix"]
            assert len(cm) == 3 and all(len(row) == 3 for row in cm)

    shap_top = track_a["shap_summary"]["top_15_mean_abs_shap"]
    assert len(shap_top) == 15
    assert all(item["mean_abs_shap"] >= 0.0 for item in shap_top)
    assert not ({item["feature"] for item in shap_top} & COMPOSITE_LEAKAGE_COLS)


def test_isolation_forest_reports_statistical_metrics_never_fake_accuracy() -> None:
    rep = _load_report()
    if_sec = rep["isolation_forest_experiments"]
    experiments = [
        if_sec["nyc_pedestrian_counts"]["all_modes"],
        if_sec["nyc_pedestrian_counts"]["pedestrian_only"],
        if_sec["sdu_occupancy_and_dwell"]["session_dwell"],
        if_sec["sdu_occupancy_and_dwell"]["hourly_activity_proxy"],
    ]
    for exp in experiments:
        assert exp["unlabeled_statistical_only"] is True
        assert exp["classification_accuracy_reported"] is None
        assert 0.0 <= exp["eval_outlier_rate_seed42"] <= 1.0
        stab = exp["seed_stability"]
        assert len(stab["seeds"]) == 3
        assert 0.0 <= stab["mean_pairwise_jaccard"] <= 1.0
        assert -1.0 <= stab["mean_pairwise_spearman"] <= 1.0

    # Privacy checks verified for SDU session dwell
    sess_feats = set(if_sec["sdu_occupancy_and_dwell"]["session_dwell"]["features"])
    assert "height" not in sess_feats
    assert "occupant_id" not in sess_feats


def test_plots_and_reproducibility_metadata_exist() -> None:
    rep = _load_report()
    assert rep["scope"] == "offline_research_only_isolated_from_operational_scoring"
    assert rep["reproducibility"]["random_seed"] == 42
    for lib in ("numpy", "pandas", "pyarrow", "scikit_learn", "xgboost", "shap", "matplotlib"):
        assert lib in rep["reproducibility"]["library_versions"]
    for rel in rep["generated_plots"]:
        p = Path(__file__).resolve().parent.parent / "experiments" / "reports" / rel
        assert p.exists() and p.stat().st_size > 1000, f"Missing/empty plot: {p}"
