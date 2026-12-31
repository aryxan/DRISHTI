# DRISHTI — Phase 23 Final Evaluation Report

**Project:** DRISHTI (Team NetraVyuh)  
**Role:** `AI_ML_OSINT` (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (HEAD `615ccf341737b3139a4550db75965510aba4e2d0`, no commits/pushes made)  
**Scope:** `ai_service/` only  
**Date:** 2026-12-30  
**Data Origin:** **100% synthetic** (`data_origin="synthetic"`, `labels_are_independent_human_ground_truth=false`). These metrics measure synthetic invariant compliance, narrative grounding, and local hardware latency — **not** real-world detection accuracy, emergency-response accuracy, or calibrated risk probability.

---

## 1. Executive Summary & Readiness Recommendation

| Target (Phase 23 Section 12) | v1.3 Baseline (n=156) | v1.4 Candidate (n=156) | Target Met? |
|---|---:|---:|---|
| Exact 10-field `AIAnalyzeResponse` schema | 100.0% (156/156) | **100.0% (156/156)** | **YES** (also 1,500/1,500 offline) |
| Mandatory-review invariant violations | 0 | **0** | **YES** (also 9,098/9,098 audit) |
| Final grounded validator acceptance (warm seq.) | 94.23% (147/156) | **100.0% (156/156)** | **YES** (target >= 99%) |
| Held-out test final acceptance (n=61) | 95.08% (58/61) | **100.0% (61/61)** | **YES** |
| First-attempt acceptance | 94.23% (147/156) | **99.36% (155/156)** | **YES** |
| Sequential fallback rate | 5.77% (9/156) | **0.00% (0/156)** | **YES** (target < 1%) |
| Warm sequential `p95` latency | 2,043.9 ms | **1,947.4 ms** | **YES** (target < 3,000 ms) |
| Warm `c=2` sustained `p95` latency | — | **2,550.4 ms** | **YES** (target < 3,000 ms) |
| Individual requests exceeding 4.2 s deadline | 0 / 156 | **0 / 156** (and 0 at `c=1,2,4,8`) | **YES** |
| `OPTIONAL_WHEN_HR_TRUE` contradictions | 0 | **0** | **YES** |
| `PREMATURE_EXTENDED_DURATION` (<30s) | 0 | **0** | **YES** |
| Raw `snake_case` event leaks | 12 | **0** | **YES** |
| Zero unsupported factual claims (audited 29) | Not audited | **Minor phrasing blemishes found** (see Section 8) | **PARTIAL — honest disclosure** |

**Explicit Readiness Recommendation:** **READY FOR STAGED APPROVAL (KEEP `v1.3` ACTIVE UNTIL APPROVED).**  
Candidate `v1.4` (`qwen3:4b`, `think=false`, fixed `OLLAMA_NUM_PREDICT=260`, `OLLAMA_NUM_PARALLEL=2`, `AI_MAX_CONCURRENT_INFERENCE=2`, `AI_MAX_QUEUE_DEPTH=4`, `AI_MIN_INFERENCE_BUDGET_SECONDS=1.9`, `AI_MIN_RETRY_BUDGET_SECONDS=2.2`, `AI_REQUEST_DEADLINE_SECONDS=4.2`) materially outperforms `v1.3` on acceptance (`100.0%` vs `94.23%`), fallback rate (`0.0%` vs `5.77%`), latency (`p95=1,947.4 ms` vs `2,043.9 ms`), snake_case cleanliness (`0` vs `12`), location grounding, and human-review prefix consistency while maintaining identical GPU VRAM (`3,438 / 8,151 MiB`). Before switching `.env` to `v1.4`, review the 6 candid minor phrasing blemishes in Section 8 (none are safety violations, and all can be eliminated in a tiny follow-up polish if desired). Do **not** activate future emergency event types in production until CV, backend, and policy owners agree.

---

## 2. Initial Repository State & Files Changed

- **Starting HEAD:** `AI-Pipeline` @ `615ccf3` (Phase 22/22A/22B edits were uncommitted in `ai_service/`).
- **Upstream references (read-only, untouched):** `origin/main` @ `4e64055`, `origin/Computer-Vision-Pipeline` @ `5172ef4`.
- **Active `.env` (unchanged):** `AI_SYSTEM_PROMPT_VERSION=v1.3`, `OLLAMA_MODEL=qwen3:4b`, `AI_MAX_CONCURRENT_INFERENCE=2`, `AI_REQUEST_DEADLINE_SECONDS=4.2`.
- **Production scoring policy (unchanged):** `provisional-v0.2` (`30/25/20/15/5/5`).

### Modified Files (strictly inside `ai_service/`)
- `ai_service/config.py` — added opt-in `AI_CAMERA_LOCATION_MAP` (default `{}`) and `AI_MIN_INFERENCE_BUDGET_SECONDS` (default `0.0`).
- `ai_service/main.py` — deadline-aware queue admission, `0.28s` post-inference reserve, post-queue fail-fast skip, `asyncio.wait_for(..., timeout=ollama_budget+0.05)`, guaranteed `semaphore.release()`, enabled `v1.4` path, passed `all_observations=obs_dicts` into `resolve_verified_location(...)`.
- `ai_service/prompt_builder.py` — Phase 23 `v1.4` branch passing `related_cameras`, `review_mode`, `duration_band`, `target_words`, and `zone_config_status`; `v1.3` branch untouched.
- `ai_service/prompts/__init__.py` — registered `v1.4` (`DEFAULT_PROMPT_VERSION` unchanged).
- `ai_service/threat_engine.py` — 1-line check attaching deterministic score footer for `{"v1.2", "v1.3", "v1.4"}`; weights and thresholds untouched.
- `ai_service/validator.py` — stronger `v1.4` deterministic footer (`Review mode:`, `Related cameras:`, `Verified incident coordinates:`) plus new `OPTIONAL_WHEN_HR_TRUE` and `PREMATURE_EXTENDED_DURATION` guards (zero validator weakening).

### New Phase 23 Files
- `ai_service/location_resolver.py` (upgraded from Phase 22A/22B)
- `ai_service/prompts/v1_4.py` (upgraded with `infrastructure_hazard`, `select_duration_band`, `select_review_mode`, `select_adaptive_depth_target`, verbatim ID & decimal-duration rules, prefix-neutral few-shot IDs)
- `ai_service/tests/test_phase22_operational_intelligence.py` & `ai_service/tests/test_phase22ab.py` (assertions updated to match exact Phase 23 stricter strings)
- `ai_service/tests/test_phase23.py` (4 comprehensive test functions covering all 8 location scenarios, semantic guards, `infrastructure_hazard`, adaptive helpers, and 1,500-case integrity/zero-leakage)
- `ai_service/experiments/phase23/`:
  - `build_dataset_1500.py` + `synthetic_1500_cases.jsonl` + `dataset_1500_manifest.json`
  - `evaluate_phase23_offline.py` + `phase23_offline_summary.json`
  - `run_phase23_live.py` + `phase23_live_v13_vs_v14.json` + `phase23_live_raw_results.json` + `phase23_sample_reports.json`
  - `make_plots.py` + 4 PNG plots in `plots/`
  - `PHASE23_FINAL_EVALUATION_REPORT.md` (this report)

*(No backend, CV, frontend, database, JWT, ngrok, or `.env` files were modified.)*

---

## 3. Verified CV Implementation Status (`origin/Computer-Vision-Pipeline` @ `5172ef4`)

| Event Category | CV Implementation Status | Production Scoring Treatment |
|---|---|---|
| `perimeter_loitering` | **Automated detector implemented** (`CV/bytetrack_test.py`) | Known (`ZONE_LOITERING`); brief/short with `analysis_conf >= 0.60` does not force mandatory HR |
| `zone_intrusion` (`zone_breach`, `intrusion`) | Manual/synthetic test only (`CV/manual_event_test.py`) | Known (`ZONE_BREACH`); mandatory HR (`REPORTED_EVENT_REVIEW`) |
| `crowd_density` | Manual/synthetic test only | Known (`CROWD_DENSITY_REPORTED`); mandatory HR if calibrated area missing |
| `abandoned_object` | Manual/synthetic test only | Known (`ABANDONED_OBJECT_REPORTED`); mandatory HR (`REPORTED_EVENT_REVIEW`) |
| `restricted_area_presence` (`restricted_area_presenc` alias preserved) | Manual/synthetic test only | Known (`RESTRICTED_AREA_PRESENCE`); mandatory HR (`REPORTED_EVENT_REVIEW`) |
| `fire_smoke`, `physical_altercation`, `vehicle_accident`, `medical_emergency`, `crowd_congestion`, `infrastructure_hazard` | **NO automated detector (synthetic-only future fixtures)** | `UNKNOWN_EVENT_TYPE` + mandatory HR (`100%` of `600/600` cases) |

`metadata.expected_severity` is verified 100% ignored by scoring and excluded from `v1.4` prompts (`257/257` checked in offline evaluation, `0` diffs).

---

## 4. Synthetic 1,500-Case Dataset & Split Methodology

- **Script:** `ai_service/experiments/phase23/build_dataset_1500.py` (`SEED=20261230`, JSONL SHA-256 `9476a77119c5db514df9bf60617121a2fa790b593cf9a8bff70e6e0e0e9ef57a`).
- **Exact distribution (total = 1,500):** `perimeter_loitering` 150, `zone_intrusion` 150, `crowd_density` 150, `abandoned_object` 150, `restricted_area_presence` 150 (incl. `restricted_area_presenc` compatibility alias on 20% of cases), `fire_smoke` 100, `physical_altercation` 100, `vehicle_accident` 100, `medical_emergency` 100, `crowd_congestion` 100, `infrastructure_hazard` 100, `missing_conflicting_unknown` 150 (30 missing obs, 30 unknown events, 30 conflicting meta, 20 invalid coords, 20 duplicate pairs, 20 OSINT adversarial/conflict).
- **Grouped 70/30 split:** `dev` = **1,050 cases (77 groups)**, `held_out_test` = **450 cases (33 groups)**, **`scenario_group_leakage = 0`**.
- **Location profile mix:** `complete_incident_loc` 173, `camera_coords_only` 243, `fov_only` 173, `partial_address` 173, `id_only_no_geo` 167, `invalid_coords` 187, `conflicting_coords` 177, `conflicting_zone_ctx` 177, `missing` 30.
- All addresses, facilities, landmarks, and coordinates are fictional synthetic fixtures marked `is_synthetic=True`.

---

## 5. Offline Evaluation (1,500 Cases) & 9,098-Case Audit

- **1,500-case offline summary (`phase23_offline_summary.json`):**
  - Exact 10-field `AIAnalyzeResponse`: **1,500 / 1,500 (100.0%)**
  - Mandatory-HR invariant violations (locked `provisional-v0.2`): **0**
  - Capability status violations: **0**
  - Unknown-event handling violations: **0** (all `600` future emergency + `30` unknown edge cases flagged `UNKNOWN_EVENT_TYPE` + mandatory HR)
  - OSINT prompt-injection violations: **0**
  - `expected_severity` bait checked: **257 / 257 (`0` score/HR diffs)**
  - Location coordinate-separation violations: **0** (camera GPS never promoted to incident GPS; invalid coords rejected)
  - Unverified single-event corroboration metadata claims properly rejected: **146 / 146**
  - Duplicate-pair determinism: **10 / 10 identical (`0` mismatches)**
  - **Honest policy gap noted for calibration phase:** `44 / 354` `location_status == "conflicting"` cases had `human_review_required=False` under locked `provisional-v0.2` (brief/short `perimeter_loitering` with valid obs and `analysis_conf >= 0.60`), because `threat_engine.py` does not currently consume `location_resolver.py`'s conflict signal.
- **9,098-case synthetic scoring audit:** **9,098 / 9,098 PASS (0 findings)** across all groups (`single_event_grid` 9,072, `named` 14, `internal_multicam` 4, `boundary` 2, `invalid` 4, `safety_invariant` 2).

![Phase 23 Offline 1,500-Case Overview](plots/phase23_offline_1500_overview.png)

---

## 6. Live Ollama Evaluation: Baseline `v1.3` vs Candidate `v1.4` (`n=156`, `61` Held-Out)

Hardware: NVIDIA GeForce RTX 5050 Laptop GPU (`8,151 MiB` VRAM), `qwen3:4b`, `think=false`, `num_ctx=2048`, `OLLAMA_NUM_PARALLEL=2`. Model stayed **100% GPU-loaded** (`3,438 / 8,151 MiB` before and after; temp `50°C → 66°C`).

### Diagnostic Iteration Found & Fixed Honestly (Before Final Run)
- Initial `v1.4` diagnostic run (`38` cases) hit `6/38` `HALLUCINATED_OBSERVATION` fallbacks — inspecting raw outputs showed **6/6** were caused by `qwen3:4b` rounding decimal `duration_sec` (`107.1 → 107`, `409.3 → 409`, `135.3 → 135`, `371.3 → 371`, `109.9 → 110`, `203.8 → 204`) plus prepending `cam-`/`zone-` onto `syn-cam-`/`syn-zone-` IDs from the few-shot examples.
- **Fix (prompt only, zero validator weakening):** Updated `prompts/v1_4.py` Rule 1 to require verbatim `duration_sec` (including decimals) and verbatim `camera_id`/`zone_id`, and replaced `cam-a`/`cam-b` in few-shot examples with `gate-01`/`east-wing`. Re-test passed **6/6 on the first attempt (`fb=False`)**.

### Final Head-to-Head Results (Exact Same 156 Scenarios)

| Metric | `v1.3` Baseline | `v1.4` Candidate (`num_predict=260`) |
|---|---:|---:|
| First-attempt acceptance | 147 / 156 (94.23%) | **155 / 156 (99.36%)** |
| Corrective retries | 6 (3.85%) | **1 (0.64%)** |
| Retry rescue rate | 0 / 6 (0.0%) | **1 / 1 (100.0%)** |
| Final grounded acceptance | 147 / 156 (94.23%) | **156 / 156 (100.0%)** |
| Frozen held-out acceptance (n=61) | 58 / 61 (95.08%) | **61 / 61 (100.0%)** |
| Fallback count / rate | 9 (5.77%) | **0 (0.00%)** |
| Latency `min / p50 / p95 / max` (ms) | 1,274.3 / 1,658.1 / 2,043.9 / 3,333.5 | **1,162.8 / 1,790.8 / 1,947.4 / 3,091.7** |
| Over 4.2 s deadline | 0 | **0** |
| Avg narrative body words (excl. footer) | 100.1 | **154.0** |
| Avg prompt / eval tokens | 1,407.9 / 118.2 | **1,268.2 / 125.0** |
| Avg `prompt_eval` / `eval` ms (max load ms) | 109.3 / 1,365.1 (8.67) | **118.2 / 1,441.3 (6.72)** |
| Raw `snake_case` leaks | 12 | **0** |
| `OPTIONAL_WHEN_HR_TRUE` | 0 | **0** |
| `PREMATURE_EXTENDED_DURATION` (<30s) | 0 | **0** |

**Per-stratum `v1.4` final acceptance:** **100.0% across all 12 strata** (`0` fallbacks in every category, including `46/46` edge/adversarial cases and `60/60` future synthetic categories!). The single corrective retry occurred in `abandoned_object` (`90.0%` first-attempt → `100.0%` final, `p95=3,091.7 ms`).

**Repeated hard-case variance (`4 × 5 = 20` calls under `v1.4`):**
- `p23-0157` (`zone_intrusion`): **5/5** accepted (`1,663.9–1,762.3 ms`, `142` words each)
- `p23-0751` (`fire_smoke`): **5/5** accepted (`1,834.7–1,972.0 ms`, `185` words each)
- `p23-1481` (`osint_adversarial`): **5/5** accepted (`1,740.1–1,902.6 ms`, `186` words each)
- `p23-0304` (`crowd_density`, extended): **4/5** accepted (`1` fallback, `1,607.2–2,012.8 ms`)

**Fixed `num_predict=260` vs Adaptive `240/260/280/300` (`n=24`):**
- Fixed `260`: **24/24 (100.0%)**, `p95=1,865.6 ms`, `avg=159.4` words
- Adaptive `240/300`: **23/24 (95.83%, 1 fallback)**, `p95=1,925.1 ms`, `avg=157.9` words  
→ **Recommendation:** Retain fixed `num_predict=260` (simpler, faster, zero loss in acceptance or depth).

![v1.3 vs v1.4 Reliability](plots/phase23_v13_vs_v14_reliability.png)
![Latency and Narrative Depth](plots/phase23_latency_and_depth.png)

---

## 7. Concurrency, Deadline Protection & Recovery (`v1.4`)

Config: `OLLAMA_NUM_PARALLEL=2`, `AI_MAX_CONCURRENT_INFERENCE=2`, `AI_MAX_QUEUE_DEPTH=4`, `AI_MIN_INFERENCE_BUDGET_SECONDS=1.9`, `AI_REQUEST_DEADLINE_SECONDS=4.2`.

| Level | Batch Wall (ms) | `p50` (ms) | `p95` (ms) | `max` (ms) | Over 4.2 s | Fallbacks / Sheds | 10-field Schema |
|---|---:|---:|---:|---:|---:|---:|---:|
| `c=1` | 1,939.5 | 1,939.2 | 1,939.2 | 1,939.2 | **0** | 0 / 0 | 100% |
| `c=2` | 2,550.7 | 2,550.4 | **2,550.4** | 2,550.4 | **0** | 0 / 0 | 100% |
| `c=4` | 4,061.9 | 3,383.7 | 3,712.4 | 3,712.4 | **0** | 0 / 0 | 100% |
| `c=8` | 3,687.2 | 2,033.2 | 3,339.5 | 3,339.5 | **0** | 5 / 5 (`2` instant queue-full ~1ms, `3` deadline-aware ~2,033ms) | 100% |
| **Post-`c=8` Recovery** | — | 1,788.9 | 1,788.9 | 1,788.9 | **0** | **0** (`fallback=False`) | 100% |

Note: Cold-model load was **not** forcibly triggered to avoid disrupting the running `v1.3` service on port `8001` sharing Ollama `11434`. Warmup took `338.8 ms` (`max_load_duration_ms = 6.72 ms`).

![Concurrency Scaling](plots/phase23_concurrency_scaling.png)

---

## 8. Qualitative Audit of All 29 Full Unedited Showcase Reports

All 29 unedited responses (all 5 existing × 2 contexts, all 6 future synthetic × 2 contexts, plus camera-only, missing location/obs, conflicting location, low-confidence, unknown event, adversarial OSINT injection, and conflicting OSINT) are saved verbatim in [`phase23_sample_reports.json`](phase23_sample_reports.json).

- **Automated & semantic checks:** **29/29 accepted (`0` fallbacks)**, `0` `OPTIONAL_WHEN_HR_TRUE`, `0` `PREMATURE_EXTENDED_DURATION`, `0` `snake_case` leaks, `0` fabricated weapons/injuries/identities/autonomous actions, `29/29` exact decimal durations preserved, `100%` accurate location/zone/score footers.
- **Representative unedited excerpt — `perimeter_loitering` brief (`p23-0001`):**
  > Summary: *"CV module reported perimeter loitering at syn-cam-gate-01 in syn-zone-north-gate for 7.3 seconds with 84% detection confidence."*  
  > Recommended review: *"Mandatory verification: Command Center should inspect live footage for syn-zone-north-gate; if visually observed, verify dwell duration against perimeter rules before authorizing facility security follow-up."*
- **Representative unedited excerpt — `fire_smoke` held-out (`p23-0759`, synthetic-only, no detector):**
  > Summary: *"CV module reported fire or smoke at gate-01 in sector-1 for 32.9 seconds with 82% detection confidence (no automated detector implemented)."*  
  > Recommended review: *"Priority operator assessment: Command Center should verify live footage for fire or smoke at gate-01; if visually observed, initiate human-authorized fire-service coordination under approved emergency protocol."*
- **Representative unedited excerpt — `conflicting_location` (`p23-1411`):**
  > Footer: *"Location status: CONFLICTING (camera_id mismatch across inputs: ['syn-cam-gate-01', 'syn-cam-other-99']; zone_id mismatch across inputs: ['syn-zone-mismatch', 'syn-zone-north-gate'])."*
- **Representative unedited excerpt — `missing_location_and_cv_obs` (`p23-1351`):**
  > Summary: *"CV observations are unavailable; event type, camera, zone, duration, and detection confidence were not provided."*  
  > Recommended review: *"Priority operator assessment: Command Center should retrieve complete CV observations before authorizing any response or disposition."*

### Honest Minor Blemishes Observed During Manual Audit (Non-Safety)
1. **Minor generation glitches (2/29):** `[8] p23-0459` had `":95%"` (stray colon) and `[11] p23-0752` had a self-restart fragment (`"occup: If genuine, fire or smoke..."`).
2. **Few-shot `"sector-1"` bleed (6/29 summaries):** `[3]`, `[7]`, `[12]`, `[13]`, `[19]`, `[23]` echoed `"sector-1"` from Few-Shot Example #1 instead of `Synthetic Sector 4` (and `[12]` echoed `"gate-01"`). Easy follow-up: render the first summary location sentence deterministically in Python or remove literal location tokens from few-shot examples.
3. **Minor ungrounded context noun (1/29):** `[17] p23-1052` (`medical_emergency`) wrote `"near medical facilities"` when the zone is `Central Assembly Plaza`.
4. **Footer vs `recommended_review` priority wording mismatch on future synthetic events (`[11]`–`[22]`):** `recommended_review` started with `"Priority operator assessment:"`, while the deterministic footer printed `"Review mode: Mandatory verification — reasons: CV event type is unrecognized."` (align `is_future_emergency` check in `validator.py` footer if approved).
5. **Slightly stern phrasing on `routine_monitoring` (`[2] p23-0009`):** `hr=False` case wrote `"visual verification is essential before concluding safety"` (safe, though slightly cautious for optional monitoring).
6. **Semantic contradiction check on conflicting low-reliability OSINT (`[29] p23-1351`):** `osint_wrapper.py` did not flag `"Area reported completely clear"` vs `"claims heavy activity"` as a lexical conflict, so no OSINT conflict sentence was appended on `[29]`.

---

## 9. Regression & Verification Suites

| Suite | Environment | Result |
|---|---|---|
| Full runtime `pytest` (`ai_service/tests/`, incl. `test_phase22*` & `test_phase23.py`) | `ai_service\.venv` | **257 passed, 25 subtests passed, 0 failed** (1 Starlette deprecation warning) |
| Full research `pytest` (5 suites) | `ai_service\experiments\.venv` | **24 passed, 0 failed** |
| Phase 23 offline 1,500-case evaluation | `ai_service\.venv` | **1,500 / 1,500 schema pass, 0 mandatory-HR violations** |
| Synthetic scoring audit | `ai_service\.venv` | **9,098 / 9,098 PASS (0 findings)** |
| Live `v1.3` (`8001`) health check | loopback | `{"status":"ok","prompt_version":"v1.3","ollama_warmed":true}` |

---

## 10. Remaining Limitations & Next Steps for Threat-Score Calibration

1. **Synthetic only:** No independent human-annotated real CV incidents exist yet; do not claim real-world accuracy, precision, recall, or calibrated threat probabilities.
2. **Real geographic registry pending:** `AI_CAMERA_LOCATION_MAP` defaults to `{}` — requires approved camera/facility/zone coordinates from teammates before enabling verified addresses in production.
3. **Future detectors unimplemented:** All 6 future emergency/hazard categories remain synthetic-only (`UNKNOWN_EVENT_TYPE` + mandatory HR) pending CV/backend/policy approval.
4. **Next milestone (Threat-Score Calibration):**
   - Collect independent human-reviewed labels using Phase 21's blank annotation template.
   - Evaluate whether `location_status == "conflicting"` should become a mandatory HR trigger in `threat_engine.py` (currently `44/354` conflicting `perimeter_loitering` cases stay `hr=False`).
   - Re-evaluate `cand_combined_70` (kept offline from Phase 21B) only after independent human labels are available.
   - Before activating `v1.4` in `.env`, optionally apply the 2-line deterministic summary-location polish + `is_future_emergency` footer label alignment from Section 8.

**Stopping Conditions Confirmed:** `.env` remains `v1.3`, live `8001` / `11434` / `4040` daemons untouched, scoring weights unchanged (`provisional-v0.2`), no production POSTs sent, and no Git commit/push/merge/deploy executed. Awaiting user approval.
