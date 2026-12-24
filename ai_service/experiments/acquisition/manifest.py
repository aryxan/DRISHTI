"""Provenance manifest helpers and SHA-256 checksums for Phase 4B datasets."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

MANIFEST_SCHEMA_VERSION = "1.0"

# Demographic / individual-level columns that MUST never enter DRISHTI research extracts.
EXCLUDED_DEMOGRAPHIC_COLUMNS: frozenset[str] = frozenset(
    {
        "susp_age_group",
        "susp_race",
        "susp_sex",
        "vic_age_group",
        "vic_race",
        "vic_sex",
        "perp_age_group",
        "perp_sex",
        "perp_race",
    }
)


def utcnow_iso() -> str:
    """Return timezone-aware UTC ISO-8601 timestamp."""
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def assert_no_demographic_columns(columns: list[str], dataset_name: str) -> None:
    """Fail fast if any demographic or individual-level column is selected."""
    lowered = {c.lower() for c in columns}
    overlap = sorted(lowered & EXCLUDED_DEMOGRAPHIC_COLUMNS)
    if overlap:
        raise ValueError(
            f"Privacy policy violation for {dataset_name}: "
            f"excluded demographic columns {overlap} must not be acquired."
        )


def load_manifest(manifest_path: Path) -> dict[str, Any]:
    """Load an existing manifest JSON or initialize a blank one."""
    if manifest_path.exists():
        return json.loads(manifest_path.read_text(encoding="utf-8"))
    return {
        "manifest_schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": utcnow_iso(),
        "datasets": {},
    }


def record_dataset_entry(
    manifest_path: Path,
    *,
    dataset_key: str,
    dataset_name: str,
    official_source_url: str,
    query_or_download_url: str,
    dataset_version: str,
    license_name: str,
    query_filters: dict[str, Any],
    selected_columns: list[str],
    time_coverage: str,
    record_count: int | None,
    file_path: Path | None,
    preprocessing_version: str,
    known_limitations: list[str],
    status: str = "acquired",
) -> dict[str, Any]:
    """Create or update one dataset provenance entry and persist atomically."""
    assert_no_demographic_columns(selected_columns, dataset_name)
    manifest = load_manifest(manifest_path)

    file_size_bytes: int | None = None
    checksum: str | None = None
    rel_path: str | None = None
    if file_path is not None and file_path.exists():
        file_size_bytes = file_path.stat().st_size
        checksum = sha256_file(file_path)
        rel_path = file_path.name

    entry: dict[str, Any] = {
        "dataset_name": dataset_name,
        "status": status,
        "official_source_url": official_source_url,
        "query_or_download_url": query_or_download_url,
        "dataset_version": dataset_version,
        "license": license_name,
        "acquired_at": utcnow_iso(),
        "query_filters": query_filters,
        "selected_columns": selected_columns,
        "time_coverage": time_coverage,
        "record_count": record_count,
        "file_name": rel_path,
        "file_size_bytes": file_size_bytes,
        "sha256": checksum,
        "preprocessing_version": preprocessing_version,
        "known_limitations": known_limitations,
    }
    manifest["generated_at"] = utcnow_iso()
    manifest["datasets"][dataset_key] = entry
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = manifest_path.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tmp_path.replace(manifest_path)
    return entry
