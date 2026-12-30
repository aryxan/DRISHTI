# DRISHTI — AI/ML & OSINT Intelligence Service (`/ai_service`)

Behavioral incident analysis microservice for **DRISHTI** (Team NETRAVYUH, SEVA First Innovation Challenge 2026). Integrates with the central FastAPI backend over `POST /analyze` (default local address: `http://127.0.0.1:8001/analyze`).

## Scope & Guardrails

- Strictly scoped to `/ai_service` (backend, CV, frontend, and shared contracts are read-only references).
- Behavioral analytics only — no facial recognition, biometrics, Aadhaar/watchlist matching, demographic profiling, or raw video processing by LLMs.
- Deterministic, explainable weighted scoring (`threat_engine.py`, `provisional-v0.1` uncalibrated weights) is kept strictly separate from local Ollama text generation (`ollama_client.py`) and offline ML research (`experiments/`).
- Mandatory `human_review_required: true` when `threat_score >= 70.0`, `confidence < 0.6`, CV observations are missing, `event_type` is unrecognized, or any validation/model/timeout error occurs.
- Zero secrets, `.env` files, virtual environments, databases, datasets, plots, or model binaries committed to Git.

## Architecture & Module Layout

| File | Responsibility |
| :--- | :--- |
| `config.py` | Typed Pydantic Settings (`AIServiceSettings`) loaded from env / local `.env` |
| `schemas.py` | Canonical `CVEventIn`, `OSINTContextItem`, `AIAnalyzeRequest`, `AIAnalyzeResponse` (`extra="forbid"`, recursive privacy guard, strict `bool`/non-finite rejection on reliability) |
| `osint_wrapper.py` | Provenance preservation, duplicate/conflict detection, untrusted-data fencing, instruction-pattern hints |
| `feature_builder.py` | Operational 12-feature mapping from `CVEventIn` + strict `AIAnalyzeRequest` adapter (never infers from opaque `event_ids`; requires verified event association + FOV overlap + time window for multi-camera corroboration) |
| `threat_engine.py` | Deterministic weighted review-priority scoring (`0.0..100.0`, provisional uncalibrated weights), distinct `analysis_completeness_score` vs `cv_detection_confidence` vs `analysis_confidence` |
| `prompts/v1_0.py` | Versioned grounded system prompt (`v1.0`, retained for auditability/rollback) |
| `prompts/v1_1.py` | Compact grounded system prompt (`v1.1`, active runtime default — cuts prompt tokens ~66% and output tokens ~49% while retaining all safety/grounding rules) |
| `prompt_builder.py` | Structured prompt builder (`v1.0` full & `v1.1` deduplicated compact) separating trusted instructions from escaped untrusted OSINT data |
| `ollama_client.py` | Async HTTPX client for localhost-only Ollama `/api/chat` structured JSON output (`num_predict=350`, per-call `timeout_seconds` deadline override) |
| `validator.py` | Strict 3-field schema validation, grounding/privacy/injection/conflict/`FALSE_NO_CAMERA_CAPTURE`/`REVIEW_FLAG_CONTRADICTION` checks, `%` CV-vs-analysis confidence parsing, zero-fabrication fallback preserving deterministic scoring |
| `main.py` | FastAPI app exposing `POST /analyze` + read-only `GET /health`, startup warmup matching `num_ctx`, bounded queue (`AI_MAX_QUEUE_DEPTH=8`), and service-side deadline (`AI_REQUEST_DEADLINE_SECONDS=4.2`) |
| `mocks/` | 30+ typed synthetic fixtures (`cv_events.json`, `osint_context.json`, `ai_requests.json`, `invalid_cases.json`, `phase4_feature_fixtures.json`) & dataset compatibility notes |
| `experiments/` | Isolated offline data engineering, provenance manifests, leakage audits, and Phase 11A research benchmarks (never imported at runtime) |
| `tests/` | Automated unit, fixture, backend-compatibility, DB-mapping, API, integration-readiness, and research-report tests + manual `e2e_local_integration.py` runner |

## Installation & Environment Setup (Windows PowerShell)

### 1. Runtime AI Service Environment

```powershell
python -m venv ai_service\.venv
ai_service\.venv\Scripts\python.exe -m pip install --upgrade pip
ai_service\.venv\Scripts\python.exe -m pip install -r ai_service\requirements.txt
Copy-Item ai_service\.env.example ai_service\.env
```

Keep `ai_service/.env` gitignored. Set `OLLAMA_MODEL=qwen2.5:3b` locally after pulling the model (`.env.example` stays generic with `OLLAMA_MODEL=`).

