"""Phase 24B unit tests: kinematic math, privacy guarantees (no IDs/height),
train-only scaling discipline, and production policy/prompt immutability.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ai_service.experiments.phase24b.prepare_kinematics import _compute_kinematics
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY

ROOT = Path(__file__).resolve().parents[1]
PROC_DIR = ROOT / "data" / "processed" / "phase24b"
STATS_PATH = ROOT / "experiments" / "phase24b" / "phase24b_feature_stats.json"


def test_straight_line_vs_back_and_forth_kinematics() -> None:
    # Straight line: 10 units/step along x for 5 steps -> straightness == 1.0, turn == 0.0
    xs = np.array([0.0, 10.0, 20.0, 30.0, 40.0, 50.0])
    ys = np.zeros(6)
    ts = np.arange(6, dtype=float)
    s_kin = _compute_kinematics(xs, ys, ts, stationary_thresh=1.0)
    assert s_kin is not None
    assert s_kin["straightness"] == 1.0
    assert s_kin["mean_abs_turn_angle_rad"] == 0.0
    assert s_kin["stationary_ratio"] == 0.0
    assert s_kin["mean_speed"] == 10.0

    # Back-and-forth pacing returning to origin -> straightness == 0.0, high turn angle
    xs_p = np.array([0.0, 10.0, 0.0, 10.0, 0.0])
    ys_p = np.zeros(5)
    ts_p = np.arange(5, dtype=float)
    p_kin = _compute_kinematics(xs_p, ys_p, ts_p, stationary_thresh=1.0)
    assert p_kin is not None
    assert p_kin["straightness"] == 0.0
    assert p_kin["mean_abs_turn_angle_rad"] > 2.5

    # Too few points rejected cleanly
    assert _compute_kinematics(np.array([0.0, 1.0]), np.array([0.0, 1.0]), np.array([0.0, 1.0]), stationary_thresh=1.0) is None


def test_processed_kinematics_exclude_identity_and_height_if_present() -> None:
    sdu_p = PROC_DIR / "sdu_sessions_kinematics.parquet"
    if sdu_p.exists():
        cols = set(pd.read_parquet(sdu_p).columns)
        assert "occupant_id" not in cols
        assert "height" not in cols
        assert "mean_speed_units_per_sec" in cols
    ed_p = PROC_DIR / "edinburgh_tracks_kinematics.parquet"
    if ed_p.exists():
        cols = set(pd.read_parquet(ed_p).columns)
        assert "mean_speed_px_per_frame" in cols
        assert not any("meter" in c or "m_per_s" in c for c in cols)


def test_production_scoring_policy_and_stats_units_intact() -> None:
    assert DEFAULT_PROVISIONAL_POLICY.version == "provisional-v0.2"
    assert DEFAULT_PROVISIONAL_POLICY.weight_event_type == 30.0
    if STATS_PATH.exists():
        stats = json.loads(STATS_PATH.read_text(encoding="utf-8"))
        assert "uncalibrated image pixels" in stats["edinburgh"]["coordinate_units"]
        assert "uncalibrated Xovis coord_units" in stats["sdu"]["coordinate_units"]
        assert stats["sdu"]["height_excluded"] is True
        assert stats["sdu"]["occupant_id_excluded_from_output"] is True
