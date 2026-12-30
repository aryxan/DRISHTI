# Phase 21 — Threat Score Calibration & Evaluation Report

- **Branch:** `AI-Pipeline` (base commit `dae8615`, zero modifications to production scoring, backend, CV, frontend, model, or live `.env`)
- **Baseline Policy Evaluated:** `provisional-v0.2` (`ai_service/threat_engine.py`, **unchanged**)
- **Evaluation Scope:** `ai_service/` offline calibration & sensitivity audit only
- **Date:** 2026-12-30

> **Scientific Integrity Notice**
> No independent human-assigned operational severity/review-priority labels currently exist in this repository or in any downloaded research dataset. Accordingly, **no ground-truth labels were fabricated**, **no production weights were modified**, and **ranking agreement (`Spearman ρ`, `Kendall τ`), review recall, missed mandatory reviews (`FN`), and false alerts (`FP`) are reported honestly as `N/A — awaiting independent human-reviewed labels`.**

---

## 1. Production Safety & Scope Lock Confirmation

The following remain **100% unmodified** relative to commit `dae8615`:
- `ai_service/threat_engine.py` (`provisional-v0.2` weights, formulas, thresholds, and mandatory safety overrides)
- `ai_service/schemas.py`, `ai_service/config.py`, `ai_service/main.py`, `ai_service/feature_builder.py`, `ai_service/prompt_builder.py`, `ai_service/validator.py`
- Ollama model (`qwen3:4b`, `think=false`), prompt version (`v1.3` in local `.env`), ngrok configuration, backend API contracts, database mappings, and event taxonomy
- All teammate-owned files (`backend/`, `CV/`, `frontend/`)

---

## 2. Research Dataset Suitability Audit

All processed Parquet files in `ai_service/data/processed/` were inspected directly from disk (exact row counts verified):

| Dataset File | Rows | Cols | Suitability Classification | Reason |
|---|---:|---:|---|---|
| `narisafe_no_geo_train.parquet` | 345,744 | 37 | `PROXY_ONLY` | Rule-based synthetic proxy labels; no DRISHTI incident human review |
| `narisafe_no_geo_val.parquet` | 72,030 | 37 | `PROXY_ONLY` | Rule-based synthetic proxy labels |
| `narisafe_no_geo_test.parquet` | 72,030 | 37 | `PROXY_ONLY` | Rule-based synthetic proxy labels |
| `sdu_occupancy_clean_no_height_no_id.parquet` | 5,485,349 | 9 | `MOVEMENT_BASELINE_ONLY` | Anonymous occupancy counts; no security review labels |
| `sdu_session_dwell_aggregates.parquet` | 67,576 | 5 | `MOVEMENT_BASELINE_ONLY` | Dwell-time distributions only |
| `sdu_hourly_activity_proxy.parquet` | 379 | 6 | `MOVEMENT_BASELINE_ONLY` | Hourly activity proxy aggregates |
| `nyc_ped_counts_2026H1.parquet` | 1,584,462 | 10 | `MOVEMENT_BASELINE_ONLY` | Public pedestrian counts; no incident labels |
| `nyc_ped_hourly_dedup_joined.parquet` | 134,417 | 8 | `MOVEMENT_BASELINE_ONLY` | Hourly pedestrian aggregates |
| `nyc_ped_sensors_6up2-gnw8.parquet` | 67 | 16 | `MOVEMENT_BASELINE_ONLY` | Sensor metadata |
| `nypd_complaints_2024.parquet` | 574,192 | 17 | `UNSUITABLE` / `CONTEXT_ONLY` | Citywide crime reports (historical/geographic domain shift, not CV review priority) |
| `nypd_shootings_5ucz-vwe8.parquet` | 24,477 | 11 | `UNSUITABLE` / `CONTEXT_ONLY` | Severe-event registry unsuitable for CCTV review-priority weighting |
| `nyc_311_light_signal_2025.parquet` | 81,833 | 16 | `CONTEXT_ONLY` | Infrastructure outage complaints; no incident scoring labels |
| `ltdv2_valid_weather_metadata.parquet` | 43,850 | 12 | `CONTEXT_ONLY` | Environmental/weather metadata only |
| `edinburgh_daily_track_counts.parquet` | 118 | 3 | `MOVEMENT_BASELINE_ONLY` | Daily aggregate track counts |
| `euro_squares_stats_comparative.parquet` | 147 | 36 | `MOVEMENT_BASELINE_ONLY` | Public-square aggregate stats |
| `euro_squares_stats_season.parquet` | 244 | 34 | `MOVEMENT_BASELINE_ONLY` | Seasonal aggregate stats |
| `meva_activity_counts.parquet` | 37 | 2 | `TAXONOMY_ONLY` | Activity category counts only |
| **Controlled real CV `CVEventIn` exports** | **0** | — | `MISSING` | No exported Diamond CV event fixtures stored in `ai_service/` (`controlled_real_cv_events.jsonl` created as empty placeholder) |
| **Independent human-reviewed labels** | **0** | — | `MISSING` | Zero independently annotated DRISHTI incidents available |