### 2. Local Ollama Configuration

```powershell
# Keep Ollama bound strictly to localhost:
$env:OLLAMA_HOST = "127.0.0.1:11434"
ollama serve
# In a second terminal:
ollama pull qwen2.5:3b
```

- Verified model: `qwen2.5:3b` (`Q4_K_M`, ~1.9 GB disk / 2.1 GB VRAM, **Qwen Research License Agreement** — non-commercial research/evaluation only).
- Startup warmup matches `OLLAMA_NUM_CTX=2048` so the first `/analyze` request avoids KV-cache reload timeouts.

### 3. Running Locally

```powershell
.\ai_service\.venv\Scripts\uvicorn.exe ai_service.main:app --host 127.0.0.1 --port 8001
```

### 4. Optional Offline Research Environment (Isolated)

```powershell
python -m venv ai_service\experiments\.venv
ai_service\experiments\.venv\Scripts\python.exe -m pip install -r ai_service\experiments\requirements.txt
```

## Canonical Contract & Database Mapping Reference

- Integration guide: `../README.md`
- Canonical OpenAPI snapshot: `../contracts/openapi.json`
- Backend schemas & orchestration: `../app/schemas.py`, `../app/main.py`
- Backend DB schema (read-only; `ai_service` has **zero** direct DB access): `../app/db.py`
- Auth compatibility: Aryan's backend authenticates end-users via JWT on `POST /api/v1/ai/analyze` and calls `POST {AI_SERVICE_URL}/analyze` with plain JSON and **no `Authorization` header**. Keep `ai_service` bound to loopback or private network isolation until a service-to-service auth contract is agreed upon.

| AI Service / API Field | Backend `incidents` Table (`app/db.py`) | Notes |
| :--- | :--- | :--- |
| `AIAnalyzeRequest.incident_id` / `AIAnalyzeResponse.incident_id` | `incidents.id` (`String(64)`, PK) | Schema allows `maxLength=128` while DB column is `String(64)` (safe for UUID4s). |
| `CVEventIn.confidence` | `incidents.confidence` (`Float`) | **CV detection confidence** — never overwritten by AI output. |
| `AIAnalyzeResponse` (all 10 fields incl. AI `confidence`) | `incidents.ai_analysis_json` (`JSON`, nullable) | Complete AI payload persisted by `app/main.py`; exposed on `IncidentOut` (`GET /api/v1/incidents`) starting at `origin/main` commit `d10cedf`. |
| `AIAnalyzeResponse.threat_score` | `incidents.threat_score` (`Float`, nullable) | Operational review priority (`0.0..100.0`). |
| `AIAnalyzeResponse.human_review_required` | `incidents.human_review_required` (`Boolean`) | Merged via logical OR (`existing or ai_result.human_review_required`). |
| `CVEventIn.evidence_sha256` | `incidents.evidence_sha256` (`String(64)`) | Lowercased 64-char SHA-256 hex digest. |
| `CVEventIn.metadata` | `incidents.metadata` (ORM attr `metadata_json`, `JSON`) | Structured event metadata; recursively scanned for forbidden privacy keys. |

`AIAnalyzeRequest` accepts both the 5-field base OpenAPI request and the 10 optional top-level enriched CV fields forwarded by `origin/main` (`d10cedf`) `_build_ai_outbound_payload` (commit `9cc6a27`), while rejecting unknown extra keys (`extra="forbid"`). `reason_codes` remains `list[str]` with `default_factory=list` to match `contracts/openapi.json`; serialized responses always emit all ten fields.

## Deployment Readiness & Security Plan (Phase 12B)

- **Current hosted status:** Only the central backend is deployed (`https://drishti-backend-bihp.onrender.com`). No hosted `/ai_service` or Ollama container exists yet in `Dockerfile` / `docker-compose.yml`.
- **Network security (MANDATORY):** Do **not** expose `POST /analyze` or Ollama (`127.0.0.1:11434`) directly to the public internet because the backend currently sends no `Authorization` header to `AI_SERVICE_URL/analyze`.
- **Recommended deployment topologies:**
  1. **Local / Demo (preferred for RTX 5050):** Run Ollama (`127.0.0.1:11434`) + `ai_service` (`127.0.0.1:8001`) + backend on the same host (or Docker private bridge network) with `AI_SERVICE_URL=http://127.0.0.1:8001`.
  2. **Cloud / Hybrid:** Deploy `ai_service` + GPU-backed Ollama inside a private VPC/tailnet behind TLS + mutually agreed service-to-service auth (bearer token or mTLS) before setting `AI_SERVICE_URL` on Render.
