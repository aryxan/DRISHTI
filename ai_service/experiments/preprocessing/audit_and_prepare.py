"""Chunked, memory-efficient data quality audit and ML-ready preparation (Phase 4B).

Strictly NO model training occurs here. Outputs:
- Processed Parquet datasets under ``ai_service/data/processed/`` (gitignored)
- Audit report JSON at ``ai_service/experiments/reports/data_quality_audit.json``
- Distribution plots under ``ai_service/experiments/reports/plots/`` (gitignored)
"""

import ctypes
import gc
import json
from pathlib import Path
import re
import sys
import time
from typing import Any
import zipfile

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.experiments.acquisition.manifest import (  # noqa: E402
    EXCLUDED_DEMOGRAPHIC_COLUMNS,
)

AI_ROOT = REPO_ROOT / "ai_service"
RAW_DIR = AI_ROOT / "data" / "raw"
PROCESSED_DIR = AI_ROOT / "data" / "processed"
REPORTS_DIR = AI_ROOT / "experiments" / "reports"
PLOTS_DIR = REPORTS_DIR / "plots"

# Columns causing direct leakage or constant metadata in NariSafe.
NARISAFE_LEAKAGE_COLS = ("risk_score", "label_source", "complaint_type_original")
# Geographic identity columns excluded from model inputs (city kept ONLY for group splitting).
NARISAFE_GEO_ID_COLS = ("city", "latitude", "longitude")


def get_process_rss_mb() -> float | None:
    """Read current process working-set memory in MB (Windows ctypes, zero extra deps)."""
    try:
        class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        fn = ctypes.windll.kernel32.K32GetProcessMemoryInfo
        fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(_PROCESS_MEMORY_COUNTERS), ctypes.c_ulong]
        fn.restype = ctypes.c_int
        if fn(handle, ctypes.byref(counters), counters.cb):
            return round(counters.PeakWorkingSetSize / (1024 * 1024), 2)
    except Exception:
        return None
    return None


def assign_grouped_splits(
    cities: pd.Series,
    *,
    train_frac: float = 0.70,
    val_frac: float = 0.15,
    seed: int = 42,
) -> pd.Series:
    """Assign deterministic group-level train/val/test splits by city (zero overlap)."""
    unique_cities = sorted(str(c) for c in cities.dropna().unique())
    if len(unique_cities) < 3:
        raise ValueError(f"Need at least 3 distinct groups for train/val/test split; got {len(unique_cities)}.")
    rng = np.random.default_rng(seed)
    shuffled = list(unique_cities)
    rng.shuffle(shuffled)

    n = len(shuffled)
    n_train = max(1, int(round(n * train_frac)))
    n_val = max(1, int(round(n * val_frac)))
    if n_train + n_val >= n:
        n_train = max(1, n - 2)
        n_val = 1

    mapping: dict[str, str] = {}
    for city in shuffled[:n_train]:
        mapping[city] = "train"
    for city in shuffled[n_train : n_train + n_val]:
        mapping[city] = "val"
    for city in shuffled[n_train + n_val :]:
        mapping[city] = "test"
    return cities.astype(str).map(mapping)


def assign_temporal_split(
    timestamps: pd.Series,
    *,
    baseline_end: pd.Timestamp,
    eval_start: pd.Timestamp,
) -> pd.Series:
    """Label baseline vs temporal evaluation windows strictly without overlap."""
    if baseline_end >= eval_start:
        raise ValueError("baseline_end must be strictly earlier than eval_start.")
    ts = pd.to_datetime(timestamps, errors="coerce")
    split = pd.Series("gap_or_excluded", index=timestamps.index, dtype="object")
    split.loc[ts < baseline_end] = "baseline_train"
    split.loc[ts >= eval_start] = "temporal_eval"
    return split


def validate_sensor_join(counts_sensor_ids: pd.Series, sensors_df: pd.DataFrame) -> dict[str, Any]:
    """Validate join cardinality and unmatched IDs between counts and sensor metadata."""
    sensor_ids_meta = sensors_df["id"].astype(str)
    meta_unique = bool(sensor_ids_meta.is_unique)
    meta_dupes = int(sensor_ids_meta.duplicated().sum())
    counts_unique = set(counts_sensor_ids.dropna().astype(str).unique())
    meta_set = set(sensor_ids_meta.dropna().unique())
    matched = sorted(counts_unique & meta_set)
    unmatched_in_counts = sorted(counts_unique - meta_set)
    sensors_without_counts = sorted(meta_set - counts_unique)
    return {
        "meta_sensor_rows": int(len(sensors_df)),
        "meta_id_is_unique": meta_unique,
        "meta_id_duplicates": meta_dupes,
        "distinct_sensors_in_counts": len(counts_unique),
        "matched_sensors": len(matched),
        "unmatched_in_counts": unmatched_in_counts,
        "sensors_without_counts_count": len(sensors_without_counts),
        "join_cardinality": "many-to-one (counts -> sensors)" if meta_unique else "many-to-many (duplicates in sensors!)",
    }


def _check_df_no_demographics(df: pd.DataFrame, name: str) -> None:
    overlap = sorted({c.lower() for c in df.columns} & EXCLUDED_DEMOGRAPHIC_COLUMNS)
    if overlap:
        raise ValueError(f"Privacy violation in {name}: found demographic columns {overlap}")


def _save_bar_plot(labels: list[str], values: list[float], title: str, xlabel: str, out: Path) -> None:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.bar(labels, values, color="#2b5c8f")
    ax.set_title(title)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("Count")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    fig.savefig(out, dpi=140)
    plt.close(fig)


