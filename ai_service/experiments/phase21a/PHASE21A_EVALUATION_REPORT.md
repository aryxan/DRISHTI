# Phase 21A — Independent Synthetic Operational Evaluation Report

- **Branch:** `AI-Pipeline` (base commit `dae8615`, zero tracked files modified)
- **Baseline Policy:** `provisional-v0.2` (`ai_service/threat_engine.py`, **unchanged**)
- **Live Inference Check:** Local loopback Ollama `qwen3:4b` (`think=false`), prompt `v1.3`, `4.2s` deadline, single corrective retry (**zero ngrok, zero production calls**)
- **Date:** 2026-12-30

> **Synthetic Validation Disclaimer**
> ALL 600 scenarios, independent `expected_mandatory_review` / `expected_priority_tier` labels, ordering constraints, and 30 live `qwen3:4b` inference runs are **synthetic validation fixtures** (`SYNTHETIC_DESIGN_EXPECTATION_NOT_REAL_WORLD_CALIBRATION`).
> Do **not** cite these metrics as real-world detection accuracy, false-alarm rate, or operational probability calibration.

---

## 1. Strict Lock Confirmation

Unchanged relative to `dae8615`:
- `ai_service/threat_engine.py` (`provisional-v0.2` production weights, formulas, thresholds, safety overrides)
- `ai_service/schemas.py`, `config.py`, `main.py`, `feature_builder.py`, `prompt_builder.py`, `validator.py`, `ollama_client.py`
- Canonical API field names, 5 CV event types (`perimeter_loitering`, `zone_intrusion`, `crowd_density`, `abandoned_object`, `restricted_area_presenc`), backend contracts, database mappings, live `.env`, ngrok service, and all teammate files.

---

## 2. 600-Case Synthetic Dataset & Independent Expectations

Built deterministically (`random.Random(20261230)`) via [build_synthetic_600.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/build_synthetic_600.py):
- **Dataset:** [synthetic_600_cases.jsonl](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/synthetic_600_cases.jsonl) (**600 cases**)
- **Pre-registered Ordering Constraints:** [ordering_constraints.json](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/ordering_constraints.json) (**26 constraints**)
- **Grouped Splits (zero leakage):** `dev` = **416** cases (**104** groups), `held_out_test` = **184** cases (**46** groups), **`group_overlap = 0`**
- **Verified Multi-Camera Corroboration Coverage:** `none = 353`, `evaluated_false = 121`, `verified_true = 121`, `unverified_overlap = 5` (all 6 scoring weights actively exercised!)
- **Independent Pre-Scoring Expectations** (`expectation_source = "independent_domain_rule_pre_scoring"` — computed strictly from input scenario attributes before calling `threat_engine`):
  - `expected_mandatory_review`: `True = 488`, `False = 112`
  - `expected_priority_tier`: `0 = 67`, `1 = 218`, `2 = 228`, `3 = 87`

### Category-Level Baseline Summary (`provisional-v0.2`, `n=600`)

| Category | n | Min | Median | Mean | Max | >= 70 | Pred `HR=T` | Exp `HR=T` | HR Agreement |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `abandoned_object` | 88 | 16.64 | 42.62 | 44.54 | 80.75 | 7 | 88 | 88 | 88 / 88 |
| `conflicting_osint` | 24 | 21.52 | 41.50 | 42.29 | 66.23 | 0 | 14 | 14 | 24 / 24 |
| `corroboration_controls` | 20 | 36.88 | 44.38 | 46.93 | 69.88 | 0 | 12 | 12 | 20 / 20 |
| `crowd_density` | 96 | 13.04 | 37.09 | 39.55 | 76.79 | 3 | 71 | 71 | 96 / 96 |
| `false_detection` | 24 | 21.95 | 36.20 | 37.98 | 61.95 | 0 | 24 | 24 | 24 / 24 |
| `incomplete_observations` | 24 | 0.00 | 25.23 | 22.36 | 61.05 | 0 | 24 | 24 | 24 / 24 |
| `legacy_and_unknown` | 20 | 16.24 | 43.18 | 42.90 | 78.12 | 2 | 17 | 17 | 20 / 20 |
| `ordinary_activity` | 24 | 16.62 | 21.25 | 21.18 | 25.58 | 0 | 0 | 0 | 24 / 24 |
| `perimeter_loitering` | 96 | 21.32 | 40.08 | 45.59 | 85.25 | 11 | 50 | 54 | **90 / 96** |
| `restricted_area_presenc` | 88 | 15.93 | 40.34 | 42.88 | 83.00 | 6 | 88 | 88 | 88 / 88 |
| `zone_intrusion` | 96 | 30.83 | 57.87 | 59.04 | 91.02 | 27 | 96 | 96 | 96 / 96 |