**Audit Conclusion:** None of the existing research datasets can validly calibrate DRISHTI's operational `provisional-v0.2` threat-scoring weights. Using rule-based proxy labels (e.g. NariSafe) or citywide crime reports (NYPD) would introduce circular bias or severe domain mismatch.

---

## 3. 200-Case Structured Evaluation Dataset & Grouped Splits

Built deterministically via [build_eval_dataset.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/build_eval_dataset.py):

- **Output dataset:** [eval_dataset_200.jsonl](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/eval_dataset_200.jsonl)
- **Provenance segregation:**
  - `synthetic`: **200 cases**
  - `controlled_real_cv`: **0 cases** (empty isolated placeholder: [controlled_real_cv_events.jsonl](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/controlled_real_cv_events.jsonl))
  - `human_label` populated: **0 / 200** (`null` for every record; `label_source = "unlabeled_pending_independent_review"`)
- **Grouped leakage-free splits:**
  - `dev`: **140 cases** across **35 scenario groups**
  - `held_out_test`: **60 cases** across **15 scenario groups**
  - Group overlap (`dev ∩ held_out_test`): **0**
- **Blank reviewer template & rubric:**
  - [reviewer_annotation_template.csv](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/reviewer_annotation_template.csv) (200 rows, blinded — omits `baseline_output` scores and review flags)
  - [ANNOTATION_GUIDE.md](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/ANNOTATION_GUIDE.md) (recommends >= 2 independent reviewers on `held_out_test` for inter-rater agreement)

### Category & Split Breakdown

| Category | Total Cases | Min Score | Median Score | Max Score | Score >= 70 | `HR=True` | `HR=False` | Mean Weight Coverage |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `perimeter_loitering` | 36 | 20.0 | 38.4 | 70.1 | 4 | 17 | 19 | 77.1% |
| `zone_intrusion` | 36 | 31.0 | 52.8 | 80.6 | 8 | 36 | 0 | 77.1% |
| `crowd_density` | 36 | 13.0 | 28.9 | 56.4 | 0 | 23 | 13 | 77.1% |
| `abandoned_object` | 32 | 16.0 | 38.9 | 65.6 | 0 | 32 | 0 | 77.0% |
| `restricted_area_presenc` | 32 | 16.0 | 34.0 | 65.6 | 0 | 32 | 0 | 77.0% |
| `missing_observations` | 8 | 0.0 | 0.0 | 0.0 | 0 | 8 | 0 | 0.0% |
| `partial_multievent` | 4 | 28.7 | 36.6 | 41.4 | 0 | 4 | 0 | 80.0% |
| `unknown_event` | 4 | 16.0 | 29.3 | 52.0 | 0 | 4 | 0 | 65.0% |
| `legacy_alias` | 4 | 19.8 | 36.7 | 51.4 | 0 | 3 | 1 | 65.0% |
| `low_confidence` | 4 | 32.5 | 36.2 | 44.0 | 0 | 4 | 0 | 75.0% |
| `multievent_batch` | 4 | 40.9 | 46.6 | 56.5 | 0 | 4 | 0 | 75.0% |
| **All 200 Cases** | **200** | **0.0** | **38.35** | **80.6** | **12** | **167** | **33** | **73.5%** |

*(Mean score across all 200 cases: **38.94**. Max weight coverage across any single-camera case: **85.0%**, because `multi_camera_confirmation` is unavailable in all 200 single-camera cases.)*

