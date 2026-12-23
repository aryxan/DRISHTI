# DRISHTI — Team NetraVyuh Backend & Security

> **Paste-Ready Integration Spec:** Any teammate (CV, AI/ML, Command UI, or Investigation UI) can paste this `README.md` directly into their AI coding agent to integrate with the DRISHTI backend without guessing schemas, endpoints, or security rules.

---

## 1. Architecture & Strict Zero-Trust / Privacy Guardrails

- **Behavioral Analytics Only:** DRISHTI tracks behavioral anomalies (loitering, perimeter proximity, zone breaches). **Facial recognition, biometric/identity tables, and Aadhaar/watchlist matching are strictly prohibited.** Any `metadata` or `camera_context` containing forbidden keys (`face_embedding`, `face_id`, `facial_recognition`, `biometric`, `biometrics`, `aadhaar`, `aadhaar_number`, `watchlist_match`, `raw_frame`, `raw_video`, `frame_base64`) is rejected with `422 Unprocessable Entity`.
- **No Raw Frames to LLMs:** Raw video frames or binary media are never sent to Ollama/LLMs. The AI service receives only structured `AIAnalyzeRequest` metadata and `osint_context[]`.
- **Mandatory Human-in-the-Loop (`human_review_required: true`):**
  - Forced `true` whenever `threat_score >= 70.0` (high/critical risk) or `confidence < 0.6` (low confidence).
  - Forced `true` on any AI service timeout, HTTP error, or invalid response schema (`AI_SERVICE_TIMEOUT`, `AI_INVALID_SCHEMA`, `AI_SERVICE_ERROR`).
- **RBAC Roles (Exact Set):** `"admin"`, `"operator"`, `"analyst"`, `"viewer"`, `"system"`.
- **Security Headers (All HTTP Responses):**
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Cache-Control: no-store`
- **Canonical OpenAPI Snapshot:** `contracts/openapi.json`

---

## 2. Quickstart (Local Development)

```bash
cd /home/mrrobot/.gemini/antigravity/scratch/DRISHTI

# 1. Configure environment (SQLite fallback works out of the box; set a strong JWT_SECRET_KEY)
cp .env.example .env

# 2. Start Mock AI Service (Terminal 1)
python3 -m uvicorn tests.mock_ai_service:app --host 127.0.0.1 --port 8001

# 3. Start DRISHTI Backend (Terminal 2)
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 4. Mint dev JWTs for all 5 RBAC roles & run smoke replay
python3 scripts/mint_tokens.py
python3 scripts/replay_events.py

# 5. Run full test suite
pytest -v
```

### Local Ops & Database Control Dashboard (Port 9000)
Run the standalone supervisor UI independently of `:8000` to start/stop the backend, stream logs, inspect live DB rows, inject test events, or reset the local dev DB:
```bash
python3 -m uvicorn scripts.ops_dashboard:app --host 127.0.0.1 --port 9000
```
Open `http://127.0.0.1:9000` and log in with local dev-only credentials: **Username** `user`, **Password** `admin`.

---

## 3. AGENT INTEGRATION CONTRACT

### A. CV Lane (`/cv`)
- **Role required:** `system` (or `admin`)
- **Endpoint:** `POST {BASE_URL}/api/v1/events/ingest`
- **Headers:**
  ```http
  Authorization: Bearer <system_jwt>
  Content-Type: application/json
  ```
- **Request Payload (`CVEventIn` — `extra="forbid"`):**
  ```json
  {
    "event_id": "evt-cam01-20261224-0001",
    "camera_id": "cam-gate-01",
    "event_type": "perimeter_loitering",
    "timestamp": "2026-12-24T01:00:00Z",
    "zone_id": "zone-north-gate",
    "duration_sec": 42.5,
    "confidence": 0.91,
    "evidence_uri": "s3://drishti-evidence/cam-gate-01/evt-0001.mp4",
    "evidence_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "metadata": {
      "track_count": 1,
      "posture": "standing"
    }
  }
  ```
- **Rules & Response:**
  - `evidence_sha256` **must** be a 64-character hex SHA-256 digest of the stored evidence artifact.
  - **Canonical HTTP Status:** `201 Created`.
  - **Idempotency:** Replaying the same `event_id` returns `201 Created` with `"status": "duplicate"` and the **same** `incident_id` (no duplicate incident created; audited as `event_ingest_duplicate`).

---