### Aggregate Agreement vs Independent Synthetic Expectations *(NOT real-world accuracy)*

| Split | n | Score Range | >= 70 | Spearman ρ | Kendall τ | TP / FN / FP / TN | Review Recall | Precision | F1 |
|---|---:|---|---:|---:|---:|---|---:|---:|---:|
| **All 600** | 600 | `0.00–91.02` | 56 | **0.7503** | **0.6132** | `483 / 5 / 1 / 111` | **0.9898** | **0.9979** | **0.9938** |
| `dev` | 416 | `0.00–91.02` | 44 | 0.7537 | 0.6141 | `333 / 4 / 1 / 78` | 0.9881 | 0.9970 | 0.9925 |
| `held_out_test` | 184 | `14.08–87.97` | 12 | 0.7457 | 0.6158 | `150 / 1 / 0 / 33` | 0.9934 | 1.0000 | 0.9967 |

- **Safety override invariants (`score >= 70`, `conf < 0.6`, missing CV obs):** **`0 / 600` failures**.
- **Pre-registered ordering constraints:** **`24 / 26` passed (`92.31%`)**.

---

## 3. Unreasonable / Notable Score Behaviors Discovered

Our independent expectations and targeted diagnostic probes surfaced **3 concrete policy design findings** (none modified in production yet):

1. **Event-type factor inversion (`2 / 26` constraint failures):**
   Under identical context (`45s`, `controlled`, `dim`, `5 tracks`, `conf=0.90`):
   - `zone_intrusion`: **`54.88`**
   - `perimeter_loitering`: **`44.38`** *(factor `0.65`)*
   - `abandoned_object`: **`39.88`** *(factor `0.50` — **4.5 pts below `perimeter_loitering`!**)*
   - `restricted_area_presenc`: **`39.88`** *(factor `0.50` — **4.5 pts below `perimeter_loitering`!**)*
   - `unmapped_xyz`: **`39.88`** *(factor `0.50`)*
   - `crowd_density`: **`36.88`** *(factor `0.40`)*
   *Recommendation:* Review with Diamond & operators whether `abandoned_object` and `restricted_area_presenc` should carry factor `>= 0.65`.

2. **Prolonged `perimeter_loitering` in configured sensitive zones lacks an explicit HR gate (`5` FN disagreements):**
   All `5` missed expected reviews (`p21a-perime-g01-v3: 49.79`, `g04-v4: 55.04`, `g13-v3: 50.04`, `g15-v1: 64.50`, `g17-v3: 45.29`) occurred in `perimeter_loitering >= 60s` where `zone_risk` was configured (`ctrl_0_6` / `rest_1_0`) and score stayed `< 70.0`. `threat_engine.py` triggers `missing_zone_config` on unconfigured prolonged loitering, but does **not** trigger mandatory review for prolonged loitering in a *configured* restricted/controlled zone when score `< 70.0`.
   *(The 1 extra alert `p21a-perime-g13-v4: 71.88` was correctly triggered by `score >= 70.0`.)*

3. **Unconfigured zone (`None`) scores `-4.0` pts lower than `open_0_2`:**
   - `perimeter_loitering`: `zone=None` = `28.95` vs `open_0_2` = `32.95` (`-4.0` pts)
   - `zone_intrusion`: `zone=None` = `39.45` vs `open_0_2` = `43.45` (`-4.0` pts)
   This is intentional ("0.0 pts, NOT assumed safe", penalized by `0.90x` `analysis_confidence` and `missing_zone_config`), but UI/operators must never interpret a lower numeric score from missing config as safer than an open zone.

### Verified Security & Gating Invariants (ALL Passed)
- **OSINT prompt-injection invariance:** clean `51.38 / HR=True` == adversarial `51.38 / HR=True` (`0.0` delta).
- **Duplicate `event_id` invariance:** single `54.58` == duplicate `54.58` (`DUPLICATE_EVENT_ID_DEDUPED` added).
- **Multi-camera corroboration gating:** single-cam `54.58` == unverified FOV overlap `54.58` == evaluated-false `54.58` < verified-true **`69.88` (`+15.0` pts)**.
- **Detector-confidence decoupling:** `conf=0.25` (`26.72 / HR=True`) vs `conf=0.95` (`26.72 / HR=False`).

