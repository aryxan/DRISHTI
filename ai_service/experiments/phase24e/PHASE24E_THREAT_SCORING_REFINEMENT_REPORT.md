# DRISHTI — Phase 24E: Threat-Scoring Refinement and Candidate Evaluation Report

**Role:** AI_ML_OSINT (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (local work continuing from Phase 24C `c6e2048` and local Phase 24D)  
**Scope:** `ai_service/` only — **NO commit, NO push, NO merge, NO deployment**  
**Active Production Policy Preserved:** `provisional-v0.2` (`30 / 25 / 20 / 15 / 5 / 5`)  
**Frozen Ollama Prompt Preserved:** `v1.4` (`qwen3:4b`, `think=false`)  
**Calibration Status:** **PENDING** — `0` independently reviewed human annotations collected; **all results below are synthetic validation only (NOT real-world accuracy)**.

---

## 1. Executive Summary

Six separately versioned offline scoring candidates were implemented in [`policies.py`](policies.py) (keeping production `provisional-v0.2` and `ai_service/threat_engine.py` completely unchanged) and evaluated across **8 suites** (`20` active manual CV tests, `118` Phase 24D replayed scenarios, `40` Phase 24C pilot cases, `600`-case & `240`-case Phase 21A/21B suites, `1,500`-case Phase 23 suite, `12` new sparse-vs-enriched CV pairs, and a **frozen unseen `120`-case holdout** hashed before scoring) plus isolated loopback `qwen3:4b` `v1.4` checks.

**Recommended Offline Candidate (for future approval AFTER real human labels):** **`cand_combined_24e` (`phase24e-combined-v1`)** — **NOT** because it produces higher scores (its mean score is actually **-0.48 pts lower** than baseline on Phase 24D!), but because it achieves:
- **100% ordering-constraint agreement** across all 3 constraint suites (`26/26` on 600-case, `8/8` on unseen 240-case, `16/16` on frozen holdout 120; baseline: `24/26`, `6/8`, `8/16`).
- **0 missed synthetic mandatory reviews** (`FN=0` on 600-case and 240-case; baseline: `5` and `23`).
- **0 un-gated location conflicts** on Phase 23's `1,500`-case suite (baseline & `cand_combined_70`: **`44`** un-gated!).
- **0 artificial score inflation** (Phase 24D mean `38.25` vs baseline `38.73`; frozen holdout mean `49.60` vs baseline `49.61`, vs `cand_combined_70` `52.01`).
- **0 mandatory safety violations**, **100% determinism**, **100% duplicate invariance**, and **no score renormalization** of missing features.

---

## 2. Candidate Policies Implemented (All Offline, `30/25/20/15/5/5` Weights Preserved)

| Candidate Key | Version | Event Factors (`intr / loit / abnd / rest / crowd`) | Duration Curve (Max 25 pts) | Review & Confidence Changes |
|---|---|---|---|---|
| `baseline_v0_2` *(ACTIVE)* | `provisional-v0.2` | `1.00 / 0.65 / 0.50 / 0.50 / 0.40` | Uniform linear cap `120s` | Hidden `0.90` missing-zone conf penalty; no dwell/conflict gates |
| `cand_combined_70` | `phase21b-combined-70` | `1.00 / 0.65 / 0.70 / 0.70 / 0.40` | Uniform linear cap `120s` | Adds prolonged-dwell gate (`zone_risk >= 0.60`, `dur >= 60s`) |
| `cand_category_factors_v1` | `phase24e-cat-balanced-v1` | `1.00 / 0.55 / 0.70 / 0.70 / 0.40` | Uniform linear cap `120s` | Rebalances loitering down slightly (`0.65→0.55`) instead of blanket inflation |
| `cand_event_duration_v1` | `phase24e-event-duration-v1` | Baseline (`1.00 / 0.65 / 0.50 / 0.50 / 0.40`) | **Event-specific v1** (below) | Isolates duration-curve effect cleanly |
| `cand_uncertainty_review_v1` | `phase24e-uncertainty-review-v1` | Baseline | Uniform linear cap `120s` | Removes `0.90` conf cliff; adds `abandoned_object` missing-zone, `location_conflict`, sensitive-zone dwell (`>=0.60`), & sparse extended (`cov<0.60, dur>=60s`) gates. **NO renormalization.** |
| **`cand_combined_24e`** | **`phase24e-combined-v1`** | **`1.00 / 0.55 / 0.70 / 0.70 / 0.40`** | **Event-specific v1** | **Full justified combination (NO score renormalization)** |

### Provisional Event-Specific Duration Curves (`event_specific_v1`, max 25 pts)
- **`zone_intrusion` / `zone_breach` / `intrusion` (breach persistence):** `min(1.0, 0.35 + 0.65 * d/120)` — brief crossing already meaningful.
- **`restricted_area_presence` / `presenc` (presence duration):** `min(1.0, 0.20 + 0.80 * d/120)`.
- **`perimeter_loitering` (dwell duration):** `0.06 * d/10` for `d <= 10s`, then smooth ramp to `1.0` at **`180s`** (brief pauses stay low; differentiates `120s` vs `180s`!).
- **`abandoned_object` (unattended duration):** `0.15 * d/15` for `d <= 15s`, then smooth ramp to `1.0` at **`240s`**.
- **`crowd_density` (observation duration, NOT threat growth):** `min(0.60, 0.60 * d/180)` — caps duration at `15/25 pts` so a long low-density plaza is NOT treated as max threat.

*All category factors and duration curves are provisional, uncalibrated heuristics pending Phase 24C independent human labels.*

---

## 3. Multi-Suite Comparative Results (Synthetic Validation Only)

**Frozen unseen holdout hash (generated before scoring):** `frozen_unseen_holdout_120.jsonl` (`seed=20270101`, `SHA-256 = ef1041ec16cf01c34f48e5b90bda332505ee919e688237d83f81f77e6d57f13d`).

| Candidate | 600 Cons | 600 ρ *(syn)* | 600 FN | 240 Cons | 240 FN | Holdout 120 Cons | Holdout Mean | Phase 24D Mean | Phase 24D HR% | P23 Un-gated Loc Conflicts | Safety Viol. |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_v0_2` | 24/26 | 0.7503 | 5 | 6/8 | 23 | 8/16 | 49.61 | 38.73 | 72.9% | **44** | 0 |
| `cand_combined_70` | **26/26** | 0.8050 | **0** | **8/8** | **0** | **16/16** | 52.01 | 40.41 | 78.8% | **44** | 0 |
| `cand_category_factors_v1` | **26/26** | **0.8128** | 6 | **8/8** | 23 | **16/16** | 51.41 | 39.40 | 72.9% | **44** | 0 |
| `cand_event_duration_v1` | 25/26 | 0.7572 | 8 | 7/8 | 23 | 12/16 | 47.80 | 37.59 | 72.9% | **44** | 0 |
| `cand_uncertainty_review_v1` | 24/26 | 0.7503 | **0** | 6/8 | **0** | 8/16 | 49.61 | 38.73 | 78.8% | **0** | 0 |
| **`cand_combined_24e`** | **26/26** | 0.8071 | **0** | **8/8** | **0** | **16/16** | **49.60** | **38.25** | 78.8% | **0** | **0** |

*Note why `cand_category_factors_v1` (`FN=6`) and `cand_event_duration_v1` (`FN=8`) alone missed extra synthetic reviews: lowering loitering base (`0.65→0.55`) and extending its duration cap (`120s→180s`) dropped 1–3 prolonged restricted-zone loitering cases below `70.0`. Pairing them with the explicit `prolonged_dwell_sensitive_zone` trigger in `cand_combined_24e` eliminates ALL missed reviews (`FN=0`) without inflating scores!*

---

## 4. Corrected vs Unresolved Behavior (Paired Controlled Scenarios)

### Corrected Examples (`baseline_v0_2` → `cand_combined_24e`)
- **Ordering inversion fixed without inflation (`P05`/`P06`, 45s controlled dusk):**
  - `perimeter_loitering`: `43.46` → **`37.42`** (`HR=False`)
  - `abandoned_object`: `38.96` → **`42.16`** (`HR=True`, now `+4.74` above loitering)
  - `restricted_area_presence`: `38.96` → **`48.08`** (`HR=True`, now `+10.66` above loitering)
- **Sparse ByteTrack 5s vs updated 90s controlled dwell (`P01`):** `20.54→17.25` (`HR=False`) vs `52.87 HR=False` → **`43.68 HR=True`**.
- **Flat duration saturation removed (`P11`, controlled dusk):** `120s` vs `180s` loitering changed from flat `59.04 / 59.04` (`HR=False`) to **`47.75 / 56.04`** (`+8.29 pts`, both `HR=True`).
- **Hidden confidence-penalty cliff removed (`P09`, unconfigured `conf=0.65`):** `ac: 0.585 (HR=True)` → **`ac: 0.65 (HR=False)`**, while extended sparse events (`P12`, `75s`, `cov=55%`) remain explicitly `HR=True` (`SPARSE_CONTEXT_EXTENDED_EVENT`).
- **Location conflict gated (`P10`):** Conflicting `zone_id` loitering flipped `HR=False` → **`HR=True`** (`LOCATION_CONFLICT_DETECTED`).
- **Brief intrusion vs brief loitering (`P07`, 5s open daylight):** `loit` `24.58→21.29` (`HR=False`) vs `intr` `35.08→43.47` (`HR=True`).
- **Unverified vs verified 2-cam corroboration (`P08`):** preserved exact `+15.0 pts` separation (`62.92` vs `77.92`).

### Unresolved / Honest Remaining Limitations
- **Crowd density weight compression (`P03`):** `180s` low density (`0.09 p/m²`, daylight) dropped sharply from `41.23 → 31.23` (`-10.0 pts`), but still scores `+3.5 pts` above `60s` high density (`1.69 p/m²`, dusk: `35.23 → 27.73`, `HR=True`), because `crowd_density` carries only `5/100 pts` weight while duration carries up to `15/100 pts` (capped at `0.60×25`). Solving that cleanly requires adjusting the `30/25/20/15/5/5` weight split after human labels are collected.
- **Unconfigured `55.0/100` ceiling remains intentional:** We deliberately refused to renormalize missing features to avoid fabricating risk scores. Approving real `AI_ZONE_RISK_MAP`, `AI_ZONE_AREA_SQM_MAP`, and `AI_LIGHTING_RISK_MAP` values remains essential operationally.
- **Minor `v1.4` prose detail on `LOCATION_CONFLICT_DETECTED`:** In loopback testing (`P10_conflict_loc_loit`), the deterministic footer correctly reports `reasons: location conflict requires verification` and `CONFLICTING (zone_id mismatch...)`, while the LLM's short sentence still references dwell duration vs zone rules; minor prompt refinement can follow if `cand_combined_24e` is later approved.

---

## 5. Isolated Loopback Ollama `v1.4` Verification (`qwen3:4b`, `think=false`)

Ran isolated localhost-only `127.0.0.1:11434` (`OLLAMA_NUM_PARALLEL=2`, temporary process terminated cleanly afterward; zero production services touched):

| Scenario | Policy | Score | Conf | HR | 10 Fields | Breakdown Match | Fallback | Latency (ms) |
|---|---|---:|---:|---|---|---|---|---:|
| `P05_abnd_45s_ctrl` | `baseline_v0_2` | 38.96 | 0.92 | `True` | `True` | `True` | `False` | 5106.5 *(cold 1st)* |
| `P05_abnd_45s_ctrl` | `cand_combined_24e` | **42.16** | 0.92 | `True` | `True` | `True` | `False` | **1702.7** |
| `P10_conflict_loc_loit` | `baseline_v0_2` | 28.75 | 0.90 | `False` | `True` | `True` | `False` | **1281.3** |
| `P10_conflict_loc_loit` | `cand_combined_24e` | **24.11** | 0.90 | **`True`** | `True` | `True` | `False` | **1527.8** |
| `P09_uncfg_conf_065` | `baseline_v0_2` | 22.62 | 0.585 | `True` | `True` | `True` | `False` | **1565.2** |
| `P09_uncfg_conf_065` | `cand_combined_24e` | **18.69** | **0.65** | **`False`** | `True` | `True` | `False` | **1218.5** |

- **6/6** accepted on first attempt (`0` fallbacks), **6/6** exact 10-field contract, **6/6** exact score/explanation match, **5/5** warm latencies `1,218.5–1,702.7 ms` (well inside `4.2s` deadline).

---

## 6. Plots & Regression Verification

### Diagnostic Plots Generated
- `ai_service/experiments/phase24e/plots/phase24e_duration_curves.png`
- `ai_service/experiments/phase24e/plots/phase24e_score_distributions_by_category.png`
- `ai_service/experiments/phase24e/plots/phase24e_ordering_and_hr_comparison.png`

### Test Suites Passed
- **Runtime `pytest` (`ai_service/.venv`):** **`267 passed, 1 warning, 25 subtests passed` in `2.71s`**
- **Research `pytest` (`ai_service/experiments/.venv`, incl. new `test_phase24e_candidates.py`):** **`36 passed` in `3.04s`**
- **Phase 23 `1,500`-case offline audit** & **Fresh `9,098`-case scoring audit** verified in Phase 24D against unchanged production code (`1,500/1,500` schema, `9,098/9,098` pass).

---

## 7. Remaining Requirements Before Real Calibration or Activation

1. Collect independent blinded human annotations from two reviewers using **Phase 24C** (`pilot_40_annotation_form.csv`), evaluate inter-rater κ (`evaluate_agreement.py`), and expand toward `≥ 200` adjudicated cases.
2. Only then run constrained learned-weight calibration (`future_training_pipeline.py`) against genuine human labels — **never** against synthetic rules or `expected_severity` strings.
3. Review and approve (with Aryan & Diamond) whether to promote `cand_combined_24e` (`phase24e-combined-v1`), configure approved `zone-north-gate` maps, and forward `people_in_zone` + dwell updates from `CV/bytetrack_test.py`.

---

## 8. Local Artifacts Produced (Uncommitted / Unpushed)

- `ai_service/experiments/phase24e/policies.py`
- `ai_service/experiments/phase24e/evaluate_phase24e.py`
- `ai_service/experiments/phase24e/frozen_unseen_holdout_120.jsonl` & `frozen_unseen_holdout_manifest.json`
- `ai_service/experiments/phase24e/phase24e_summary.json`
- `ai_service/experiments/phase24e/phase24e_paired_comparison.csv` & `phase24e_118_comparison.csv` *(local, gitignored by `*.csv`)*
- `ai_service/experiments/phase24e/phase24e_loopback_v14_comparison.json`
- `ai_service/experiments/phase24e/plots/*.png` *(3 diagnostic plots)*
- `ai_service/tests/test_phase24e_candidates.py`
- `ai_service/experiments/phase24e/PHASE24E_THREAT_SCORING_REFINEMENT_REPORT.md`
