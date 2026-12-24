"""Offline Phase 4C research feature preparation (dedup joins & objective proxies).

Keeps every dataset strictly independent. ZERO model training occurs here.
Does NOT block on European Squares 01.Trajectories.zip.
"""

import json
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[3]
PROCESSED = REPO_ROOT / "ai_service" / "data" / "processed"
REPORTS = REPO_ROOT / "ai_service" / "experiments" / "reports"


def prepare_nyc_dedup_sensor_features() -> dict:
    """Deduplicate 6up2-gnw8 sensor metadata BEFORE joining to ct66-47at counts."""
    counts = pd.read_parquet(PROCESSED / "nyc_ped_counts_2026H1.parquet")
    sensors = pd.read_parquet(PROCESSED / "nyc_ped_sensors_6up2-gnw8.parquet")

    before_rows = len(sensors)
    sensors_dedup = (
        sensors.sort_values("id")
        .drop_duplicates(subset=["id"], keep="first")
        .copy()
    )
    after_rows = len(sensors_dedup)
    assert sensors_dedup["id"].is_unique, "Deduplicated sensor IDs must be unique!"

    # Aggregate hourly per sensor & travelmode + baseline/eval split tag
    counts["hour_bucket"] = pd.to_datetime(counts["timestamp"]).dt.floor("h")
    hourly = (
        counts.groupby(["sensor_id", "travelmode", "split", "hour_bucket"], observed=True)["counts"]
        .sum()
        .reset_index()
    )
    joined = hourly.merge(
        sensors_dedup[["id", "name", "lat", "lon"]],
        left_on="sensor_id",
        right_on="id",
        how="left",
        validate="many_to_one",
    ).drop(columns=["id"])

    out_path = PROCESSED / "nyc_ped_hourly_dedup_joined.parquet"
    joined.to_parquet(out_path, index=False, compression="snappy")
    return {
        "sensors_before_dedup": int(before_rows),
        "sensors_after_dedup": int(after_rows),
        "duplicate_sensor_rows_removed": int(before_rows - after_rows),
        "hourly_joined_rows": int(len(joined)),
        "unmatched_after_join": int(joined["name"].isna().sum()),
        "validate_cardinality": "many_to_one_passed",
        "output_file": out_path.name,
        "output_size_bytes": int(out_path.stat().st_size),
    }


def prepare_sdu_occupancy_proxy() -> dict:
    """Compute objective per-camera/day/hour presence count proxies (no height, no occupant_id)."""
    sdu = pd.read_parquet(PROCESSED / "sdu_occupancy_clean_no_height_no_id.parquet")
    assert "height" not in sdu.columns, "Privacy violation: height must be absent!"
    assert "occupant_id" not in sdu.columns, "Privacy violation: occupant_id must be absent!"

    sdu["hour"] = (sdu["sec_of_day"] // 3600).astype("int16")
    # Note: reading count per hour is an objective activity-load proxy, NOT exact crowd_density!
    agg = (
        sdu.groupby(["day_id", "hour", "camera_id", "workday", "split"], observed=True)
        .size()
        .reset_index(name="reading_count_proxy")
    )
    out_path = PROCESSED / "sdu_hourly_activity_proxy.parquet"
    agg.to_parquet(out_path, index=False, compression="snappy")
    return {
        "rows": int(len(agg)),
        "columns": list(agg.columns),
        "caveat": "reading_count_proxy is raw sensor activity load, NOT exact crowd_density.",
        "output_file": out_path.name,
        "output_size_bytes": int(out_path.stat().st_size),
    }


def main() -> None:
    report = {
        "nyc_ped_dedup_hourly": prepare_nyc_dedup_sensor_features(),
        "sdu_hourly_activity_proxy": prepare_sdu_occupancy_proxy(),
    }
    out = REPORTS / "phase4c_research_features_summary.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
