#!/usr/bin/env python3
"""Standalone Local Ops & Database Control Dashboard for DRISHTI (Port 9000).

Run independently of :8000:
    python3 -m uvicorn scripts.ops_dashboard:app --host 127.0.0.1 --port 9000
"""

from __future__ import annotations

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import hmac
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from typing import Any, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect, status
from fastapi.responses import HTMLResponse
import httpx
from pydantic import BaseModel
from sqlalchemy import delete, func, select

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.mint_tokens import load_dotenv_file  # noqa: E402

load_dotenv_file(ROOT_DIR / ".env")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{ROOT_DIR / 'drishti_local.db'}")
os.environ.setdefault("JWT_SECRET_KEY", "ops-dashboard-local-dev-placeholder-secret")

from app.db import (  # noqa: E402
    AuditLog,
    CameraQuarantine,
    Incident,
    close_db,
    get_engine,
    get_session_factory,
    init_db,
    utcnow,
    write_audit_log,
)

# LOCAL DEV-ONLY CREDENTIALS (never use in production)
DEV_OPS_USERNAME = "user"
DEV_OPS_PASSWORD = "admin"
SESSION_COOKIE_NAME = "drishti_ops_session"
SESSION_TTL_SECONDS = 8 * 3600
_SESSION_SECRET = secrets.token_bytes(32)
_PID_FILE = ROOT_DIR / ".ops_backend.pid"


class LoginRequest(BaseModel):
    username: str
    password: str


