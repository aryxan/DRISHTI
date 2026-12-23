# DRISHTI (Team NetraVyuh) — Backend & Security Handoff

## 1. Service & Contract
- **OpenAPI Snapshot:** `contracts/openapi.json`
- **Local Base URL:** `http://127.0.0.1:8000`
- **WebSocket Hub:** `ws://127.0.0.1:8000/ws/alerts`
- **Security Headers (all HTTP responses):**
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Cache-Control: no-store`

## 2. Authentication & RBAC
All `/api/v1/*` endpoints require `Authorization: Bearer <JWT>`.
Required JWT claims:
- `sub`: caller identifier (e.g. `cv-edge-01`, `frontend-analyst-1`)
- `role`: one of `"admin"`, `"operator"`, `"analyst"`, `"viewer"`, `"system"`
- `iss`: `drishti-auth` (configurable via `JWT_ISSUER`)
- `aud`: `drishti-api` (configurable via `JWT_AUDIENCE`)
- `exp`: expiration Unix timestamp

| Endpoint | Allowed Roles | Canonical Status | Notes |
| --- | --- | --- | --- |
| `GET /health` | Public | `200` | Liveness check |
| `POST /api/v1/events/ingest` | `system`, `admin` | `201` | Idempotent by `event_id`; replays return `201` with `status: "duplicate"` and same `incident_id` |
| `POST /api/v1/ai/analyze` | `admin`, `operator`, `analyst`, `system` | `200` | Forwards to `AI_SERVICE_URL/analyze`; returns fallback (`human_review_required: true`) on timeout/error/bad schema |
| `GET /api/v1/incidents` | `admin`, `operator`, `analyst`, `viewer` | `200` | Paginated (`limit`, `offset`) |
| `POST /api/v1/security/cameras/quarantine` | `admin`, `operator` | `200` | Audits, calls stubbed network hook, broadcasts over `/ws/alerts` |

## 3. Team Integration Notes

### CV Pipeline (`system` role)
- Send behavioral events to `POST /api/v1/events/ingest` (`CVEventIn`).
- `evidence_sha256` must be a 64-character hex SHA-256 digest.
- **Privacy boundary:** Biometric, facial recognition, Aadhaar, watchlist, or raw video frame fields are rejected (`422`).

### AI / ML Service (`AI_SERVICE_URL/analyze`)
- Receives `AIAnalyzeRequest` (`incident_id`, `event_ids[]`, `osint_context[]`, `camera_context`, `requested_output[]`). Never receives raw video frames.
- Must return `AIAnalyzeResponse` (`incident_id`, `model_name`, `system_prompt_version`, `summary`, `explanation`, `recommended_review`, `threat_score` 0..100, `confidence` 0..1, `reason_codes[]`, `human_review_required`).
- Backend forces `human_review_required = true` whenever `threat_score >= 70.0`, `confidence < 0.6`, or the AI service times out / returns invalid JSON/schema.

### React Frontends (`viewer`, `analyst`, `operator`, `admin`)
- Mint dev JWTs with `python3 scripts/mint_tokens.py`.
- Connect to `WS /ws/alerts` for live JSON events (`type: "incident_created"` and `type: "camera_quarantined"`).

## 4. Connecting Remotely (Zero-VPN / Tunnel)
1. **Backend host:** Run `./scripts/start_remote_dev.sh` (binds FastAPI on `127.0.0.1:8000`) and expose **only** port `8000` via Cloudflare Quick Tunnel:
   ```bash
   cloudflared tunnel --url http://127.0.0.1:8000
   ```
   Never expose raw camera/RTSP ports or PostgreSQL (`5432`) through the tunnel.
2. **CORS & WebSocket origins:** Add your React frontend origin(s) (or tunnel origin) to `CORS_ORIGINS` in `.env` as a comma-separated list and restart Uvicorn.
3. **Teammate client configuration:**
   - **CV & AI/ML services:** Set API base URL to `https://<your-tunnel-subdomain>.trycloudflare.com`.
   - **React frontends:** Set REST base URL to `https://<your-tunnel-subdomain>.trycloudflare.com` and WebSocket URL to `wss://<your-tunnel-subdomain>.trycloudflare.com/ws/alerts`.
   - **Auth:** Include `Authorization: Bearer <role-jwt>` on all `/api/v1/*` requests.
