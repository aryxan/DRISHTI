"""Phase 24C unit tests: pilot dataset & blinding integrity, split leakage checks,
inter-rater agreement math, gated training pipeline refusal, and policy immutability.

NOTE: Any small in-memory dicts used inside `test_evaluate_agreement_math` are
ephemeral unit-test fixtures verifying kappa math only — never saved as human labels.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import pytest

from ai_service.experiments.phase24c.build_pilot_40 import (
    _write_csv,
    build_core_40,
    build_experimental_future_12,
    CORE_JSONL,
    EXP_JSONL,
    FORBIDDEN_BLINDING_KEYS,
    SPLIT_MANIFEST,
)
from ai_service.experiments.phase24c.evaluate_agreement import compute_agreement
from ai_service.experiments.phase24c.future_training_pipeline import (
    InsufficientHumanLabelsError,
    fit_constrained_weights,
    load_verified_human_annotations,
)
from ai_service.experiments.phase24c import validate_splits
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY


@pytest.fixture
def blank_forms(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """Use synthetic blank forms even when a reviewer has local CSVs."""
    core = tmp_path / validate_splits.CORE_CSV.name
    future = tmp_path / validate_splits.EXP_CSV.name
    _write_csv(core, build_core_40()[1])
    _write_csv(future, build_experimental_future_12()[1])
    monkeypatch.setattr(validate_splits, "CORE_CSV", core)
    monkeypatch.setattr(validate_splits, "EXP_CSV", future)
    return core, future


def test_pilot_40_and_experimental_12_validation(blank_forms) -> None:
    report = validate_splits.validate_all()
    assert report["all_checks_passed"] is True
    assert report["cross_file_id_overlap"] == 0
    assert report["core_40_splits"]["total"] == 40
    assert report["core_40_splits"]["group_leakage"] == 0
    assert report["core_40_splits"]["incident_id_leakage"] == 0
    assert report["experimental_12_splits"]["total"] == 12
    assert report["experimental_12_splits"]["group_leakage"] == 0
    assert report["experimental_12_splits"]["incident_id_leakage"] == 0
    assert report["core_csv_blinding"]["forbidden_columns_found"] == 0
    assert report["core_csv_blinding"]["all_reviewer_columns_blank"] is True
    assert report["experimental_csv_blinding"]["forbidden_columns_found"] == 0
    assert report["experimental_csv_blinding"]["all_reviewer_columns_blank"] is True


def test_reviewer_csv_headers_exclude_blinding_and_split_keys(blank_forms) -> None:
    for path in blank_forms:
        with path.open(encoding="utf-8") as fh:
            headers = set(next(csv.reader(fh)))
        assert headers.isdisjoint(FORBIDDEN_BLINDING_KEYS)
        assert "split" not in headers
        assert "scenario_group_id" not in headers

    manifest = json.loads(SPLIT_MANIFEST.read_text(encoding="utf-8"))
    assert manifest["human_labels_populated"] == 0
    assert manifest["core_total"] == 40
    assert manifest["experimental_future_total"] == 12
    assert len(CORE_JSONL.read_text(encoding="utf-8").splitlines()) == 40
    assert len(EXP_JSONL.read_text(encoding="utf-8").splitlines()) == 12


def test_evaluate_agreement_math_in_memory() -> None:
    rev1 = [
        {"case_id": "t1", "operational_priority_0_to_3_or_insufficient": "0", "immediate_assessment_warranted": "false", "mandatory_review_opinion": "false", "brief_reasoning": "r1"},
        {"case_id": "t2", "operational_priority_0_to_3_or_insufficient": "2", "immediate_assessment_warranted": "true", "mandatory_review_opinion": "true", "brief_reasoning": "r1"},
        {"case_id": "t3", "operational_priority_0_to_3_or_insufficient": "3", "immediate_assessment_warranted": "true", "mandatory_review_opinion": "true", "brief_reasoning": "r1"},
        {"case_id": "t4", "operational_priority_0_to_3_or_insufficient": "insufficient_information", "immediate_assessment_warranted": "insufficient_information", "mandatory_review_opinion": "true", "brief_reasoning": "r1"},
    ]
    rev2 = [
        {"case_id": "t1", "operational_priority_0_to_3_or_insufficient": "0", "immediate_assessment_warranted": "false", "mandatory_review_opinion": "false", "brief_reasoning": "r2"},
        {"case_id": "t2", "operational_priority_0_to_3_or_insufficient": "1", "immediate_assessment_warranted": "false", "mandatory_review_opinion": "true", "brief_reasoning": "r2"},
        {"case_id": "t3", "operational_priority_0_to_3_or_insufficient": "3", "immediate_assessment_warranted": "true", "mandatory_review_opinion": "true", "brief_reasoning": "r2"},
        {"case_id": "t4", "operational_priority_0_to_3_or_insufficient": "insufficient_information", "immediate_assessment_warranted": "insufficient_information", "mandatory_review_opinion": "true", "brief_reasoning": "r2"},
    ]
    res = compute_agreement(rev1, rev2)
    assert res["shared_cases"] == 4
    assert res["exact_priority_agreement_pct"] == 75.0
    assert res["insufficient_info_agreement_kappa"] == 1.0
    assert res["ordinal_paired_count"] == 3
    assert res["ordinal_quadratic_weighted_kappa"] > 0.7
    assert res["disagreement_count"] == 1
    assert res["disagreements_pre_adjudication"][0]["case_id"] == "t2"


def test_training_gate_refuses_blank_and_non_human_labels(tmp_path: Path, blank_forms) -> None:
    with pytest.raises(InsufficientHumanLabelsError):
        load_verified_human_annotations(blank_forms[0], min_labeled=1)

    bad_csv = tmp_path / "bad_llm_labels.csv"
    with bad_csv.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["case_id", "reviewer_id", "operational_priority_0_to_3_or_insufficient"])
        w.writeheader()
        w.writerow({"case_id": "p40-01", "reviewer_id": "qwen3-auto", "operational_priority_0_to_3_or_insufficient": "1"})
    with pytest.raises(InsufficientHumanLabelsError, match="non-human reviewer_id"):
        load_verified_human_annotations(bad_csv, min_labeled=1)

    # Confirm constrained weight solver preserves sum=100 and [2, 45] bounds
    rng = np.random.default_rng(42)
    X = rng.uniform(0, 1, size=(20, 6))
    y = rng.uniform(10, 90, size=20)
    w = fit_constrained_weights(X, y)
    assert abs(float(w.sum()) - 100.0) < 1e-6
    assert bool(np.all(w >= 2.0 - 1e-6)) and bool(np.all(w <= 45.0 + 1e-6))


def test_production_policy_unchanged() -> None:
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"
    assert DEFAULT_PROVISIONAL_POLICY.weight_event_type == 30.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_duration == 25.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_zone_risk == 20.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_multi_camera == 15.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_lighting_context == 5.0
    assert DEFAULT_PROVISIONAL_POLICY.weight_crowd_density == 5.0
