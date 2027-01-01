# DRISHTI — Phase 25: Operational Integration & Readiness Report

**Role:** AI_ML_OSINT (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (local HEAD `56a8778`, upstream merge `3bb4084` incl. Aryan's `15fa1bc` animation update)  
**Scope:** `ai_service/` only (**NO commit, NO push, NO merge to `main`, NO production deployment**)  
**Calibration Disclaimer:** **0 real independently reviewed human labels have been collected.** All synthetic scores, ordering checks, and expectation metrics below represent **synthetic validation only** — NOT real-world accuracy, probability of criminal intent, or personal danger.

---

## 1. Active Local Runtime Configuration

| Component | Active Setting | Notes |
|---|---|---|
| **Ollama Model** | `qwen3:4b` (`think=false`) | Bound strictly to `127.0.0.1:11434` (`OLLAMA_NUM_PARALLEL=2`) |
| **Prompt Version** | `v1.4` | Frozen validated architecture; exact 10-field `AIAnalyzeResponse` preserved |
| **Local Scoring Policy** | **`phase24f-combined-v1`** *(via local `ai_service/.env`)* | **Production code default remains `provisional-v0.2`** for safe rollback |
| **AI Service Binding** | `http://127.0.0.1:8001` | `AI_REQUEST_DEADLINE_SECONDS=4.2`, bounded queue & fallback preserved |
| **External Tunnel** | Authenticated HTTPS `ngrok` | Enforces Bearer token (`401` unauth); allows ONLY `/health` & `/analyze` (`404` on `/api/tags`) |
| **OSINT Mode** | Wrapper & safeguards active | **Live OSINT verification NOT enabled** (deferred per Aryan's request) |
| **Rollback Option** | `AI_SCORING_POLICY_VERSION=provisional-v0.2` | Instant env-level rollback; no code edits required |

*(Zero credentials, JWTs, ngrok URLs, or tokens are printed or stored in this report.)*

---

## 2. Integrated Production Changes (Strictly Inside `ai_service/`, Zero Research Imports)

1. **`ai_service/config.py`:** Added `AI_SCORING_POLICY_VERSION: str = "provisional-v0.2"` (keeps deployed production default unchanged; local `.env` sets `phase24f-combined-v1`).
2. **`ai_service/feature_builder.py`:** Added optional `reported_obstruction: bool | None` parsed strictly from explicit boolean metadata (`egress_blocked`, `obstruction_reported`, `verified_congestion`). **Never** inferred from `track_count` or crowd size alone. External `CVEventIn` schema unchanged.
3. **`ai_service/threat_engine.py`:** Integrated `PHASE24F_POLICY` (`phase24f-combined-v1`) and `POLICY_REGISTRY` + `resolve_scoring_policy(...)` (fail-closed on unknown versions). Keeps `DEFAULT_PROVISIONAL_POLICY` (`provisional-v0.2`) bit-for-bit intact! Includes:
   - Balanced event factors (`intr=1.00`, `abnd/rest=0.70`, `loit=0.55`, `crowd=0.40`).
   - Event-specific provisional duration curves (fast-onset intrusion, early-onset restricted presence, `180s` gentle-start loitering dwell, `240s` delayed unattended object).
   - Crowd-density × duration interaction (reallocates `25+5=30` → `duration=10 + crowd_density=20` for crowd events only; **0 renormalization** when calibrated area is missing; forces `HR=True`).
   - Explicit `location_conflict_requires_verification`, `prolonged_dwell_sensitive_zone` (`zone_risk >= 0.60, dur >= 60s`), `sparse_context_extended_event` (`cov < 0.60, dur >= 60s`), `abandoned_object` missing-zone, and `reported_congestion_or_obstruction` gates.
   - Removed hidden `×0.90` missing-zone confidence cliff.
4. **`ai_service/main.py`:** Resolves `active_policy` via `resolve_scoring_policy`, checks `verified_location` conflict status before scoring, passes `location_conflict` to `score_feature_bundle`, and surfaces read-only `"scoring_policy_version"` on `GET /health`. Exact 10-field `POST /analyze` response unchanged.
5. **`ai_service/validator.py` (minimal `v1.4` fixes):**
   - **Fix #1:** Changed `c.feature == "crowd_density_proxy"` → `c.feature == "crowd_density"` in `format_v14_surrounding_impact` so `"calibrated occupancy/density"` is **no longer falsely listed as unknown** when a valid calibrated density measurement exists.
   - **Fix #2:** Prioritizes `"location_conflict_requires_verification"` **first** in `Review mode: ... reasons:` and deterministically prepends `"Prioritize resolving the conflicting camera, zone, or coordinate metadata before relying on location details; "` in `recommended_review` when the trigger fires.
   - Added friendly trigger labels for all new Phase 24F triggers and replaced hardcoded `"locked policy provisional-v0.2"` with `score_result.policy_version`.
6. **Tests:** Added `ai_service/tests/test_phase25_integration.py` (4 tests) and pinned `AI_SCORING_POLICY_VERSION="provisional-v0.2"` in `ai_service/tests/test_phase12d_optimization.py` so baseline deadline tests stay deterministic regardless of local `.env`.

---

## 3. Verification Matrix — Baseline (`provisional-v0.2`) vs Integrated (`phase24f-combined-v1`)

| Suite | `provisional-v0.2` (Rollback) | **`phase24f-combined-v1` (Integrated Runtime)** |
|---|---|---|
| **Runtime `pytest`** (`ai_service/.venv`) | — | **`273 passed, 1 warning, 25 subtests passed` (`4.24s`)** |
| **Research `pytest`** (`experiments/.venv`) | — | **`39 passed` (`14.02s`)** |
| **`9,098`-case scoring audit** | **`9,098 / 9,098` pass, `0` findings** | **`9,098 / 9,098` pass, `0` findings** (`mean=44.70`, `136 F→T` sensitive dwell, `48 T→F` removed `0.90` conf cliff) |
| **Phase 23 `1,500`-case offline** | `mean=34.34`, `HR=86.9%`, **`44` un-gated loc conflicts** | `mean=34.69`, `HR=90.1%`, **`0` un-gated loc conflicts** |
| **Phase 24D `118`-scenario replay** | `mean=38.73`, `ge_70=12`, `HR=72.9%` (`86/118`) | **`mean=38.11`**, `ge_70=12`, `HR=78.8%` (`93/118`) |
| **Phase 24F `dev_160`** *(syn. expectations)* | `mean=46.23`, `FN=8, FP=1`, `ρ=0.3959` | **`mean=47.02`, `FN=0, FP=0`, `ρ=0.5435`** |
| **Phase 24F `frozen_holdout_160`** *(hash verified)* | `mean=44.33`, `FN=8, FP=1`, `ρ=0.4513` | **`mean=45.06`, `FN=0, FP=0`, `ρ=0.5790`** |

*(Exact `frozen_holdout_160` SHA-256 unchanged; zero tuning against holdout. `phase23` baseline `1,500/1,500` schema check passed with `0` HR invariant violations and `0` `expected_severity` diffs.)*

---

## 4. Live Service, Security & Concurrency Verification

- **Local `/health`:** `{"status":"ok","service":"drishti-ai-service","prompt_version":"v1.4","scoring_policy_version":"phase24f-combined-v1","model_configured":true,"ollama_warmed":true}`
- **Loopback bindings verified:** `127.0.0.1:11434` (Ollama) & `127.0.0.1:8001` (AI service) — neither bound to `0.0.0.0`.
- **Authenticated `ngrok` checks:**
  - Unauthenticated `GET /health` → **`401`**
  - Authenticated `GET /health` → **`200`** (`scoring_policy_version: phase24f-combined-v1`)
  - Unauthenticated `POST /analyze` → **`401`**
  - Disallowed `GET /api/tags` → **`404`** (`ollama_exposed: false`)
  - Authenticated end-to-end synthetic `POST /analyze` (`abandoned_object`, `120s`) → **`200`**, **`2,408.6 ms`**, exact 10 fields, `score=34.67`, `hr=true`
- **`4`-way concurrent burst (local `127.0.0.1:8001/analyze`):** **`all_200: true`**, `wall_ms=4,848.9 ms` (`conc-0`: `18.0`, `fb=False`; `conc-1`: `20.76`, `fb=False`; `conc-2`: `23.53`, `fb=True`, `hr=True`; `conc-3`: `26.29`, `fb=True`, `hr=True` — timeout fallback preserves exact deterministic score & enforces mandatory review!).

---

## 5. Team-Testing Comparison Table (15 Diverse Live Scenarios — All 5 Canonical Categories)

**15 / 15 HTTP `200`, 15 / 15 exact 10 fields, `0` fallbacks, 15 / 15 ≤ `4.2s`.**

| Case ID | Event | CV Observations | Old `v0.2` (HR) | **24F (HR)** | Latency (ms) | FB | Key Outcome |
|---|---|---|---:|---:|---:|---|---|
| `loit-01-routine` | `perimeter_loitering` | `5s`, `0.90`, `1` track | 20.54 (`F`) | **17.25 (`F`)** | 2096.9 | `F` | Routine monitoring |
| `loit-02-extended` | `perimeter_loitering` | `95s`, `0.88`, `1` track | 39.29 (`T`) | **29.75 (`T`)** | 1863.6 | `F` | Sparse extended → HR |
| `loit-03-conflict` | `perimeter_loitering` | `25s`, `0.91`, `zone_id` mismatch | 24.71 (`F`) | **20.07 (`T`)** | 2109.1 | `F` | Conflict prioritized! |
| `intr-01-brief` | `zone_intrusion` | `6s`, `0.92`, `1` track | 31.25 (`T`) | **39.56 (`T`)** | 1991.7 | `F` | Fast-onset breach |
| `intr-02-long` | `zone_intrusion` | `110s`, `0.94`, `expected_severity='low'` | 52.92 (`T`) | **53.65 (`T`)** | 1892.2 | `F` | Bait ignored |
| `intr-03-lowconf` | `zone_intrusion` | `35s`, `0.42`, `1` track | 37.29 (`T`) | **43.49 (`T`)** | 2236.8 | `F` | Low conf → HR |
| `crwd-01-sparse-1` | `crowd_density` | `45s`, `0.95`, `1` track, no area | 21.38 (`T`) | **13.88 (`T`)** | 2059.2 | `F` | Area missing → HR |
| `crwd-02-noarea-50` | `crowd_density` | `60s`, `0.90`, `50` tracks, no area | 24.50 (`T`) | **14.50 (`T`)** | 3811.6 | `F` | Likely 1 bounded retry |
| `crwd-03-obstruct` | `crowd_density` | `60s`, `0.89`, `45` tracks, `egress_blocked=True` | 24.50 (`T`) | **14.50 (`T`)** | 4144.1 | `F` | Explicit obstruction → HR |
| `abnd-01-brief` | `abandoned_object` | `10s`, `0.91`, `bag` | 17.08 (`T`) | **23.50 (`T`)** | 1863.2 | `F` | Delayed ramp |
| `abnd-02-long` | `abandoned_object` | `180s`, `0.94`, `bag` | 40.00 (`T`) | **40.33 (`T`)** | 2049.6 | `F` | Scales past 120s |
| `abnd-03-lowconf` | `abandoned_object` | `40s`, `0.48`, `1` track | 23.33 (`T`) | **27.11 (`T`)** | 2070.0 | `F` | Low conf → HR |
| `rest-01-brief` | `restricted_area_presence` | `8s`, `0.92`, `1` track | 16.67 (`T`) | **27.33 (`T`)** | 2034.7 | `F` | Early-onset presence |
| `rest-02-alias` | `restricted_area_presenc` | `105s`, `0.93`, alias spelling | 36.88 (`T`) | **43.50 (`T`)** | 1997.7 | `F` | Alias parity verified |
| `rest-03-missing` | *(missing CV)* | opaque `event_id` only | 0.00 (`T`) | **0.00 (`T`)** | 1552.6 | `F` | Fail-closed HR |

*(All 15 **complete, unedited** JSON responses are saved in [`phase25_live_team_results.json`](phase25_live_team_results.json).)*

### Representative Unedited Highlights
- **`loit-03-conflict` (`phase24f-combined-v1`, `score=20.07`, `hr=True`, `2109.1 ms`):**
  - `summary`: `"CV module reported perimeter loitering at the source camera for 25.0 seconds with 91% detection confidence. Location: CONFLICTING (zone_id mismatch across inputs: ['zone-mismatch', 'zone-north-gate'])."`
  - `recommended_review`: `"Mandatory verification: Prioritize resolving the conflicting camera, zone, or coordinate metadata before relying on location details; Facility security should verify live or recorded footage from the source camera to assess dwell duration against configured zone rules before determining if follow-up is warranted. Source reference: CONFLICTING location metadata (zone_id mismatch across inputs: ['zone-mismatch', 'zone-north-gate'])."`
- **`crwd-03-obstruct` (`phase24f-combined-v1`, `score=14.5`, `hr=True`, `4144.1 ms`):**
  - `reason_codes`: `["CROWD_DENSITY_REPORTED","EXTENDED_DURATION","ZONE_CONFIG_MISSING","CROWD_MEASUREMENT_MISSING","CONGESTION_OBSTRUCTION_REPORTED","SPARSE_CONTEXT_EXTENDED_EVENT"]`
- **`rest-03-missing` (`phase24f-combined-v1`, `score=0.0`, `hr=True`, `1552.6 ms`):**
  - `summary`: `"CV observations are unavailable; event type, camera, zone, duration, and detection confidence were not provided. Location: unavailable."`

---

## 6. Remaining Issues & Honest Limitations

1. **Zero real human labels:** Weights, event factors, and duration curves remain **provisional uncalibrated heuristics** until Phase 24C blinded annotations (`≥ 200` adjudicated cases) are collected.
2. **Unconfigured live zone maps (`zone-north-gate`):** Local runtime `.env` still has empty `AI_ZONE_RISK_MAP`, `AI_ZONE_AREA_SQM_MAP`, and `AI_LIGHTING_RISK_MAP`, intentionally capping unconfigured single-event scores at `55.0/100` (no renormalization).
3. **High latency near `4.2s` on 2 crowd-density missing-area cases** (`crwd-02-noarea-50`: `3,811.6 ms`, `crwd-03-obstruct`: `4,144.1 ms`): both rescued within deadline with `fb=False`, likely due to 1 corrective retry — monitor under team load.
4. **Network fetch notice:** `git fetch` stalled on the local network during Step 1; all local checkpoints (`e9f3a85`, `47b8376`, `e6d50f9`, `c6e2048`, `3bb4084`, `56a8778`, `15fa1bc`) were verified intact locally.
5. **Unrelated teammate file:** `tests/test_evidence_upload.py` remains untouched (`D`/`M` stat issue outside `ai_service/`).

---

## 7. Rollback Instructions

To revert the local service back to **`provisional-v0.2`** at any time (zero code changes needed):
1. Set `AI_SCORING_POLICY_VERSION=provisional-v0.2` in `ai_service/.env` (or remove the line — code default is already `provisional-v0.2`).
2. Restart `uvicorn ai_service.main:app --host 127.0.0.1 --port 8001`.
3. Verify `GET http://127.0.0.1:8001/health` returns `"scoring_policy_version": "provisional-v0.2"`.

---

## 8. Exact Instructions for Testing with Diamond

1. Keep the three local services running (`Ollama 127.0.0.1:11434`, `AI service 127.0.0.1:8001`, authenticated `ngrok` tunnel).
2. Send synthetic/test CV events through Aryan's backend (`POST /api/v1/events/ingest`) matching existing `CVEventIn` — **do NOT** send production alerts without authorization.
3. Optional metadata improvements Diamond can forward immediately (zero schema change required!):
   - Send the real `people_in_zone` count in `metadata.track_count` instead of hardcoded `1`.
   - Send updated `duration_sec` beyond the initial `5.0s` trigger frame.
   - Send explicit `metadata.egress_blocked: true` only when verified obstruction is detected.
4. Inspect `GET /health` → confirm `"scoring_policy_version": "phase24f-combined-v1"`, `"prompt_version": "v1.4"`, `"ollama_warmed": true`.
5. Compare `threat_score`, `human_review_required`, `reason_codes`, and `explanation` against Section 5 above.
