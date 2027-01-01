# DRISHTI — Phase 24F: Final Offline Evaluation Report

**Role:** AI_ML_OSINT (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (local work continuing from Phase 24C `c6e2048`, Phase 24D, and Phase 24E)  
**Scope:** `ai_service/` only — **NO commit, NO push, NO merge, NO deployment**  
**Active Production Policy Preserved:** `provisional-v0.2` (`30 / 25 / 20 / 15 / 5 / 5`)  
**Frozen Ollama Reporting Preserved:** `v1.4` (`qwen3:4b`, `think=false`)  
**Calibration Status:** **PENDING** — `0` real independent human labels collected; **all expectations and metrics below are synthetic validation only (NOT real-world accuracy)**.

---

## 1. Executive Summary & Recommendation

Phase 24F resolves the remaining **crowd-density × duration scoring inversion** discovered in Phase 24E (`P03_crowd_long_low` = `31.23` vs `P03_crowd_mod_high` = `27.73`) without inflating overall scores, without renormalizing missing evidence, and without modifying production `provisional-v0.2` or frozen `v1.4`.

### Recommended Offline Candidate (Awaiting Approval & Real Human Labels)
**`cand_combined_24f` (`phase24f-combined-v1`)** — strictly offline, **NOT activated**:
- Reverses the crowd-density inversion by **`+21.39 pts` separation** (`ordinary_180s_low_0_09` drops **`41.23 → 31.23 → 18.34`**, `HR=False`; `high_60s_1_69` rises **`35.23 → 27.73 → 39.73`**, `HR=True`).
- Achieves **`15/15` ordering constraints**, **`0` missed reviews (`FN=0`)**, and **`0` false alerts (`FP=0`)** against independent synthetic expectations on **both** `fresh_dev_160` and `frozen_holdout_160` (SHA-256 hashed before scoring).
- Improves synthetic ranking Spearman ρ from **`0.4513 → 0.5790`** (`+0.1277`) on `frozen_holdout_160` and **`0.3959 → 0.5435`** (`+0.1476`) on `fresh_dev_160`.
- **Zero artificial score inflation:** Phase 24D 118-scenario mean score actually **decreased** from `38.73` (`v0.2`) → `38.25` (`cand_24e`) → **`38.11`** (`cand_24f`)!

---

## 2. Root Cause & Fix — Crowd-Density Scoring Issue

### Why `cand_combined_24e` Scored `31.23` (Low Density, 180s) > `27.73` (High Density, 60s)
1. **Low ceiling on `crowd_density` (`5/100 pts`):** Even an 18× denser crowd (`1.69` vs `0.09 p/m²`) gained only `+4.00 pts` (`4.23` vs `0.23`).
2. **Additive independence from density:** A sparse 3-minute gathering (`0.09 p/m²`) earned the full `15.0 pts` of duration (`0.60 × 25`), overwhelming density by 3×!

### Phase 24F Reallocated Budget (Crowd Events Only — Still Sums to `100.0`!)
- Non-crowd events keep exact `cand_combined_24e` weights (`30/25/20/15/5/5`), balanced factors (`intr=1.00, abnd/rest=0.70, loit=0.55`), event-specific duration curves, and uncertainty-aware review gates.
- `crowd_density` / `provisional_crowd_clustering` reallocate `(duration=25 + density=5 = 30 pts)` into:
  - **`crowd_density`: `20.0 pts`** (`20.0 * min(1, density / 2.0)` when calibrated area IS available; `0.0` + `[MISSING]` + `HR=True` when area is unavailable — **never renormalized!**)
  - **`duration_sec`: `10.0 pts` modulated by density:**
    - Calibrated area available: `10.0 * min(1, dur/120) * (0.10 + 0.90 * d_norm)`
    - Calibrated area unavailable: `10.0 * min(1, dur/120) * 0.50` *(max `5.0 pts`, uncertainty preserved, `HR=True`)*
  - Explicit verified congestion/obstruction metadata (`egress_blocked=True`) triggers `CONGESTION_OBSTRUCTION_REPORTED` → `HR=True` without inferring dangerousness from raw `track_count` alone.

### Crowd-Density Before-vs-After Deep Dive

| Scenario | Dur | Tracks / Area | Density (p/m²) | Obstr. | `v0.2` (HR) | `cand_24e` (HR) | **`cand_24f` (HR)** | `24f` `dur / den` pts |
|---|---:|---|---:|---|---:|---:|---:|---|
| `ordinary_180s_low_0_09` | 180s | 6 / 65 m² | 0.09 | No | 41.23 (`F`) | 31.23 (`F`) | **18.34 (`F`)** | `1.42/10`, `0.92/20` |
| `moderate_60s_0_60` | 60s | 39 / 65 m² | 0.60 | No | 30.00 (`F`) | 22.50 (`F`) | **23.85 (`F`)** | `1.85/10`, `6.00/20` |
| `high_60s_1_69` | 60s | 110 / 65 m² | 1.69 | No | 35.23 (`T`) | 27.73 (`T`) | **39.73 (`T`)** | `4.31/10`, `16.92/20` |
| `sustained_high_180s_1_69` | 180s | 110 / 65 m² | 1.69 | No | 47.73 (`T`) | 37.73 (`T`) | **44.04 (`T`)** | `8.62/10`, `16.92/20` |
| `missing_area_50_tracks` | 60s | 50 / `None` | `None` | No | 28.50 (`T`) | 21.00 (`T`) | **18.50 (`T`)** | `2.50/10`, `0.00/20 [MISS]` |
| `obstruction_reported_60s` | 60s | 45 / 65 m² | 0.69 | Yes | 32.73 (`F`) | 25.23 (`F`) | **27.48 (`T`)** | `2.06/10`, `6.92/20` |
| `restricted_high_180s_corr` | 180s | 110 / 65 m² | 1.69 | Yes | 81.23 (`T`) | 71.23 (`T`) | **77.54 (`T`)** | `8.62/10`, `16.92/20` |

---

## 3. Historical CV Replay (`118` Phase 24D Scenarios incl. Diamond's Inputs)

| Policy | Mean Score | Min | Max | ≥ 70 | HR=True Count (%) |
|---|---:|---:|---:|---:|---:|
| `provisional-v0.2` *(ACTIVE)* | 38.73 | 0.0 | 100.0 | 12 | 86 / 118 (`72.9%`) |
| `cand_combined_24e` | 38.25 | 0.0 | 100.0 | 12 | 93 / 118 (`78.8%`) |
| **`cand_combined_24f`** | **38.11** | 0.0 | 100.0 | 12 | 93 / 118 (`78.8%`) |

*(Full scenario-by-scenario diffs, contributions, and triggers saved locally in `phase24f_118_comparison.csv`.)*

---

## 4. Fresh 320-Scenario Evaluation (`dev_160` + `frozen_holdout_160`)

- `fresh_dev_160.jsonl` (`seed=20270201`, `160` cases)
- `frozen_holdout_160.jsonl` (`seed=20270202`, `160` cases, **`SHA-256 = 89087f30ceea247fd8cb0c36bff3883de0a18c5c1cb17f92a78e9a541c243f8d`**, hashed BEFORE scoring — zero tuning against holdout).
- **Important disclaimer:** TP/FN/FP/TN and Spearman ρ below measure agreement with **pre-registered synthetic expectations**, **NOT** real-world accuracy or independent human labels!

| Split | Policy | Mean Score | HR Workload | Syn. TP / FN / FP / TN | Syn. Recall / Prec | Syn. ρ | Constraints |
|---|---|---:|---:|---|---|---:|---:|
| `dev_160` | `baseline_v0_2` | 46.23 | 81.9% | 130 / **8** / **1** / 21 | 0.9420 / 0.9924 | 0.3959 | 8/15 |
| `dev_160` | `cand_combined_24e` | 46.78 | 86.2% | 138 / 0 / 0 / 22 | 1.0000 / 1.0000 | 0.4770 | 14/15 |
| **`dev_160`** | **`cand_combined_24f`** | **47.02** | **86.2%** | **138 / 0 / 0 / 22** | **1.0000 / 1.0000** | **0.5435** | **15/15** |
| `hold_160` | `baseline_v0_2` | 44.33 | 84.4% | 134 / **8** / **1** / 17 | 0.9437 / 0.9926 | 0.4513 | 8/15 |
| `hold_160` | `cand_combined_24e` | 44.67 | 88.1% | 141 / **1** / 0 / 18 | 0.9930 / 1.0000 | 0.5112 | 14/15 |
| **`hold_160`** | **`cand_combined_24f`** | **45.06** | **88.8%** | **142 / 0 / 0 / 18** | **1.0000 / 1.0000** | **0.5790** | **15/15** |

### Per-Event Breakdown on `frozen_holdout_160` (`cand_combined_24f` vs `baseline_v0_2`)

| Event Type | n | `v0.2` Mean (HR%) | `cand_24e` Mean (HR%) | **`cand_24f` Mean (HR%)** |
|---|---:|---:|---:|---:|
| `perimeter_loitering` | 31 | 44.78 (38.7%) | 39.24 (54.8%) | **39.24 (54.8%)** |
| `zone_intrusion` | 30 | 57.33 (100.0%) | 61.99 (100.0%) | **61.99 (100.0%)** |
| `crowd_density` | 32 | 41.32 (87.5%) | 33.48 (90.6%) | **35.42 (93.8%)** |
| `abandoned_object` | 30 | 42.34 (100.0%) | 44.19 (100.0%) | **44.19 (100.0%)** |
| `restricted_area_presence` | 28 | 43.39 (100.0%) | 52.27 (100.0%) | **52.27 (100.0%)** |
| `unavailable` *(missing CV)* | 6 | 0.00 (100.0%) | 0.00 (100.0%) | **0.00 (100.0%)** |

*(Per-event metrics for `dev_160` and all exact values are in `phase24f_summary.json`.)*

---

## 5. Isolated Loopback Ollama `v1.4` Verification (`qwen3:4b`, `think=false`)

Temporary localhost-only `127.0.0.1:11434` instance (`OLLAMA_NUM_PARALLEL=2`, stopped cleanly afterward; zero production services touched):

- **Cold-start test:** `elapsed_ms = 3,965.1 ms`, `used_fallback = False`, exact 10 fields *(startup warmup remains mandatory since cold starts can exceed `4.2s` under load)*.
- **Warm-inference tests (`4/4` accepted on 1st attempt, `0` fallbacks, ALL `≤ 4.2s`):**

| Case | Policy Score (vs `v0.2`) | HR | Latency (ms) | Exact 10f & Factor Match | Notable Output Check |
|---|---:|---|---:|---|---|
| `crowd_ordinary_180s_low` | **18.34** *(41.23)* | `False` | 1201.1 | `True` / `True` | `duration 1.42/10, crowd density 0.92/20 = 18.34/100`; `Routine monitoring` |
| `crowd_high_60s_1_69` | **39.73** *(35.23)* | `True` | 1669.6 | `True` / `True` | `duration 4.31/10, crowd density 16.92/20 = 39.73/100`; `crowd density proxy is elevated` |
| `crowd_missing_area_50` | **18.50** *(28.50)* | `True` | 1591.0 | `True` / `True` | `coverage: 65%`, `Unavailable factors: camera corroboration, crowd density; not assumed safe` |
| `location_conflict_loit` | **24.11** *(28.75)* | `True` | 1453.2 | `True` / `True` | `CONFLICTING (zone_id mismatch...)`; `reasons: location conflict requires verification` |

- **Deadline fallback safeguard test (simulated `AI_TIMEOUT`):** `model_name = "fallback"`, `threat_score_preserved = True`, `human_review_required = True`, `exact_10_fields = True`.

---

## 6. Final Verification Suite Results

| Verification Check | Result |
|---|---|
| Runtime `pytest` (`ai_service/.venv`) | **`267 passed, 1 warning, 25 subtests passed` (`2.51s`)** |
| Research `pytest` (`ai_service/experiments/.venv`, incl. `test_phase24f_crowd.py`) | **`39 passed` (`2.60s`)** |
| Phase 23 `1,500`-case offline evaluation | **`1,500/1,500` schema (`100%`), `0` HR violations, `0` `expected_severity` diffs** (`44` loc conflicts un-gated in active `v0.2`) |
| Fresh `9,098`-case synthetic scoring audit | **`9,098/9,098` passed, `0` findings** |
| Diagnostic plots | `plots/phase24f_crowd_density_interaction.png`, `plots/phase24f_historical_118_by_category.png`, `plots/phase24f_frozen_holdout_160_summary.png` |

---

## 7. Remaining Weaknesses & Real-World Calibration Requirements

1. **Zero real human labels collected:** Until two independent reviewers annotate Phase 24C's `pilot_40_annotation_form.csv` and expand toward `≥ 200` adjudicated scenarios, all weights, thresholds, and curves remain **provisional uncalibrated heuristics**.
2. **Unconfigured runtime ceiling (`55.0/100`):** Intentionally retained (no renormalization). Real `AI_ZONE_RISK_MAP`, `AI_ZONE_AREA_SQM_MAP`, and `AI_LIGHTING_RISK_MAP` approval is required for live `zone-north-gate` scoring.
3. **Minor frozen `v1.4` wording items (deferred until `v1.4` reopens):**
   - Deterministic `Surrounding impact` footer lists `"calibrated occupancy/density"` under `Impact unknowns:` even when calibrated density is available.
   - On `location_conflict_loit`, the deterministic footer clearly states the `zone_id` mismatch and mandatory conflict review, while the LLM's brief prose sentence still references dwell duration vs perimeter rules.
4. **High overall HR workload (`86–89%` on mixed synthetic suites):** Primarily driven by unconditional category-level review gates (`zone_intrusion`, `abandoned_object`, `restricted_area_presence`) plus missing context — reducing operator workload requires team policy sign-off after collecting real review outcomes.
5. **CV upstream dependencies:** Diamond's `CV/bytetrack_test.py` currently omits the computed `people_in_zone` count and freezes `duration_sec` at `5.0s`.

---

## 8. Local Artifacts Produced (Uncommitted / Unpushed)

- `ai_service/experiments/phase24f/policies_24f.py`
- `ai_service/experiments/phase24f/evaluate_phase24f.py`
- `ai_service/experiments/phase24f/fresh_dev_160.jsonl`, `frozen_holdout_160.jsonl`, `frozen_holdout_160_manifest.json`
- `ai_service/experiments/phase24f/phase24f_summary.json` & `phase24f_118_comparison.csv` *(local, gitignored by `*.csv`)*
- `ai_service/experiments/phase24f/phase24f_loopback_v14_samples.json`
- `ai_service/experiments/phase24f/plots/*.png` *(3 diagnostic plots)*
- `ai_service/tests/test_phase24f_crowd.py`
- `ai_service/experiments/phase24f/PHASE24F_FINAL_EVALUATION_REPORT.md`