---

## 4. Safety Override & Mandatory Human-Review Verification

Automated invariant checks executed on all 200 baseline outputs via [calibrate_and_evaluate.py](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/calibrate_and_evaluate.py):

- `score >= 70.0` without `human_review_required=True`: **0 failures**
- `analysis_confidence < 0.6` without `human_review_required=True`: **0 failures**
- `observations_available=False` without `human_review_required=True`: **0 failures**
- Total `safety_override_failures`: **`[]` (0 / 200)**

### Observed Human-Review Trigger Counts Across 200 Cases
- `reported_event_requires_verification`: 106
- `low_cv_detection_confidence`: 74
- `low_analysis_confidence`: 74
- `missing_zone_config`: 27
- `score_at_or_above_high_risk_threshold`: 12
- `missing_crowd_measurement`: 12
- `missing_essential_cv_observations`: 8
- `elevated_crowd_density_proxy`: 4
- `missing_referenced_event_observations`: 4
- `unknown_event_type`: 4

*(Note: `crowd_density` cases with valid calibrated area and sufficient confidence correctly produce `HR=False` (13/36), while incomplete or elevated cases escalate to `HR=True` (23/36). Brief/routine `perimeter_loitering` with adequate context produces `HR=False` (19/36).)*

---

## 5. Weight Sensitivity Analysis (One-at-a-Time `±50%`, Renormalized to Sum `100.0`)

Baseline `provisional-v0.2` weights:
`event_type=30.0`, `duration=25.0`, `zone_risk=20.0`, `multi_camera=15.0`, `lighting_context=5.0`, `crowd_density=5.0`.

| Weight Field | Perturbation | New Weight | Mean Score Delta | Max \|Score Delta\| | Spearman ρ vs Baseline | HR Flags Changed |
|---|---|---:|---:|---:|---:|---:|
| `weight_event_type` | `-50%` | 17.65 | -3.575 | 12.16 | 0.9822 | 0 |
| `weight_event_type` | `+50%` | 39.13 | +2.640 | 9.00 | 0.9819 | 3 |
| `weight_duration` | `-50%` | 14.29 | +0.166 | 6.86 | 0.9782 | 3 |
| `weight_duration` | `+50%` | 33.33 | -0.129 | 5.33 | 0.9921 | 0 |
| `weight_zone_risk` | `-50%` | 11.11 | -0.743 | 6.54 | 0.9798 | 3 |
| `weight_zone_risk` | `+50%` | 27.27 | +0.611 | 5.35 | 0.9908 | 0 |
| `weight_multi_camera` | `-50%` | 8.11 | +3.158 | 6.54 | 1.0000 | 0 |
| `weight_multi_camera` | `+50%` | 20.93 | -2.718 | 5.62 | 1.0000 | 3 |
| `weight_lighting_context` | `-50%` | 2.56 | +0.116 | 1.52 | 0.9974 | 3 |
| `weight_lighting_context` | `+50%` | 7.32 | -0.110 | 1.44 | 0.9988 | 0 |
| `weight_crowd_density` | `-50%` | 2.56 | +0.545 | 1.85 | 0.9980 | 0 |
| `weight_crowd_density` | `+50%` | 7.32 | -0.516 | 1.78 | 0.9987 | 3 |

### Key Sensitivity Observations
1. **High rank stability:** Across every `±50%` single-weight perturbation, Spearman ρ vs baseline stayed between **`0.9782`** and **`1.0000`**, showing the baseline ordering is structurally stable rather than brittle.
2. **Highest absolute impact:** `weight_event_type` caused the largest score shift (`-3.575` mean, `12.16` max abs delta).
3. **Unexercised `multi_camera_confirmation` weight (`15%`):** Because all 200 cases are single-camera (`multi_camera_confirmation` available = `0 / 200`), perturbing `weight_multi_camera` leaves ranking untouched (`ρ = 1.0000`) while uniformly rescaling active weights — shifting scores by `-2.718` to `+3.158` points and toggling **3** borderline cases across the `>= 70.0` gate.
4. **Borderline sensitivity at `70.0`:** Six of the twelve perturbations flipped exactly **3** cases across the `>= 70.0` mandatory-review gate, illustrating why independent human labels are required before tuning either weights or the threshold.