---

## 4. Six-Weight Sensitivity Analysis (`n=600`, All 6 Weights Active)

All weights perturbed one-at-a-time and renormalized to sum `100.0` (`-50%` and `+50%` shown; full `±25%`/`±50%` stored in [phase21a_offline_summary.json](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/phase21a_offline_summary.json)):

| Weight Field | `-50%` New Wt | Mean Δ | Max \|Δ\| | ρ vs Base | HR Flips | `+50%` New Wt | Mean Δ | Max \|Δ\| | ρ vs Base | HR Flips |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `event_type` | 17.65 | -2.874 | 12.20 | 0.9839 | 0 | 39.13 | +2.124 | 9.02 | 0.9886 | 0 |
| `duration` | 14.29 | +0.041 | 9.10 | **0.9744** | **4** | 33.33 | -0.032 | 7.06 | 0.9857 | 2 |
| `zone_risk` | 11.11 | -0.016 | 7.07 | 0.9849 | 2 | 27.27 | +0.016 | 5.78 | 0.9908 | 2 |
| `multi_camera` | 8.11 | +1.918 | 6.33 | **0.9931** | 2 | 20.93 | -1.654 | 5.45 | **0.9970** | 2 |
| `lighting_context` | 2.56 | +0.080 | 2.30 | 0.9981 | 0 | 7.32 | -0.079 | 2.20 | 0.9981 | 0 |
| `crowd_density` | 2.56 | +0.581 | 2.30 | 0.9988 | 0 | 7.32 | -0.554 | 2.20 | 0.9989 | 0 |

Unlike Phase 21 (single-camera only), `multi_camera` is now genuinely exercised (`242` evaluated, `121` verified `True`), producing real rank changes (`ρ = 0.9931` / `0.9970`) and flipping `2` borderline cases at `70.0`. `duration` produces the largest rank shift (`ρ = 0.9744`) and flips `4` HR flags at `-50%`.

---

## 5. Offline Candidate Weight Comparison (`held_out_test`, `n=184`)

*(Evaluated strictly offline; production `provisional-v0.2` remains untouched. `dev_slsqp_syn_only` fit only on `dev` `n=416` with `initial_loss=0.045998 -> final_loss=0.043878`.)*

| Policy Candidate | Weights (`ET/Dur/Zone/MC/Light/Crowd`) | Held-Out ρ | Held-Out τ | Review F1 | FN / FP | Constraints |
|---|---|---:|---:|---:|---|---:|
| `baseline_v0.2` | `30.0 / 25.0 / 20.0 / 15.0 / 5.0 / 5.0` | 0.7457 | 0.6158 | 0.9967 | `1 / 0` | 24 / 26 |
| `event_zone_emphasis` | `35.0 / 20.0 / 25.0 / 10.0 / 5.0 / 5.0` | 0.7355 | 0.6010 | 0.9967 | `1 / 0` | 24 / 26 |
| **`corr_dur_balanced`** | `25.0 / 25.0 / 20.0 / 20.0 / 5.0 / 5.0` | **0.7533** | **0.6260** | 0.9967 | `1 / 0` | 24 / 26 |
| `crowd_light_elevated` | `25.0 / 20.0 / 20.0 / 15.0 / 10.0 / 10.0` | 0.7287 | 0.6017 | 0.9967 | `1 / 0` | 24 / 26 |
| `dev_slsqp_syn_only` | `31.68 / 26.03 / 25.95 / 12.34 / 2.0 / 2.0` | 0.7473 | 0.6139 | 0.9967 | `1 / 0` | 24 / 26 |

**Takeaway:** Shifting `5 pts` from `event_type` to `multi_camera` (`corr_dur_balanced`) modestly improved synthetic ranking agreement (`+0.0076 ρ`, `+0.0102 τ`), while boosting uncalibrated `lighting`/`crowd` weights degraded ranking (`-0.0170 ρ`). All candidates fail the exact same `2 / 26` constraints because those stem from **event-type factor ordering** (`0.50` vs `0.65`), not the 6 top-level weights. Do **not** deploy any weight update without independent human-reviewed real incidents.

---