- **Recommended timeout & verified Phase 12D settings (retain backend `AI_TIMEOUT_SECONDS=5.0`):**
  - `AI_SYSTEM_PROMPT_VERSION=v1.1`, `OLLAMA_NUM_CTX=2048`, `OLLAMA_NUM_PREDICT=350`, `OLLAMA_KEEP_ALIVE=15m`, `OLLAMA_NUM_PARALLEL=1` (server-side; `NUM_PARALLEL=2` regressed on 8 GB RTX 5050), `AI_MAX_CONCURRENT_INFERENCE=1`, `AI_REQUEST_DEADLINE_SECONDS=4.2` (~0.6–0.8s network headroom inside `5.0s`), `AI_MAX_QUEUE_DEPTH=8`.
  - Live HTTP benchmark (`v1.1`, `deadline=4.2s`, `qwen2.5:3b` `100% GPU`, `2331 MiB` VRAM, `57–61°C`): `c=1` **`1171 ms`** (`0/1` fallback, `0/1` over `5s`), `c=2` **`2327 ms`** (`0/2` fallback, `0/2` over `5s`), `c=4` **`4413 ms`** (`1/4` timeout fallback, `0/4` over `5s`), `c=8` **`4406 ms`** (`5/8` timeout fallback, `0/8` over `5s`).
  - Raise backend `AI_TIMEOUT_SECONDS` to `6.0–8.0s+` only if more than 3 simultaneous live LLM narratives per burst are required over a remote tunnel.
- **License note:** `qwen2.5:3b` is governed by the **Qwen Research License Agreement** (non-commercial research/evaluation only).

## Verified Research & Runtime Results Summary

- **Phase 11A (Offline Research — `experiments/reports/phase11a_evaluation_report.json`):**
  - **NariSafe proxy-label benchmark** (grouped 24/5/5 city split, zero overlap, 31 leakage-reduced features excluding 5 pre-computed composite scores): Random Forest `test_macroF1=0.8557` (`PR-AUC=0.9204`), XGBoost `0.8357` (`PR-AUC=0.9104`, `ECE=0.0358`), LogReg `0.7892` (`PR-AUC=0.9010`). Dropping the 5 composite scores **improved** test Macro-F1 across all 3 models (quantifying circularity/overfitting on 24 cities). **Strictly offline proxy benchmark — NOT real-world threats.**
  - **Isolation Forest** (unlabeled statistical outliers, chronological splits with purge gaps, 3-seed stability): NYC hourly counts showed seasonal winter→spring shift (`eval_outlier_rate=24.71%` all modes / `22.71%` pedestrian-only vs. `5.0%` prior; Spearman `0.974–0.981`); indoor same-season SDU session dwell stayed aligned (`5.31%`; Jaccard `0.929`, Spearman `0.945`). No classification accuracy fabricated.
  - Zero runtime imports of research libraries or persisted proxy-label model binaries.
