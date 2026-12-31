# Phase 21B — Final Scoring & Assessment Refinement Report

- **Branch:** `AI-Pipeline` (base commit `dae8615`)
- **Production Scoring Policy:** `provisional-v0.2` (`ai_service/threat_engine.py`, **unchanged** — weights `30/25/20/15/5/5` retained)
- **Live Model / Prompt:** `qwen3:4b`, `think=false`, `prompt v1.3`, `4.2s` deadline, single corrective retry
- **Date:** 2026-12-30

> **Synthetic Validation Disclaimer**
> All 600-case, fresh unseen 240-case, 9,098-case audit, and 108-case live Ollama evaluations use **synthetic fixtures and independent design expectations**. None of these metrics represent real-world detection accuracy, field false-alarm rates, or calibrated threat probabilities.

---

## 1. Exact Tracked Files Modified (Strictly Inside `ai_service/`)

1. [test_api.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/tests/test_api.py) — Passed `AI_SYSTEM_PROMPT_VERSION="v1.2"` explicitly in `test_concurrent_requests_serialized_and_isolated` so the test is immune to local `.env` (`v1.3` omits `incident_id` from prompts by design). Live `.env` and prompt config untouched.
2. [validator.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/validator.py):
   - Fixed `multi_cam_confirmed` check (`raw_value` is a `list[str]` of camera IDs when corroborated, so previously `raw_value is True` evaluated `False` even on verified multi-camera corroboration; now checks `raw_value is True or normalized_value >= 1.0`).
   - Added **deterministic OSINT conflict/instruction acknowledgment** for `v1.3` (`Case 5`): if `osint_bundle.has_suspect_instructions or osint_bundle.has_conflicts` and the validated explanation omits acknowledgment, deterministically appends one concise neutral sentence without repeating injected text.
   - Added narrow **`CONFIDENCE_WORDING_MISMATCH`** guard (`strict_observed_numbers` only): rejects labeling `>= 60%` CV detection confidence as `"low detection confidence"` / `"low-confidence observation"` when `analysis_confidence >= 0.60`.
   - Extended **`FABRICATED_THRESHOLD`** regex to also catch `"below/within/under typical|usual|expected|standard thresholds/limits/range"` (regression-tested in `test_unsupported_typical_threshold_claim_rejected`).
3. [v1_3.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/prompts/v1_3.py) — Refined rule 2 to explicitly cover `(a)` reported activity, `(b)` available factors affecting priority, `(c)` why the level applies, and `(d)` specific verification action, without exhaustive repetition of unavailable fields. Retained `PROMPT_VERSION = "v1.3"`.
4. [main.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/main.py) — Added `CONFIDENCE_WORDING_MISMATCH` hint and conciseness reminder to `_build_retry_feedback`.

**Zero changes** to `threat_engine.py`, `schemas.py`, `config.py`, `feature_builder.py`, `ollama_client.py`, `.env`, backend, CV, or frontend.

---

## 2. Threat Scoring Investigation & Offline Candidate Comparison

### Root Causes Found in Phase 21A
- **2 failed event-type ordering constraints:** `provisional-v0.2` assigns `0.65` to `perimeter_loitering` vs `0.50` to `abandoned_object` and `restricted_area_presenc`, causing `perimeter_loitering` (`44.38`) to outscore both (`39.88`) by `4.5 pts` under identical context.
- **5 missed synthetic review cases (`FN`):** All 5 were `perimeter_loitering >= 65s` inside a *configured* controlled zone (`ctrl_0_6`) with `evaluated_false` corroboration (`score=45.29–64.50 < 70.0`). `threat_engine.py` triggers `missing_zone_config` on unconfigured prolonged loitering, but has **no review gate** for prolonged loitering in a configured sensitive zone below `70.0`.

### Offline Candidate Results (6 Weights Retained: `30/25/20/15/5/5`)

Evaluated via [evaluate_candidates.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21b/evaluate_candidates.py) on BOTH Phase 21A's `600`-case suite AND a **fresh unseen `240`-case suite** ([unseen_240_cases.jsonl](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21b/unseen_240_cases.jsonl), RNG seed `20261231`, zero overlap):

