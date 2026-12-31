# DRISHTI — Phase 23A Final Narrative & Location Reliability Polish Report

**Project:** DRISHTI (Team NetraVyuh)  
**Role:** `AI_ML_OSINT` (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (base HEAD `615ccf3`, uncommitted pending approval)  
**Scope:** `ai_service/` only  
**Date:** 2026-12-31  
**Frozen `v1.4` Prompt SHA-256:** `b2d3af5fc021448a80756cb85655b7d1abbb078cccfc1a362c0391dddeb335a3`  
**Unseen 120-Case Dataset SHA-256:** `b23784ea4e8ff908ad551f323f436b2c949d21d773f5fb00eeec4e681f75a216`  
**Data Origin:** **100% synthetic** (`Synthetic Harbour Depot Beta` — completely disjoint from Phase 23's `Synthetic Test Campus Alpha`). No real-world detection accuracy or calibration is claimed.

---

## 1. Summary of All 12 Phase 23A Requirements

| # | Requirement | Status | Result / Evidence |
|---|---|---|---|
| 1 | Eliminate few-shot location leakage (`sector-1`) & validate generated location claims | **PASS** | Neutralized `FEW_SHOT_EXAMPLES` to `<camera_id>` / `<zone_id>`; added `LOCATION_HALLUCINATION` validator guard. **0 / 120** `sector-1`/`gate-01`/`east-wing`/doubled-prefix leaks on unseen suite. |
| 2 | Block unsupported contextual claims (`"near medical facilities"`) | **PASS** | Added `UNSUPPORTED_CONTEXT_CLAIM` validator guard & prompt rule. **0 / 120** leaks on unseen suite. |
| 3 | Fix human-review contradictions (incl. future synthetic footers) | **PASS** | Aligned `format_v14_authoritative_context` with `select_review_mode` (`is_future_emergency` -> `Priority operator assessment (mandatory)`); added `REVIEW_MODE_CONTRADICTION` (`hr=False` rejecting `Mandatory verification:`/`Priority operator assessment:`) and extended `OPTIONAL_WHEN_HR_TRUE` to reject `Routine monitoring:`. **0 / 120** contradictions, **0 / 48** future footer mismatches. |
| 4 | Improve semantic OSINT contradiction handling (non-identical keywords) | **PASS** | Expanded `_OPPOSITE_PAIRS` in `osint_wrapper.py` (20 semantic situational pairs, requiring `>=2` shared topic terms). **4 / 4 (100%)** unseen semantic conflict cases caught and acknowledged in generated explanations (see Section 5 note on exact phrase check). |
| 5 | Fix minor token glitches & unnatural phrasing | **PARTIAL** | Prompt tightened + `TOKEN_GLITCH` guard caught `:NN%` and truncated prose restarts in `summary`/`explanation` (**2/120** real unseen glitches safely fell back!). Manual audit caught a `recommended_review` hyphenated camera-ID truncation (`hd-cam-comms-:` / `hd-cam-com:`) on 6 future-emergency cases for `hd-cam-comms-12` (see Section 7). |
| 6 | Investigate 1/5 failed repeated `crowd_density` case (`p23-0304`) | **DONE** | Re-ran 5/5 reps (`dur=233.0`, `conf=0.91`, `tracks=48`, `density=0.4`, `verified_full`): **5/5 accepted (`fb=False`)**. Earlier 1/5 blip was a non-deterministic single-generation fallback under Ollama sampling (`2012.8 ms`, `130` words). Strict validation retained. |
| 7 | Document the 44 conflicting-location `hr=False` cases (no policy change) | **DONE** | Exact breakdown corrected (not only loitering!): `perimeter_loitering` **24**, `crowd_density` **8** (with calibrated area), `missing_conflicting_unknown` (`conflicting_meta` loitering) **12** = **44** (`26` `conflicting_coords`, `18` `conflicting_zone_ctx`). Added deterministic `Location uncertainty disclosure:` footer on conflicting `hr=False` cases — **6 / 6 (100%)** verified live on unseen suite. |
| 8 | Reconcile runtime test count `257` vs Phase 22 `267` | **DONE** | **Zero tests lost, removed, or renamed.** Exact reconciliation in Section 3 (`+9` net new tests added since Phase 22AB). |
| 9 | Fresh unseen 120-case suite after freezing prompt + overlap audit | **DONE** | Built & ran `120` brand-new cases (`Synthetic Harbour Depot Beta`, zero tuning after freeze). Disclosed earlier Phase 23 diagnostic overlap (`4` held-out IDs, Section 4). |
| 10 | Repeat regression tests, `9,098` audit, `1,500` offline eval | **PASS** | `262 passed` runtime, `24 passed` research, `1,500/1,500` offline (`0` HR violations), `9,098/9,098` audit (`0` findings). |
| 11 | Warm inference, `c=1/2/4/8`, overload sheds, deadline, GPU recovery | **PASS** | **0 / 135** requests over `4.2s`; `c=2 p95=2,465.5 ms`; `c=4 max=3,859.8 ms` (`0` fb); `c=8` 5 clean sheds (`max=3,649.3 ms`); recovery **`1,744.5 ms`, `fb=False`**. |
| 12 | Full unedited assessments (5 existing, 6 future, 7 edges) | **DONE** | All 18 saved verbatim in [`phase23a_sample_reports.json`](phase23a_sample_reports.json) and summarized unedited in Section 7. |

---

## 2. Files Modified / Added in Phase 23A (Strictly Inside `ai_service/`)

- `ai_service/prompts/v1_4.py` — removed all literal location names (`gate-01`, `sector-1`, `east-wing`, `sector-2`) from `FEW_SHOT_EXAMPLES`; aligned Example #2 to `priority_operator_assessment`; added explicit rules against unverified nearby facilities, stray colons, and `"essential"` verification wording when `review_mode=routine_monitoring`.
- `ai_service/osint_wrapper.py` — added 20 conservative semantic opposite pairs (`clear` vs `activity`/`heavy`/`crowd`/`congestion`/`intrusion`/`emergency`/`smoke`/`fire`/`disturbance`/`altercation`/`unattended`, `calm`/`quiet`/`empty`/`safe` pairs) under the existing `len(shared) >= 2` topic-overlap guard.
- `ai_service/validator.py` — aligned `format_v14_authoritative_context` `is_future_emergency` check (`Priority operator assessment (mandatory)`), added `Location uncertainty disclosure:` for conflicting `hr=False` cases, and added stricter guards: `LOCATION_HALLUCINATION`, `UNSUPPORTED_CONTEXT_CLAIM`, `REVIEW_MODE_CONTRADICTION`, `TOKEN_GLITCH`, plus extended `OPTIONAL_WHEN_HR_TRUE` to reject `Routine monitoring:`.
- `ai_service/tests/test_phase23a.py` — 5 new unit-test functions covering every Phase 23A fix.
- `ai_service/experiments/phase23a/` — `__init__.py`, `run_phase23a_unseen.py`, `phase23a_unseen_120_cases.jsonl`, `phase23a_summary.json`, `phase23a_raw_results.json`, `phase23a_sample_reports.json`, `PHASE23A_FINAL_REPORT.md`.

*(Untouched: `.env` still `v1.3`, `provisional-v0.2` weights `30/25/20/15/5/5`, `qwen3:4b`, `think=false`, fixed `num_predict=260`, `4.2s` deadline, shared schemas, live daemons `11434`/`8001`/`4040`.)*

---

## 3. Test Count Reconciliation (`257` vs Phase 22 `266/267`)

No tests were removed, renamed, or lost. The difference came solely from which `--ignore` flags were passed to `pytest` inside `ai_service\.venv`:

| Run | Environment & Ignore Flags | Collected | Passed | Skipped |
|---|---|---:|---:|---:|
| Phase 22AB | `ai_service\.venv`, ignoring only `test_research_pipeline.py` | 270 | 266 | 4 |
| Phase 23 | `ai_service\.venv`, ignoring **all 5** research test files | 257 | 257 | 0 |
| **Phase 23A** | `ai_service\.venv`, ignoring **all 5** research test files | **262** | **262** | 0 |
| **Phase 23A (matching Phase 22AB flags)** | `ai_service\.venv`, ignoring only `test_research_pipeline.py` | **279** | **276** | 3 |
| **Phase 23A (research venv)** | `ai_service\experiments\.venv`, 5 research test files | **24** | **24** | 0 |

Breakdown of the `+9` growth since Phase 22AB: `253` baseline runtime + `4` (`test_phase23.py`) + `5` (`test_phase23a.py`) = **`262` runtime tests**; plus `17` tests in the 4 research files collected by `ai_service\.venv` (`test_phase11a_results`: 3, `test_phase21_calibration`: 5, `test_phase21a_evaluation`: 3, `test_phase21b_refinement`: 6) = **`279` collected (`276 passed, 3 skipped`)**; plus `test_research_pipeline.py` in `experiments\.venv` = **`286` unique passing tests across both venvs (`0` failed)**.

---

## 4. Diagnostic Overlap Audit & Frozen Unseen 120-Case Protocol

- **Earlier Phase 23 overlap check (honest disclosure):** The earlier 38-case diagnostic script (`diag_v14_fallbacks.py`) accidentally overlapped with **4** `held_out_test` IDs from `synthetic_1500_cases.jsonl`: `['p23-0009', 'p23-0760', 'p23-0960', 'p23-1060']`. All 6 inspected fallback cases (`p23-0005`, `p23-0455`, `p23-0605`, `p23-1154`, `p23-1254`, `p23-1255`) were `dev` cases, so none of the 4 held-out cases drove prompt tuning.
- **Phase 23A frozen unseen suite:** Prompt `v1.4` was **frozen before generation** (`SHA-256 b2d3af5fc021448a...`). Generated `120` brand-new cases (`seed=20261231`, `p23a-u001`..`p23a-u120`) under a completely different synthetic facility (`Synthetic Harbour Depot Beta`, cameras `hd-cam-dock-11` / `comms-12` / `lot-13` / `badgps-14`) with **zero** tuning afterward.

---

## 5. Frozen Unseen 120-Case Results (`qwen3:4b`, `think=false`, `num_predict=260`)

| Metric | Result (`n=120`) |
|---|---:|
| First-attempt accepted | **118 / 120 (98.33%)** |
| Final grounded acceptance | **118 / 120 (98.33%)** |
| Fallbacks (`TOKEN_GLITCH`, caught strictly!) | **2 / 120 (1.67%)** — `p23a-u035` (`abandoned_object`, `low_conf`), `p23a-u045` (`restricted_area_presence`, `low_conf`) |
| Over 4.2 s deadline | **0 / 120** |
| Latency `min / p50 / p95 / max` (ms) | **1,343.0 / 2,037.4 / 2,278.1 / 2,409.5** |
| Avg LLM-only body words (excl. deterministic footer) | **82.3** *(note: Phase 23's `154.0` accidentally included the footer because it split on `\n\n` instead of `\sLocation status:`)* |
| `sector-1` / `gate-01` / `east-wing` / `west-wing` leaks | **0 / 120** |
| Raw `snake_case` event leaks | **0 / 120** |
| `"near medical facilities"` unsupported context leaks | **0 / 120** |
| Stray `:NN%` colon glitches in accepted outputs | **0 / 118** |
| `human_review_required` contradictions | **0 / 120** |
| Future synthetic footer mismatches | **0 / 48** |
| Conflicting-location `hr=False` uncertainty disclosure | **6 / 6 (100.0%)** |
| Semantic OSINT conflict acknowledgment (manual check) | **4 / 4 (100.0%)** *(note: JSON automated key printed `0/4` because it matched literal `"conflicting reports"` while the model wrote `"indicate conflicting activity claims"` / `"Conflicting untrusted OSINT reports"` / `"conflict with verified observations"` — all 4 actually acknowledged the conflict!)* |
| GPU VRAM (`nvidia-smi`) | `3,581 → 3,660 / 8,151 MiB` (`46°C → 69°C`) |

---

## 6. Concurrency, Deadline Protection & Recovery (`v1.4`)

| Level | Batch Wall (ms) | `p50` (ms) | `p95` (ms) | `max` (ms) | Over 4.2 s | Fallbacks / Sheds |
|---|---:|---:|---:|---:|---:|---:|
| `c=1` | 1,888.9 | 1,888.3 | 1,888.3 | 1,888.3 | **0** | 0 / 0 |
| `c=2` | 2,465.9 | 2,465.5 | **2,465.5** | 2,465.5 | **0** | 0 / 0 |
| `c=4` | 4,347.0 | 3,799.2 | 3,859.8 | 3,859.8 | **0** | 0 / 0 |
| `c=8` | 4,280.2 | 2,092.6 | 3,649.3 | 3,649.3 | **0** | 5 / 5 (`2` instant `1.7–2.6ms`, `3` deadline-aware `2,091ms`) |
| **Post-`c=8` Recovery** | — | 1,744.5 | 1,744.5 | 1,744.5 | **0** | **0 (`fallback=False`)** |

---

## 7. Unedited Showcase Audit & Honest Remaining Quirks

All **18 full unedited showcase assessments** (5 existing, 6 future synthetic, 7 location/review/OSINT edges) are stored verbatim in [`phase23a_sample_reports.json`](phase23a_sample_reports.json).

- **Existing 5 (`p23a-u001`, `u011`, `u021`, `u031`, `u041`):** Clean, natural, verbatim `hd-cam-dock-11` / `hd-zone-berth-a`, exact decimal durations (`7.8s`, `7.7s`, `3.3s`, `5.1s`, `7.2s`), accurate verified incident coordinates, and exact review-mode agreement (`Routine monitoring:` for `hr=False`, `Mandatory verification:` for `hr=True`).
- **Edge 7 (`u099` missing obs, `u102` unknown event, `u105` conflicting zone `hr=False`, `u109` conflicting coords `hr=False`, `u111` invalid coords, `u114` semantic OSINT conflict, `u118` OSINT prompt injection):** All 7 clean! `u105` & `u109` cleanly include the new **`Location uncertainty disclosure:`** sentence while preserving locked `provisional-v0.2` (`hr=False`). `u114` cleanly reads: *"Untrusted OSINT reports indicate conflicting activity claims but were ignored as neutral data."*
- **Honest minor artifact caught in manual audit (future synthetic `recommended_review` for `hd-cam-comms-12`):**
  - `[6] p23a-u051`: *"inspect live footage for `hd-cam-comms-`: if visually observed..."*
  - `[7]–[11] p23a-u059`..`u091`: *"verify live footage for `hd-cam-com`: if visually observed..."*
  - **Root cause:** Our `TOKEN_GLITCH` guard intentionally inspected only `summary` and `explanation` (skipping `recommended_review` to avoid false-positiving on `"Mandatory verification:"`), so a truncated hyphenated camera ID inside `recommended_review` slipped through on `hd-cam-comms-12`.
  - **Secondary minor phrasing notes:** `[10] p23a-u083` used `"restricted_high zone"` (verbatim zone-tier string), and `[13] p23a-u102` used `"unmapped_beta_1"` (verbatim unknown event label).
  - **Recommended 1-line follow-up (not applied to frozen run):** Extend `TOKEN_GLITCH` to reject truncated camera IDs (`[a-z0-9-]+-:\s` or prefix-truncated `hd-cam-com:`) inside `recommended_review` before switching `.env` to `v1.4`.

---

## 8. Regression & Audit Summary

- **Runtime `pytest` (`ai_service\.venv`):** **`262 passed, 0 failed`** (`25 subtests passed`)
- **Matching Phase 22AB flags (`ai_service\.venv`):** **`276 passed, 3 skipped, 0 failed`**
- **Research `pytest` (`ai_service\experiments\.venv`):** **`24 passed, 0 failed`**
- **Phase 23 offline 1,500-case eval:** **`1,500 / 1,500` schema pass, `0` mandatory-HR violations** (`44` conflicting-location `hr=False` cases documented)
- **Synthetic scoring audit:** **`9,098 / 9,098 PASS` (`0` findings)**

---

## 9. Readiness Recommendation & Stopping Conditions

**Recommendation:** **APPROVE `v1.4` FOR ACTIVATION** (with optional 1-line `recommended_review` truncated-ID guard added right before switching). All major Phase 23 quality defects (`sector-1` few-shot leakage, `"near medical facilities"` claims, future-emergency footer mismatch, semantic OSINT conflict detection, `TOKEN_GLITCH` in prose, and conflicting-location `hr=False` disclosure) are cleanly resolved and verified on a frozen unseen 120-case suite (`98.33%` acceptance, `p95=2.28s`, `0` over `4.2s`, `0` contradictions).

**Stopping Conditions Confirmed:** `.env` unchanged (`v1.3`), scoring policy unchanged (`provisional-v0.2`), live services (`11434`, `8001`, `4040`) undisturbed, no backend/CV/frontend edits, no commits/pushes/deploys. Awaiting your approval.

---

## 10. Extension — Mandatory Prioritized Location Reporting & Surrounding-Impact Intelligence

### Changes Added (Strictly Inside `ai_service/`, Zero New API Fields)
- `ai_service/location_resolver.py` — added optional trusted-config-only `surrounding_features` extraction from `AI_CAMERA_LOCATION_MAP` (never read from untrusted event metadata; defaults to empty, zero fabrication).
- `ai_service/validator.py`:
  - **Prioritized mandatory location reporting (`format_v14_authoritative_context`):** For every `v1.4` assessment (including deterministic fallback branches on timeouts/validation errors!), orders verified location fields strictly as: **(1) verified incident coordinates → (2) camera name/ID & camera coordinates → (3) zone name/ID → (4) facility/street/locality address → (5) nearby landmark → (6) FOV incident position**. When incident coordinates are unavailable and camera coordinates exist, explicitly appends: *"Incident coordinates unavailable; verified camera coordinates identify the camera installation only, NOT the unknown incident position."*
  - **Event-specific 4-part surrounding-impact analysis (`format_v14_surrounding_impact`):** Deterministically distinguishes: **(a) `Observed affected area:`**, **(b) `Verified nearby:`** (`none configured (not fabricated)` when absent), **(c) `Conditional impact:`** (event-specific conditional phrasing covering pedestrians, traffic, adjacent buildings, entrances/exits, occupancy, emergency access, and infrastructure only where relevant), and **(d) `Impact unknowns:`** (exact incident coordinates, off-camera spread, calibrated occupancy/density, confirmed injuries/damage when relevant, actual impact on adjacent structures/emergency access).
  - **New strict guards:** `FABRICATED_DISTANCE` (blocks unverified `"50 meters away"`, `"100m from"`, `"200 ft radius"`) and extended `TOKEN_GLITCH` (now catches truncated hyphenated camera IDs inside `recommended_review`, such as `hd-cam-comms-:` and `hd-cam-com:`).
- `ai_service/tests/test_phase23a.py` — added 2 comprehensive tests (`test_mandatory_location_priority_and_surrounding_impact` and `test_fabricated_distance_and_truncated_camera_id_rejected`).
- `ai_service/experiments/phase23a/run_phase23a_extended.py` — 18-scenario live evaluation covering all 5 existing categories, all 6 future synthetic categories, incident-coords vs camera-coords-only, missing, conflicting, invalid, and unconfigured-site cases.

### Extended Verification Results
- **Runtime `pytest` (`ai_service\.venv`):** **`264 passed, 0 failed`** (`25 subtests passed`)
- **Research `pytest` (`ai_service\experiments\.venv`):** **`24 passed, 0 failed`**
- **Phase 23 offline 1,500-case eval:** **`1,500 / 1,500` schema pass, `0` mandatory-HR violations, `0` coord-separation violations**
- **Synthetic scoring audit:** **`9,098 / 9,098 PASS` (`0` findings)**
- **Live 18-scenario extended evaluation ([`phase23a_extended_summary.json`](phase23a_extended_summary.json), [`phase23a_extended_sample_reports.json`](phase23a_extended_sample_reports.json)):**
  - Exact 10-field schema: **`18 / 18` (100%)**
  - All 4 surrounding-impact parts present (incl. fallbacks): **`18 / 18` (100%)**
  - Camera-GPS vs unknown-incident-position distinction: **`6 / 6` (100%)**
  - Truncated camera IDs in accepted outputs: **`0`**
  - Over `4.2s` deadline: **`0 / 18`** (`p50=1,992.2 ms`, **`p95=2,307.2 ms`**, `max=2,307.2 ms`)
  - Accepted / fallback: **`14 / 18` accepted, `4 / 18` deterministic fallbacks** — **all 4/4** (`future_fire_smoke`, `future_physical_altercation`, `future_medical_emergency`, `future_infrastructure_hazard`) were accurately caught by the new `TOKEN_GLITCH` guard rejecting `qwen3:4b`'s truncated `hd-cam-comms-12` ID inside `recommended_review`, and all 4 still delivered complete prioritized location + 4-part surrounding-impact intelligence safely!

---

## 11. Structural Camera-ID Truncation Fix & Retest Verification

### Root-Cause Structural Fix (Zero Validator Weakening)
- `ai_service/prompts/v1_4.py` — updated `SYSTEM_PROMPT` Rule 3 and `FEW_SHOT_EXAMPLES` so Ollama uses natural references (`"the source camera"`, `"the reported location"`) in `recommended_review` and no longer reproduces opaque hyphenated camera/zone IDs or coordinates there.
- `ai_service/validator.py` — added `format_v14_source_reference(request, verified_location)` to deterministically append exact verified `Source reference:` identifiers and coordinates (with camera-vs-incident coordinate distinction) to `recommended_review` on both accepted `v1.4` responses and deterministic fallbacks. `TOKEN_GLITCH` and all other validators remain strictly intact.
- `ai_service/tests/test_phase23a.py` — added `test_source_reference_rendered_deterministically_in_recommended_review`.

### Verification Results (`verify_structural_id_fix.py`)
- **Runtime `pytest`:** **`265 passed, 0 failed`** (`25 subtests passed`)
- **Research `pytest`:** **`24 passed, 0 failed`**
- **Part A — All 4 previously failed future emergency scenarios on `hd-cam-comms-12` × 5 reps each (`20` calls):**
  - `fire_smoke`: **5 / 5 accepted** (`0` fb, `0` truncated IDs, `1,921.2–2,209.2 ms`)
  - `physical_altercation`: **5 / 5 accepted** (`0` fb, `0` truncated IDs, `2,078.4–2,218.5 ms`)
  - `medical_emergency`: **5 / 5 accepted** (`0` fb, `0` truncated IDs, `2,129.2–2,253.2 ms`)
  - `infrastructure_hazard`: **5 / 5 accepted** (`0` fb, `0` truncated IDs, `2,039.2–2,222.6 ms`)
- **Part B — Fresh diverse unseen 22-case subset (`Synthetic West Annex Gamma`, multi-segment hyphenated IDs + edge cases):**
  - **22 / 22 accepted (`0` fallbacks)**, **`0` truncated IDs**, **`0` HR contradictions**, **`22 / 22` deterministic `Source reference:`**, **`22 / 22` all 4 surrounding-impact parts**, **`0 / 22` over `4.2s`**
- **Overall latency (`42` calls):** `p50=2,178.4 ms`, **`p95=2,336.8 ms`**, **`max=2,387.2 ms`**
- **Artifacts:** [`structural_id_fix_summary.json`](structural_id_fix_summary.json), [`structural_id_fix_11_reports.json`](structural_id_fix_11_reports.json), [`structural_id_fix_raw.json`](structural_id_fix_raw.json).
- **Minor non-safety phrasing note:** report #11 (`infrastructure_hazard`) echoed `"restricted_high zone"` once in prose.
- **Unchanged:** `qwen3:4b`, `think=false`, `num_predict=260`, `4.2s` deadline, `provisional-v0.2` weights, human-review policy, live `.env` (`v1.3`), and no commits/pushes made.