- **Phase 11B / 12A (Runtime & Local E2E — `experiments/reports/phase12a_local_integration_report.json`):**
  - Live `qwen2.5:3b` (`num_predict=350`): `28/28` valid JSON (`0` truncations); warm latency `min 1.19s / p95 2.01s`; cold startup warmup `4.35s`.
  - Concurrency sweep (`semaphore=1`): `c=1` `1.36s`, `c=2` `2.11s`, `c=4` `4.66s`, `c=8` `9.39s` (`4/8` over backend's `5.0s` default timeout; `0` Ollama failures).
  - Full local E2E against unmodified `app.main:app` + isolated SQLite DB passed: `401` invalid/expired JWT, `403` RBAC, `201` ingest & duplicate idempotency, `200` AI analyze (`1756.51 ms`), DB preservation of `incidents.confidence=0.91` vs `ai_analysis_json.confidence=0.0`, and safe fallback on timeout / unreachable / invalid schema.

## Running Tests & Local E2E Check

```powershell
# Automated runtime suite (offline, deterministic)
.\ai_service\.venv\Scripts\python.exe -m pytest ai_service\tests\ -q

# Automated research verification suite
.\ai_service\experiments\.venv\Scripts\python.exe -m pytest ai_service\tests\test_research_pipeline.py ai_service\tests\test_phase11a_results.py -q

# Optional manual Phase 12A local E2E runner (requires separate backend venv with sqlalchemy/aiosqlite/PyJWT)
.\ai_service\.venv\Scripts\python.exe ai_service\tests\e2e_local_integration.py `
    --ai-python .\ai_service\.venv\Scripts\python.exe `
    --backend-python <path-to-backend-venv>\Scripts\python.exe
```

## Remaining Integration Dependencies

- **Central Backend (Aryan):**
  1. Forward structured CV observations (`event_type`, `duration_sec`, CV `confidence`, `timestamp`, `metadata`) inside `AIAnalyzeRequest` (e.g., `camera_context.observations[]`) without altering top-level keys.
  2. Supply/confirm sources for `verified_event_associations`, `camera_fov_groups`, `zone_risk_map`, and `zone_area_sqm_map`.
  3. Consider raising `AI_TIMEOUT_SECONDS` from `5.0` → `10–12s` for burst queueing (`c >= 4`).
  4. Optionally expose `ai_analysis_json` on `IncidentOut` (`GET /api/v1/incidents`).
  5. Optional alignment of `incidents.id` (`String(64)`) vs `incident_id` (`maxLength=128`), and off-localhost service auth if deployed beyond loopback.
- **Computer Vision (Diamond):**
  1. Freeze official `event_type` taxonomy (currently provisional 4-class allowlist).
  2. Deliver ByteTrack `CVEventIn`-compatible JSON exports to `POST /api/v1/events/ingest`.

## Phase 18 — Event-specific assessments (candidate; benchmark before online use)

Based on the `AI-Pipeline` checkpoint `f264cb1`. No changes to the public
request/response schemas, backend, CV, database, or frontend. No automatic
classification of a person, intent, verified identity, or automatic enforcement.

- `provisional-v0.2`: recognizes the reported CV labels
  `zone_intrusion`, `crowd_density`, `abandoned_object`,
  `restricted_area_presenc` (exact provided spelling), and
  `restricted_area_presence`; retains existing labels and mobile `intrusion`.
  Reported intrusion labels share the existing breach contribution, not a claim
  that a breach has been independently verified. Object and restricted-presence
  labels use the previous neutral unknown-event factor until reviewed; crowd
  density shares the existing crowd-clustering factor. No change to the six
  weight budgets. All factors remain provisional, not calibrated probabilities.
- The deterministic engine decides required review: high score (>=70), low
  analysis confidence (<0.6), unrecognized or missing observations, validation
  failure/timeout, reported breach/restricted presence/object, crowd report with
  missing measurements/config or elevated measured proxy, extended loitering
  without zone configuration. Brief known loitering can remain optional review.
  Review is not a conclusion about dangerousness. A low score with unavailable
  context is not clearance.
- Local facility configuration is deliberately empty unless explicitly approved.
  `AI_ZONE_RISK_MAP` takes JSON zone -> [tier, score 0..1];
  `AI_ZONE_AREA_SQM_MAP` takes zone -> positive measured area;
  `AI_LIGHTING_RISK_MAP` takes normalized lighting label -> score 0..1.
  Do not infer zone sensitivity from names or raw metadata. Track count is not
  unique people, and cannot become density without calibrated area.
- `v1.2` sends compact validated observations, selected event, relevant missing
  fields and deterministic component contributions to Ollama. The final
  explanation adds the authoritative point breakdown and coverage, even when
  narrative fallback is used. Version v1.0 and v1.1 prompts remain selectable.
  Fallback is explicitly labelled; new numeric grounding checks reject common
  unsupported duration/count claims. They are heuristic, not a proof of accuracy.
- Qwen3 chat and warmup requests explicitly send `think: false`, preventing
  thinking-token exhaustion from yielding an empty final answer. Qwen2.5 retains
  its existing request body. Strict JSON schema and validation remain active.
- Update the existing ignored `ai_service/.env` to select
  `AI_SYSTEM_PROMPT_VERSION=v1.2` and choose the Ollama model only after a real
  GPU benchmark. No credentials or token changes required. This candidate
  preserves the existing queue and deadline defaults; detailed prompts may take
  longer. Do not route real deliveries until the local benchmark and full suite pass.

Offline regression:
```powershell
.\ai_service\.venv\Scripts\python.exe -m unittest ai_service.tests.test_phase18_assessment -v
.\ai_service\.venv\Scripts\python.exe -m pytest ai_service\tests -q
```

Live local GPU benchmark (requires both models already installed; no production
backend requests, synthetic data and synthetic zone configuration only):
```powershell
.\ai_service\.venv\Scripts\python.exe -m ai_service.tests.benchmark_phase18 --models qwen2.5:3b qwen3:4b --repeat 3
```
Inspect latency, fallback rate, actual narratives and review flags. Compare with
`--prompt v1.1` if needed. Do not claim GPU performance from mock tests.
