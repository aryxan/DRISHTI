"""Dataset split & strict blinding validator for Phase 24C annotation artifacts."""

from __future__ import annotations

from collections import Counter
import csv
import json
from pathlib import Path
from typing import Any

from ai_service.experiments.phase24c.build_pilot_40 import (
    CORE_CSV,
    CORE_JSONL,
    EXP_CSV,
    EXP_JSONL,
    FORBIDDEN_BLINDING_KEYS,
    OUT_DIR,
)

BLANK_REVIEWER_COLS = [
    "reviewer_id",
    "review_timestamp_utc",
    "operational_priority_0_to_3_or_insufficient",
    "immediate_assessment_warranted",
    "mandatory_review_opinion",
    "contributing_factors",
    "assessment_uncertainty_1_to_5",
    "brief_reasoning",
]


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def validate_all() -> dict[str, Any]:
    core_j = _load_jsonl(CORE_JSONL)
    exp_j = _load_jsonl(EXP_JSONL)

    # 1. Zero ID overlap & zero group overlap between dev and held_out_test
    core_ids = {r["case_id"] for r in core_j}
    exp_ids = {r["case_id"] for r in exp_j}
    assert len(core_ids) == 40
    assert len(exp_ids) == 12
    assert core_ids.isdisjoint(exp_ids), "Core/experimental case_id collision!"

    def _check_splits(recs: list[dict[str, Any]], label: str) -> dict[str, Any]:
        dev_g = {r["scenario_group_id"] for r in recs if r["split"] == "dev"}
        test_g = {r["scenario_group_id"] for r in recs if r["split"] == "held_out_test"}
        dev_inc = {r["structured_payload"]["incident_id"] for r in recs if r["split"] == "dev"}
        test_inc = {r["structured_payload"]["incident_id"] for r in recs if r["split"] == "held_out_test"}
        assert dev_g.isdisjoint(test_g), f"{label}: scenario_group_id leakage!"
        assert dev_inc.isdisjoint(test_inc), f"{label}: incident_id leakage!"
        assert all(r["human_label"] is None for r in recs), f"{label}: pre-populated human_label!"
        return {
            "total": len(recs),
            "dev_count": sum(1 for r in recs if r["split"] == "dev"),
            "held_out_count": sum(1 for r in recs if r["split"] == "held_out_test"),
            "dev_groups": len(dev_g),
            "held_out_groups": len(test_g),
            "group_leakage": len(dev_g & test_g),
            "incident_id_leakage": len(dev_inc & test_inc),
            "annotation_groups": dict(Counter(r["annotation_group"] for r in recs)),
            "data_origins": dict(Counter(r["data_origin"] for r in recs)),
        }

    # 2. Strict blinding & blank-label verification on BOTH CSV forms
    def _check_csv(path: Path, expected_n: int, expected_group: str) -> dict[str, Any]:
        with path.open(encoding="utf-8") as fh:
            reader = csv.DictReader(fh)
            fieldnames = set(reader.fieldnames or [])
            rows = list(reader)
        assert len(rows) == expected_n, f"{path.name}: expected {expected_n}, got {len(rows)}"
        leaked_cols = fieldnames & FORBIDDEN_BLINDING_KEYS
        assert not leaked_cols, f"{path.name}: forbidden unblinded columns {leaked_cols}!"
        assert "split" not in fieldnames and "scenario_group_id" not in fieldnames, f"{path.name}: split metadata leaked to reviewer!"
        for r in rows:
            assert r["annotation_group"] == expected_group
            for col in BLANK_REVIEWER_COLS:
                assert r[col] == "", f"{path.name}: reviewer column '{col}' is NOT blank on {r['case_id']}!"
        return {"rows": len(rows), "forbidden_columns_found": 0, "all_reviewer_columns_blank": True}

    report = {
        "core_40_splits": _check_splits(core_j, "core_40"),
        "experimental_12_splits": _check_splits(exp_j, "experimental_12"),
        "core_csv_blinding": _check_csv(CORE_CSV, 40, "core_existing_taxonomy"),
        "experimental_csv_blinding": _check_csv(EXP_CSV, 12, "experimental_future_unsupported_no_detector"),
        "cross_file_id_overlap": len(core_ids & exp_ids),
        "all_checks_passed": True,
    }
    (OUT_DIR / "phase24c_split_validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    print(json.dumps(validate_all(), indent=2))


if __name__ == "__main__":
    main()
