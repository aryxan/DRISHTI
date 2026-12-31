# DRISHTI — Phase 24A: Dataset Suitability & Threat-Scoring Model Feasibility Report

**Project:** DRISHTI (Team NetraVyuh)  
**Role:** `AI_ML_OSINT` (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` @ `e9f3a85` (frozen Ollama `v1.4` reporting module unchanged)  
**Scope:** `ai_service/` read-only research & feasibility audit (**no model training performed, no weights/policies/.env/contracts changed**)  
**Date:** 2027-01-01  

> **Executive Verdict (Scientific Integrity First)**
> **Zero independently reviewed real DRISHTI incident labels currently exist** in this repository or in any acquired research dataset (`controlled_real_cv_events.jsonl = 0` rows; completed human annotations = `0`). Therefore:
> - **DO NOT** train Random Forest, XGBoost, or learned threat-scoring weights on NariSafe proxy labels, NYPD crime reports, or synthetic rule-generated labels to replace `provisional-v0.2` in production. Doing so creates circular bias or severe domain shift and cannot measure real-world threat accuracy.
> - **DO** train **unsupervised movement-anomaly baselines (`IsolationForest`)** legitimately right now in Phase 24B using our **real unlabeled trajectory datasets** (118 daily Edinburgh Forum track zips + deduplicated SDU occupancy/trajectories) — strictly as a *rarity/anomaly signal*, never as threat severity.
> - **HOLD** supervised/ordinal priority-weight learning (constrained linear/ordinal regression, hybrid learned + deterministic safety layer) until our **blinded human-reviewed dataset** reaches the minimum sample gate defined in Section 5.

---

## 1. Complete Dataset Suitability Audit

All processed Parquet files in `ai_service/data/processed/`, raw archives in `ai_service/data/raw/`, and synthetic suites in `ai_service/experiments/` were inspected directly from disk.

### A. Real & External Research Datasets (`ai_service/data/`)

| Dataset (File) | Verified Rows × Cols | Label Definition & Provenance | Data Quality / Key Issues | Leakage Risk | CV Event Relevance | Suitability Class |
|---|---:|---|---|---|---|---|
| **NariSafe ML Features** (`narisafe_no_geo_{train,val,test}.parquet`; raw CSV 40 cols drops `city`, `latitude`, `longitude`) | `345,744 + 72,030 + 72,030` = **`489,804`** × `37` | `risk_level` (`low`/`medium`/`high`) — **rule-based proxy label** synthesized from `complaint_severity` (1–3), crime rate, lighting, police/transport scores. **NOT real reviewed CCTV outcomes.** | `0` nulls, `0` dups; severe class imbalance (`high`: 4.3% train, 4.2% val, 9.1% test!). | **CRITICAL.** Composite score columns (`lighting_score`, `police_access_score`, `transport_access_score`, `urban_density_score`) + `complaint_severity` directly encode the target formula! Phase 11A ablation dropping composites + severity dropped LR macro-F1 `-0.0486` (`0.789 → 0.741`) and PR-AUC `-0.0600` (`0.901 → 0.841`). | Weak / indirect (`crowd_density` & `lighting` conceptual context only; zero CV trajectories). | **`PROXY_ONLY`** (benchmark/ablation research only — **unsuitable** for DRISHTI priority calibration) |
| **SDU Occupancy & Trajectories** (`sdu_occupancy_clean_no_height_no_id.parquet`; raw 31 MB zip) | **`5,485,349`** × `9` (`3` cams, `13` days) | **No labels** (real anonymous `(time, day_id, workday, holiday, x, y, camera_id, sec_of_day, split)`). | `0` nulls, `0` dups in first 100k; temporal splits clean (`4.19M` train / `758k` eval / `535k` purge gap). | Low if split chronologically with purge gap; **must** fit scalers on `baseline_train` only. | High for `crowd_density` (105 m²), `perimeter_loitering` / dwell baselines, virtual boundary crossings. | **`MOVEMENT_BASELINE_ONLY`** (excellent for **unsupervised anomaly** & dwell distribution baselines!) |
| **SDU Session Dwell Aggregates** (`sdu_session_dwell_aggregates.parquet`) | **`67,576`** × `5` (`3` cams, `13` days) | **No labels** (`duration_sec` median `0.8s`, p75 `5.7s`, p95 `86.0s`, max `22,428.6s`). | **`49,667` exact duplicate rows (`73.5%`!)** because dropping transient IDs collapsed short sessions (`0.0–0.8s`) into identical `(day_id, camera_id, duration_sec, n_obs, split)` tuples! | Moderate if duplicated rows inflate `n_estimators` / outlier density estimates. **Must deduplicate or weight/aggregate carefully.** | High for `duration_sec` / dwell distribution baselines. | **`MOVEMENT_BASELINE_ONLY`** (dedup required before Phase 24B modeling) |
| **SDU Hourly Activity Proxy** (`sdu_hourly_activity_proxy.parquet`) | `379` × `6` | **No labels** (`reading_count_proxy`). | `0` nulls, `0` dups; small sample (`259` train / `85` eval). | Low. | Low–moderate (hourly volume baseline). | **`MOVEMENT_BASELINE_ONLY`** |
| **Edinburgh Informatics Forum Tracks** (raw: **`118`** daily zips `tracks.*.zip`, processed: `edinburgh_daily_track_counts.parquet`) | Raw: **`118` days** (~146+ real tracks/day); Processed: `118` × `3` | **No labels** (real overhead pedestrian `(x, y, frame)` trajectories + summary stats in `Properties.R*`). | Processed table has **only daily counts** (`0` nulls, `0` dups); raw zips are clean & **untapped**! | Low if split chronologically by day/month with purge gap. | **Very high** for real unlabeled movement speed, turning/trajectory changes, dwell, straightness, & temporal persistence! | **`MOVEMENT_BASELINE_ONLY`** (**#1 untapped real dataset** for Phase 24B Isolation Forest!) |
| **NYC Pedestrian Counts** (`nyc_ped_counts_2026H1.parquet`, `nyc_ped_hourly_dedup_joined.parquet`, `nyc_ped_sensors_6up2-gnw8.parquet`) | `1,584,462` × `10` (`134,417` hourly, `67` sensors) | **No labels** (`2026-01-01` to `2026-06-30`). | `0` nulls in counts; `6` nullable cols in sensor metadata; strong **seasonal/temporal drift** (Phase 11A: `contamination=0.05` flagged **`24.7%`** of eval hours!). | Must fit sensor z-scores strictly on `baseline_train` (`811.8k` train / `709.5k` eval / `63.2k` gap). | Moderate (`crowd_density` temporal volume baselines; no trajectories). | **`MOVEMENT_BASELINE_ONLY`** (seasonal drift stress-test!) |
| **NYPD Complaints 2024** (`nypd_complaints_2024.parquet`) | **`574,192`** × `17` | `law_cat_cd` (`MISDEMEANOR` 298.8k, `FELONY` 186.8k, `VIOLATION` 88.6k) — **citywide police reports, NOT CCTV review priority**. | `0.06%` null `pd_cd`; clean date range `2024-01-01`..`2024-12-31`. | High ethical/domain-shift risk if linked to unrelated facility cameras (explicitly barred by DRISHTI policy!). | None directly for CV detections. | **`UNSUITABLE` / `CONTEXT_ONLY`** |
| **NYPD Shootings** (`nypd_shootings_5ucz-vwe8.parquet`) | `24,477` × `11` | Police registry (`2006-01-01`..`2026-09-28`). | **`58.6%` null `location_desc`**. | Severe domain shift & barred for live individual scoring. | None. | **`UNSUITABLE` / `CONTEXT_ONLY`** |
| **NYC 311 Street Light / Signal 2025** (`nyc_311_light_signal_2025.parquet`) | `81,833` × `16` | Municipal outage tickets (`Traffic Signal` 48.0k, `Street Light` 33.8k). | **`100%` null `location_type`**, `5.76%` null lat/lon, `5.28%` null zip. | Not a threat/review label. | Indirect (`lighting` outage context only). | **`CONTEXT_ONLY`** |
| **LTDv2 Valid Weather Metadata** (`ltdv2_valid_weather_metadata.parquet`) | `43,850` × `12` | Environmental/weather metadata (thermal camera COCO context). | `0` nulls, `0` dups. | Low. | Indirect (`lighting`/weather context + vehicle class metadata). | **`CONTEXT_ONLY`** |
| **European Squares v1.1 Stats** (`euro_squares_stats_{comparative,season}.parquet`) | `147` × `36`; `244` × `34` | **No threat labels** (aggregate square stats: speed, duration, weather). | `2` dups + `6.15%` weather nulls in `season`; small sample. | Low. | Indirect (`speed`/`duration` macro reference ranges). | **`MOVEMENT_BASELINE_ONLY`** |
| **MEVA Activity Counts** (`meva_activity_counts.parquet`; raw CSVs) | `37` × `2` | Acted video activity counts (NO raw video clips locally). | `person_abandons_package` has **`n = 1`**! (`person_enters/exits_scene_through_structure`: 5,348/5,421; `carries_heavy_object`: 2,633; `hand_interacts`: 1,902). | Counts only; acted scenarios != real CCTV threats. | Taxonomy mapping reference only. | **`TAXONOMY_ONLY`** |

### B. Synthetic DRISHTI Evaluation Suites (`ai_service/experiments/`) & Missing Real Data

| Suite | Records | Labels / Provenance | Purpose & Limitation |
|---|---:|---|---|
| `calibration/eval_dataset_200.jsonl` | `200` | **`human_label = null` (`0/200`)**; blinded `reviewer_annotation_template.csv` ready | Primary target template for **future independent human review** (140 dev / 60 held-out, 0 group overlap). |
| `calibration/controlled_real_cv_events.jsonl` | **`0`** | Empty placeholder | Awaiting real exported `CVEventIn` records from Diamond's CV pipeline. |
| `phase21a/synthetic_600_cases.jsonl` | `600` | Synthetic pre-registered rules (`NOT` human ground truth) | Policy ordering & sensitivity testing. |
| `phase21b/unseen_240_cases.jsonl` | `240` | Synthetic pre-registered rules (`NOT` human ground truth) | Offline candidate verification (`cand_combined_70`). |
| `phase23/synthetic_1500_cases.jsonl` | `1,500` | Synthetic invariants (`11` strata + edges, 1,050/450 split) | Pipeline contract, narrative grounding & HR invariant testing. |
| `phase23a/phase23a_unseen_120_cases.jsonl` | `120` | Synthetic unseen (`Synthetic Harbour Depot Beta`) | Frozen `v1.4` narrative/location verification. |

### C. Prior Phase 11A Empirical Benchmark Reference (Verified from Disk)
- **NariSafe Track A (composites dropped, `complaint_severity` still present — 24/5/5 city split):** LR macro-F1 `0.789` (PR-AUC `0.901`, ECE `0.095`), RF macro-F1 `0.856` (PR-AUC `0.920`, ECE `0.094`), XGBoost macro-F1 `0.836` (PR-AUC `0.910`, ECE **`0.036`**).
- **NariSafe Track B (composite + `complaint_severity` leakage removed):** LR macro-F1 drops **`-0.0486`**, XGBoost **`-0.0237`**, RF **`-0.0124`** — empirically confirming proxy-target leakage!
- **Isolation Forest (unlabeled):** NYC hourly (`69,088` train / `59,953` eval) had **`24.7%` eval outlier rate** (vs `5%` prior — seasonal drift!), seed Spearman **`0.974`**, Jaccard `0.863`. SDU dwell (`55,215` train / `8,695` eval) had **`5.3%` eval outlier rate**, seed Spearman **`0.945`**, Jaccard `0.929` (needs deduplication before Phase 24B!).

---

## 2. Feature Audit (Existing 6 + Candidate Behavioral Features)

### A. Existing Six `provisional-v0.2` Scoring Parameters

| Parameter | Active Weight | Current CV Runtime Availability | Real Offline Data Availability | Key Limitation |
|---|---:|---|---|---|
| `event_type` | `30.0` | **Partial** (only `perimeter_loitering` automated in `CV/bytetrack_test.py`; others manual/synthetic) | MEVA counts only (`n=37` classes) | Taxonomy & severity weights uncalibrated; `provisional-v0.2` assigns `loitering=0.65 > abandoned_object=0.50` (flagged in Phase 21B). |
| `duration_sec` | `25.0` | **Available** (via `CVEventIn`) | SDU, Edinburgh raw zips, Euro Sq | Linear cap at `120s` is arbitrary; `sdu_session_dwell` shows heavy right-skew (`median=0.8s`, `p95=86s`, `max=22,429s` → log/quantile scaling worth testing!). |
| `zone_risk` | `20.0` | **Config-pending** (`AI_ZONE_RISK_MAP` empty in live `.env`!) | Proxy-only (not transferable) | Real facility risk map must come from operator approval — never city crime rates. |
| `multi_camera_confirmation` | `15.0` | **Unavailable** (no backend FOV-overlap/association correlator yet) | SDU (`3` synced cams), MEVA | Weight `15%` currently unexercised on all single-camera live events (caps max coverage at `85%`). |
| `lighting_context` | `5.0` | **Config-pending** (`metadata.lighting` + `AI_LIGHTING_RISK_MAP` empty) | LTDv2 weather, NYC 311 outages | Weak contextual modifier only; never dangerousness signal. |
| `crowd_density` | `5.0` | **Config-pending** (`track_count` present sometimes, `AI_ZONE_AREA_SQM_MAP` empty) | SDU (105 m²), NYC counts | Raw `track_count != density`; occlusion/FOV blind spots unmodeled. |

### B. Candidate Additional Behavioral Features (Zero Identity / Zero Biometrics)

| Candidate Feature | Available from Live CV Now? | Extractable from Existing Real Offline Data? | Privacy / Safety Risk | Recommendation |
|---|---|---|---|---|
| **Movement speed** | No (requires per-frame track velocities) | **YES — Edinburgh raw zips (118 days)** & SDU `(x, y, time)` | Low (anonymous kinematics) | **Offline anomaly research (Phase 24B)**; future optional CV summary stat (`mean_speed_px_s`). |
| **Trajectory changes (turning angle / tortuosity / straightness)** | No | **YES — Edinburgh raw zips & SDU** | Low | **Offline anomaly research (Phase 24B)** — strong differentiator between straight passage vs pacing/circling! |
| **Dwell patterns (stop count, stop duration ratio, log-duration)** | Partial (`duration_sec` only) | **YES — Edinburgh & SDU** | Low | Immediate offline feature; future CV enhancement. |
| **Occupancy changes (delta tracks/window, z-score vs time-of-day)** | No | **YES — SDU & NYC counts** | Low | Strong contextual signal for `crowd_density` / `crowd_congestion` without inflating individual risk. |
| **Object presence (`vehicle_present`, unattended object class)** | Partial (opt-in `metadata.vehicle_present`; baseline YOLO11n tracks person class 0 only) | **YES — LTDv2 & MEVA** | Low | Future CV detector expansion (no identity/plate OCR). |
| **Verified boundary crossings (line/polygon cross count)** | Partial (`zone_intrusion` manual test only) | **YES — virtual polygons on Edinburgh & SDU** | Low | High-value future CV feature distinguishing proximity vs confirmed entry. |
| **Temporal persistence (repeated triggers on same zone/time window)** | Partial (deduped inside backend batches) | **YES — SDU & NYC counts** | Low | Strong operational review feature (reduces transient detector flicker). |
| **Evidence completeness (`weight_coverage`, `analysis_confidence`, missing flags)** | **YES (already computed!)** | Synthetic suites | Zero (meta-quality) | Keep strictly separate as **data-quality / mandatory-review gate**, NOT additive threat severity! |

*(Explicitly prohibited & excluded: facial recognition, demographics, Aadhaar/ID matching, watchlist, clothing/appearance profiling, body height — already stripped from SDU!)*

---

## 3. Model Suitability Assessment (vs `provisional-v0.2`)

Available libraries in `ai_service/experiments/.venv`: `numpy`, `pandas`, `scipy`, `scikit-learn`, `xgboost`, `shap`, `matplotlib`, `pyarrow`.

| Model Family | Can Train Legitimately Today? | Honest Role in DRISHTI | Pros / Cons |
|---|---|---|---|
| **`provisional-v0.2` (deterministic rules)** | Already active (frozen baseline) | **Keep active in production** | 100% explainable, deterministic, audit-safe; uncalibrated weights. |
| **Isolation Forest** (`sklearn`) | **YES — legitimately trainable NOW** (unlabeled real data!) | **Offline & shadow movement-anomaly detector** (rarity relative to normal site baseline — *NOT* threat probability!) | No labels needed, fast, privacy-safe; sensitive to seasonal drift (`24.7%` outlier rate on NYC drift test!). |
| **Constrained Linear / Ordinal Regression** (`scipy` SLSQP / `sklearn` LogisticRegression ordinal) | **NO for production weights** (0 human labels!); **YES** for synthetic sanity checks | **Primary candidate for Phase 24C learned weights** once `>= 200` blinded human-reviewed incidents exist! | Preserves exact additive explainability (`sum = 100`), bounded non-negative monotonic weights, audit-friendly! |
| **Random Forest** (`sklearn`) | **NO** for DRISHTI priority (only proxy NariSafe labels exist) | Offline non-linear benchmark once real human labels exist (`>= 600–1,000` cases) | Captures feature interactions (`duration × zone_risk`); harder to explain point-by-point than additive linear. |
| **XGBoost** (`xgboost`) | **NO** for DRISHTI priority (only proxy NariSafe labels exist) | Offline benchmark + SHAP attribution once real human labels exist (`>= 600–1,000` cases) | Best calibration in Phase 11A proxy test (`ECE=0.036`); risk of overfitting small human-labeled sets (`< 500` rows). |
| **Hybrid Learned + Deterministic Safety Safeguards** | **NO for learned weights yet** — architecture ready! | **Target long-term production design** (learned constrained score + immutable `HR=True` overrides for `>=70`, `conf<0.6`, missing obs, unknown events, conflicting location/OSINT) | Best of both worlds: evidence-based weights + hard zero-bypass safety guarantees. |

### Blinded Human Annotation Process (Required Prerequisite for Priority Learning)
Building directly on `ai_service/experiments/calibration/reviewer_annotation_template.csv` and `ANNOTATION_GUIDE.md`:
1. **Expand pool to `>= 300–500` real + controlled CV events** (keep `synthetic` vs `controlled_real_cv` strictly tagged; include Diamond's real ByteTrack exports + multi-camera pairs).
2. **Strict blinding:** hide `threat_score`, `reason_codes`, `human_review_required`, and LLM narrative so reviewers cannot anchor to `provisional-v0.2`.
3. **Dual independent review** on **100% of `held_out_test`** (target `>= 100` cases) and `>= 20%` of `dev`; measure **Cohen's κ / weighted κ / Krippendorff's α** (gate: `κ >= 0.70` before fitting weights!).
4. **Adjudicate disagreements** with a 3rd senior reviewer while preserving raw pre-adjudication ratings for uncertainty analysis.
5. **Log evidence sufficiency** separately from priority tier (`0..3`) and mandatory review (`true/false`).

---

## 4. Leakage-Safe Evaluation Design

1. **Splits (Zero Leakage):**
   - **Temporal + purge gap** for unlabeled anomaly models (e.g., Edinburgh first ~70% days train, 7-day purge gap, final ~25% days eval; SDU retain existing `baseline_train` / `purge_gap` / `temporal_eval`!).
   - **Grouped scenario + site/camera split** for priority models: all observations from the same `scenario_group_id` or physical incident stay in one split (`dev` / `val` / `held_out_test`), **plus** leave-one-camera-out / leave-one-site-out cross-site generalization!
   - Fit **all** scalers, z-scores, encoders, and quantile caps strictly on `train`.
2. **Feature Importance & Ablation:** Leave-one-feature-group-out ablation (`event_type`, `duration`, `zone_risk`, `multi_cam`, `lighting`, `crowd_density`, `anomaly_score`), permutation importance, and SHAP summary plots (offline research only).
3. **Strict Metric Separation (3 Distinct Quantities):**
   - **Anomaly detection (`IsolationForest`):** outlier rate stability vs prior, multi-seed **Spearman ρ** & **top-k Jaccard**, temporal drift shift, synthetic-perturbation sensitivity (injected loiter/sprint/circling tracks — labeled synthetic!).
   - **Incident-review priority (supervised/ordinal):** **Spearman ρ**, **Kendall τ**, **NDCG@k** / Recall@Top-K operator queue, **ordinal MAE** (on `0..3` tiers), **ECE & Brier score** (only when calibrated probabilities exist).
   - **Review-policy safety:** **mandatory review recall**, **missed mandatory reviews (`FN`, target = `0`)**, **false alerts (`FP`)**, operator workload `%`, threshold sensitivity around `70.0`.
   - **Detection confidence (`cv_detection_confidence`):** reported strictly as an uncalibrated detector quality metric — never mixed into priority ranking targets!
4. **Uncertainty & Missing-Data Handling:** Evaluate robustness under 10–50% missing optional context (`zone_risk`, `area`, `lighting`, `multi_cam`); verify missing data **increases uncertainty / triggers review** and never lowers priority falsely to "safe".
5. **Independent Human Evaluation:** Final candidate must beat or match `provisional-v0.2` on **blinded held-out human labels** across **both** ranking agreement and `FN <= baseline` with zero safety-override failures before replacing active weights.

---

## 5. Detailed Phase 24B Training & Evaluation Plan

### Track 1 — Immediately Executable (Zero New Labels Needed, Legitimate Real Data)
**Goal:** Build and rigorously evaluate an **offline, privacy-safe, unlabeled movement-anomaly research baseline** (`statistical_anomaly_score` prototype — **NOT** wired into live `threat_engine.py`!).
1. **Preprocess Edinburgh Forum raw zips (118 days):** parse anonymous `(x, y, frame)` tracks (no IDs stored after session aggregation) into kinematics: `duration_sec`, `log1p_duration`, `mean_speed`, `speed_std`, `p95_speed`, `mean_abs_turn_angle`, `path_straightness`, `stop_ratio`, `virtual_boundary_crossings`, `hour_sin/cos`, `dow_sin/cos`.
2. **Deduplicate & fix SDU sessions:** deduplicate `sdu_session_dwell_aggregates.parquet` (or recompute clean unique anonymous sessions from `sdu_occupancy_clean_no_height_no_id.parquet` inside `baseline_train` only!) and compare against Edinburgh kinematic distributions.
3. **Train & evaluate `IsolationForest` (3+ seeds: `42`, `123`, `2026`):**
   - Temporal split with purge gap on **Edinburgh** (primary) and **SDU** (cross-site check).
   - Report outlier rate vs `contamination`, seed stability (Jaccard, Spearman), temporal drift diagnostics (comparing against NYC's `24.7%` drift!), and **cross-site transfer failure modes**.
   - Run **controlled kinematic perturbation tests** (e.g., synthetic pacing/circling/extreme dwell/rapid-sprint tracks) strictly labeled synthetic.
4. **Produce artifacts:** reproducible preprocessing script, feature schema JSON, plots, and `PHASE24B_ANOMALY_BASELINE_REPORT.md`.

### Track 2 — Gated Priority-Weight Calibration (Unlocked ONLY After Independent Human Labels)
**Entry Gate:** `>= 200` blinded human-reviewed incidents (`>= 60–100` dual-reviewed `held_out_test` with `κ >= 0.70`), including controlled real CV exports from Diamond & multi-camera pairs if available.
1. Fit **constrained linear / ordinal regression** (`sum=100`, non-negative bounded weights, monotonic duration/zone/density priors) vs `provisional-v0.2` and `cand_combined_70`.
2. Compare **Random Forest** and **XGBoost** offline ONLY if labeled `n >= 600` (otherwise flag overfitting risk honestly).
3. Test **Hybrid model** (constrained learned score + optional `statistical_anomaly_score` ablation + immutable deterministic `HR=True` overrides).
4. Evaluate **cross-camera / leave-one-zone-out** generalization, missing-data ablation, `FN / FP / workload`, and **SHAP/contribution explainability**.
5. **Approval Gate:** Require explicit team sign-off before changing `DEFAULT_PROVISIONAL_POLICY` in `ai_service/threat_engine.py`.

---

## 6. Stopping Conditions Confirmed
- Active `threat_engine.py` (`provisional-v0.2`), `v1.4` Ollama reporting module (`e9f3a85`), `.env`, API contracts, review safeguards, and teammate files are **100% untouched**.
- **No model training executed** and **no commits, pushes, or deploys performed**.
- Awaiting your approval to proceed with **Phase 24B (Track 1: real unlabeled Edinburgh + deduplicated SDU Isolation Forest anomaly baseline research)**.
