"""Phase 21A regression tests for the 600-case synthetic operational evaluation."""

from __future__ import annotations

import json

import pytest

from ai_service.experiments.phase21a.build_synthetic_600 import (
    OUT_DIR,
    build_600_cases,
)

CANONICAL_TYPES = {
    "perimeter_loitering",
    "zone_intrusion",
    "crowd_density",
    "abandoned_object",
    "restricted_area_presenc",
}


def test_build_600_cases_structure_leakage_and_independence() -> None:
    cases, constraints = build_600_cases()
    assert len(cases) == 600
    assert len(constraints) >= 20

    ids = [c["case_id"] for c in cases]
    assert len(ids) == len(set(ids))

    dev_g = {c["scenario_group_id"] for c in cases if c["split"] == "dev"}
    test_g = {c["scenario_group_id"] for c in cases if c["split"] == "held_out_test"}
    assert len(dev_g) > 0 and len(test_g) > 0
    assert not (dev_g & test_g)

    cats = {c["category"] for c in cases}
    assert CANONICAL_TYPES.issubset(cats)
    assert {"ordinary_activity", "false_detection", "incomplete_observations", "conflicting_osint", "corroboration_controls", "legacy_and_unknown"}.issubset(cats)

    corr_modes = {c["corroborated_mode"] for c in cases}
    assert {"none", "unverified_overlap", "evaluated_false", "verified_true"}.issubset(corr_modes)

    # All labels are explicitly synthetic design expectations assigned before scoring.
    assert all(c["data_origin"] == "synthetic" for c in cases)
    assert all(
        c["independent_expectation"]["expectation_source"] == "independent_domain_rule_pre_scoring"
        for c in cases
    )
    # Zero threat_engine output stored inside build_600_cases records.
    assert all("threat_score" not in c for c in cases)


def test_phase21a_offline_summary_invariants() -> None:
    p = OUT_DIR / "phase21a_offline_summary.json"
    if not p.exists():
        pytest.skip("phase21a_offline_summary.json not generated yet")
    data = json.loads(p.read_text(encoding="utf-8"))
    assert data["total_cases"] == 600
    assert data["safety_override_failures"] == []
    assert data["multi_camera_available_count"] > 0
    assert data["multi_camera_true_count"] > 0
    assert data["behavior_probes"]["osint_injection_invariance"]["invariant_held"] is True
    assert data["behavior_probes"]["duplicate_event_id_invariance"]["invariant_held"] is True
    assert data["behavior_probes"]["corroboration_gating"]["invariant_held"] is True
    assert "SYNTHETIC" in data["disclaimer"]


def test_phase21a_evaluate_600_sensitivity_covers_all_six_weights() -> None:
    pytest.importorskip("scipy")
    p = OUT_DIR / "phase21a_offline_summary.json"
    if not p.exists():
        pytest.skip("phase21a_offline_summary.json not generated yet")
    data = json.loads(p.read_text(encoding="utf-8"))
    fields = {r["weight_field"] for r in data["sensitivity_6_weights"]}
    assert fields == {
        "weight_event_type",
        "weight_duration",
        "weight_zone_risk",
        "weight_multi_camera",
        "weight_lighting_context",
        "weight_crowd_density",
    }
    # Because multi_camera is genuinely exercised, its perturbation changes rank order (< 1.0).
    mc_rhos = [r["spearman_vs_baseline"] for r in data["sensitivity_6_weights"] if r["weight_field"] == "weight_multi_camera"]
    assert any(rho < 1.0 for rho in mc_rhos)
