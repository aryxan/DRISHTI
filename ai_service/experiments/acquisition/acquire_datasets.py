"""Resumable, checkpointed, privacy-safe dataset acquisition for Phase 4B.

All raw outputs are written strictly inside ``ai_service/data/raw/`` (gitignored).
Demographic columns (suspect/victim/perpetrator age, race, sex) are excluded
at the API ``$select`` query layer so they are never downloaded or stored.
"""

import argparse
import csv
import json
from pathlib import Path
import sys
import time
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.experiments.acquisition.manifest import (  # noqa: E402
    assert_no_demographic_columns,
    record_dataset_entry,
)

AI_ROOT = REPO_ROOT / "ai_service"
RAW_DIR = AI_ROOT / "data" / "raw"
CHECKPOINT_DIR = AI_ROOT / "data" / "interim" / "checkpoints"
MANIFEST_PATH = AI_ROOT / "experiments" / "reports" / "manifest.json"
PREPROCESSING_VERSION = "phase4b-v1.0"

# Non-identifying column selections (all demographic/individual fields excluded).
NYPD_COMPLAINT_COLS = [
    "cmplnt_num",
    "cmplnt_fr_dt",
    "cmplnt_fr_tm",
    "rpt_dt",
    "addr_pct_cd",
    "ky_cd",
    "ofns_desc",
    "pd_cd",
    "pd_desc",
    "crm_atpt_cptd_cd",
    "law_cat_cd",
    "boro_nm",
    "loc_of_occur_desc",
    "prem_typ_desc",
    "juris_desc",
    "latitude",
    "longitude",
]

NYPD_SHOOTINGS_ACTIVE_COLS = [
    "incident_key",
    "occur_date",
    "occur_time",
    "boro",
    "loc_of_occur_desc",
    "precinct",
    "jurisdiction_code",
    "loc_classfctn_desc",
    "location_desc",
    "latitude",
    "longitude",
]

PED_COUNTS_COLS = [
    "sensor_id",
    "travelmode",
    "direction",
    "flowid",
    "flowname",
    "timestamp",
    "granularity",
    "counts",
    "status",
]

PED_SENSORS_COLS = [
    "id",
    "name",
    "lat",
    "lon",
    "firstdata",
    "lastdata",
    "granularity",
    "travelmodes",
    "directional",
    "hastimestampeddata",
    "hasweather",
    "counters_id",
    "counters_serial",
    "counters_installationdate",
    "counters_detachmentdate",
    "domain_name",
]

NYC_311_LIGHT_SIGNAL_COLS = [
    "unique_key",
    "created_date",
    "closed_date",
    "agency",
    "complaint_type",
    "descriptor",
    "descriptor_2",
    "location_type",
    "incident_zip",
    "borough",
    "community_board",
    "police_precinct",
    "status",
    "resolution_description",
    "latitude",
    "longitude",
]


def _request_with_retry(
    client: httpx.Client,
    url: str,
    params: dict[str, str] | None = None,
    *,
    max_retries: int = 5,
    base_sleep: float = 2.0,
) -> httpx.Response:
    """GET with exponential backoff for transient network errors / HTTP 429/5xx."""
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = client.get(url, params=params)
            if resp.status_code in (429, 500, 502, 503, 504):
                wait = base_sleep * (2 ** (attempt - 1))
                print(f"  [retry {attempt}/{max_retries}] HTTP {resp.status_code}, sleeping {wait:.1f}s")
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp
        except httpx.HTTPError as exc:
            last_exc = exc
            wait = base_sleep * (2 ** (attempt - 1))
            print(f"  [retry {attempt}/{max_retries}] {type(exc).__name__}, sleeping {wait:.1f}s")
            time.sleep(wait)
    raise RuntimeError(f"Failed GET {url} after {max_retries} retries: {last_exc}")