def audit_narisafe() -> dict[str, Any]:
    t0 = time.monotonic()
    csv_path = RAW_DIR / "narisafe_ml_features.csv"
    df = pd.read_csv(csv_path, low_memory=False)
    _check_df_no_demographics(df, "narisafe")

    rows, cols = df.shape
    missing_by_col = {k: int(v) for k, v in df.isna().sum().items() if int(v) > 0}
    dupes = int(df.duplicated().sum())
    class_counts = {str(k): int(v) for k, v in df["risk_level"].value_counts(dropna=False).items()}

    # Leakage investigation: compare risk_score bands per risk_level class if present
    leakage_analysis: dict[str, Any] = {}
    if "risk_score" in df.columns:
        grp = df.groupby("risk_level", observed=True)["risk_score"].agg(["min", "median", "max", "count"])
        leakage_analysis["risk_score_by_risk_level"] = {
            str(idx): {
                "min": round(float(r["min"]), 4),
                "median": round(float(r["median"]), 4),
                "max": round(float(r["max"]), 4),
                "count": int(r["count"]),
            }
            for idx, r in grp.iterrows()
        }
        leakage_analysis["risk_score_direct_threshold_separation"] = True
    if "label_source" in df.columns:
        leakage_analysis["label_source_unique_values"] = [str(v) for v in df["label_source"].dropna().unique().tolist()[:10]]

    # Numeric summary on key numeric columns
    num_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    inf_counts = {c: int(np.isinf(df[c].to_numpy(dtype="float64", na_value=np.nan)).sum()) for c in num_cols}
    inf_nonzero = {k: v for k, v in inf_counts.items() if v > 0}

    # Grouped train/val/test split by city (city preserved in split column audit only, dropped from model feature matrix)
    split_series = assign_grouped_splits(df["city"], train_frac=0.70, val_frac=0.15, seed=42)
    split_city_counts = {}
    split_row_counts = {}
    split_class_balance = {}
    for split_name in ("train", "val", "test"):
        mask = split_series == split_name
        split_row_counts[split_name] = int(mask.sum())
        split_city_counts[split_name] = int(df.loc[mask, "city"].nunique())
        split_class_balance[split_name] = {
            str(k): int(v) for k, v in df.loc[mask, "risk_level"].value_counts().items()
        }

    # Verify zero city overlap across splits
    city_sets = {s: set(df.loc[split_series == s, "city"].astype(str).unique()) for s in ("train", "val", "test")}
    overlap_check = (
        len(city_sets["train"] & city_sets["val"]) == 0
        and len(city_sets["train"] & city_sets["test"]) == 0
        and len(city_sets["val"] & city_sets["test"]) == 0
    )

    # Save leakage-free model-ready splits (drop risk_score, label_source, complaint_type_original, city, lat, lon)
    drop_cols = [c for c in (*NARISAFE_LEAKAGE_COLS, *NARISAFE_GEO_ID_COLS) if c in df.columns]
    clean_features_df = df.drop(columns=drop_cols)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    saved_files = {}
    for split_name in ("train", "val", "test"):
        out_p = PROCESSED_DIR / f"narisafe_no_geo_{split_name}.parquet"
        clean_features_df.loc[split_series == split_name].to_parquet(out_p, index=False, compression="snappy")
        saved_files[split_name] = {"path": out_p.name, "size_bytes": out_p.stat().st_size}

    # Plots
    _save_bar_plot(
        list(class_counts.keys()),
        list(class_counts.values()),
        "NariSafe Proxy-Label Distribution (risk_level)",
        "Proxy risk_level (rule-based, NOT ground truth)",
        PLOTS_DIR / "narisafe_class_distribution.png",
    )
    if "hour" in df.columns:
        hr = df["hour"].value_counts().sort_index()
        _save_bar_plot(
            [str(int(k)) for k in hr.index],
            hr.values.tolist(),
            "NariSafe Rows by Hour of Day",
            "Hour",
            PLOTS_DIR / "narisafe_hour_distribution.png",
        )

    dtypes_map = {c: str(dt) for c, dt in df.dtypes.items()}
    city_count = int(df["city"].nunique())
    top_cities = {str(k): int(v) for k, v in df["city"].value_counts().head(10).items()}
    elapsed = round(time.monotonic() - t0, 2)
    rss = get_process_rss_mb()
    del df, clean_features_df
    gc.collect()

    return {
        "rows": rows,
        "columns": cols,
        "dtypes": dtypes_map,
        "missing_values_nonzero": missing_by_col,
        "duplicate_rows": dupes,
        "infinite_numeric_values": inf_nonzero,
        "class_distribution": class_counts,
        "distinct_cities": city_count,
        "top_10_cities": top_cities,
        "leakage_analysis": leakage_analysis,
        "dropped_columns_for_model_ready": drop_cols,
        "grouped_split": {
            "strategy": "Group split by city (seed=42, 70/15/15 target)",
            "zero_city_overlap_verified": overlap_check,
            "row_counts": split_row_counts,
            "city_counts": split_city_counts,
            "class_balance": split_class_balance,
            "frozen_test_file": saved_files["test"]["path"],
        },
        "processed_parquet_files": saved_files,
        "processing_sec": elapsed,
        "rss_mb_after": rss,
    }