class BackendSupervisor:
    """Manages the local DRISHTI backend Uvicorn subprocess on 127.0.0.1:8000."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen[str] | None = None
        self._started_at: float | None = None
        self._logs: deque[str] = deque(maxlen=250)
        self._lock = threading.Lock()

    def _read_stream(self, proc: subprocess.Popen[str]) -> None:
        if proc.stdout is None:
            return
        for line in proc.stdout:
            self._logs.append(line.rstrip("\n"))

    def is_running(self) -> bool:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return True
            if self._proc is not None and self._proc.poll() is not None:
                self._proc = None
                self._started_at = None
                _PID_FILE.unlink(missing_ok=True)
            return False

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                return {"status": "already_running", "pid": self._proc.pid}
            cmd = [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ]
            self._logs.append(f"[ops] starting: {' '.join(cmd)}")
            proc = subprocess.Popen(
                cmd,
                cwd=str(ROOT_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            self._proc = proc
            self._started_at = time.time()
            _PID_FILE.write_text(str(proc.pid), encoding="utf-8")
            threading.Thread(target=self._read_stream, args=(proc,), daemon=True).start()
            return {"status": "started", "pid": proc.pid}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._proc = None
                self._started_at = None
                _PID_FILE.unlink(missing_ok=True)
                return {"status": "already_stopped"}
            pid = self._proc.pid
            self._logs.append(f"[ops] stopping pid={pid}...")
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=2.0)
            self._proc = None
            self._started_at = None
            _PID_FILE.unlink(missing_ok=True)
            self._logs.append(f"[ops] stopped pid={pid}")
            return {"status": "stopped", "pid": pid}

    def status_snapshot(self) -> dict[str, Any]:
        running = self.is_running()
        pid = self._proc.pid if running and self._proc else None
        uptime = round(time.time() - self._started_at, 1) if running and self._started_at else 0.0
        return {
            "running": running,
            "pid": pid,
            "uptime_sec": uptime,
            "logs": list(self._logs)[-80:],
        }


supervisor = BackendSupervisor()


def _sign_session(username: str, exp: int) -> str:
    payload = f"{username}:{exp}"
    sig = hmac.new(_SESSION_SECRET, payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


def _verify_session(token: str | None) -> str | None:
    if not token:
        return None
    parts = token.split(":")
    if len(parts) != 3:
        return None
    username, exp_str, sig = parts
    try:
        exp = int(exp_str)
    except ValueError:
        return None
    if exp < int(time.time()):
        return None
    expected = hmac.new(
        _SESSION_SECRET, f"{username}:{exp}".encode("utf-8"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    return username


def require_ops_user(request: Request) -> str:
    """Require valid signed ops session cookie."""
    user = _verify_session(request.cookies.get(SESSION_COOKIE_NAME))
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ops dashboard authentication required.",
        )
    return user


async def _collect_snapshot() -> dict[str, Any]:
    """Collect live backend status, /health ping, DB counts, and recent rows."""
    proc_info = supervisor.status_snapshot()
    health_ok = False
    health_payload: dict[str, Any] | str = "unreachable"
    try:
        async with httpx.AsyncClient(timeout=0.8) as client:
            resp = await client.get("http://127.0.0.1:8000/health")
            health_ok = resp.status_code == 200
            health_payload = resp.json()
    except Exception:
        health_ok = False

    engine = get_engine()
    async with get_session_factory()() as session:
        inc_count = await session.scalar(select(func.count()).select_from(Incident)) or 0
        audit_count = await session.scalar(select(func.count()).select_from(AuditLog)) or 0
        quar_count = await session.scalar(select(func.count()).select_from(CameraQuarantine)) or 0

        incidents = [
            {
                "id": r.id,
                "event_id": r.event_id,
                "camera_id": r.camera_id,
                "event_type": r.event_type,
                "zone_id": r.zone_id,
                "confidence": r.confidence,
                "threat_score": r.threat_score,
                "human_review_required": r.human_review_required,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in (
                await session.scalars(select(Incident).order_by(Incident.created_at.desc()).limit(25))
            ).all()
        ]
        audits = [
            {
                "id": r.id,
                "actor_sub": r.actor_sub,
                "actor_role": r.actor_role,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "outcome": r.outcome,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in (
                await session.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(25))
            ).all()
        ]
        quarantines = [
            {
                "id": r.id,
                "camera_id": r.camera_id,
                "reason": r.reason,
                "quarantined_by": r.quarantined_by,
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in (
                await session.scalars(
                    select(CameraQuarantine).order_by(CameraQuarantine.id.desc()).limit(25)
                )
            ).all()
        ]

    return {
        "backend": {
            **proc_info,
            "health_ok": health_ok,
            "health": health_payload,
            "db_dialect": engine.dialect.name,
        },
        "counts": {
            "incidents": inc_count,
            "audit_logs": audit_count,
            "camera_quarantines": quar_count,
        },
        "tables": {
            "incidents": incidents,
            "audit_logs": audits,
            "camera_quarantines": quarantines,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    try:
        yield
    finally:
        supervisor.stop()
        await close_db()


app = FastAPI(title="DRISHTI Local Ops & DB Dashboard", version="0.1.0", lifespan=lifespan)


@app.post("/api/login")
async def login(payload: LoginRequest, response: Response) -> dict[str, str]:
    """Authenticate local dev user (user / admin)."""
    user_ok = hmac.compare_digest(payload.username, DEV_OPS_USERNAME)
    pass_ok = hmac.compare_digest(payload.password, DEV_OPS_PASSWORD)
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    exp = int(time.time()) + SESSION_TTL_SECONDS
    token = _sign_session(payload.username, exp)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=SESSION_TTL_SECONDS,
    )
    return {"status": "ok", "username": payload.username}


@app.post("/api/logout")
async def logout(response: Response) -> dict[str, str]:
    response.delete_cookie(SESSION_COOKIE_NAME)
    return {"status": "logged_out"}


@app.get("/api/me")
async def me(user: str = Depends(require_ops_user)) -> dict[str, str]:
    return {"username": user}


@app.get("/api/snapshot")
async def snapshot(_: str = Depends(require_ops_user)) -> dict[str, Any]:
    return await _collect_snapshot()


@app.post("/api/backend/start")
async def start_backend(_: str = Depends(require_ops_user)) -> dict[str, Any]:
    return supervisor.start()


@app.post("/api/backend/stop")
async def stop_backend(_: str = Depends(require_ops_user)) -> dict[str, Any]:
    return supervisor.stop()


@app.post("/api/db/inject-test-event")
async def inject_test_event(user: str = Depends(require_ops_user)) -> dict[str, Any]:
    """Insert a sample behavioral incident + audit row directly for local testing."""
    event_id = f"ops-test-{uuid4().hex[:8]}"
    async with get_session_factory()() as session:
        incident = Incident(
            event_id=event_id,
            camera_id="cam-ops-01",
            event_type="perimeter_loitering",
            timestamp=utcnow(),
            zone_id="zone-ops-test",
            duration_sec=25.0,
            confidence=0.88,
            evidence_uri=f"s3://drishti-evidence/ops/{event_id}.mp4",
            evidence_sha256="d" * 64,
            metadata_json={"source": "ops_dashboard"},
            human_review_required=False,
        )
        session.add(incident)
        await session.flush()
        await write_audit_log(
            session,
            actor_sub=f"ops:{user}",
            actor_role="admin",
            action="ops_inject_test_event",
            resource_type="incident",
            resource_id=incident.id,
            outcome="success",
            details={"event_id": event_id},
        )
        await session.commit()
        return {"status": "injected", "incident_id": incident.id, "event_id": event_id}


@app.delete("/api/db/{table}/{row_id}")
async def delete_row(
    table: Literal["incidents", "audit_logs", "camera_quarantines"],
    row_id: str,
    _: str = Depends(require_ops_user),
) -> dict[str, Any]:
    """Delete an individual test row from the selected table."""
    async with get_session_factory()() as session:
        if table == "incidents":
            res = await session.execute(delete(Incident).where(Incident.id == row_id))
        elif table == "audit_logs":
            res = await session.execute(delete(AuditLog).where(AuditLog.id == int(row_id)))
        else:
            res = await session.execute(
                delete(CameraQuarantine).where(CameraQuarantine.id == int(row_id))
            )
        await session.commit()
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Row not found.")
        return {"status": "deleted", "table": table, "id": row_id}


@app.post("/api/db/reset")
async def reset_db(_: str = Depends(require_ops_user)) -> dict[str, str]:
    """Clear all rows across incidents, audit_logs, and camera_quarantines."""
    async with get_session_factory()() as session:
        await session.execute(delete(Incident))
        await session.execute(delete(AuditLog))
        await session.execute(delete(CameraQuarantine))
        await session.commit()
    return {"status": "reset_complete"}


@app.websocket("/ws/live")
async def ws_live(websocket: WebSocket) -> None:
    """Stream real-time backend status, logs, and DB rows every 1.5s."""
    user = _verify_session(websocket.cookies.get(SESSION_COOKIE_NAME))
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    await websocket.accept()
    try:
        while True:
            await websocket.send_json(await _collect_snapshot())
            await asyncio.sleep(1.5)
    except (WebSocketDisconnect, Exception):
        return


_DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>DRISHTI Ops &amp; DB Control (:9000)</title>
  <style>
    :root {
      --bg: #0b0f14; --panel: #121821; --border: #222c3a; --text: #e6edf3;
      --muted: #8b949e; --ok: #2ea043; --warn: #d29922; --bad: #f85149; --accent: #388bfd;
    }
    * { box-sizing: border-box; font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; }
    body { margin: 0; background: var(--bg); color: var(--text); font-size: 14px; }
    .wrap { max-width: 1180px; margin: 0 auto; padding: 20px; }
    .card { background: var(--panel); border: 1px solid var(--border); border-radius: 8px; padding: 16px; margin-bottom: 16px; }
    .row { display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }
    .between { justify-content: space-between; }
    h1, h2, h3 { margin: 0 0 10px; font-weight: 600; }
    h1 { font-size: 18px; } h2 { font-size: 15px; color: var(--muted); }
    input { background: var(--bg); color: var(--text); border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px; }
    button { background: var(--accent); color: #fff; border: 0; border-radius: 6px; padding: 8px 12px; cursor: pointer; font-weight: 500; }
    button.ok { background: var(--ok); } button.bad { background: var(--bad); } button.ghost { background: #21262d; color: var(--text); }
    button:disabled { opacity: 0.5; cursor: not-allowed; }
    .pill { padding: 3px 8px; border-radius: 999px; font-size: 12px; font-weight: 600; background: #21262d; }
    .pill.on { background: rgba(46,160,67,.2); color: #56d364; }
    .pill.off { background: rgba(248,81,73,.2); color: #ff7b72; }
    pre { background: var(--bg); border: 1px solid var(--border); border-radius: 6px; padding: 10px; max-height: 200px; overflow: auto; font-size: 12px; margin: 0; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th, td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--border); }
    th { color: var(--muted); font-weight: 600; }
    .tabs button { margin-right: 6px; }
    .hidden { display: none; }
    .muted { color: var(--muted); font-size: 12px; }
  </style>
</head>
<body>
<div class="wrap">
  <div id="loginView" class="card" style="max-width:380px; margin:60px auto;">
    <h1>DRISHTI Local Ops Login</h1>
    <p class="muted">Dev-only local supervisor (<code>:9000</code>). Default: <code>user</code> / <code>admin</code></p>
    <form id="loginForm" class="row" style="flex-direction:column; align-items:stretch;">
      <input id="username" placeholder="Username" value="user" required />
      <input id="password" type="password" placeholder="Password" required />
      <button type="submit">Sign In</button>
      <div id="loginErr" class="muted" style="color:#ff7b72;"></div>
    </form>
  </div>

  <div id="appView" class="hidden">
    <div class="row between" style="margin-bottom:14px;">
      <div class="row">
        <h1 style="margin:0;">DRISHTI Ops &amp; DB Supervisor</h1>
        <span id="syncPill" class="pill">Connecting...</span>
      </div>
      <div class="row">
        <span class="muted">Signed in as <strong id="whoami">user</strong></span>
        <button class="ghost" onclick="logout()">Logout</button>
      </div>
    </div>

    <div class="card">
      <div class="row between">
        <div class="row">
          <strong>Backend (:8000)</strong>
          <span id="procPill" class="pill off">Stopped</span>
          <span id="healthPill" class="pill off">/health: down</span>
          <span class="muted">PID: <code id="pidVal">-</code></span>
          <span class="muted">Uptime: <code id="uptimeVal">0s</code></span>
          <span class="muted">DB Dialect: <code id="dialectVal">-</code></span>
        </div>
        <div class="row">
          <button class="ok" onclick="backendAction('start')">Start Backend</button>
          <button class="bad" onclick="backendAction('stop')">Stop Backend</button>
        </div>
      </div>
      <div style="margin-top:12px;">
        <h2>Live Backend Logs (stdout/stderr)</h2>
        <pre id="logsBox">(no logs yet)</pre>
      </div>
    </div>

    <div class="card">
      <div class="row between" style="margin-bottom:10px;">
        <div class="tabs">
          <button id="tab-incidents" onclick="setTab('incidents')">Incidents (<span id="cnt-incidents">0</span>)</button>
          <button id="tab-audit_logs" class="ghost" onclick="setTab('audit_logs')">Audit Logs (<span id="cnt-audit_logs">0</span>)</button>
          <button id="tab-camera_quarantines" class="ghost" onclick="setTab('camera_quarantines')">Quarantines (<span id="cnt-camera_quarantines">0</span>)</button>
        </div>
        <div class="row">
          <button class="ghost" onclick="injectTestEvent()">+ Inject Test Event</button>
          <button class="bad" onclick="resetDb()">Reset Local Dev DB</button>
        </div>
      </div>
      <div style="overflow-x:auto;">
        <table id="dataTable">
          <thead id="tableHead"></thead>
          <tbody id="tableBody"></tbody>
        </table>
      </div>
    </div>
  </div>
</div>

<script>
let currentTab = 'incidents';
let latestData = null;
let ws = null;

async function api(path, opts = {}) {
  const res = await fetch(path, { credentials: 'same-origin', ...opts });
  if (res.status === 401) { showLogin(); throw new Error('unauthorized'); }
  return res;
}

function showLogin() {
  if (ws) { ws.close(); ws = null; }
  document.getElementById('loginView').classList.remove('hidden');
  document.getElementById('appView').classList.add('hidden');
}

function showApp(user) {
  document.getElementById('whoami').textContent = user;
  document.getElementById('loginView').classList.add('hidden');
  document.getElementById('appView').classList.remove('hidden');
  connectWs();
}

document.getElementById('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  document.getElementById('loginErr').textContent = '';
  const username = document.getElementById('username').value;
  const password = document.getElementById('password').value;
  const res = await fetch('/api/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) {
    document.getElementById('loginErr').textContent = 'Invalid credentials (try user / admin)';
    return;
  }
  const data = await res.json();
  showApp(data.username);
});

async function logout() {
  await fetch('/api/logout', { method: 'POST', credentials: 'same-origin' });
  showLogin();
}

function connectWs() {
  if (ws) ws.close();
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${proto}//${location.host}/ws/live`);
  ws.onopen = () => {
    const p = document.getElementById('syncPill');
    p.textContent = 'Live Sync (WS)'; p.className = 'pill on';
  };
  ws.onmessage = (ev) => {
    latestData = JSON.parse(ev.data);
    render(latestData);
  };
  ws.onclose = () => {
    const p = document.getElementById('syncPill');
    p.textContent = 'Disconnected'; p.className = 'pill off';
  };
}

function render(data) {
  const b = data.backend;
  const procPill = document.getElementById('procPill');
  procPill.textContent = b.running ? 'Running' : 'Stopped';
  procPill.className = b.running ? 'pill on' : 'pill off';

  const healthPill = document.getElementById('healthPill');
  healthPill.textContent = b.health_ok ? '/health: ok' : '/health: down';
  healthPill.className = b.health_ok ? 'pill on' : 'pill off';

  document.getElementById('pidVal').textContent = b.pid ?? '-';
  document.getElementById('uptimeVal').textContent = `${b.uptime_sec}s`;
  document.getElementById('dialectVal').textContent = b.db_dialect;

  const logsBox = document.getElementById('logsBox');
  logsBox.textContent = b.logs.length ? b.logs.join('\\n') : '(no logs yet)';
  logsBox.scrollTop = logsBox.scrollHeight;

  for (const k of ['incidents', 'audit_logs', 'camera_quarantines']) {
    document.getElementById(`cnt-${k}`).textContent = data.counts[k];
  }
  renderTable();
}

function setTab(tab) {
  currentTab = tab;
  for (const k of ['incidents', 'audit_logs', 'camera_quarantines']) {
    document.getElementById(`tab-${k}`).className = k === tab ? '' : 'ghost';
  }
  renderTable();
}

function renderTable() {
  if (!latestData) return;
  const rows = latestData.tables[currentTab] || [];
  const head = document.getElementById('tableHead');
  const body = document.getElementById('tableBody');
  if (!rows.length) {
    head.innerHTML = '<tr><th>No rows in table</th></tr>';
    body.innerHTML = '';
    return;
  }
  const cols = Object.keys(rows[0]);
  head.innerHTML = '<tr>' + cols.map(c => `<th>${c}</th>`).join('') + '<th>Action</th></tr>';
  body.innerHTML = rows.map(r => {
    const cells = cols.map(c => `<td>${String(r[c] ?? '')}</td>`).join('');
    return `<tr>${cells}<td><button class="bad" style="padding:4px 8px;font-size:11px;" onclick="delRow('${currentTab}','${r.id}')">Delete</button></td></tr>`;
  }).join('');
}

async function backendAction(action) {
  await api(`/api/backend/${action}`, { method: 'POST' });
}

async function injectTestEvent() {
  await api('/api/db/inject-test-event', { method: 'POST' });
}

async function delRow(table, id) {
  await api(`/api/db/${table}/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

async function resetDb() {
  if (!confirm('Delete ALL rows from incidents, audit_logs, and camera_quarantines?')) return;
  await api('/api/db/reset', { method: 'POST' });
}

(async function init() {
  try {
    const res = await api('/api/me');
    const data = await res.json();
    showApp(data.username);
  } catch (_) {
    showLogin();
  }
})();
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
async def index() -> str:
    return _DASHBOARD_HTML


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("scripts.ops_dashboard:app", host="127.0.0.1", port=9000)
