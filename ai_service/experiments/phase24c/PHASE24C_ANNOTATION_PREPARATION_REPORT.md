# DRISHTI — Phase 24C: Blinded Incident-Priority Annotation Preparation Report

**Role:** AI_ML_OSINT (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (built on Phase 24B checkpoint `e6d50f9`)  
**Scope:** `ai_service/` only  
**Status:** Preparation complete — **0 human labels collected; 0 operational priority models trained**

---

## 1. Executive Summary

Phase 24C establishes a reproducible, strictly blinded human-annotation workflow to collect independently reviewed incident-priority labels before training any learned threat-scoring or priority-ranking model.

- **Pilot core dataset:** 40 synthetic scenarios (`pilot_40_scenarios.jsonl` + blinded `pilot_40_annotation_form.csv`) covering all five canonical CV event categories (including the `restricted_area_presenc` compatibility spelling) plus missing, conflicting, and unknown-event edge cases.
- **Separate experimental future group:** 12 synthetic scenarios (`experimental_future_12_scenarios.jsonl` + blinded `experimental_future_12_annotation_form.csv`) for six future unsupported emergency/hazard categories (no automated CV detector implemented).
- **Strict blinding & split hygiene:** Automated validation (`validate_splits.py`) confirmed **0** `scenario_group_id` leakage, **0** `incident_id` leakage, **0** cross-file ID overlap, **0** forbidden unblinded columns in either reviewer CSV, and **100% blank** reviewer label columns.
- **Pre-adjudication agreement evaluator:** `evaluate_agreement.py` computes exact agreement, Cohen's κ on `insufficient_information`, linear and quadratic weighted κ on ordinal tiers `0..3`, binary κ on `immediate_assessment_warranted` and `mandatory_review_opinion`, ordinal confusion matrix, and full pre-adjudication disagreement export.
- **Gated future training pipeline:** `future_training_pipeline.py` refuses to train unless at least `--min-labeled` (default `200`) genuine human ratings are provided and rejects synthetic/non-human `reviewer_id` tags (`llm`, `qwen`, `ollama`, `gpt`, `auto`, `provisional`).
- **Production unchanged:** `provisional-v0.2` (`30/25/20/15/5/5`), frozen Ollama `v1.4` (`e9f3a85`), API contracts, mandatory review safeguards, and deferred live OSINT remain untouched. `IsolationForest` outputs from Phase 24B remain strictly research-only.

---

## 2. Dataset Inventory & Split Design

### 2.1 Core Existing Taxonomy (`core_existing_taxonomy`, n = 40)

| Reported Event Type | Count | Notes |
|---|---:|---|
| `perimeter_loitering` | 10 | 8 core (brief/moderate/extended, daylight/dusk/low_light/unlit_night, low confidence, unconfigured zone, corroborated) + 2 conflicting metadata/GPS edge cases (`p40-38`, `p40-39`) |
| `zone_intrusion` | 8 | Standard/sensitive/restricted/unconfigured zones, daylight–night, low confidence, corroborated |
| `crowd_density` | 8 | Calibrated density (`0.08–1.50 tracks/m²`), missing calibrated area (density unknown), low confidence, restricted corridor |
| `abandoned_object` | 6 | Public bench to restricted doorway & main gate, brief to 240 s, low confidence, unconfigured zone, corroborated |
| `restricted_area_presence` | 4 | Brief/short/low-confidence/sustained night corroborated |
| `restricted_area_presenc` | 2 | Compatibility alias spelling explicitly retained (`p40-32`, `p40-34`) |
| `unavailable` | 1 | Missing essential CV observations (`p40-37`, opaque `event_id` only) |
| `unmapped_sensor_signal` | 1 | Unrecognized event label (`p40-40`) |
| **Total** | **40** | **100% `data_origin = "synthetic"`, 0 human labels populated** |

- **Grouped split (`pilot_40_splits.json`, hidden from reviewers):**
  - `dev`: **28** cases across **14** scenario groups
  - `held_out_test`: **12** cases across **6** scenario groups
  - Leakage: `group_leakage = 0`, `incident_id_leakage = 0`

### 2.2 Experimental Future Unsupported Group (`experimental_future_unsupported_no_detector`, n = 12)

Stored in completely separate files so future categories without automated CV detectors cannot contaminate core calibration:

| Experimental Label | Count | Split | Detector Status |
|---|---:|---|---|
| `fire_smoke` | 2 | 1 dev (`grp-fut-fire-01`), 1 held-out (`grp-fut-fire-02`) | No automated CV detector |
| `physical_altercation` | 2 | 1 dev (`grp-fut-alt-01`), 1 held-out (`grp-fut-alt-02`) | No automated CV detector |
| `vehicle_accident` | 2 | 1 dev (`grp-fut-veh-01`), 1 held-out (`grp-fut-veh-02`) | No automated CV detector |
| `medical_emergency` | 2 | 1 dev (`grp-fut-med-01`), 1 held-out (`grp-fut-med-02`) | No automated CV detector |
| `crowd_congestion` | 2 | 1 dev (`grp-fut-cong-01`), 1 held-out (`grp-fut-cong-02`) | No automated CV detector |
| `infrastructure_hazard` | 2 | 1 dev (`grp-fut-inf-01`), 1 held-out (`grp-fut-inf-02`) | No automated CV detector |
| **Total** | **12** | **6 dev (6 groups) / 6 held-out (6 groups)** | **Synthetic fixtures only** |

---

## 3. Blinding Verification & Reviewer Form Schema

### 3.1 Fields Shown to Reviewers
`case_id`, `annotation_group`, `data_origin`, `reported_event_type`, `reported_observations`, `duration_sec`, `cv_detection_confidence`, `zone_context`, `occupancy_context`, `lighting_context`, `multi_camera_corroboration`, `location_information`, `available_evidence`, `important_missing_information`.

### 3.2 Fields Explicitly Hidden (Verified Absent)
`threat_score`, `predicted_score`, `expected_severity`, `human_review_required`, `reason_codes`, `policy_version`, `cand_combined_70`, `anomaly_score`, `llm_summary`, `llm_explanation`, `split`, `scenario_group_id`.

### 3.3 Fields Filled Independently by Reviewers (Currently 100% Blank)
- `reviewer_id` (anonymous identifier, e.g. `rev-01`, `rev-02`)
- `review_timestamp_utc` (ISO-8601 UTC)
- `operational_priority_0_to_3_or_insufficient` (`0`, `1`, `2`, `3`, or `insufficient_information`)
- `immediate_assessment_warranted` (`true`, `false`, or `insufficient_information`)
- `mandatory_review_opinion` (`true` or `false` — kept **separate** from priority tier!)
- `contributing_factors` (semicolon-separated observed facts)
- `assessment_uncertainty_1_to_5` (`1` = very certain, `5` = very uncertain)
- `brief_reasoning` (1–2 factual sentences grounded in observed facts and unknowns)

Full instructions for two independent reviewers are documented in [`REVIEWER_INSTRUCTIONS.md`](REVIEWER_INSTRUCTIONS.md).

---

## 4. Two-Reviewer Agreement & Disagreement Workflow

1. Two reviewers annotate `pilot_40_annotation_form.csv` independently **without** consulting each other, existing scores, or LLMs.
2. Save separate copies (e.g., `pilot_40_rev01.csv`, `pilot_40_rev02.csv`) and never overwrite raw individual files.
3. Run:
   ```powershell
   python -m ai_service.experiments.phase24c.evaluate_agreement `
     --rev1 pilot_40_rev01.csv --rev2 pilot_40_rev02.csv `
     --out agreement_pilot_40.json
   ```
4. Recorded pre-adjudication metrics:
   - Exact priority agreement (`%`)
   - Binary Cohen's κ on `insufficient_information`
   - Linear and quadratic weighted Cohen's κ on ordinal pairs `0..3`
   - `4 × 4` ordinal confusion matrix
   - Binary Cohen's κ on `immediate_assessment_warranted` and `mandatory_review_opinion`
   - Full `disagreements_pre_adjudication` table with both reviewers' ratings and reasoning
5. Disagreements are resolved in a documented adjudication session (with a third reviewer if needed) into a **separate** adjudicated file.

---

## 5. Methodology to Expand from Pilot (40) to ≥ 200 Reviewed Scenarios

The pilot 40 cases validate reviewer comprehension, rubric clarity, and inter-rater agreement — they are **not** sufficient for priority model training.

### 5.1 Initial Expansion Target (`n ≥ 200` Core Scenarios)
1. **Audit pilot disagreements first:** Revise ambiguous wording in `REVIEWER_INSTRUCTIONS.md` (especially `0` vs `1` routine boundary, `missing_area`, and `mandatory_review_opinion` separation) before expanding.
2. **Stratified expansion across core taxonomy:**
   - `perimeter_loitering`: ~40–45 cases (including controlled real CV outputs once available)
   - `zone_intrusion`: ~35–40 cases
   - `crowd_density`: ~35–40 cases (balanced calibrated vs missing-area)
   - `abandoned_object`: ~30–35 cases
   - `restricted_area_presence` (+ `presenc` alias): ~30–35 cases
   - Missing / conflicting / unknown-event edge cases: ~20–25 cases
3. **Keep `experimental_future` separate:** Only move a future category into core calibration after Diamond implements and validates an automated CV detector and backend/team owners approve its taxonomy entry.

### 5.2 Adaptive Stopping Rules (When Is ≥ 200 Enough vs Expand Further?)
Sample counts are planning targets, **not** guarantees of calibration. Expand past 200 when any of the following hold:
- **Category coverage gap:** Any core event category has fewer than 25 non-`insufficient_information` adjudicated ratings, or fewer than 5 cases in any active priority tier (`0..3`).
- **Low reviewer agreement:** Quadratic weighted κ `< 0.70` overall or `< 0.60` within any category (fix rubric first, then re-sample).
- **Model instability:** Cross-validated constrained-weight standard deviation across group folds exceeds ±5 weight points or held-out ranking Spearman ρ confidence interval spans more than 0.15.
- **Nonlinear model consideration:** Only evaluate `RandomForest` or `XGBoost` as primary contenders once `n ≥ 600` diverse adjudicated examples are available across multiple sites/cameras.

### 5.3 Partitioning & Real-CV Separation
- **Grouped splits (~70% `dev` / ~30% frozen `held_out_test`):** Group by `scenario_group_id` (and by camera/recording session for real CV clips) so variants of the same incident never cross splits. Re-run `validate_splits.py` after every expansion.
- **Separate provenance tracks:** Never mix `data_origin="synthetic"` and `data_origin="controlled_real_cv"` silently in metrics. Report **synthetic-only**, **controlled-real-only**, and **combined (flagged)** evaluation slices separately.
- **Privacy protections for real CV events:** Strip or hash identifying metadata before annotation; no facial recognition, identity tags, biometrics, or raw PII in reviewer spreadsheets; keep raw video/clips local and access-controlled outside Git.
- **Zero fabricated labels:** Never populate human-label columns using an LLM (`qwen3:4b`, etc.) or `provisional-v0.2` formulas.

---

## 6. Prepared Future Training Pipeline (Gated — Not Executed)

[`future_training_pipeline.py`](future_training_pipeline.py) prepares the Track 2 modeling architecture without running training prematurely:

1. **Human-label safety gate:** `load_verified_human_annotations()` raises `InsufficientHumanLabelsError` if `< min_labeled` (default `200`) genuine ordinal ratings exist, or if any `reviewer_id` contains automated tags (`llm`, `qwen`, `ollama`, `gpt`, `auto`, `provisional`).
2. **Prepared model comparison slots (post-annotation only):**
   - **Baseline:** `provisional-v0.2` deterministic weighted scoring (`30/25/20/15/5/5`)
   - **Constrained linear weight regression:** `fit_constrained_weights()` via SLSQP (`sum = 100.0`, bounds `[2.0, 45.0]` per factor)
   - **Ordinal regression:** cumulative-threshold ordinal model slot for `0..3` tiers
   - **Nonlinear offline benchmarks (`RF` / `XGBoost`):** gated behind `n ≥ 200` and emits an explicit overfitting warning when `n < 600`
3. **Evaluation metrics:** `Spearman ρ`, `Kendall τ`, group-CV stability, and independent mandatory safety-gate recall (safety overrides evaluated separately from priority ranking).
4. **Isolation Forest status:** Phase 24B kinematic anomaly scores remain **research-only** and strictly excluded from operational threat scoring.

---

## 7. Verification Summary

- `build_pilot_40.py`: generated `40` core + `12` separate experimental future synthetic scenarios and blank blinded CSVs (`human_labels_populated: 0`).
- `validate_splits.py` (`phase24c_split_validation.json`):
  - `core_40_splits`: `28 dev / 12 held_out_test`, `group_leakage: 0`, `incident_id_leakage: 0`
  - `experimental_12_splits`: `6 dev / 6 held_out_test`, `group_leakage: 0`, `incident_id_leakage: 0`
  - `core_csv_blinding` & `experimental_csv_blinding`: `forbidden_columns_found: 0`, `all_reviewer_columns_blank: true`
  - `cross_file_id_overlap: 0`, `all_checks_passed: true`
- `future_training_pipeline.py` live gate check on blank `pilot_40_annotation_form.csv`: cleanly raised `InsufficientHumanLabelsError: Only 0 valid human-reviewed ordinal ratings found; minimum gate is 200. Refusing to train an operational priority model.`
- Fix applied during verification: split the 6 `experimental_future_12` pairs into distinct group IDs (`grp-fut-*-01` dev vs `grp-fut-*-02` held-out) after `validate_splits.py` caught shared group IDs across splits.

---

## 8. Artifacts Delivered

| File | Purpose |
|---|---|
| `ai_service/experiments/phase24c/build_pilot_40.py` | Reproducible generator for 40 core + 12 experimental future scenarios & blinded CSVs |
| `ai_service/experiments/phase24c/pilot_40_scenarios.jsonl` | 40 core synthetic scenario records (`human_label: null`) |
| `ai_service/experiments/phase24c/pilot_40_annotation_form.csv` | Strictly blinded blank reviewer spreadsheet (core 40; local, gitignored by `*.csv`, regenerated deterministically by `build_pilot_40.py`) |
| `ai_service/experiments/phase24c/experimental_future_12_scenarios.jsonl` | 12 separate future unsupported synthetic scenarios (`human_label: null`) |
| `ai_service/experiments/phase24c/experimental_future_12_annotation_form.csv` | Strictly blinded blank reviewer spreadsheet (experimental future 12; local, gitignored by `*.csv`, regenerated deterministically by `build_pilot_40.py`) |
| `ai_service/experiments/phase24c/pilot_40_splits.json` | Separate split manifest (hidden from reviewers) |
| `ai_service/experiments/phase24c/REVIEWER_INSTRUCTIONS.md` | Two-reviewer blinded annotation guide & adjudication rules |
| `ai_service/experiments/phase24c/evaluate_agreement.py` | Pre-adjudication κ, weighted κ, confusion matrix & disagreement exporter |
| `ai_service/experiments/phase24c/validate_splits.py` | Automated split-leakage, ID-disjointness & blinding validator |
| `ai_service/experiments/phase24c/phase24c_split_validation.json` | Verified validation output (`all_checks_passed: true`) |
| `ai_service/experiments/phase24c/future_training_pipeline.py` | Gated post-annotation training scaffold (`InsufficientHumanLabelsError`) |
| `ai_service/tests/test_phase24c_annotation.py` | Unit tests for Phase 24C integrity, agreement math, gate & policy immutability |

---

## 9. Next Step (Blocked on Real Human Review)

No priority-model training should begin until two independent reviewers return completed, blinded `pilot_40_annotation_form.csv` ratings, `evaluate_agreement.py` verifies inter-rater agreement, and the dataset is expanded toward `≥ 200` adjudicated scenarios.