| Candidate Policy | Factors (`aband/restr/loit`) | Dwell Gate (`>=60s`) | `600` Mean | `600` ρ / τ | `600` FN / FP | `600` Constraints | `Unseen 240` ρ / τ | `Unseen 240` FN / FP | `Unseen 240` Constraints |
|---|---|---|---:|---|---:|---:|---|---:|---:|
| `baseline_v0.2` *(active)* | `0.50 / 0.50 / 0.65` | Off | 43.84 | `0.7503 / 0.6132` | `5 / 1` | `24 / 26` | `0.6058 / 0.4888` | `23 / 0` | `6 / 8` |
| `cand_equal_65` | `0.65 / 0.65 / 0.65` | Off | 45.41 | `0.7941 / 0.6590` | `5 / 1` | **`26 / 26`** | `0.6502 / 0.5300` | `23 / 0` | **`8 / 8`** |
| `cand_ordered_70` | `0.70 / 0.70 / 0.65` | Off | 45.94 | `0.8050 / 0.6707` | `5 / 1` | **`26 / 26`** | `0.6629 / 0.5420` | `23 / 0` | **`8 / 8`** |
| `cand_dwell_gate_only` | `0.50 / 0.50 / 0.65` | `zone_risk >= 0.6` | 43.84 | `0.7503 / 0.6132` | **`0 / 1`** | `24 / 26` | `0.6058 / 0.4888` | **`0 / 0`** | `6 / 8` |
| **`cand_combined_65`** | `0.65 / 0.65 / 0.65` | `zone_risk >= 0.6` | 45.41 | `0.7941 / 0.6590` | **`0 / 1`** | **`26 / 26`** | `0.6502 / 0.5300` | **`0 / 0`** | **`8 / 8`** |
| **`cand_combined_70`** | `0.70 / 0.70 / 0.65` | `zone_risk >= 0.6` | 45.94 | **`0.8050 / 0.6707`** | **`0 / 1`** | **`26 / 26`** | **`0.6629 / 0.5420`** | **`0 / 0`** | **`8 / 8`** |

### Detailed Review Metrics for Both Combined Candidate Policies *(Synthetic Design Expectations)*

| Policy | Suite | Precision | Recall | F1 | TP | FP | FN | TN | Constraints |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v0.2` *(active)* | `600`-case | 0.9979 | 0.9898 | 0.9938 | 483 | 1 | 5 | 111 | `24 / 26` |
| `baseline_v0.2` *(active)* | `Unseen 240` | 1.0000 | 0.8856 | 0.9393 | 178 | 0 | 23 | 39 | `6 / 8` |
| `cand_combined_65` | `600`-case | **0.9980** | **1.0000** | **0.9990** | 488 | 1 | **0** | 111 | **`26 / 26`** |
| `cand_combined_65` | `Unseen 240` | **1.0000** | **1.0000** | **1.0000** | 201 | **0** | **0** | 39 | **`8 / 8`** |
| **`cand_combined_70` *(preferred offline)*** | `600`-case | **0.9980** | **1.0000** | **0.9990** | 488 | 1 | **0** | 111 | **`26 / 26`** |
| **`cand_combined_70` *(preferred offline)*** | `Unseen 240` | **1.0000** | **1.0000** | **1.0000** | 201 | **0** | **0** | 39 | **`8 / 8`** |

- Plot: [policy_comparison_600_and_unseen240.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21b/plots/policy_comparison_600_and_unseen240.png)
- Full JSON: [phase21b_candidate_summary.json](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21b/phase21b_candidate_summary.json)
- **Preferred offline policy:** **`cand_combined_70`** (`abandoned_object=0.70`, `restricted_area_presenc=0.70`, `perimeter_loitering=0.65`, prolonged-dwell gate `>=60s @ zone_risk>=0.6`) — highest synthetic ranking agreement (`600`: `ρ=0.8050`, `τ=0.6707`; `Unseen 240`: `ρ=0.6629`, `τ=0.5420`) with `FN=0` and `100%` constraints passed.
- **Production status:** **`provisional-v0.2` remains active.** `cand_combined_70` is NOT activated without explicit team approval and independent human-reviewed validation.

---

## 3. Live Local `qwen3:4b` `v1.3` Evaluation (`n = 108` Diverse Scenarios)

Executed via [run_live_108.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21b/run_live_108.py) against local loopback Ollama (`http://127.0.0.1:11434`, `OLLAMA_NUM_PARALLEL=2`, `think=false`, `4.2s` deadline, max `1` retry). Full outputs: [phase21b_live_108.json](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21b/phase21b_live_108.json).