### B. AI / ML Lane (`/ai_service`)
- **Service URL configured on backend:** `AI_SERVICE_URL/analyze` (default `http://localhost:8001/analyze`)
- **Request Payload Received from Backend (`AIAnalyzeRequest`):**
  ```json
  {
    "incident_id": "3f9a1c2e-8b4d-4c1a-9f11-1234567890ab",
    "event_ids": ["evt-cam01-20261224-0001"],
    "osint_context": [
      {
        "source_id": "osint-01",
        "source_name": "Regional Advisory Feed",
        "retrieved_at": "2026-12-24T00:45:00Z",
        "reliability": 0.85,
        "summary": "Scheduled maintenance near North Gate."
      }
    ],
    "camera_context": {
      "camera_id": "cam-gate-01",
      "zone_id": "zone-north-gate"
    },
    "requested_output": ["summary", "threat_score", "reason_codes"]
  }
  ```
- **Exact JSON Response Required (`AIAnalyzeResponse` — `extra="forbid"`):**
  ```json
  {
    "incident_id": "3f9a1c2e-8b4d-4c1a-9f11-1234567890ab",
    "model_name": "drishti-behavioral-llm",
    "system_prompt_version": "v1.0",
    "summary": "Single individual loitering near north gate perimeter for 42.5s.",
    "explanation": "Duration exceeds 30s zone threshold; no corroborating OSINT threat.",
    "recommended_review": "Verify perimeter camera feed and guard patrol log.",
    "threat_score": 55.0,
    "confidence": 0.86,
    "reason_codes": ["ZONE_LOITERING", "PERIMETER_PROXIMITY"],
    "human_review_required": false
  }
  ```
- **Fallback Behavior:** If `AI_SERVICE_URL/analyze` times out (`AI_TIMEOUT_SECONDS`), returns HTTP >= 400, or fails strict Pydantic v2 validation, the backend returns a safe fallback `AIAnalyzeResponse` (`threat_score: 0.0`, `confidence: 0.0`, `human_review_required: true`, `reason_codes: ["AI_SERVICE_TIMEOUT" | "AI_INVALID_SCHEMA" | "AI_SERVICE_ERROR"]`) and writes an `audit_logs` row (`outcome: "fallback"`).

---

### C. Frontend Lanes (`/frontend-command` & `/frontend-investigation`)
- **Authentication:** Include `Authorization: Bearer <jwt>` on all `/api/v1/*` requests. Missing/invalid JWT returns `401`; insufficient role returns `403`.
- **RBAC Permissions Matrix:**
  | Endpoint | `admin` | `operator` | `analyst` | `viewer` | `system` |
  | --- | :---: | :---: | :---: | :---: | :---: |
  | `GET /health` | Public | Public | Public | Public | Public |
  | `POST /api/v1/events/ingest` | ✅ | ❌ | ❌ | ❌ | ✅ |
  | `POST /api/v1/ai/analyze` | ✅ | ✅ | ✅ | ❌ | ✅ |
  | `GET /api/v1/incidents` | ✅ | ✅ | ✅ | ✅ | ❌ |
  | `POST /api/v1/security/cameras/quarantine` | ✅ | ✅ | ❌ | ❌ | ❌ |
- **Live WebSocket (`WS {WS_URL}/ws/alerts`):**
  - **Origin Policy:** Browser WebSocket connections send an `Origin` header; that origin **must** be listed in `CORS_ORIGINS` (default: `http://localhost:3000`, `http://localhost:5173`, `http://127.0.0.1:3000`, `http://127.0.0.1:5173`), otherwise the handshake is closed with `1008`.
  - **Broadcast Event Shapes:**
    - `{"type": "incident_created", "incident_id": "...", "event_id": "...", "camera_id": "...", "event_type": "...", "zone_id": "...", "confidence": 0.91, "evidence_sha256": "...", "human_review_required": false, "timestamp": "..."}`
    - `{"type": "camera_quarantined", "camera_id": "...", "reason": "...", "quarantined_by": "...", "network_hook_status": "stub_enforced", "timestamp": "..."}`

---

## 4. Live Deployment & Teammate Integration Guide

### Live Production Endpoints (Render + Neon)
- **REST Base URL:** `https://drishti-backend-bihp.onrender.com`
- **WebSocket Alerts URL:** `wss://drishti-backend-bihp.onrender.com/ws/alerts`
- **Database:** Neon PostgreSQL (AWS Asia Pacific 1 - Singapore)
- **Interactive Docs:** `https://drishti-backend-bihp.onrender.com/docs` (Root `GET /` returns `200 OK` service metadata)

> **Cold-Start Notice:** The Render free tier sleeps after 15 minutes of inactivity. Before starting test runs or demos, wake the service by calling `GET https://drishti-backend-bihp.onrender.com/health` and allow ~30–50 seconds for the first response.