def _stream_download(url: str, dest: Path, *, timeout: float = 120.0) -> None:
    """Stream-download a binary/CSV file to disk without loading it into RAM."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  [skip] {dest.name} already exists ({dest.stat().st_size:,} bytes)")
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        with client.stream("GET", url) as resp:
            resp.raise_for_status()
            with tmp.open("wb") as fh:
                total = 0
                for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                    fh.write(chunk)
                    total += len(chunk)
    tmp.replace(dest)
    print(f"  [done] {dest.name} ({total:,} bytes)")


def _download_socrata_csv_paged(
    *,
    dataset_key: str,
    dataset_id: str,
    columns: list[str],
    where_clause: str | None,
    order_clause: str,
    out_csv: Path,
    page_size: int = 50000,
    max_rows: int | None = None,
    sleep_between_pages: float = 0.25,
) -> int:
    """Download a Socrata dataset page-by-page into CSV with resume checkpoints."""
    assert_no_demographic_columns(columns, dataset_key)
    CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    ckpt_path = CHECKPOINT_DIR / f"{dataset_key}.checkpoint.json"
    base_url = f"https://data.cityofnewyork.us/resource/{dataset_id}.csv"

    offset = 0
    rows_written = 0
    completed = False
    if ckpt_path.exists():
        ckpt = json.loads(ckpt_path.read_text(encoding="utf-8"))
        if ckpt.get("completed") and out_csv.exists():
            print(f"  [skip] {dataset_key} already completed ({ckpt['rows_written']:,} rows)")
            return int(ckpt["rows_written"])
        if out_csv.exists() and ckpt.get("where_clause") == where_clause:
            offset = int(ckpt["offset"])
            rows_written = int(ckpt["rows_written"])
            print(f"  [resume] {dataset_key} from offset={offset:,} rows_written={rows_written:,}")

    mode = "a" if offset > 0 and out_csv.exists() else "w"
    write_header = mode == "w"

    with httpx.Client(timeout=httpx.Timeout(connect=30.0, read=120.0, write=30.0, pool=30.0)) as client:
        with out_csv.open(mode, encoding="utf-8", newline="") as fh:
            while True:
                limit = page_size
                if max_rows is not None:
                    remaining = max_rows - rows_written
                    if remaining <= 0:
                        completed = True
                        break
                    limit = min(limit, remaining)

                params: dict[str, str] = {
                    "$select": ",".join(columns),
                    "$order": order_clause,
                    "$limit": str(limit),
                    "$offset": str(offset),
                }
                if where_clause:
                    params["$where"] = where_clause

                resp = _request_with_retry(client, base_url, params=params)
                lines = resp.text.splitlines()
                if len(lines) <= 1:
                    completed = True
                    break

                data_lines = lines[1:]
                if write_header:
                    fh.write(lines[0] + "\n")
                    write_header = False
                fh.write("\n".join(data_lines) + "\n")
                fh.flush()

                batch_n = len(data_lines)
                rows_written += batch_n
                offset += batch_n
                ckpt_path.write_text(
                    json.dumps(
                        {
                            "dataset_key": dataset_key,
                            "where_clause": where_clause,
                            "offset": offset,
                            "rows_written": rows_written,
                            "completed": False,
                        }
                    ),
                    encoding="utf-8",
                )
                print(f"  [{dataset_key}] +{batch_n:,} rows (total={rows_written:,})")
                if batch_n < limit:
                    completed = True
                    break
                time.sleep(sleep_between_pages)

    ckpt_path.write_text(
        json.dumps(
            {
                "dataset_key": dataset_key,
                "where_clause": where_clause,
                "offset": offset,
                "rows_written": rows_written,
                "completed": completed,
            }
        ),
        encoding="utf-8",
    )
    return rows_written


def _count_csv_rows(path: Path) -> int:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return max(0, sum(1 for _ in fh) - 1)


def acquire_narisafe() -> None:
    print("[A] Acquiring NariSafe Risk Awareness Dataset...")
    base = "https://huggingface.co/datasets/avnisinghal001/narisafe-risk-awareness-dataset/resolve/main"
    csv_path = RAW_DIR / "narisafe_ml_features.csv"
    cfg_path = RAW_DIR / "narisafe_feature_config.json"
    _stream_download(f"{base}/narisafe_ml_features.csv", csv_path, timeout=180.0)
    _stream_download(f"{base}/feature_config.json", cfg_path, timeout=60.0)

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        header = next(csv.reader(fh))
    rows = _count_csv_rows(csv_path)
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="narisafe",
        dataset_name="NariSafe Risk Awareness Dataset (full)",
        official_source_url="https://huggingface.co/datasets/avnisinghal001/narisafe-risk-awareness-dataset",
        query_or_download_url=f"{base}/narisafe_ml_features.csv",
        dataset_version="hf-main-2026-12",
        license_name="MIT License",
        query_filters={"file": "narisafe_ml_features.csv"},
        selected_columns=header,
        time_coverage="NCRB 2021-2023 city-level aggregates + OSM snapshot",
        record_count=rows,
        file_path=csv_path,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "risk_level target is a rule-based proxy label, NOT incident-level ground truth.",
            "risk_score directly generates risk_level and causes target leakage.",
            "Author README explicitly prohibits use for policing, individual risk scoring, or real-time prediction.",
            "City-level aggregates; not directly compatible with live camera CV events.",
        ],
    )


def acquire_ped_sensors() -> None:
    print("[C] Acquiring NYC Bicycle & Pedestrian Count Sensors (6up2-gnw8)...")
    out = RAW_DIR / "nyc_ped_sensors_6up2-gnw8.csv"
    rows = _download_socrata_csv_paged(
        dataset_key="nyc_ped_sensors",
        dataset_id="6up2-gnw8",
        columns=PED_SENSORS_COLS,
        where_clause=None,
        order_clause="id ASC",
        out_csv=out,
        page_size=5000,
    )
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="nyc_ped_sensors",
        dataset_name="NYC Bicycle and Pedestrian Count Sensors",
        official_source_url="https://data.cityofnewyork.us/Transportation/Bicycle-and-Pedestrian-Count-Sensors/6up2-gnw8",
        query_or_download_url="https://data.cityofnewyork.us/resource/6up2-gnw8.csv",
        dataset_version="socrata-6up2-gnw8",
        license_name="NYC Open Data Terms of Use (Public Domain)",
        query_filters={},
        selected_columns=PED_SENSORS_COLS,
        time_coverage="Master sensor metadata table (active + historical)",
        record_count=rows,
        file_path=out,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=["Metadata only; no threat or anomaly labels."],
    )


def acquire_ped_counts() -> None:
    print("[B] Acquiring NYC Bicycle & Pedestrian Counts (ct66-47at, coherent 2026-01 to 2026-06 window)...")
    out = RAW_DIR / "nyc_ped_counts_ct66-47at_2026H1.csv"
    where = "timestamp >= '2026-01-01T00:00:00' AND timestamp < '2026-07-01T00:00:00'"
    rows = _download_socrata_csv_paged(
        dataset_key="nyc_ped_counts",
        dataset_id="ct66-47at",
        columns=PED_COUNTS_COLS,
        where_clause=where,
        order_clause="timestamp ASC, sensor_id ASC, flowid ASC",
        out_csv=out,
        page_size=50000,
        max_rows=1_800_000,
        sleep_between_pages=0.2,
    )
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="nyc_ped_counts",
        dataset_name="NYC Bicycle and Pedestrian Counts (2026 H1 slice)",
        official_source_url="https://data.cityofnewyork.us/resource/ct66-47at.json",
        query_or_download_url="https://data.cityofnewyork.us/resource/ct66-47at.csv",
        dataset_version="socrata-ct66-47at-2026H1",
        license_name="NYC Open Data Terms of Use (Public Domain)",
        query_filters={"where": where, "max_rows": 1_800_000},
        selected_columns=PED_COUNTS_COLS,
        time_coverage="2026-01-01 to 2026-06-30 (bounded up to 1.8M rows)",
        record_count=rows,
        file_path=out,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "Automated flow counts only; no threat or anomaly ground-truth labels.",
            "Do NOT interpret counts or statistical outliers as individual dangerousness.",
        ],
    )


def acquire_nypd_complaints() -> None:
    print("[D] Acquiring NYPD Complaint Data Historic (qgea-i56i, 2024 non-identifying subset)...")
    out = RAW_DIR / "nypd_complaints_qgea-i56i_2024.csv"
    where = "cmplnt_fr_dt >= '2024-01-01T00:00:00' AND cmplnt_fr_dt < '2025-01-01T00:00:00'"
    rows = _download_socrata_csv_paged(
        dataset_key="nypd_complaints_2024",
        dataset_id="qgea-i56i",
        columns=NYPD_COMPLAINT_COLS,
        where_clause=where,
        order_clause="cmplnt_fr_dt ASC, cmplnt_num ASC",
        out_csv=out,
        page_size=50000,
        sleep_between_pages=0.25,
    )
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="nypd_complaints_2024",
        dataset_name="NYPD Complaint Data Historic (2024 non-demographic extract)",
        official_source_url="https://data.cityofnewyork.us/Public-Safety/NYPD-Complaint-Data-Historic/qgea-i56i",
        query_or_download_url="https://data.cityofnewyork.us/resource/qgea-i56i.csv",
        dataset_version="socrata-qgea-i56i-2024",
        license_name="NYC Open Data Terms of Use (Public Domain)",
        query_filters={"where": where, "demographics_excluded": True},
        selected_columns=NYPD_COMPLAINT_COLS,
        time_coverage="2024-01-01 to 2024-12-31",
        record_count=rows,
        file_path=out,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "Historical NYC reported complaints only; excluded susp_* and vic_* demographic columns at query layer.",
            "Independent contextual benchmark; NEVER link to live camera events or individual risk scores.",
        ],
    )


def acquire_nypd_shootings() -> None:
    print("[E] Acquiring active NYPD Shootings (2006-Present) incident table (5ucz-vwe8)...")
    out = RAW_DIR / "nypd_shootings_5ucz-vwe8.csv"
    rows = _download_socrata_csv_paged(
        dataset_key="nypd_shootings_active",
        dataset_id="5ucz-vwe8",
        columns=NYPD_SHOOTINGS_ACTIVE_COLS,
        where_clause=None,
        order_clause="occur_date ASC, incident_key ASC",
        out_csv=out,
        page_size=50000,
    )
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="nypd_shootings_active",
        dataset_name="NYPD Shootings (2006-Present) — Active Incident Table",
        official_source_url="https://data.cityofnewyork.us/Public-Safety/Shootings-2006-Present-/5ucz-vwe8",
        query_or_download_url="https://data.cityofnewyork.us/resource/5ucz-vwe8.csv",
        dataset_version="socrata-5ucz-vwe8",
        license_name="NYC Open Data Terms of Use (Public Domain)",
        query_filters={"note": "Replaces archived 833y-fsy8; excludes victim/offender tables pztn-9bne & gdk4-mbsv"},
        selected_columns=NYPD_SHOOTINGS_ACTIVE_COLS,
        time_coverage="2006-01-01 to latest quarterly release (2026)",
        record_count=rows,
        file_path=out,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "Incident-level NYC historical data only; companion offender/victim demographic tables intentionally NOT acquired.",
            "Independent historical research only; NEVER connect to runtime DRISHTI scoring.",
        ],
    )


def acquire_nyc_311_lighting() -> None:
    print("[F] Acquiring NYC 311 Street Light & Traffic Signal subset (erm2-nwe9, 2025)...")
    out = RAW_DIR / "nyc_311_light_signal_erm2-nwe9_2025.csv"
    where = (
        "(complaint_type='Street Light Condition' OR complaint_type='Traffic Signal Condition') "
        "AND created_date >= '2025-01-01T00:00:00' AND created_date < '2026-01-01T00:00:00'"
    )
    rows = _download_socrata_csv_paged(
        dataset_key="nyc_311_light_signal_2025",
        dataset_id="erm2-nwe9",
        columns=NYC_311_LIGHT_SIGNAL_COLS,
        where_clause=where,
        order_clause="created_date ASC, unique_key ASC",
        out_csv=out,
        page_size=50000,
    )
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="nyc_311_light_signal_2025",
        dataset_name="NYC 311 Street Light & Traffic Signal Requests (2025)",
        official_source_url="https://data.cityofnewyork.us/Social-Services/311-Service-Requests-from-2020-to-Present/erm2-nwe9",
        query_or_download_url="https://data.cityofnewyork.us/resource/erm2-nwe9.csv",
        dataset_version="socrata-erm2-nwe9-2025",
        license_name="NYC Open Data Terms of Use (Public Domain)",
        query_filters={"where": where},
        selected_columns=NYC_311_LIGHT_SIGNAL_COLS,
        time_coverage="2025-01-01 to 2025-12-31",
        record_count=rows,
        file_path=out,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "Service requests reflect resident/municipal reports, NOT direct illuminance measurements or threat evidence.",
            "Reporting bias exists across boroughs and times of day.",
        ],
    )


def register_deferred_video_datasets() -> None:
    """Record provenance entries for MOT17, CityFlowV2, and AI City 2021 (not downloaded)."""
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="mot17_deferred",
        dataset_name="MOT17 (CV team managed; no raw video downloaded in /ai_service)",
        official_source_url="https://motchallenge.net/data/MOT17/",
        query_or_download_url="https://motchallenge.net/data/MOT17/",
        dataset_version="MOT17",
        license_name="CC BY-NC-SA 3.0 (Non-commercial research, attribution, share-alike)",
        query_filters={"download_in_ai_service": False},
        selected_columns=[],
        time_coverage="14 sequences (7 train / 7 test), 11,235 frames",
        record_count=None,
        file_path=None,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "Awaiting structured CVEventIn JSON exports from Diamond (ByteTrack + behavioral events pending).",
            "gt.txt mark column is an evaluation flag, NOT calibrated event confidence; no threat labels.",
        ],
        status="deferred_awaiting_cv_export",
    )
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="cityflowv2_deferred",
        dataset_name="CityFlowV2 / AI City 2022 Track 1 (videos not downloaded)",
        official_source_url="https://www.aicitychallenge.org/",
        query_or_download_url="https://www.aicitychallenge.org/",
        dataset_version="AI City 2022 Track 1",
        license_name="AI City Challenge Data License (non-commercial research, portal agreement required)",
        query_filters={"download_in_ai_service": False},
        selected_columns=[],
        time_coverage="3.58 hours across 46 cameras / 16 intersections (US city)",
        record_count=None,
        file_path=None,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "Official standalone annotations-only download is NOT publicly unauthenticated; gated behind portal license agreement.",
            "Vehicle multi-camera tracking labels only; no pedestrian security-threat labels.",
        ],
        status="deferred_gated_portal",
    )
    record_dataset_entry(
        MANIFEST_PATH,
        dataset_key="aicity2021_track4_deferred",
        dataset_name="AI City 2021 Track 4 Traffic Anomaly (videos not downloaded)",
        official_source_url="https://www.aicitychallenge.org/",
        query_or_download_url="https://www.aicitychallenge.org/",
        dataset_version="AI City 2021 Track 4",
        license_name="AI City Challenge Data License (non-commercial research, portal agreement required)",
        query_filters={"download_in_ai_service": False},
        selected_columns=[],
        time_coverage="100 train + 150 test videos (~15 min each, ~410p, 30 fps)",
        record_count=None,
        file_path=None,
        preprocessing_version=PREPROCESSING_VERSION,
        known_limitations=[
            "Standalone anomaly timestamp files are gated behind portal agreement; top-team GitHub repos host code/format parsers, not official label dumps.",
            "Traffic crashes and stalled vehicles only — not pedestrian perimeter security.",
        ],
        status="deferred_gated_portal",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="DRISHTI Phase 4B resumable dataset acquisition")
    parser.add_argument(
        "--only",
        nargs="*",
        choices=["narisafe", "sensors", "counts", "complaints", "shootings", "311", "deferred"],
        help="Optional subset of datasets to acquire.",
    )
    args = parser.parse_args()
    targets = set(args.only) if args.only else {
        "narisafe", "sensors", "counts", "complaints", "shootings", "311", "deferred"
    }

    t0 = time.monotonic()
    if "narisafe" in targets:
        acquire_narisafe()
    if "sensors" in targets:
        acquire_ped_sensors()
    if "counts" in targets:
        acquire_ped_counts()
    if "complaints" in targets:
        acquire_nypd_complaints()
    if "shootings" in targets:
        acquire_nypd_shootings()
    if "311" in targets:
        acquire_nyc_311_lighting()
    if "deferred" in targets:
        register_deferred_video_datasets()
    print(f"Acquisition finished in {time.monotonic() - t0:.1f}s. Manifest: {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
