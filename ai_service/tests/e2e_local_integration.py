"""Portable Phase 12A local end-to-end integration runner (manual / opt-in).

Starts:
- Live ``ai_service.main:app`` on ``127.0.0.1:8001`` (production default path;
  no test-only hooks enabled).
- Unmodified central backend ``app.main:app`` on ``127.0.0.1:8000`` backed by an
  isolated temporary SQLite database and an ephemeral per-run JWT secret.

Verifies:
- Health probes, JWT auth (401), RBAC (403), canonical CV event ingestion (201),
  duplicate idempotency, low-confidence human-review preservation, authenticated
  ``POST /api/v1/ai/analyze`` -> ``POST /analyze``, direct SQLite verification
  (``incidents.confidence`` vs ``ai_analysis_json``, ``evidence_sha256``,
  ``metadata``, ``threat_score``, ``human_review_required``), ``GET /api/v1/incidents``,
  and backend timeout / unreachable / invalid-schema fallback behavior.

Usage (from repository root):
    python ai_service/tests/e2e_local_integration.py \\
        --ai-python ai_service/.venv/Scripts/python.exe \\
        --backend-python <path-to-backend-venv-python>

Never sends production POST requests or writes secrets/databases into the repo.
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Any

import httpx
import jwt

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
JWT_ISSUER = "drishti-auth"
JWT_AUDIENCE = "drishti-api"


def _mint(secret: str, sub: str, role: str, *, exp_delta_sec: int = 600) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": sub,
        "role": role,
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=exp_delta_sec)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def _wait_health(url: str, timeout_s: float = 40.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    last_err = ""
    while time.monotonic() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code == 200:
                return r.json()
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.4)
    raise RuntimeError(f"Service at {url} did not become healthy within {timeout_s}s: {last_err}")


def _spawn_uvicorn(python_exe: Path, target: str, port: int, env_extra: dict[str, str]) -> subprocess.Popen:
    env = os.environ.copy()
    env.update(env_extra)
    return subprocess.Popen(
        [
            str(python_exe),
            "-m",
            "uvicorn",
            target,
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _stop_proc(proc: subprocess.Popen | None) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def run_e2e(ai_python: Path, backend_python: Path, out_path: Path | None) -> dict[str, Any]:
    jwt_secret = secrets.token_urlsafe(32)
    cv_doc = json.loads((REPO_ROOT / "ai_service" / "mocks" / "cv_events.json").read_text(encoding="utf-8"))
    cv_by_id = {s["scenario_id"]: s["payload"] for s in cv_doc["scenarios"]}
    ev_std = cv_by_id["cv_01_loitering_standard"]
    ev_low = next(s["payload"] for s in cv_doc["scenarios"] if s["payload"]["confidence"] < 0.6)

    with tempfile.TemporaryDirectory(prefix="drishti_e2e_") as tmp_dir:
        db_path = Path(tmp_dir) / "e2e_test.db"
        db_uri = f"sqlite+aiosqlite:///{db_path.as_posix()}"

        def _be_env(ai_url: str, ai_timeout: str = "5.0") -> dict[str, str]:
            return {
                "DATABASE_URL": db_uri,
                "JWT_SECRET_KEY": jwt_secret,
                "JWT_ALGORITHM": "HS256",
                "JWT_ISSUER": JWT_ISSUER,
                "JWT_AUDIENCE": JWT_AUDIENCE,
                "AI_SERVICE_URL": ai_url,
                "AI_TIMEOUT_SECONDS": ai_timeout,
                "AI_SYSTEM_PROMPT_VERSION": "v1.0",
            }

        ai_proc = be_proc = be_to_proc = be_down_proc = bad_ai_proc = be_bad_proc = None
        results: dict[str, Any] = {}
        try:
            ai_proc = _spawn_uvicorn(ai_python, "ai_service.main:app", 8001, {})
            results["ai_health"] = _wait_health("http://127.0.0.1:8001/health", timeout_s=45.0)

            be_proc = _spawn_uvicorn(backend_python, "app.main:app", 8000, _be_env("http://127.0.0.1:8001", "5.0"))
            results["be_health"] = _wait_health("http://127.0.0.1:8000/health", timeout_s=20.0)

            tok_sys = _mint(jwt_secret, "cv-edge-01", "system")
            tok_op = _mint(jwt_secret, "ops-analyst-01", "operator")
            tok_view = _mint(jwt_secret, "auditor-01", "viewer")
            tok_bad_sig = _mint(secrets.token_urlsafe(32), "cv-edge-01", "system")
            tok_expired = _mint(jwt_secret, "cv-edge-01", "system", exp_delta_sec=-120)

            with httpx.Client(base_url="http://127.0.0.1:8000", timeout=10.0) as c:
                results["auth_checks"] = {
                    "missing_jwt": c.post("/api/v1/events/ingest", json=ev_std).status_code,
                    "invalid_signature_jwt": c.post(
                        "/api/v1/events/ingest",
                        json=ev_std,
                        headers={"Authorization": f"Bearer {tok_bad_sig}"},
                    ).status_code,
                    "expired_jwt": c.post(
                        "/api/v1/events/ingest",
                        json=ev_std,
                        headers={"Authorization": f"Bearer {tok_expired}"},
                    ).status_code,
                }
                results["rbac_checks"] = {
                    "viewer_ingest": c.post(
                        "/api/v1/events/ingest",
                        json=ev_std,
                        headers={"Authorization": f"Bearer {tok_view}"},
                    ).status_code,
                    "operator_ingest": c.post(
                        "/api/v1/events/ingest",
                        json=ev_std,
                        headers={"Authorization": f"Bearer {tok_op}"},
                    ).status_code,
                    "viewer_analyze": c.post(
                        "/api/v1/ai/analyze",
                        json={"incident_id": "dummy", "event_ids": ["evt-1"]},
                        headers={"Authorization": f"Bearer {tok_view}"},
                    ).status_code,
                }

                r_ing1 = c.post("/api/v1/events/ingest", json=ev_std, headers={"Authorization": f"Bearer {tok_sys}"})
                d_ing1 = r_ing1.json()
                inc_id = d_ing1["incident_id"]

                r_dup = c.post("/api/v1/events/ingest", json=ev_std, headers={"Authorization": f"Bearer {tok_sys}"})
                d_dup = r_dup.json()

                r_low = c.post("/api/v1/events/ingest", json=ev_low, headers={"Authorization": f"Bearer {tok_sys}"})
                d_low = r_low.json()

                results["ingestion"] = {
                    "created_status_code": r_ing1.status_code,
                    "created_status": d_ing1["status"],
                    "duplicate_status_code": r_dup.status_code,
                    "duplicate_status": d_dup["status"],
                    "same_incident_id_on_duplicate": d_dup["incident_id"] == inc_id,
                    "low_conf_human_review_required": d_low["human_review_required"],
                }

                ai_req = {
                    "incident_id": inc_id,
                    "event_ids": [ev_std["event_id"]],
                    "osint_context": [
                        {
                            "source_id": "osint-e2e-01",
                            "source_name": "Synthetic Regional Advisory",
                            "retrieved_at": "2026-12-24T00:45:00Z",
                            "reliability": 0.85,
                            "summary": "Scheduled maintenance near North Gate.",
                        }
                    ],
                    "camera_context": {
                        "camera_id": ev_std["camera_id"],
                        "zone_id": ev_std["zone_id"],
                    },
                    "requested_output": ["summary", "threat_score", "reason_codes"],
                }
                t0 = time.monotonic()
                r_ai = c.post("/api/v1/ai/analyze", json=ai_req, headers={"Authorization": f"Bearer {tok_op}"})
                lat_ms = round((time.monotonic() - t0) * 1000.0, 2)
                d_ai = r_ai.json()
                results["ai_analyze_live"] = {
                    "http_status": r_ai.status_code,
                    "latency_ms": lat_ms,
                    "all_10_fields_present": len(d_ai) == 10,
                    "model_name": d_ai.get("model_name"),
                    "system_prompt_version": d_ai.get("system_prompt_version"),
                    "threat_score": d_ai.get("threat_score"),
                    "confidence": d_ai.get("confidence"),
                    "reason_codes": d_ai.get("reason_codes"),
                    "human_review_required": d_ai.get("human_review_required"),
                }

                r_list = c.get("/api/v1/incidents", headers={"Authorization": f"Bearer {tok_view}"})
                matched = next(row for row in r_list.json() if row["id"] == inc_id)
                results["incidents_api"] = {
                    "http_status": r_list.status_code,
                    "cv_confidence_preserved": matched["confidence"],
                    "threat_score": matched["threat_score"],
                    "human_review_required": matched["human_review_required"],
                    "ai_analysis_json_exposed_in_incident_out": "ai_analysis_json" in matched,
                }

            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            row_std = dict(conn.execute("SELECT * FROM incidents WHERE id = ?", (inc_id,)).fetchone())
            row_low = dict(conn.execute("SELECT * FROM incidents WHERE id = ?", (d_low["incident_id"],)).fetchone())
            conn.close()
            stored_ai = json.loads(row_std["ai_analysis_json"])
            results["db_persistence"] = {
                "incident_id_matches": row_std["id"] == inc_id == stored_ai["incident_id"],
                "cv_confidence_in_db": row_std["confidence"],
                "ai_confidence_in_json": stored_ai["confidence"],
                "evidence_sha256_matches": row_std["evidence_sha256"] == ev_std["evidence_sha256"].lower(),
                "metadata_preserved": json.loads(row_std["metadata"]) == ev_std["metadata"],
                "threat_score_in_db": row_std["threat_score"],
                "human_review_required_in_db": bool(row_std["human_review_required"]),
                "ai_analysis_json_field_count": len(stored_ai),
                "low_conf_cv_confidence_in_db": row_low["confidence"],
                "low_conf_human_review_in_db": bool(row_low["human_review_required"]),
            }

            be_to_proc = _spawn_uvicorn(backend_python, "app.main:app", 8002, _be_env("http://127.0.0.1:8001", "0.05"))
            _wait_health("http://127.0.0.1:8002/health", timeout_s=20.0)
            with httpx.Client(base_url="http://127.0.0.1:8002", timeout=10.0) as c:
                r_to = c.post("/api/v1/ai/analyze", json=ai_req, headers={"Authorization": f"Bearer {tok_op}"})
                results["backend_timeout_fallback"] = {
                    "http_status": r_to.status_code,
                    "reason_codes": r_to.json()["reason_codes"],
                    "human_review_required": r_to.json()["human_review_required"],
                }
            _stop_proc(be_to_proc)
            be_to_proc = None

            be_down_proc = _spawn_uvicorn(backend_python, "app.main:app", 8003, _be_env("http://127.0.0.1:19999", "2.0"))
            _wait_health("http://127.0.0.1:8003/health", timeout_s=20.0)
            with httpx.Client(base_url="http://127.0.0.1:8003", timeout=10.0) as c:
                r_dn = c.post("/api/v1/ai/analyze", json=ai_req, headers={"Authorization": f"Bearer {tok_op}"})
                results["ai_unreachable_fallback"] = {
                    "http_status": r_dn.status_code,
                    "reason_codes": r_dn.json()["reason_codes"],
                    "human_review_required": r_dn.json()["human_review_required"],
                }
            _stop_proc(be_down_proc)
            be_down_proc = None

            bad_ai_proc = subprocess.Popen(
                [
                    str(backend_python),
                    "-c",
                    "from fastapi import FastAPI; import uvicorn; a=FastAPI(); a.post('/analyze')(lambda: {'bad': 'schema', 'threat_score': 'nan'}); uvicorn.run(a, host='127.0.0.1', port=8009, log_level='error')",
                ],
                cwd=str(REPO_ROOT),
            )
            time.sleep(1.5)
            be_bad_proc = _spawn_uvicorn(backend_python, "app.main:app", 8004, _be_env("http://127.0.0.1:8009", "2.0"))
            _wait_health("http://127.0.0.1:8004/health", timeout_s=20.0)
            with httpx.Client(base_url="http://127.0.0.1:8004", timeout=10.0) as c:
                r_bad = c.post("/api/v1/ai/analyze", json=ai_req, headers={"Authorization": f"Bearer {tok_op}"})
                results["ai_invalid_schema_fallback"] = {
                    "http_status": r_bad.status_code,
                    "reason_codes": r_bad.json()["reason_codes"],
                    "human_review_required": r_bad.json()["human_review_required"],
                }

            conn = sqlite3.connect(str(db_path))
            conn.row_factory = sqlite3.Row
            results["audit_trail"] = [
                {"action": r["action"], "outcome": r["outcome"]}
                for r in conn.execute("SELECT action, outcome FROM audit_logs ORDER BY id").fetchall()
            ]
            conn.close()
        finally:
            for proc in (be_bad_proc, bad_ai_proc, be_down_proc, be_to_proc, be_proc, ai_proc):
                _stop_proc(proc)

    if out_path is not None:
        out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local DRISHTI Phase 12A E2E integration check.")
    parser.add_argument("--ai-python", type=Path, default=Path(sys.executable))
    parser.add_argument("--backend-python", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    res = run_e2e(args.ai_python.resolve(), args.backend_python.resolve(), args.out)
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