---

## 6. Constrained Optimization & Human-Review Agreement Metrics

| Metric | Baseline (`provisional-v0.2`) | Constrained Candidate (`SLSQP`, `dev` only) | Status |
|---|---|---|---|
| Spearman `ρ` vs human priority tier | `N/A` | `N/A` | `AWAITING_INDEPENDENT_HUMAN_LABELS` |
| Kendall `τ` vs human priority tier | `N/A` | `N/A` | `AWAITING_INDEPENDENT_HUMAN_LABELS` |
| Mandatory review recall | `N/A` | `N/A` | `AWAITING_INDEPENDENT_HUMAN_LABELS` |
| Missed mandatory reviews (`FN`) | `N/A` | `N/A` | `AWAITING_INDEPENDENT_HUMAN_LABELS` |
| False alerts (`FP`) | `N/A` | `N/A` | `AWAITING_INDEPENDENT_HUMAN_LABELS` |
| Optimization fit (`dev` split, sum=100, bounded) | Baseline retained | `SKIPPED_NO_HUMAN_LABELS` | Refuses to fit without >= 10 real labeled `dev` cases |

**How to execute true calibration once human reviewers finish labeling:**
```powershell
$env:PYTHONPATH = "C:\Users\gumbh\.gemini\antigravity\scratch\DRISHTI"
.\ai_service\experiments\.venv\Scripts\python.exe -m ai_service.experiments.calibration.calibrate_and_evaluate `
  --annotations <path-to-completed-reviewer_annotation_template.csv>
```
This validates every row (`reviewer_id`, `priority_tier_0_to_3 ∈ {0,1,2,3}`, `mandatory_human_review_label ∈ {true,false}`), fits `SLSQP` constrained weights strictly on the grouped `dev` split (`140` cases), and evaluates both baseline and candidate untouched on `held_out_test` (`60` cases).

---

## 7. Generated Visual Artifacts

- [baseline_score_distribution_by_event.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/plots/baseline_score_distribution_by_event.png) — Score distributions by event category against the `70.0` mandatory review threshold.
- [weight_sensitivity_tornado.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/plots/weight_sensitivity_tornado.png) — One-at-a-time `±50%` mean score delta tornado plot (renormalized to sum `100.0`).
- [completeness_vs_score_coverage.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/plots/completeness_vs_score_coverage.png) — Observed scoring-weight coverage vs review-priority score, colored by `human_review_required`.
- [review_policy_breakdown.png](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/plots/review_policy_breakdown.png) — Count of `human_review_required=True` vs `False` across all 11 evaluation categories.
- Machine-readable summary: [phase21_evaluation_summary.json](file:///C:/Users/gumbh/.gemini/antigravity/scratch/DRISHTI/ai_service/experiments/calibration/phase21_evaluation_summary.json)

---

## 8. Remaining Calibration Limitations & Next Requirements

1. **Zero independent human-reviewed labels:** Real accuracy, recall, `FN`, `FP`, and optimal weight updates cannot be claimed until domain reviewers independently annotate `reviewer_annotation_template.csv` (ideally >= 2 reviewers on `held_out_test` to report Cohen's `κ` / Krippendorff's `α`).
2. **Zero controlled real CV exports in `ai_service/`:** Diamond's real CV pipeline currently emits `perimeter_loitering`; once exported as `CVEventIn` JSONs, add them to `controlled_real_cv_events.jsonl` while keeping them segregated from synthetic fixtures.
3. **Single-camera dataset coverage:** `multi_camera_confirmation` (`15%` nominal weight) is unexercised (`0 / 200` available), capping max observed coverage at `85.0%`. Adding real or controlled multi-camera corroborated scenarios is required before calibrating `weight_multi_camera`.
4. **Provisional weights retained:** `provisional-v0.2` remains the active uncalibrated baseline until real labels justify a versioned update approved by the team.
5. **`.gitignore` note:** `ai_service/.gitignore` ignores `*.csv` (so `reviewer_annotation_template.csv` is currently gitignored) while PNGs under `experiments/calibration/plots/` are not under `experiments/reports/plots/`. Review before any future approved commit.
