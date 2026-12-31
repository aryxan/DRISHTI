# DRISHTI — Dynamic Real-Time Intelligence & Surveillance for Holistic Threat Identification

**Link:** https://drishticommand.vercel.app/command-center |
**Team NETRAVYUH** | *SEVA FIRST Innovation Challenge 2026* | *Thapar Institute of Engineering & Technology (TIET)*  
**Faculty Mentor:** Dr. Suresh Raikwar (Professor, CSE, TIET)

---

## 1. Problem Statement & Vision

National security, border/coastal perimeters, and critical infrastructure generate massive volumes of CCTV/RTSP video. Traditional surveillance systems provide isolated video feeds and basic motion alerts, forcing operators to manually review hours of footage without cross-camera correlation or contextual intelligence.

**DRISHTI** bridges this gap through a **Detect → Alert → Investigate → Respond** pipeline that unifies:
1. **Computer Vision (`CV/`)** — Real-time person detection, multi-object tracking, and behavioral anomaly detection.
2. **Secure Intelligence Core (`app/`)** — Zero-trust FastAPI backend with JWT RBAC, immutable audit trails, strict evidence validation, and WebSocket alerting.
3. **Explainable Local AI (`ai_service/`)** — Deterministic policy-based threat scoring paired with local Ollama (`qwen3` non-thinking mode, `v1.4` prompt) summaries, location resolution, and OSINT context fusion.
4. **Unified Multi-Portal Frontend (`frontend_member_1/command-center/`)** — Houses **Command Centre** (live WebRTC WHEP feeds, tactical Leaflet map, real-time incident queue), **AI Investigation Portal** (`src/ai/`, OSINT correlation & forensic timeline), and **Security Auditor** (RBAC user management, paged login/audit search, runtime monitoring, and dedicated Email tab) behind a post-login **Portal Chooser**.

> **Human-in-the-Loop Guarantee:** AI assists operators with explainable prioritization and summaries — it **never** makes autonomous enforcement decisions.

---

## 2. System Architecture & Data Flow

```text
┌────────────────────────┐      POST /api/v1/events/ingest       ┌───────────────────────────────┐
│   CV Pipeline (CV/)    │ ────────────────────────────────────▶ │   DRISHTI FastAPI Core (app/) │
│  YOLO11n + ByteTrack   │      POST /api/v1/events/{id}/evidence│   PostgreSQL/Neon + WebSocket │
└────────────────────────┘                                       └──────────────┬────────────────┘
                                                                                │ POST /analyze
┌────────────────────────┐      WebRTC (MediaMTX WHEP)                          ▼
│  Command Center UI     │ ◀──────────────────────────────────── ┌───────────────────────────────┐
│  React + Leaflet + WS  │ ◀──── WSS /ws/alerts + REST API ───── │  AI Microservice (ai_service/)│
└────────────────────────┘                                       │  Threat Engine + Ollama LLM   │
                                                                 └───────────────────────────────┘
```

### Key Modules
| Directory | Responsibility |
| :--- | :--- |
| `app/` | FastAPI backend, async SQLAlchemy (`incidents`, `audit_logs`, `camera_quarantines`, `evidence_blobs`, `security_users`, `email_delivery_logs`, `direct_email_threads`, `direct_email_replies`), JWT RBAC, WebSocket hub |
| `ai_service/` | Deterministic `threat_engine.py`, `feature_builder.py`, `location_resolver.py`, `osint_wrapper.py`, `v1.0–v1.4` prompts, local Ollama client (`qwen3`), and offline `experiments/` |
| `CV/` | YOLO11n + ByteTrack tracking, perimeter loitering/proximity/breach detection, SHA-256 evidence hashing |
| `frontend_member_1/command-center/` | React + TypeScript + Tailwind + Leaflet + MediaMTX WHEP WebRTC player, unified Command Centre, AI Investigation Portal (`src/ai/`), and Security Auditor (`AuditorTools.tsx`) |
| `contracts/openapi.json` | Canonical OpenAPI 3.1 contract snapshot locked by CI tests |
| `scripts/` | Dev/staging JWT minting (`mint_tokens.py`, `generate_mate_handoff.py`), SQL migrations (`scripts/sql/`) |

---

## 3. Cybersecurity & Zero-Trust Guardrails