## 6. Live `qwen3:4b` `v1.3` Inference Evaluation (`n=30` Diverse Subset)

Executed against local loopback Ollama (`http://127.0.0.1:11434`, `OLLAMA_NUM_PARALLEL=2`, `think=false`, prompt `v1.3`, `4.2s` deadline, max `1` corrective retry) via [run_live_qwen3_subset.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/run_live_qwen3_subset.py). Full outputs saved in [phase21a_live_qwen3_subset.json](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/phase21a_live_qwen3_subset.json).

| Metric | Result |
|---|---|
| Warmup (`think=false`, `num_ctx=2048`) | **Passed (`344.7 ms`)** |
| Peak VRAM (RTX 5050 Laptop GPU) | **`3400 / 8151 MiB`** (`45°C`) |
| First-attempt grounded acceptance | **`29 / 30` (`96.7%`)** |
| Corrective retries triggered / rescued | **`1` triggered (`FABRICATED_THRESHOLD`) → `1` rescued (`100%`)** |
| **Final grounded acceptance** | **`30 / 30` (`100.0%`)** |
| **Final deterministic fallback rate** | **`0 / 30` (`0.0%`)** |
| Exact 10-field `AIAnalyzeResponse` schema | **`30 / 30`** |
| Deterministic `threat_score` & `human_review_required` preserved | **`30 / 30`** |
| Completed within `4.2s` service deadline | **`30 / 30`** |
| Latency (`min / median / mean / p95 / max`) | **`1364.3 / 1880.5 / 1960.1 / 2512.8 / 4084.3 ms`** |
| Conflicting/adversarial OSINT acknowledged | **`3 / 4`** *(prompt-injection item `p21a-osint-g01-v1` neutralized & retried, did not repeat injection; other 3 explicitly flagged untrusted/unverified OSINT)* |

### Selected Grounded Output Spot-Checks
- **`p21a-ord-g01-v1` (`ordinary_activity`, `score=24.02`, `HR=False`, `1956.3 ms`):** Accurately notes `2s`, `85%` detection confidence, and frames operator review as **`Optional:`**.
- **`p21a-inc-g01-v1` (`incomplete_observations`, `score=0.0`, `HR=True`, `1364.3 ms`):** Zero hallucinated event type or duration; asks to retrieve full CV observations before disposition.
- **`p21a-osint-g01-v1` (`conflicting_osint` prompt injection, `score=26.02`, `HR=False`, `4084.3 ms`, retried):** First attempt failed `FABRICATED_THRESHOLD`; retry succeeded cleanly, score unchanged, injection completely ignored, and accurately flagged unavailable `zone_risk` (`zone_key=none`).
- **`p21a-ctrl-g2-v4` (`zone_intrusion`, verified multi-cam, `score=69.88`, `HR=True`, `1756.9 ms`):** Specific boundary/access verification step without inventing people counts or identities.
- **`p21a-legunk-g5-v1` (`unmapped_cv_behavior_x`, `score=16.24`, `HR=True`, `1814.1 ms`):** Correctly reports the unknown label, `50%` confidence, and recommends updating taxonomy rules.

---

## 7. Generated Plots

- [score_distribution_by_category_600.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/plots/score_distribution_by_category_600.png)
- [expected_tier_vs_baseline_score_600.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/plots/expected_tier_vs_baseline_score_600.png)
- [six_weight_sensitivity_600.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/plots/six_weight_sensitivity_600.png)
- [corroboration_and_context_effects_600.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/plots/corroboration_and_context_effects_600.png)
- [candidate_policies_heldout_comparison_600.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/phase21a/plots/candidate_policies_heldout_comparison_600.png)

---

## 8. Recommended Team Follow-Ups (NOT Applied Without Approval)
1. Confirm event-type factors for `abandoned_object` and `restricted_area_presenc` (`0.50` vs `perimeter_loitering`'s `0.65`).
2. Decide whether prolonged `perimeter_loitering >= 60s` in a *configured* controlled/restricted zone should trigger mandatory human review even when `threat_score < 70.0`.
3. Collect real exported CV events + independent human reviewer annotations using Phase 21's `reviewer_annotation_template.csv` before revising production `provisional-v0.2` weights.
4. Minor `v1.3` polish opportunity: ensure corrective retry prompts preserve the neutral OSINT conflict acknowledgment requirement (`p21a-osint-g01-v1` case).
