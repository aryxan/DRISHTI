"""Phase 24B data preparation: anonymous kinematic extraction & SDU duplicate audit.

STRICT PRIVACY & CALIBRATION GUARANTEES:
- Edinburgh Informatics Forum tracks (118 daily zips): coordinates are UNCALIBRATED
  pixels and frame rate is NOT verified inside local archives. Output strictly uses
  `px`, `frames`, and `px_per_frame` — NEVER metres or m/s.
- SDU Occupancy & Trajectories (Zenodo 3451537, 13 days, 3 Xovis PC2 cams):
  `height` is dropped immediately and NEVER read into features. `occupant_id` is used
  ephemerally in memory ONLY to reconstruct per-session kinematics & diagnose the 73.5%
  duplicate-row issue in `sdu_session_dwell_aggregates.parquet`, then STRICTLY DROPPED.
  Coordinates are reported strictly in uncalibrated `coord_units` / `coord_units_per_sec`
  (SDU README states `[Number]`, NOT verified metres per unit).
- Processed parquets are written to gitignored `ai_service/data/processed/phase24b/`.
- Only compact aggregate statistics JSON is written to `experiments/phase24b/`.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import re
import time
import zipfile
from typing import Any

import numpy as np
import pandas as pd

AI_SERVICE_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = AI_SERVICE_ROOT / "data" / "raw"
OUT_PROC_DIR = AI_SERVICE_ROOT / "data" / "processed" / "phase24b"
OUT_EXP_DIR = Path(__file__).resolve().parent
STATS_PATH = OUT_EXP_DIR / "phase24b_feature_stats.json"

ED_TRACK_RE = re.compile(r"TRACK\.R(\d+)=\[(.*)\];")
ED_PT_RE = re.compile(r"\[(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\]")

# Academic-year chronological ordering observed in local Edinburgh files (no Nov present).
MONTH_ORDER = {"Aug": 1, "Sep": 2, "Oct": 3, "Dec": 4, "Jan": 5, "May": 6, "Jun": 7, "Jul": 8}


def _compute_kinematics(xs: np.ndarray, ys: np.ndarray, ts: np.ndarray, *, stationary_thresh: float) -> dict[str, float] | None:
    """Compute anonymous kinematic features from >= 3 ordered (x, y, t) points."""
    if len(xs) < 3:
        return None
    order = np.argsort(ts, kind="mergesort")
    xs, ys, ts = xs[order], ys[order], ts[order]
    dt = np.diff(ts)
    dx = np.diff(xs)
    dy = np.diff(ys)
    valid = dt > 0
    if int(valid.sum()) < 2:
        return None
    dt_v = dt[valid]
    dx_v = dx[valid]
    dy_v = dy[valid]
    step_dist = np.hypot(dx_v, dy_v)
    speeds = step_dist / dt_v

    path_len = float(step_dist.sum())
    net_disp = float(math.hypot(float(xs[-1] - xs[0]), float(ys[-1] - ys[0])))
    duration = float(ts[-1] - ts[0])
    straightness = float(min(1.0, max(0.0, net_disp / path_len))) if path_len > 1e-9 else 0.0

    # Turning angles between consecutive non-zero displacement vectors
    turn_angles: list[float] = []
    for i in range(len(dx_v) - 1):
        n1 = math.hypot(float(dx_v[i]), float(dy_v[i]))
        n2 = math.hypot(float(dx_v[i + 1]), float(dy_v[i + 1]))
        if n1 > 1e-6 and n2 > 1e-6:
            cos_a = (float(dx_v[i] * dx_v[i + 1] + dy_v[i] * dy_v[i + 1])) / (n1 * n2)
            cos_a = max(-1.0, min(1.0, cos_a))
            turn_angles.append(abs(math.acos(cos_a)))
    mean_abs_turn = float(np.mean(turn_angles)) if turn_angles else 0.0

    is_stat = speeds < stationary_thresh
    stat_ratio = float(np.mean(is_stat))
    # Count contiguous stationary runs
    stat_runs = int(np.sum(np.diff(np.concatenate(([0], is_stat.astype(np.int8), [0]))) == 1))

    return {
        "n_points": float(len(xs)),
        "duration": round(duration, 4),
        "log1p_duration": round(math.log1p(max(0.0, duration)), 6),
        "path_length": round(path_len, 4),
        "net_displacement": round(net_disp, 4),
        "mean_speed": round(float(np.mean(speeds)), 4),
        "speed_std": round(float(np.std(speeds)), 4),
        "p95_speed": round(float(np.percentile(speeds, 95)), 4),
        "straightness": round(straightness, 6),
        "mean_abs_turn_angle_rad": round(mean_abs_turn, 6),
        "stationary_ratio": round(stat_ratio, 6),
        "stationary_run_count": float(stat_runs),
    }


def _edinburgh_split(month_str: str) -> str:
    if month_str in ("Aug", "Sep", "Oct", "Dec"):
        return "baseline_train"
    if month_str == "Jan":
        return "purge_gap"
    return "temporal_eval"  # May, Jun, Jul


def process_edinburgh() -> tuple[pd.DataFrame, dict[str, Any]]:
    t0 = time.monotonic()
    ed_dir = RAW_DIR / "edinburgh_forum_tracks"
    zips = sorted(ed_dir.glob("tracks.*.zip"))
    rows: list[dict[str, Any]] = []
    skipped_short = 0
    x_min, x_max, y_min, y_max = float("inf"), float("-inf"), float("inf"), float("-inf")

    for zp in zips:
        # tracks.Aug01.zip -> month="Aug", day=1
        tag = zp.stem.replace("tracks.", "")
        month_str = tag[:3]
        day_num = int(tag[3:])
        chrono_key = MONTH_ORDER.get(month_str, 99) * 100 + day_num
        split = _edinburgh_split(month_str)

        day_tracks: list[tuple[float, dict[str, Any]]] = []
        with zipfile.ZipFile(zp) as zf:
            name = zf.namelist()[0]
            content = zf.open(name).read().decode("utf-8", errors="ignore")
        for m in ED_TRACK_RE.finditer(content):
            pts_raw = ED_PT_RE.findall(m.group(2))
            if len(pts_raw) < 3:
                skipped_short += 1
                continue
            arr = np.array([[float(a), float(b), float(c)] for a, b, c in pts_raw], dtype=np.float64)
            xs, ys, fs = arr[:, 0], arr[:, 1], arr[:, 2]
            kin = _compute_kinematics(xs, ys, fs, stationary_thresh=1.0)
            if kin is None:
                skipped_short += 1
                continue
            x_min = min(x_min, float(xs.min()))
            x_max = max(x_max, float(xs.max()))
            y_min = min(y_min, float(ys.min()))
            y_max = max(y_max, float(ys.max()))
            start_f = float(fs.min())
            day_tracks.append((start_f, {
                "day_tag": tag,
                "month": month_str,
                "chrono_key": chrono_key,
                "split": split,
                "start_frame": start_f,
                "duration_frames": kin["duration"],
                "log1p_duration": kin["log1p_duration"],
                "n_points": kin["n_points"],
                "path_length_px": kin["path_length"],
                "net_displacement_px": kin["net_displacement"],
                "mean_speed_px_per_frame": kin["mean_speed"],
                "speed_std_px_per_frame": kin["speed_std"],
                "p95_speed_px_per_frame": kin["p95_speed"],
                "straightness": kin["straightness"],
                "mean_abs_turn_angle_rad": kin["mean_abs_turn_angle_rad"],
                "stationary_ratio": kin["stationary_ratio"],
                "stationary_run_count": kin["stationary_run_count"],
            }))

        # Temporal persistence proxy: count of tracks starting within +/- 1000 frames same day
        if day_tracks:
            starts = np.sort(np.array([st for st, _ in day_tracks], dtype=np.float64))
            for st, rec in day_tracks:
                lo = int(np.searchsorted(starts, st - 1000.0, side="left"))
                hi = int(np.searchsorted(starts, st + 1000.0, side="right"))
                rec["temporal_persistence_2k_frames"] = float(max(0, hi - lo - 1))
                rows.append(rec)

    df = pd.DataFrame(rows)
    df.insert(0, "anon_track_idx", np.arange(len(df), dtype=np.int64))
    out_path = OUT_PROC_DIR / "edinburgh_tracks_kinematics.parquet"
    df.to_parquet(out_path, index=False)

    num_cols = [
        "duration_frames", "path_length_px", "net_displacement_px",
        "mean_speed_px_per_frame", "p95_speed_px_per_frame",
        "straightness", "mean_abs_turn_angle_rad", "stationary_ratio",
        "temporal_persistence_2k_frames",
    ]
    q_stats = {
        c: {str(q): round(float(df[c].quantile(q)), 4) for q in (0.0, 0.25, 0.5, 0.75, 0.95, 0.99, 1.0)}
        for c in num_cols
    }
    stats = {
        "source": "Edinburgh Informatics Forum Pedestrian Database (local 118 daily zips)",
        "coordinate_units": "uncalibrated image pixels (px)",
        "time_units": "integer frame index (fps NOT verified in local files — NOT converted to seconds/m/s)",
        "spatial_bounds_px": {"x_min": x_min, "x_max": x_max, "y_min": y_min, "y_max": y_max},
        "zip_files_processed": len(zips),
        "valid_tracks_extracted": int(len(df)),
        "skipped_short_or_invalid_tracks": int(skipped_short),
        "split_counts": {str(k): int(v) for k, v in df["split"].value_counts().items()},
        "split_days": {
            str(sp): int(sub["day_tag"].nunique())
            for sp, sub in df.groupby("split")
        },
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "quantiles": q_stats,
    }
    return df, stats


def _sdu_split(day_id: int) -> str:
    # Match existing SDU temporal split convention from processed parquet
    if day_id <= 9:
        return "baseline_train"
    if day_id == 10:
        return "purge_gap"
    return "temporal_eval"


def _parse_sec_of_day(series: pd.Series) -> np.ndarray:
    td = pd.to_timedelta(series, errors="coerce")
    return td.dt.total_seconds().to_numpy(dtype=np.float64)


def process_sdu_and_audit_duplicates() -> tuple[pd.DataFrame, dict[str, Any]]:
    t0 = time.monotonic()
    sdu_zip = RAW_DIR / "sdu_occupancy_trajectory_zenodo_3451537.zip"
    # Read ONLY needed columns — explicitly EXCLUDE `height`!
    usecols = ["time", "day_id", "workday", "holiday", "x", "y", "occupant_id", "camera_id"]
    with zipfile.ZipFile(sdu_zip) as zf:
        with zf.open("occupancy_presence_and_trajectories.csv") as fh:
            raw_df = pd.read_csv(fh, usecols=usecols)

    total_raw_rows = int(len(raw_df))
    exact_raw_dup_rows = int(raw_df.duplicated().sum())
    exact_no_id_dup_rows = int(raw_df.drop(columns=["occupant_id"]).duplicated().sum())
    raw_df = raw_df.drop_duplicates().copy()
    raw_df["sec_of_day"] = _parse_sec_of_day(raw_df["time"])
    raw_df = raw_df.dropna(subset=["sec_of_day", "x", "y", "occupant_id", "camera_id", "day_id"])
    raw_df["hour"] = np.clip((raw_df["sec_of_day"] // 3600).astype(int), 0, 23)

    # Check camera-wise coordinate bounds (verify uncalibrated coord_units!)
    cam_bounds = {
        str(cam): {
            "x_min": float(sub["x"].min()), "x_max": float(sub["x"].max()),
            "y_min": float(sub["y"].min()), "y_max": float(sub["y"].max()),
            "rows": int(len(sub)),
        }
        for cam, sub in raw_df.groupby("camera_id")
    }

    # --- Original session-level duplicate root-cause audit ---
    sess_meta = (
        raw_df.groupby(["day_id", "camera_id", "occupant_id"], sort=False)
        .agg(
            t_min=("sec_of_day", "min"),
            t_max=("sec_of_day", "max"),
            n_obs=("sec_of_day", "count"),
        )
        .reset_index()
    )
    sess_meta["duration_sec"] = (sess_meta["t_max"] - sess_meta["t_min"]).round(2)
    n_unique_sessions = int(len(sess_meta))
    no_id_agg = sess_meta[["day_id", "camera_id", "duration_sec", "n_obs"]]
    collapsed_dups = int(no_id_agg.duplicated().sum())
    collapsed_short_le_1s = int(no_id_agg[sess_meta["duration_sec"] <= 1.0].duplicated().sum())

    # Compare against existing processed sdu_session_dwell_aggregates.parquet
    existing_dwell = pd.read_parquet(AI_SERVICE_ROOT / "data" / "processed" / "sdu_session_dwell_aggregates.parquet")
    dup_audit = {
        "raw_total_readings": total_raw_rows,
        "raw_exact_duplicate_readings": exact_raw_dup_rows,
        "raw_exact_dup_pct": round(100.0 * exact_raw_dup_rows / total_raw_rows, 4),
        "raw_duplicates_if_id_dropped": exact_no_id_dup_rows,
        "true_unique_sessions_by_day_cam_occid": n_unique_sessions,
        "existing_dwell_parquet_rows": int(len(existing_dwell)),
        "existing_dwell_parquet_exact_dups": int(existing_dwell.duplicated().sum()),
        "existing_dwell_parquet_dup_pct": round(100.0 * int(existing_dwell.duplicated().sum()) / len(existing_dwell), 2),
        "collapsed_identical_tuples_after_dropping_id": collapsed_dups,
        "collapsed_pct_of_unique_sessions": round(100.0 * collapsed_dups / n_unique_sessions, 2),
        "collapsed_short_sessions_le_1s": collapsed_short_le_1s,
        "diagnosis": (
            "The 73.5% duplicate rows in sdu_session_dwell_aggregates.parquet are NOT accidental "
            "duplicate log records — raw reading duplication is near zero. Rather, they are genuinely "
            "separate anonymous sessions that collapsed to identical (day_id, camera_id, duration_sec, n_obs) "
            "tuples once occupant_id was removed for privacy (predominantly brief <=1s pass-through sessions)."
        ),
    }

    # --- Extract anonymous per-session kinematics (drop occupant_id before saving!) ---
    # Hourly session count per (day_id, camera_id, hour) for temporal persistence
    hourly_counts = (
        raw_df.groupby(["day_id", "camera_id", "hour"])["occupant_id"]
        .nunique()
        .to_dict()
    )

    # Split into >= 3-point trajectories per anonymous (day_id, camera_id, occupant_id)
    raw_df = raw_df.sort_values(["day_id", "camera_id", "occupant_id", "sec_of_day"], kind="mergesort")
    session_rows: list[dict[str, Any]] = []
    skipped_short = 0

    for (day_id, cam_id, _occ_id), grp in raw_df.groupby(["day_id", "camera_id", "occupant_id"], sort=False):
        if len(grp) < 3:
            skipped_short += 1
            continue
        xs = grp["x"].to_numpy(dtype=np.float64)
        ys = grp["y"].to_numpy(dtype=np.float64)
        ts = grp["sec_of_day"].to_numpy(dtype=np.float64)
        kin = _compute_kinematics(xs, ys, ts, stationary_thresh=1.0)
        if kin is None:
            skipped_short += 1
            continue
        hr = int(grp["hour"].iloc[0])
        workday = bool(grp["workday"].iloc[0])
        holiday = bool(grp["holiday"].iloc[0])
        did = int(day_id)
        session_rows.append({
            "day_id": did,
            "camera_id": str(cam_id),
            "hour": hr,
            "workday": workday,
            "holiday": holiday,
            "split": _sdu_split(did),
            "duration_sec": kin["duration"],
            "log1p_duration": kin["log1p_duration"],
            "n_points": kin["n_points"],
            "path_length_units": kin["path_length"],
            "net_displacement_units": kin["net_displacement"],
            "mean_speed_units_per_sec": kin["mean_speed"],
            "speed_std_units_per_sec": kin["speed_std"],
            "p95_speed_units_per_sec": kin["p95_speed"],
            "straightness": kin["straightness"],
            "mean_abs_turn_angle_rad": kin["mean_abs_turn_angle_rad"],
            "stationary_ratio": kin["stationary_ratio"],
            "stationary_run_count": kin["stationary_run_count"],
            "temporal_persistence_per_hr": float(hourly_counts.get((day_id, cam_id, hr), 1)),
        })

    # Notice: NO occupant_id and NO height in output DataFrame!
    df = pd.DataFrame(session_rows)
    df.insert(0, "anon_session_idx", np.arange(len(df), dtype=np.int64))
    out_path = OUT_PROC_DIR / "sdu_sessions_kinematics.parquet"
    df.to_parquet(out_path, index=False)

    num_cols = [
        "duration_sec", "path_length_units", "net_displacement_units",
        "mean_speed_units_per_sec", "p95_speed_units_per_sec",
        "straightness", "mean_abs_turn_angle_rad", "stationary_ratio",
        "temporal_persistence_per_hr",
    ]
    q_stats = {
        c: {str(q): round(float(df[c].quantile(q)), 4) for q in (0.0, 0.25, 0.5, 0.75, 0.95, 0.99, 1.0)}
        for c in num_cols
    }
    stats = {
        "source": "SDU Occupancy & Trajectories (Zenodo 3451537, 3 Xovis PC2 cams, summer 2019, 105 m2)",
        "coordinate_units": "uncalibrated Xovis coord_units (README states [Number], NOT verified metres)",
        "time_units": "clock seconds (derived from timestamp column)",
        "height_excluded": True,
        "occupant_id_excluded_from_output": True,
        "camera_coordinate_bounds": cam_bounds,
        "duplicate_investigation": dup_audit,
        "valid_sessions_extracted": int(len(df)),
        "skipped_short_or_invalid_sessions": int(skipped_short),
        "split_counts": {str(k): int(v) for k, v in df["split"].value_counts().items()},
        "camera_counts": {str(k): int(v) for k, v in df["camera_id"].value_counts().items()},
        "workday_counts": {str(k): int(v) for k, v in df["workday"].value_counts().items()},
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "quantiles": q_stats,
    }
    return df, stats


def main() -> None:
    OUT_PROC_DIR.mkdir(parents=True, exist_ok=True)
    OUT_EXP_DIR.mkdir(parents=True, exist_ok=True)
    print("Processing Edinburgh 118 daily track zips...", flush=True)
    _, ed_stats = process_edinburgh()
    print(f"  Edinburgh done: {ed_stats['valid_tracks_extracted']:,} tracks in {ed_stats['elapsed_sec']}s", flush=True)

    print("Processing SDU raw zip & auditing 73.5% duplicates...", flush=True)
    _, sdu_stats = process_sdu_and_audit_duplicates()
    print(f"  SDU done: {sdu_stats['valid_sessions_extracted']:,} sessions in {sdu_stats['elapsed_sec']}s", flush=True)
    print(f"  SDU dup diagnosis: raw_exact_dups={sdu_stats['duplicate_investigation']['raw_exact_duplicate_readings']:,}, collapsed_after_id_drop={sdu_stats['duplicate_investigation']['collapsed_identical_tuples_after_dropping_id']:,}", flush=True)

    all_stats = {"edinburgh": ed_stats, "sdu": sdu_stats}
    STATS_PATH.write_text(json.dumps(all_stats, indent=2), encoding="utf-8")
    print("Saved stats JSON:", STATS_PATH, flush=True)


if __name__ == "__main__":
    main()
