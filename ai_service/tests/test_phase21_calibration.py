"""Phase 21 regression tests for the offline calibration & evaluation harness."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from ai_service.experiments.calibration.build_eval_dataset import (
    OUT_DIR,
    build_200_cases,
    write_dataset_and_template,
)

CANONICAL_TYPES = {
    "perimeter_loitering",
    "zone_intrusion",
    "crowd_density",
    "abandoned_object",
    "restricted_area_presenc",
}


def test_build_200_cases_structure_and_zero_leakage() -> None:
    cases = build_200_cases()
    assert len(cases) == 200

    case_ids = [c["case_id"] for c in cases]
    assert len(case_ids) == len(set(case_ids))

    dev_groups = {c["scenario_group_id"] for c in cases if c["split"] == "dev"}
    test_groups = {c["scenario_group_id"] for c in cases if c["split"] == "held_out_test"}
    assert len(dev_groups) == 35
    assert len(test_groups) == 15
    assert not (dev_groups & test_groups)

    assert sum(1 for c in cases if c["split"] == "dev") == 140
    assert sum(1 for c in cases if c["split"] == "held_out_test") == 60

    cats = {c["category"] for c in cases}
    assert CANONICAL_TYPES.issubset(cats)

    # Zero fabricated human labels; all records marked synthetic.
    assert all(c["human_label"] is None for c in cases)
    assert all(c["label_source"] == "unlabeled_pending_independent_review" for c in cases)
    assert all(c["data_origin"] == "synthetic" for c in cases)


def test_template_and_dataset_artifacts_written_cleanly(tmp_path: Path) -> None:
    cases = build_200_cases()
    write_dataset_and_template(cases, out_dir=tmp_path)

    tpl_path = tmp_path / "reviewer_annotation_template.csv"
    assert tpl_path.exists()
    assert (tmp_path / "eval_dataset_200.jsonl").exists()
    assert (tmp_path / "controlled_real_cv_events.jsonl").exists()

    with tpl_path.open("r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 200
    assert "baseline_score" not in rows[0]
    assert "threat_score" not in rows[0]
    assert "human_review_required" not in rows[0]
    assert all(r["priority_tier_0_to_3"] == "" for r in rows)
    assert all(r["mandatory_human_review_label"] == "" for r in rows)
    assert all(r["reviewer_id"] == "" for r in rows)


def test_committed_phase21_summary_reports_na_without_labels() -> None:
    summary_path = OUT_DIR / "phase21_evaluation_summary.json"
    if not summary_path.exists():
        pytest.skip("phase21_evaluation_summary.json not generated yet")
    data = json.loads(summary_path.read_text(encoding="utf-8"))
    assert data["total_cases"] == 200
    assert data["safety_override_failures"] == []
    assert data["human_review_evaluation"]["status"] == "N/A_AWAITING_INDEPENDENT_HUMAN_LABELS"
    assert data["human_review_evaluation"]["labeled_count"] == 0
    assert data["human_review_evaluation"]["spearman_rho"] is None
    assert data["constrained_optimization"]["status"] == "SKIPPED_NO_HUMAN_LABELS"


def test_load_annotations_validation_rules(tmp_path: Path) -> None:
    pytest.importorskip("scipy")
    from ai_service.experiments.calibration.calibrate_and_evaluate import load_annotations

    valid_ids = {"c1", "c2"}
    bad_tier = tmp_path / "bad_tier.csv"
    bad_tier.write_text(
        "case_id,reviewer_id,priority_tier_0_to_3,mandatory_human_review_label\n"
        "c1,rev-01,5,true\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="priority_tier_0_to_3"):
        load_annotations(bad_tier, valid_ids)

    missing_rev = tmp_path / "missing_rev.csv"
    missing_rev.write_text(
        "case_id,reviewer_id,priority_tier_0_to_3,mandatory_human_review_label\n"
        "c1,,2,true\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="reviewer_id"):
        load_annotations(missing_rev, valid_ids)

    bad_bool = tmp_path / "bad_bool.csv"
    bad_bool.write_text(
        "case_id,reviewer_id,priority_tier_0_to_3,mandatory_human_review_label\n"
        "c1,rev-01,2,maybe\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="mandatory_human_review_label"):
        load_annotations(bad_bool, valid_ids)


def test_constrained_optimizer_in_memory_quarantined_mock() -> None:
    pytest.importorskip("scipy")
    from ai_service.experiments.calibration.calibrate_and_evaluate import (
        WEIGHT_BOUNDS,
        WEIGHT_FIELDS,
        evaluate_against_labels,
        optimize_weights_constrained,
        score_cases,
    )

    cases = build_200_cases()
    dev_cases = [c for c in cases if c["split"] == "dev"]
    test_cases = [c for c in cases if c["split"] == "held_out_test"]

    # Quarantined in-memory synthetic mock strictly to exercise optimizer math (NEVER saved or reported as accuracy).
    mock_annotations = {}
    for c in dev_cases[:24] + test_cases[:12]:
        sc = c["baseline_output"]["threat_score"]
        tier = 3 if sc >= 70 else (2 if sc >= 45 else (1 if sc >= 25 else 0))
        mock_annotations[c["case_id"]] = {
            "reviewer_id": "unit-test-mock",
            "priority_tier": tier,
            "mandatory_review": c["baseline_output"]["human_review_required"],
            "evidence_sufficient": c["baseline_output"]["analysis_completeness_score"] >= 0.7,
        }

    cand_pol, meta = optimize_weights_constrained(dev_cases, mock_annotations)
    assert meta["optimizer_success"] is True

    weights = [getattr(cand_pol, k) for k in WEIGHT_FIELDS]
    assert sum(weights) == pytest.approx(100.0, abs=1e-3)
    for k in WEIGHT_FIELDS:
        lo, hi = WEIGHT_BOUNDS[k]
        assert lo - 1e-3 <= getattr(cand_pol, k) <= hi + 1e-3

    # Held-out test scoring still enforces safety overrides.
    test_out = score_cases(test_cases, cand_pol)
    for o in test_out:
        if o["threat_score"] >= 70.0 or o["analysis_confidence"] < 0.6 or not o["observations_available"]:
            assert o["human_review_required"] is True

    metrics = evaluate_against_labels(test_out, mock_annotations)
    assert metrics["status"] == "OK"
    assert metrics["n_labeled"] == 12