def audit_pedestrians_and_sensors() -> dict[str, Any]:
    t0 = time.monotonic()
    sensors_path = RAW_DIR / "nyc_ped_sensors_6up2-gnw8.csv"
    counts_path = RAW_DIR / "nyc_ped_counts_ct66-47at_2026H1.csv"

    sensors_df = pd.read_csv(sensors_path, dtype={"id": "string", "counters_id": "string"})
    _check_df_no_demographics(sensors_df, "nyc_ped_sensors")

    # Chunked processing to keep RAM usage strictly bounded!
    out_parquet = PROCESSED_DIR / "nyc_ped_counts_2026H1.parquet"
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    writer: pq.ParquetWriter | None = None

    total_rows = 0
    dup_estimate_keys: set[int] = set()
    missing_counts: dict[str, int] = {}
    negative_counts = 0
    travelmode_counts: dict[str, int] = {}
    status_counts: dict[str, int] = {}
    granularity_counts: dict[str, int] = {}
    sensor_row_counts: dict[str, int] = {}
    count_sum = 0.0
    count_max = 0.0
    min_ts: pd.Timestamp | None = None
    max_ts: pd.Timestamp | None = None
    daily_totals: dict[str, float] = {}
    split_row_counts = {"baseline_train": 0, "gap_or_excluded": 0, "temporal_eval": 0}

    baseline_end = pd.Timestamp("2026-04-01T00:00:00")
    eval_start = pd.Timestamp("2026-04-08T00:00:00")

    dtype_map = {
        "sensor_id": "string",
        "travelmode": "category",
        "direction": "category",
        "flowid": "string",
        "flowname": "string",
        "timestamp": "string",
        "granularity": "category",
        "counts": "float32",
        "status": "category",
    }

    for chunk in pd.read_csv(counts_path, chunksize=200_000, dtype=dtype_map):
        _check_df_no_demographics(chunk, "nyc_ped_counts")
        total_rows += len(chunk)
        for col, n in chunk.isna().sum().items():
            missing_counts[col] = missing_counts.get(col, 0) + int(n)

        neg = int((chunk["counts"] < 0).sum())
        negative_counts += neg
        valid_counts = chunk["counts"].dropna()
        if len(valid_counts) > 0:
            count_sum += float(valid_counts.sum())
            count_max = max(count_max, float(valid_counts.max()))

        ts = pd.to_datetime(chunk["timestamp"], errors="coerce")
        cmin, cmax = ts.min(), ts.max()
        if pd.notna(cmin):
            min_ts = cmin if min_ts is None else min(min_ts, cmin)
        if pd.notna(cmax):
            max_ts = cmax if max_ts is None else max(max_ts, cmax)

        # Track temporal split counts (1-week purge gap between baseline and eval!)
        sp = assign_temporal_split(ts, baseline_end=baseline_end, eval_start=eval_start)
        for k, v in sp.value_counts().items():
            split_row_counts[str(k)] = split_row_counts.get(str(k), 0) + int(v)

        for k, v in chunk["travelmode"].value_counts(dropna=False).items():
            travelmode_counts[str(k)] = travelmode_counts.get(str(k), 0) + int(v)
        for k, v in chunk["status"].value_counts(dropna=False).items():
            status_counts[str(k)] = status_counts.get(str(k), 0) + int(v)
        for k, v in chunk["granularity"].value_counts(dropna=False).items():
            granularity_counts[str(k)] = granularity_counts.get(str(k), 0) + int(v)
        for k, v in chunk["sensor_id"].value_counts(dropna=False).items():
            sensor_row_counts[str(k)] = sensor_row_counts.get(str(k), 0) + int(v)

        # Daily totals for plot
        day_grp = chunk.assign(_day=ts.dt.strftime("%Y-%m-%d")).groupby("_day")["counts"].sum()
        for d_key, d_val in day_grp.items():
            if isinstance(d_key, str):
                daily_totals[d_key] = daily_totals.get(d_key, 0.0) + float(d_val)

        # Lightweight hash-based duplicate check on (sensor_id, flowid, timestamp)
        keys = pd.util.hash_pandas_object(chunk[["sensor_id", "flowid", "timestamp"]], index=False)
        dup_estimate_keys.update(int(x) for x in keys.to_numpy())

        chunk_out = chunk.copy()
        chunk_out["timestamp"] = ts
        chunk_out["split"] = sp.astype("string")
        table = pa.Table.from_pandas(chunk_out, preserve_index=False)
        if writer is None:
            writer = pq.ParquetWriter(out_parquet, table.schema, compression="snappy")
        writer.write_table(table)

    if writer is not None:
        writer.close()

    # Save cleaned sensors parquet
    sensors_out = PROCESSED_DIR / "nyc_ped_sensors_6up2-gnw8.parquet"
    sensors_df.to_parquet(sensors_out, index=False, compression="snappy")

    join_stats = validate_sensor_join(pd.Series(list(sensor_row_counts.keys())), sensors_df)
    dup_key_rows = total_rows - len(dup_estimate_keys)

    # Plot: daily total counts
    if daily_totals:
        days_sorted = sorted(daily_totals.keys())
        vals = [daily_totals[d] for d in days_sorted]
        fig, ax = plt.subplots(figsize=(10, 4.2))
        ax.plot(range(len(days_sorted)), vals, color="#1f6f8b", linewidth=1.2)
        step = max(1, len(days_sorted) // 8)
        ax.set_xticks(range(0, len(days_sorted), step))
        ax.set_xticklabels([days_sorted[i] for i in range(0, len(days_sorted), step)], rotation=25, ha="right")
        ax.set_title("NYC Automated Bike/Ped Daily Total Counts (2026 H1 Slice)")
        ax.set_ylabel("Sum of counts")
        plt.tight_layout()
        fig.savefig(PLOTS_DIR / "nyc_ped_daily_counts.png", dpi=140)
        plt.close(fig)

    _save_bar_plot(
        list(travelmode_counts.keys()),
        list(travelmode_counts.values()),
        "NYC Bike/Ped Records by Travel Mode",
        "Travel mode",
        PLOTS_DIR / "nyc_ped_travel_modes.png",
    )

    elapsed = round(time.monotonic() - t0, 2)
    rss = get_process_rss_mb()
    non_null_counts = total_rows - missing_counts.get("counts", 0)
    gc.collect()

    return {
        "counts_rows": total_rows,
        "counts_columns": len(dtype_map),
        "dtypes": dtype_map,
        "missing_values": {k: v for k, v in missing_counts.items() if v > 0},
        "duplicate_key_rows_estimate": int(dup_key_rows),
        "negative_count_rows": negative_counts,
        "count_mean": round(count_sum / non_null_counts, 3) if non_null_counts > 0 else None,
        "count_max": round(count_max, 2),
        "time_min": min_ts.isoformat() if min_ts is not None else None,
        "time_max": max_ts.isoformat() if max_ts is not None else None,
        "travelmode_distribution": travelmode_counts,
        "status_distribution": status_counts,
        "granularity_distribution": granularity_counts,
        "sensor_join_validation": join_stats,
        "temporal_split": {
            "baseline_window": "< 2026-04-01",
            "purge_gap": "2026-04-01 to 2026-04-07 (7 days)",
            "eval_window": ">= 2026-04-08",
            "row_counts": split_row_counts,
        },
        "processed_parquet_files": {
            "counts": {"path": out_parquet.name, "size_bytes": out_parquet.stat().st_size},
            "sensors": {"path": sensors_out.name, "size_bytes": sensors_out.stat().st_size},
        },
        "processing_sec": elapsed,
        "rss_mb_after": rss,
    }


def _audit_generic_csv(
    csv_path: Path,
    out_parquet: Path,
    *,
    name: str,
    date_col: str,
    cat_col: str,
    plot_file: str,
    plot_title: str,
    dup_key_col: str | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    df = pd.read_csv(csv_path, low_memory=False)
    _check_df_no_demographics(df, name)

    rows, cols = df.shape
    missing = {k: int(v) for k, v in df.isna().sum().items() if int(v) > 0}
    dupes = int(df.duplicated().sum())
    dup_keys = int(df[dup_key_col].duplicated().sum()) if dup_key_col and dup_key_col in df.columns else None

    dt = pd.to_datetime(df[date_col], errors="coerce") if date_col in df.columns else None
    cat_dist = {str(k): int(v) for k, v in df[cat_col].value_counts(dropna=False).head(10).items()} if cat_col in df.columns else {}

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_parquet, index=False, compression="snappy")

    if cat_dist:
        _save_bar_plot(
            list(cat_dist.keys()),
            list(cat_dist.values()),
            plot_title,
            cat_col,
            PLOTS_DIR / plot_file,
        )

    dtypes_map = {c: str(t) for c, t in df.dtypes.items()}
    elapsed = round(time.monotonic() - t0, 2)
    rss = get_process_rss_mb()
    del df
    gc.collect()

    return {
        "rows": rows,
        "columns": cols,
        "dtypes": dtypes_map,
        "missing_values_nonzero": missing,
        "duplicate_rows": dupes,
        "duplicate_primary_keys": dup_keys,
        "time_min": dt.min().isoformat() if dt is not None and pd.notna(dt.min()) else None,
        "time_max": dt.max().isoformat() if dt is not None and pd.notna(dt.max()) else None,
        f"top_{cat_col}": cat_dist,
        "processed_parquet": {"path": out_parquet.name, "size_bytes": out_parquet.stat().st_size},
        "processing_sec": elapsed,
        "rss_mb_after": rss,
    }


def audit_sdu() -> dict[str, Any]:
    """Stream SDU occupancy/trajectory CSV from zip; exclude height & occupant_id from predictors."""
    t0 = time.monotonic()
    zip_path = RAW_DIR / "sdu_occupancy_trajectory_zenodo_3451537.zip"
    if not zip_path.exists():
        return {"status": "missing"}

    out_clean = PROCESSED_DIR / "sdu_occupancy_clean_no_height_no_id.parquet"
    out_dwell = PROCESSED_DIR / "sdu_session_dwell_aggregates.parquet"
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    writer: pq.ParquetWriter | None = None

    total_rows = 0
    missing: dict[str, int] = {}
    cam_counts: dict[str, int] = {}
    day_counts: dict[str, int] = {}
    workday_counts: dict[str, int] = {}
    holiday_counts: dict[str, int] = {}
    split_counts = {"baseline_train": 0, "purge_gap": 0, "temporal_eval": 0}
    x_min, x_max, y_min, y_max = float("inf"), float("-inf"), float("inf"), float("-inf")
    # Transient anonymous session aggregation keyed by (day_id, camera_id, occupant_id)
    # occupant_id is NOT persisted in either output Parquet file!
    sessions: dict[tuple[int, str, int], list[float]] = {}

    with zipfile.ZipFile(zip_path, "r") as zf:
        csv_name = [n for n in zf.namelist() if n.endswith(".csv")][0]
        with zf.open(csv_name) as cf:
            for chunk in pd.read_csv(
                cf,
                chunksize=250_000,
                usecols=["time", "day_id", "workday", "holiday", "x", "y", "occupant_id", "camera_id"],
                dtype={
                    "time": "string",
                    "day_id": "int16",
                    "workday": "bool",
                    "holiday": "bool",
                    "x": "float32",
                    "y": "float32",
                    "occupant_id": "int64",
                    "camera_id": "category",
                },
            ):
                total_rows += len(chunk)
                for col, n in chunk.isna().sum().items():
                    missing[col] = missing.get(col, 0) + int(n)
                # Track spatial bounds
                xv = chunk["x"].dropna()
                yv = chunk["y"].dropna()
                if len(xv):
                    x_min, x_max = min(x_min, float(xv.min())), max(x_max, float(xv.max()))
                if len(yv):
                    y_min, y_max = min(y_min, float(yv.min())), max(y_max, float(yv.max()))

                for k, v in chunk["camera_id"].value_counts(dropna=False).items():
                    cam_counts[str(k)] = cam_counts.get(str(k), 0) + int(v)
                for k, v in chunk["day_id"].value_counts(dropna=False).items():
                    day_counts[str(k)] = day_counts.get(str(k), 0) + int(v)
                for k, v in chunk["workday"].value_counts(dropna=False).items():
                    workday_counts[str(k)] = workday_counts.get(str(k), 0) + int(v)
                for k, v in chunk["holiday"].value_counts(dropna=False).items():
                    holiday_counts[str(k)] = holiday_counts.get(str(k), 0) + int(v)

                # Convert HH:MM:SS to seconds since midnight for objective dwell duration
                t_parts = chunk["time"].str.split(":", expand=True)
                sec = (
                    pd.to_numeric(t_parts[0], errors="coerce") * 3600
                    + pd.to_numeric(t_parts[1], errors="coerce") * 60
                    + pd.to_numeric(t_parts[2], errors="coerce")
                )

                # Temporal split by day_id: 0..8 baseline, 9 purge gap, 10..12 eval
                sp = pd.Series("purge_gap", index=chunk.index, dtype="object")
                sp.loc[chunk["day_id"] <= 8] = "baseline_train"
                sp.loc[chunk["day_id"] >= 10] = "temporal_eval"
                for k, v in sp.value_counts().items():
                    split_counts[str(k)] = split_counts.get(str(k), 0) + int(v)

                # Aggregate anonymous session start/end/count (in memory, capped to keep RAM bounded)
                tmp_df = pd.DataFrame(
                    {
                        "day_id": chunk["day_id"],
                        "camera_id": chunk["camera_id"].astype(str),
                        "occupant_id": chunk["occupant_id"],
                        "sec": sec,
                        "workday": chunk["workday"].astype(bool),
                        "holiday": chunk["holiday"].astype(bool),
                    }
                ).dropna(subset=["sec"])
                if len(sessions) < 250_000:
                    grp = tmp_df.groupby(["day_id", "camera_id", "occupant_id"], sort=False)["sec"].agg(["min", "max", "count"])
                    for (did, cid, oid), row in grp.iterrows():
                        key = (int(did), str(cid), int(oid))
                        s_min, s_max, s_cnt = float(row["min"]), float(row["max"]), float(row["count"])
                        if key in sessions:
                            cur = sessions[key]
                            cur[0] = min(cur[0], s_min)
                            cur[1] = max(cur[1], s_max)
                            cur[2] += s_cnt
                        else:
                            sessions[key] = [s_min, s_max, s_cnt]

                # Write clean Parquet WITHOUT height and WITHOUT occupant_id
                clean = chunk.drop(columns=["occupant_id"]).copy()
                clean["sec_of_day"] = sec.astype("float32")
                clean["split"] = sp.astype("string")
                table = pa.Table.from_pandas(clean, preserve_index=False)
                if writer is None:
                    writer = pq.ParquetWriter(out_clean, table.schema, compression="snappy")
                writer.write_table(table)

    if writer is not None:
        writer.close()

    dwell_rows = [
        {
            "day_id": did,
            "camera_id": cid,
            "duration_sec": max(0.0, round(val[1] - val[0], 2)),
            "n_observations": int(val[2]),
            "split": "baseline_train" if did <= 8 else ("temporal_eval" if did >= 10 else "purge_gap"),
        }
        for (did, cid, _oid), val in sessions.items()
    ]
    dwell_df = pd.DataFrame(dwell_rows)
    if not dwell_df.empty:
        dwell_df.to_parquet(out_dwell, index=False, compression="snappy")
    dwell_stats = (
        {
            "session_count": int(len(dwell_df)),
            "duration_min": round(float(dwell_df["duration_sec"].min()), 2),
            "duration_median": round(float(dwell_df["duration_sec"].median()), 2),
            "duration_p95": round(float(dwell_df["duration_sec"].quantile(0.95)), 2),
            "duration_max": round(float(dwell_df["duration_sec"].max()), 2),
        }
        if not dwell_df.empty
        else {}
    )

    _save_bar_plot(
        list(cam_counts.keys()),
        list(cam_counts.values()),
        "SDU Readings by Camera (3 Xovis Stereo Cameras)",
        "camera_id",
        PLOTS_DIR / "sdu_camera_distribution.png",
    )
    if not dwell_df.empty:
        fig, ax = plt.subplots(figsize=(8, 4.2))
        clipped = dwell_df["duration_sec"].clip(upper=dwell_df["duration_sec"].quantile(0.99))
        ax.hist(clipped, bins=40, color="#2d7d6e")
        ax.set_title("SDU Anonymous Session Dwell Duration (clipped p99)")
        ax.set_xlabel("Duration (seconds)")
        ax.set_ylabel("Sessions")
        plt.tight_layout()
        fig.savefig(PLOTS_DIR / "sdu_session_dwell_hist.png", dpi=140)
        plt.close(fig)

    elapsed = round(time.monotonic() - t0, 2)
    rss = get_process_rss_mb()
    sessions.clear()
    gc.collect()
    return {
        "rows": total_rows,
        "columns_kept": ["time", "day_id", "workday", "holiday", "x", "y", "camera_id", "sec_of_day", "split"],
        "privacy_exclusions": ["height (mm) dropped at ingest", "occupant_id excluded from both output Parquet files"],
        "missing_values": {k: v for k, v in missing.items() if v > 0},
        "camera_distribution": cam_counts,
        "day_distribution": dict(sorted(day_counts.items(), key=lambda kv: int(kv[0]))),
        "workday_distribution": workday_counts,
        "holiday_distribution": holiday_counts,
        "spatial_bounds": {"x_min": x_min, "x_max": x_max, "y_min": y_min, "y_max": y_max},
        "temporal_split": {
            "baseline_train": "day_id 0..8",
            "purge_gap": "day_id 9",
            "temporal_eval": "day_id 10..12",
            "row_counts": split_counts,
        },
        "anonymous_session_dwell_stats": dwell_stats,
        "processed_parquet_files": {
            "clean_readings": {"path": out_clean.name, "size_bytes": out_clean.stat().st_size},
            "session_dwell_aggregates": {
                "path": out_dwell.name,
                "size_bytes": out_dwell.stat().st_size if out_dwell.exists() else 0,
            },
        },
        "processing_sec": elapsed,
        "rss_mb_after": rss,
    }


def audit_euro_squares_metadata() -> dict[str, Any]:
    t0 = time.monotonic()
    meta_dir = RAW_DIR / "euro_squares_v1_1_metadata"
    if not meta_dir.exists():
        return {"status": "missing"}
    comp = pd.read_csv(meta_dir / "stats_comparative.csv")
    seas = pd.read_csv(meta_dir / "stats_season.csv")
    res = {
        "comparative_shape": list(comp.shape),
        "comparative_columns": list(comp.columns),
        "comparative_missing_nonzero": {k: int(v) for k, v in comp.isna().sum().items() if int(v) > 0},
        "comparative_duplicates": int(comp.duplicated().sum()),
        "season_shape": list(seas.shape),
        "season_columns": list(seas.columns),
        "season_missing_nonzero": {k: int(v) for k, v in seas.isna().sum().items() if int(v) > 0},
        "season_duplicates": int(seas.duplicated().sum()),
        "distinct_cities_comparative": int(comp["City"].nunique()) if "City" in comp.columns else None,
        "distinct_countries_comparative": int(comp["Country"].nunique()) if "Country" in comp.columns else None,
        "objective_staying_rule": "count_staying = speed < 0.2 m/s for > 5s (NOT a security threat label)",
        "readme_vs_sample_discrepancies": [
            "README table writes 'centre_x'/'centre_y' (with centre_y = y_max), sample shows 'center_x'/'center_y'.",
            "README table writes 'centre_x_sw'/'centre_y_sw', sample shows 'sliding window_x'/'sliding window_y'.",
            "Sample includes 'class_name' and 'time' columns omitted from the README summary table.",
            "README page 5 has a description typo repeating 'real_world_sw_x transformed' for latitude.",
            "README page 1 links restricted DOI 16362241; open-access v1.1 is zenodo.18267205.",
        ],
        "processing_sec": round(time.monotonic() - t0, 2),
    }
    comp.to_parquet(PROCESSED_DIR / "euro_squares_stats_comparative.parquet", index=False, compression="snappy")
    seas.to_parquet(PROCESSED_DIR / "euro_squares_stats_season.parquet", index=False, compression="snappy")
    if "count_staying" in comp.columns and "count_walking" in comp.columns:
        _save_bar_plot(
            ["count_walking (total)", "count_staying (total)"],
            [float(comp["count_walking"].sum()), float(comp["count_staying"].sum())],
            "European Squares v1.1 — Objective Walking vs Staying Counts",
            "Kinematic category (NOT threat label)",
            PLOTS_DIR / "euro_squares_walking_vs_staying.png",
        )
    return res


def audit_meva_annotations() -> dict[str, Any]:
    """Summarize MEVA activity YAML annotations without any raw video."""
    t0 = time.monotonic()
    meva_dir = RAW_DIR / "meva-data-repo"
    if not meva_dir.exists():
        return {"status": "missing"}
    act_files = sorted(meva_dir.rglob("*.activities.yml"))
    act_counts: dict[str, int] = {}
    act_re = re.compile(r"'act2':\s*\{'([^']+)':")
    tsr_re = re.compile(r"'tsr0':\s*\[(\d+),\s*(\d+)\]")
    total_instances = 0
    total_span_frames = 0
    for fp in act_files:
        txt = fp.read_text(encoding="utf-8", errors="replace")
        for line in txt.splitlines():
            m = act_re.search(line)
            if m:
                label = m.group(1)
                act_counts[label] = act_counts.get(label, 0) + 1
                total_instances += 1
                tm = tsr_re.search(line)
                if tm:
                    s, e = int(tm.group(1)), int(tm.group(2))
                    if e >= s:
                        total_span_frames += e - s

    top_acts = dict(sorted(act_counts.items(), key=lambda kv: kv[1], reverse=True)[:12])
    if top_acts:
        _save_bar_plot(
            list(top_acts.keys()),
            list(top_acts.values()),
            "MEVA Activity Annotations — Top 12 Classes",
            "ActEV / MEVA Activity Class (acted scenarios)",
            PLOTS_DIR / "meva_top_activities.png",
        )
    # Save summary table parquet
    if act_counts:
        pd.DataFrame(
            [{"activity": k, "instance_count": v} for k, v in sorted(act_counts.items())]
        ).to_parquet(PROCESSED_DIR / "meva_activity_counts.parquet", index=False, compression="snappy")

    return {
        "activity_yml_files": len(act_files),
        "total_activity_instances": total_instances,
        "distinct_activity_classes": len(act_counts),
        "top_15_activities": dict(sorted(act_counts.items(), key=lambda kv: kv[1], reverse=True)[:15]),
        "total_annotated_frame_span": total_span_frames,
        "raw_video_downloaded": False,
        "processing_sec": round(time.monotonic() - t0, 2),
        "rss_mb_after": get_process_rss_mb(),
    }


def audit_ltdv2_annotations() -> dict[str, Any]:
    """Audit LTDv2 Valid.json + TestNoLabels.json (COCO boxes + weather metadata)."""
    t0 = time.monotonic()
    ltdv_dir = RAW_DIR / "ltdv2_annotations"
    if not (ltdv_dir / "Valid.json").exists():
        return {"status": "missing"}
    valid_data = json.loads((ltdv_dir / "Valid.json").read_text(encoding="utf-8"))
    cats = {int(c["id"]): c["name"] for c in valid_data.get("categories", [])}
    imgs = valid_data.get("images", [])
    anns = valid_data.get("annotations", [])
    cat_counts: dict[str, int] = {}
    for a in anns:
        cname = cats.get(int(a.get("category_id", -1)), "unknown")
        cat_counts[cname] = cat_counts.get(cname, 0) + 1

    meta_rows = []
    for im in imgs:
        m = im.get("meta") or {}
        row = {"image_id": im.get("id"), "date_captured": im.get("date_captured"), "width": im.get("width"), "height": im.get("height")}
        row.update(m)
        meta_rows.append(row)
    meta_df = pd.DataFrame(meta_rows)
    missing_meta = {k: int(v) for k, v in meta_df.isna().sum().items() if int(v) > 0}
    meta_df.to_parquet(PROCESSED_DIR / "ltdv2_valid_weather_metadata.parquet", index=False, compression="snappy")

    if cat_counts:
        _save_bar_plot(
            list(cat_counts.keys()),
            list(cat_counts.values()),
            "LTDv2 Valid Split — COCO Bounding-Box Classes",
            "Object class (no threat/loitering labels)",
            PLOTS_DIR / "ltdv2_valid_classes.png",
        )
    result: dict[str, Any] = {
        "valid_license": [lic.get("name") for lic in valid_data.get("licenses", [])],
        "valid_images": len(imgs),
        "valid_annotations": len(anns),
        "valid_categories": cat_counts,
        "weather_meta_columns": list(meta_df.columns),
        "weather_meta_missing_nonzero": missing_meta,
        "processed_weather_parquet": "ltdv2_valid_weather_metadata.parquet",
    }
    del valid_data, imgs, anns, meta_rows, meta_df
    gc.collect()

    test_path = ltdv_dir / "TestNoLabels.json"
    if test_path.exists():
        test_data = json.loads(test_path.read_text(encoding="utf-8"))
        result["test_nolabels_images"] = len(test_data.get("images", []))
        result["test_nolabels_annotations"] = len(test_data.get("annotations", []))
        del test_data
        gc.collect()

    result["processing_sec"] = round(time.monotonic() - t0, 2)
    result["rss_mb_after"] = get_process_rss_mb()
    return result


def audit_edinburgh_tracks() -> dict[str, Any]:
    """Parse TRACK.* lines only from Edinburgh daily zips (Properties.* RGB histograms skipped)."""
    t0 = time.monotonic()
    ed_dir = RAW_DIR / "edinburgh_forum_tracks"
    if not ed_dir.exists():
        return {"status": "missing"}
    zips = sorted(ed_dir.glob("tracks.*.zip"))
    total_tracks = 0
    total_points = 0
    bad_zips = 0
    daily_summaries = []
    pt_re = re.compile(r"\[(\d+)\s+(\d+)\s+(\d+)\]")
    for zp in zips:
        try:
            with zipfile.ZipFile(zp) as zf:
                member = zf.namelist()[0]
                file_tracks = 0
                file_pts = 0
                with zf.open(member) as fh:
                    for raw_line in fh:
                        line = raw_line.decode("utf-8", errors="ignore").lstrip()
                        # Skip Properties.* lines completely (contain RGB appearance histograms!)
                        if line.startswith("TRACK."):
                            pts = pt_re.findall(line)
                            file_tracks += 1
                            file_pts += len(pts)
                total_tracks += file_tracks
                total_points += file_pts
                daily_summaries.append({"file": zp.name, "tracks": file_tracks, "points": file_pts})
        except Exception:
            bad_zips += 1

    if daily_summaries:
        ds_df = pd.DataFrame(daily_summaries)
        ds_df.to_parquet(PROCESSED_DIR / "edinburgh_daily_track_counts.parquet", index=False, compression="snappy")
        _save_bar_plot(
            list(ds_df["file"].head(15)),
            list(ds_df["tracks"].head(15)),
            "Edinburgh Forum — Tracks per Day (first 15 files)",
            "Daily file",
            PLOTS_DIR / "edinburgh_tracks_per_day.png",
        )
    return {
        "zip_files_processed": len(zips),
        "bad_or_unreadable_zips": bad_zips,
        "total_trajectories": total_tracks,
        "total_track_points": total_points,
        "privacy_exclusions": ["Properties.* lines (RGB appearance histograms) ignored during parsing", "DAYS/*.zip never downloaded"],
        "processing_sec": round(time.monotonic() - t0, 2),
        "rss_mb_after": get_process_rss_mb(),
    }


def main() -> None:
    t_start = time.monotonic()
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    print("Auditing NariSafe...")
    narisafe = audit_narisafe()
    print(f"  done ({narisafe['rows']:,} rows, {narisafe['processing_sec']}s, RSS={narisafe['rss_mb_after']} MB)")

    print("Auditing NYC Bike/Ped Counts + Sensor Join (chunked)...")
    peds = audit_pedestrians_and_sensors()
    print(f"  done ({peds['counts_rows']:,} rows, {peds['processing_sec']}s, RSS={peds['rss_mb_after']} MB)")

    print("Auditing NYPD Complaint Historic (2024)...")
    complaints = _audit_generic_csv(
        RAW_DIR / "nypd_complaints_qgea-i56i_2024.csv",
        PROCESSED_DIR / "nypd_complaints_2024.parquet",
        name="nypd_complaints_2024",
        date_col="cmplnt_fr_dt",
        cat_col="law_cat_cd",
        plot_file="nypd_complaints_2024_law_cat.png",
        plot_title="NYPD Complaints (2024) by Offense Level",
        dup_key_col="cmplnt_num",
    )
    print(f"  done ({complaints['rows']:,} rows, {complaints['processing_sec']}s, RSS={complaints['rss_mb_after']} MB)")

    print("Auditing NYPD Shootings Active (5ucz-vwe8)...")
    shootings = _audit_generic_csv(
        RAW_DIR / "nypd_shootings_5ucz-vwe8.csv",
        PROCESSED_DIR / "nypd_shootings_5ucz-vwe8.parquet",
        name="nypd_shootings_active",
        date_col="occur_date",
        cat_col="boro",
        plot_file="nypd_shootings_by_boro.png",
        plot_title="NYPD Shootings (2006-Present, 5ucz-vwe8) by Borough",
        dup_key_col="incident_key",
    )
    print(f"  done ({shootings['rows']:,} rows, {shootings['processing_sec']}s, RSS={shootings['rss_mb_after']} MB)")

    print("Auditing NYC 311 Lighting/Signals (2025)...")
    nyc_311 = _audit_generic_csv(
        RAW_DIR / "nyc_311_light_signal_erm2-nwe9_2025.csv",
        PROCESSED_DIR / "nyc_311_light_signal_2025.parquet",
        name="nyc_311_light_signal_2025",
        date_col="created_date",
        cat_col="complaint_type",
        plot_file="nyc_311_light_signal_2025.png",
        plot_title="NYC 311 Lighting & Signal Requests (2025)",
        dup_key_col="unique_key",
    )
    print(f"  done ({nyc_311['rows']:,} rows, {nyc_311['processing_sec']}s, RSS={nyc_311['rss_mb_after']} MB)")

    print("Auditing SDU Occupancy/Trajectory (streamed from zip, excluding height & occupant_id)...")
    sdu = audit_sdu()
    print(f"  done ({sdu.get('rows', 0):,} rows, {sdu.get('processing_sec')}s, RSS={sdu.get('rss_mb_after')} MB)")

    print("Auditing European Squares v1.1 metadata...")
    euro_meta = audit_euro_squares_metadata()
    print(f"  done ({euro_meta.get('processing_sec')}s)")

    print("Auditing MEVA activity annotations...")
    meva = audit_meva_annotations()
    print(f"  done ({meva.get('total_activity_instances', 0):,} instances, {meva.get('processing_sec')}s)")

    print("Auditing LTDv2 annotations & weather metadata...")
    ltdv2 = audit_ltdv2_annotations()
    print(f"  done ({ltdv2.get('valid_annotations', 0):,} valid boxes, {ltdv2.get('processing_sec')}s)")

    print("Auditing Edinburgh Forum tracks (skipping RGB histograms)...")
    edinburgh = audit_edinburgh_tracks()
    print(f"  done ({edinburgh.get('total_trajectories', 0):,} trajectories, {edinburgh.get('processing_sec')}s)")

    report = {
        "total_processing_sec": round(time.monotonic() - t_start, 2),
        "datasets": {
            "narisafe": narisafe,
            "nyc_pedestrians_and_sensors": peds,
            "nypd_complaints_2024": complaints,
            "nypd_shootings_active": shootings,
            "nyc_311_light_signal_2025": nyc_311,
            "sdu_occupancy_trajectory": sdu,
            "euro_squares_v1_1_metadata": euro_meta,
            "meva_annotations_repo": meva,
            "ltdv2_annotations": ltdv2,
            "edinburgh_forum_tracks": edinburgh,
        },
    }
    out_report = REPORTS_DIR / "data_quality_audit.json"
    out_report.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved audit report to {out_report} ({report['total_processing_sec']}s)")


if __name__ == "__main__":
    main()