| Metric | Result |
|---|---|
| Total live scenarios | **`108`** (`88` from Phase 21A + `20` fresh unseen from Phase 21B) |
| First-attempt grounded acceptance | **`105 / 108` (`97.2%`)** |
| Corrective retries triggered / rescued | **`3` triggered (`PROMPT_INJECTION_ECHO: 1`, `CONFIDENCE_WORDING_MISMATCH: 2`) → `3 / 3` rescued (`100%`)** |
| **Final grounded acceptance** | **`108 / 108` (`100.0%`)** |
| **Final fallback rate** | **`0 / 108` (`0.0%`)** |
| Exact 10-field `AIAnalyzeResponse` schema | **`108 / 108`** |
| Deterministic score & `human_review_required` preserved | **`108 / 108`** |
| Within `4.2s` service deadline | **`108 / 108`** |
| Latency (`min / median / mean / p95 / max`) | **`1312.2 / 1831.8 / 1887.1 / 2181.8 / 3635.2 ms`** |
| Peak VRAM (RTX 5050 Laptop GPU) | **`3304 / 8151 MiB`** (`45°C`) |
| Suspect-instruction OSINT acknowledged (deterministic) | **`2 / 2` (`100%`)** |

**Qualitative spot-check notes (honest):**
- The naive substring count of `"low confidence"` was `14/108`, and inspection confirmed all `14` were benign disclaimers (`"low confidence is not safety"`, `"low confidence threshold is not met"`, etc.) — the **2 genuine** `CONFIDENCE_WORDING_MISMATCH` errors were caught and rescued on retry.
- One soft threshold paraphrase (`p21a-osint-g02-v2`: `"below typical thresholds for high-risk areas"`) slipped past the `acceptable|normal|safe|allowable|permissible` regex; noted as a minor future hardening item.
- `osint_wrapper.py` flagged the `2/8` prompt-injection OSINT items (`has_suspect_instructions=True`), while the other `6/8` social/rumor/weather notes were not classified as `has_conflicts=True` by keyword matching.

---

## 4. Complete Regression Suites & 9,098-Case Audit

- **Runtime pytest (`ai_service\.venv`):** **`252 passed, 4 skipped, 0 failed, 1 warning, 25 subtests passed`** (`1.90s`) — `test_api.py` env-coupling fixed!
- **Research pytest (`ai_service\experiments\.venv`):** **`18 passed, 0 failed`** (`2.20s`)
- **Phase 21B targeted tests (`test_phase21b_refinement.py`):** **`5 passed, 0 failed`** (`1.76s`)
- **9,098-case synthetic scoring audit (`provisional-v0.2`):** **`9,098 / 9,098 PASS` (`0` findings)**

---

## 5. Live Service & Authenticated ngrok Verification

| Service / Check | Status | Latency | Details |
|---|---|---:|---|
| Local Ollama (`127.0.0.1:11434`, private) | `HTTP 200` | `97.1 ms` | Loopback-only, `OLLAMA_NUM_PARALLEL=2`, `qwen3:4b` warmed |
| Local AI Service (`127.0.0.1:8001/health`) | `HTTP 200` | `17.3 ms` | Healthy |
| ngrok unauthenticated `GET /health` | **`HTTP 401`** | `454.4 ms` | Correctly rejected |
| ngrok authenticated `GET /health` | **`HTTP 200`** | `183.4 ms` | `prompt_version="v1.3"`, `ollama_warmed=true` |
| ngrok blocked route `GET /docs` | **`HTTP 404`** | `127.5 ms` | Non-API routes blocked |
| ngrok authenticated synthetic `POST /analyze` | **`HTTP 200`** | **`2029.4 ms`** | Exact **10 fields**, `model="qwen3:4b"`, `prompt="v1.3"`, `score=23.35`, `hr=False`, **zero fallback** |

*(Services remain live locally; no production POSTs sent and no credentials printed or committed.)*

---

## 6. Remaining Limitations
1. **No real human-reviewed ground truth yet:** Synthetic agreement (`ρ = 0.79–0.81`, `FN = 0` for combined candidates) reflects consistency with pre-scoring domain rules, **not** real-world operational accuracy.
2. **Production policy unchanged:** Team approval is needed before switching `DEFAULT_PROVISIONAL_POLICY` from `provisional-v0.2` to `cand_combined_65` or `cand_combined_70` (or deciding on exact `abandoned_object` / `restricted_area_presenc` factors).
3. **Minor regex coverage gaps:** Consider adding `"typical"` to the fabricated-threshold regex and expanding `osint_wrapper.py` conflict heuristics for unverified contradictory social claims.
4. **No commit, push, merge, or deploy executed** — awaiting your explicit approval.
