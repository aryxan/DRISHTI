"""Safe, atomic, traversal-proof PDF report store for DRISHTI /ai_service (Phase 26).

- Sanitizes incident IDs strictly (no `..`, `/`, `\\`, or arbitrary paths).
- Verifies `.resolve()` containment inside the configured reports directory.
- Writes atomically via temp file + `os.replace` (safe under duplicate/concurrent calls).
- Stores companion JSON metadata (SHA-256 + timestamp + model/policy version) for audit.
- Never logs raw sensitive incident report contents.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def sanitize_report_filename(incident_id: str) -> str:
    """Return a deterministic, safe PDF stem strictly preventing path traversal."""
    raw = (incident_id or "").strip()
    if _SAFE_ID_RE.fullmatch(raw) and ".." not in raw:
        return raw
    # Hash unsafe identifiers so no path separators or control chars can escape
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"incident-{digest}"


class PDFReportStore:
    """Containment-checked local storage for generated DRISHTI incident PDFs."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, filename: str) -> Path:
        candidate = (self.base_dir / filename).resolve()
        try:
            candidate.relative_to(self.base_dir)
        except ValueError as exc:
            raise ValueError(f"Unsafe report path blocked: {filename}") from exc
        return candidate

    def save_report(
        self,
        *,
        incident_id: str,
        pdf_bytes: bytes,
        model_name: str,
        prompt_version: str,
        policy_version: str,
        response_json: dict[str, Any] | None = None,
        audit_record: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Atomically persist PDF bytes and audit metadata; returns safe summary dict."""
        if not pdf_bytes.startswith(b"%PDF-"):
            raise ValueError("Refusing to store invalid non-PDF bytes.")
        stem = sanitize_report_filename(incident_id)
        pdf_path = self._resolve_safe_path(f"{stem}.pdf")
        meta_path = self._resolve_safe_path(f"{stem}.meta.json")
        pdf_sha = hashlib.sha256(pdf_bytes).hexdigest()

        # Idempotent skip if identical PDF already stored
        if pdf_path.exists() and meta_path.exists():
            try:
                existing = json.loads(meta_path.read_text(encoding="utf-8"))
                if existing.get("pdf_sha256") == pdf_sha:
                    return existing
            except (OSError, ValueError):
                pass

        tmp_pdf = self._resolve_safe_path(f".{stem}.{os.getpid()}.tmp.pdf")
        tmp_meta = self._resolve_safe_path(f".{stem}.{os.getpid()}.tmp.json")
        meta: dict[str, Any] = {
            "incident_id": incident_id,
            "filename": pdf_path.name,
            "size_bytes": len(pdf_bytes),
            "pdf_sha256": pdf_sha,
            "model_name": model_name,
            "system_prompt_version": prompt_version,
            "scoring_policy_version": policy_version,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "response_sha256": (
                hashlib.sha256(json.dumps(response_json, sort_keys=True).encode("utf-8")).hexdigest()
                if response_json is not None
                else None
            ),
            "audit_record": audit_record,
        }
        try:
            tmp_pdf.write_bytes(pdf_bytes)
            os.replace(tmp_pdf, pdf_path)
            tmp_meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")
            os.replace(tmp_meta, meta_path)
        finally:
            for p in (tmp_pdf, tmp_meta):
                if p.exists():
                    try:
                        p.unlink()
                    except OSError:
                        pass
        return meta

    def get_report_path(self, incident_id: str) -> Path | None:
        """Return safe resolved PDF path if present, else None (never traverses)."""
        stem = sanitize_report_filename(incident_id)
        path = self._resolve_safe_path(f"{stem}.pdf")
        return path if path.is_file() else None