- **5-Role RBAC (`app/security.py`):** `"admin"`, `"operator"`, `"analyst"`, `"viewer"`, `"system"`.
- **Privacy Boundary (`app/schemas.py`):** Strictly behavioral analytics — rejects biometric, facial-recognition, Aadhaar, watchlist, or raw-frame keys (`face_embedding`, `biometrics`, `aadhaar`, `frame_base64`, etc.) with `422 Unprocessable Entity`.
- **Strict Evidence Media Enforcement (`POST /api/v1/events/{event_id}/evidence`):**
  - Allows **only** verified JPEG, PNG, WebP, MP4, and WebM (max `15 MB`).
  - Blocks `.php`, `.phtml`, `.phar`, `.sh`, `.py`, `.js`, `.html`, `.svg`, `.exe`, double extensions (`shell.php.jpg`), embedded `<?php` / `<script` payloads, and MIME/magic-byte mismatches (`415 Unsupported Media Type`).
- **Network Attack Containment:** `POST /api/v1/security/cameras/quarantine` isolates compromised camera nodes while keeping the wider grid operational.
- **Mandatory Security Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store` on all HTTP responses.
- **Mandatory Authenticator 2FA & Instant Session Revocation:** First-time users enroll Google or Microsoft Authenticator (TOTP RFC 6238) before entering any portal, with Email OTP fallback if their phone is unavailable. Revoking a user immediately pushes `session_revoked` over `/ws/alerts` and terminates active sessions.
- **Mandatory Human Review (`human_review_required: true`):** Enforced whenever `threat_score >= 70.0`, `confidence < 0.6`, or on any AI timeout/fallback.

---

## 4. Core API Endpoints

| Endpoint | Method | Allowed Roles | Purpose |
| :--- | :--- | :--- | :--- |
| `/health` | `GET` | Public | Backend liveness check |
| `/api/v1/events/ingest` | `POST` | `system`, `admin` | Idempotent CV event ingestion + AI enrichment |
| `/api/v1/events/{event_id}/evidence` | `POST` / `GET` | `system`,`admin` / all roles | Strict image/video evidence upload & authenticated retrieval |
| `/api/v1/events/{event_id}/acknowledge` | `POST` | `admin`, `operator`, `analyst` | Acknowledge event/incident & broadcast over `/ws/alerts` |
| `/api/v1/incidents` | `GET` | `admin`, `operator`, `analyst`, `viewer` | List behavioral incidents & AI analysis |
| `/api/v1/incidents/{incident_id}/status` | `POST` | `admin`, `operator`, `analyst` | Update incident status (`open`, `acknowledged`, `investigating`, `resolved`, `review`) |
| `/api/v1/ai/analyze` | `POST` | `admin`, `operator`, `analyst`, `system` | Trigger/re-run AI enrichment via `AI_SERVICE_URL/analyze` |
| `/api/v1/cameras/{camera_id}/frame` | `POST` / `GET` | `system`,`admin`,`operator` / all roles | Live camera JPEG frame relay |
| `/api/v1/security/cameras/quarantine` | `POST` | `admin`, `operator` | Quarantine a camera node & log audit trail |
| `/api/v1/security/emails` | `POST` | `admin`, `analyst` | Send unboxed direct emails via Google Mail macro to all approved users or a specific user |
| `/api/v1/security/email-usage` | `GET` | `admin`, `analyst` | Daily email quota usage (`X / 100`) across OTP, resets, portal access, and direct emails |
| `/api/v1/auth/totp/setup` & `/confirm` | `POST` | Authenticated | Provision and verify Google/Microsoft Authenticator TOTP |
| `/ws/alerts` | `WS` | Valid JWT (browser subprotocol or Authorization header) | Real-time `incident_created`, `incident_updated`, `frame_update`, `camera_quarantined`, `session_revoked` |

### Canonical Service Contracts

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

### Dashboard sign-in and password changes

- **Stay signed in for 3 days** is selected by default. On shared computers, clear it to keep access in the current tab for up to eight hours. Explicit sign-out ends the browser session and its OTP exemption.
- A remembered browser exchanges an HttpOnly cookie and session ID at `POST /api/v1/auth/session` for a fresh access token. The server enforces the 72-hour deadline from the original OTP. If cookies are blocked, sign in with the password again. The device token can skip OTP only until that same deadline.
- Password resets require their own email code. For an auditor change, request a code at `POST /api/v1/security/users/{user_id}/password-otp` and include `challenge_id` and `otp_code` with the credentials update. Changing the password invalidates all browser sessions and outstanding challenges for that user.
- Deploy the API before the UI. Startup creates `browser_sessions`. Existing dashboard users must sign in again once. Use HTTPS, `ENVIRONMENT=production`, a stable JWT secret, configured OTP webhook credentials, and the frontend origin in `CORS_ORIGINS`. Forward cookies and WebSocket subprotocols through any proxy. Development codes must never be enabled in production.

---

## 5. Quickstart

### Backend (`app/`)
```bash
cp .env.example .env   # Configure DATABASE_URL (Neon/SQLite) & strong JWT_SECRET_KEY (>= 16 chars)
pip install -r requirements.txt
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pytest -v
```
*(If using Neon/PostgreSQL, run [scripts/sql/001_add_evidence_blobs.sql](scripts/sql/001_add_evidence_blobs.sql) in the Neon SQL Editor or let `init_db()` create tables on startup.)*

### Local AI Service (`ai_service/`)
```bash
cp ai_service/.env.example ai_service/.env   # Set OLLAMA_MODEL=qwen3:4b (or qwen3:8b)
ollama pull qwen3:4b
python3 -m uvicorn ai_service.main:app --host 127.0.0.1 --port 8001
```

### Command Center UI (`frontend_member_1/command-center/`)
```bash
cd frontend_member_1/command-center
npm install
npm run dev
```

---

## 6. Datasets & Model Benchmarks

Offline research (`ai_service/experiments/`) is strictly isolated from runtime scoring, with zero demographic/biometric columns and SHA-256 provenance tracking (`ai_service/experiments/reports/manifest.json`):

| Dataset | Purpose & Notes | Source |
| :--- | :--- | :--- |
| **NariSafe Risk Awareness Dataset** | Proxy risk classification (`72,030` frozen test rows, zero city overlap): **XGBoost** `acc=0.8897`, `ECE=0.0358`; **Random Forest** `acc=0.8834`, `PR-AUC=0.9204` | [Hugging Face](https://huggingface.co/datasets/avnisinghal001/narisafe-risk-awareness-dataset) |
| **European Squares v1.1** | Public-space crowd & scene metadata (`CC-BY-4.0`, 39 European squares) | [Zenodo (DOI: 10.5281/zenodo.18267205)](https://doi.org/10.5281/zenodo.18267205) |
| **MOT17** | Multi-object tracking & trajectory evaluation | [MOTChallenge](https://motchallenge.net/data/MOT17/) |
| **AI City Challenge** | Multi-camera traffic & surveillance benchmarks | [AI City Challenge](https://www.aicitychallenge.org/) |
| **NYC Open Data (Sensors & Public Safety)** | Unsupervised Isolation Forest temporal/dwell stability (`mean pairwise Spearman > 0.94`) | [NYC Pedestrian Sensors](https://data.cityofnewyork.us/Transportation/Bicycle-and-Pedestrian-Count-Sensors/6up2-gnw8) · [NYPD Historic](https://data.cityofnewyork.us/Public-Safety/NYPD-Complaint-Data-Historic/qgea-i56i) |
| **Runtime `threat_engine` Benchmark** | 200-event synthetic CV evaluation: **ROC-AUC `0.9601`**, mean analysis confidence `0.6486` | `ai_service/threat_engine.py` |

---

## 7. Prior Art, Patents & IPR Potential

- **Referenced Prior Art Patents:**
  - *Smart Skynet Application Platform* — `CN103269355A`
  - *Facial-Recognition Skynet* — `CN106412502A`
- **DRISHTI Differentiation & IPR Potential:**
  - **Cyber-Resilient Attack Containment:** Zero-trust camera authentication with per-camera network quarantine isolating compromised devices without disrupting the wider surveillance grid.
  - **Cross-Camera Behavioral Correlation:** Correlates behavioral events, timestamps, zones, and OSINT context without requiring invasive biometric/facial-recognition lock-in.
  - **Retrofit-Ready Architecture:** Works over existing IP/RTSP CCTV, mobile edge nodes (WebRTC/WHEP), drones, and body cameras.

---

## 8. Team NETRAVYUH

| Member | GitHub | Role & Responsibilities |
| :--- | :--- | :--- |
| **Aryan Gupta** | `aryxan` | **Team Leader** — Cybersecurity, FastAPI Backend, RBAC, Network Security & System Integration |
| **Diamond Taneja** | `tanejadiamond-cpu` | **Computer Vision & OpenCV** — YOLO11, ByteTrack, Loitering/Intrusion & Evidence Hashing |
| **Dhairya Gumbhir** | `gumbhirdhairya-rgb` | **AI/ML & OSINT** — Local Ollama Inference, Deterministic Threat Scoring & Experiments |
| **Balgopal Rai Singh** | `gopal12390` | **Frontend — Command Center** — Live Cameras, WebRTC/WHEP, Geospatial Map & Live Alerts |
| **Anish Vaddan** | — | **Team Member** — Research & System Support |