### Auth & Roles (`HTTPBearer`)
All `/api/v1/*` routes require:
```http
Authorization: Bearer <jwt>
```
- `system` / `admin` → `POST /api/v1/events/ingest`
- `admin` / `operator` / `analyst` / `system` → `POST /api/v1/ai/analyze`
- `admin` / `operator` / `analyst` / `viewer` → `GET /api/v1/incidents`
- `admin` / `operator` → `POST /api/v1/security/cameras/quarantine`

### Sample `curl` & WebSocket Commands

1. **Wake / Health Check**
   ```bash
   curl -s https://drishti-backend-bihp.onrender.com/health
   ```

2. **Ingest Behavioral CV Event (CV Lane — `system` JWT)**
   *(Note: `evidence_sha256` must be a 64-character hex digest; `confidence` must be `0.0`–`1.0`.)*
   ```bash
   curl -X POST https://drishti-backend-bihp.onrender.com/api/v1/events/ingest \
     -H "Authorization: Bearer $SYSTEM_JWT" \
     -H "Content-Type: application/json" \
     -d '{
       "event_id": "evt-cam01-0001",
       "camera_id": "cam-gate-01",
       "event_type": "perimeter_loitering",
       "timestamp": "2026-12-24T01:00:00Z",
       "zone_id": "zone-north-gate",
       "duration_sec": 42.5,
       "confidence": 0.91,
       "evidence_uri": "s3://drishti-evidence/cam-gate-01/evt-0001.mp4",
       "evidence_sha256": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
       "metadata": {"track_count": 1, "posture": "standing"}
     }'
   ```

3. **Request AI Analysis (AI/ML & Analyst Lane — `analyst`/`system` JWT)**
   ```bash
   curl -X POST https://drishti-backend-bihp.onrender.com/api/v1/ai/analyze \
     -H "Authorization: Bearer $ANALYST_JWT" \
     -H "Content-Type: application/json" \
     -d '{
       "incident_id": "<incident_id>",
       "event_ids": ["evt-cam01-0001"],
       "osint_context": [],
       "camera_context": {"camera_id": "cam-gate-01", "zone_id": "zone-north-gate"},
       "requested_output": ["summary", "threat_score", "reason_codes"]
     }'
   ```

4. **List Incidents with Pagination (Frontend Lane — `viewer`+ JWT)**
   ```bash
   curl -s "https://drishti-backend-bihp.onrender.com/api/v1/incidents?limit=25&offset=0" \
     -H "Authorization: Bearer $VIEWER_JWT"
   ```

5. **Quarantine Camera (Frontend/Operator Lane — `operator`/`admin` JWT)**
   ```bash
   curl -X POST https://drishti-backend-bihp.onrender.com/api/v1/security/cameras/quarantine \
     -H "Authorization: Bearer $OPERATOR_JWT" \
     -H "Content-Type: application/json" \
     -d '{"camera_id": "cam-gate-01", "reason": "Suspected feed tampering"}'
   ```

6. **Live Alerts WebSocket (Frontend Lane)**
   Connect to `wss://drishti-backend-bihp.onrender.com/ws/alerts` (browser `Origin` must be in `CORS_ORIGINS`).

### CORS & Local-Only Ops Reminder
- **Frontend Vercel / Tunnel Origins:** Add deployed Vercel URLs (e.g. `https://drishti-command.vercel.app`) to the `CORS_ORIGINS` environment variable on Render (comma-separated, no trailing slashes).
- **Local Ops Dashboard (`scripts/ops_dashboard.py` on `127.0.0.1:9000`):** Strictly local-only for development supervision and DB inspection; **never deploy or expose port `9000` publicly**.

---

## 5. Remote Tunnel Connection (Zero-VPN Local Host)

1. **Backend host:** Run `./scripts/start_remote_dev.sh` (or `--with-mock-ai`) and expose **only** `:8000`:
   ```bash
   cloudflared tunnel --url http://127.0.0.1:8000
   ```
   Never expose raw camera/RTSP ports or PostgreSQL (`5432`).
2. **Allow teammate frontend origins:** Add the React dev/hosted origin(s) to `CORS_ORIGINS` in `.env` (comma-separated) and restart `:8000`.
3. **Teammate client config:**
   ```env
   # Switch from local:
   # VITE_API_BASE_URL=http://127.0.0.1:8000
   # VITE_WS_URL=ws://127.0.0.1:8000/ws/alerts

   # To Render (or Cloudflare Tunnel):
   VITE_API_BASE_URL=https://drishti-backend-bihp.onrender.com
   VITE_WS_URL=wss://drishti-backend-bihp.onrender.com/ws/alerts
   ```
