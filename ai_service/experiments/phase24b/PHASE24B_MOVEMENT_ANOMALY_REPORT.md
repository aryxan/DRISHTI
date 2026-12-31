# DRISHTI — Phase 24B: Real-Data Movement Anomaly Research Report

**Project:** DRISHTI (Team NetraVyuh)  
**Role:** `AI_ML_OSINT` (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (base `47b8376`, production `provisional-v0.2` and Ollama `v1.4` unchanged)  
**Scope:** `ai_service/` offline research only (**zero integration into production threat scoring; no live OSINT implemented**)  
**Date:** 2027-01-01  

> **Scientific Integrity Notice**
> Real observations in both **Edinburgh Informatics Forum** and **SDU Occupancy & Trajectories** are **unlabeled**. **Zero classification accuracy is claimed or fabricated** for real observations. `IsolationForest` scores represent **statistical rarity relative to a site's normal movement baseline** — **NOT** threat severity, criminal intent, or emergency probability.

---

## 1. Provenance, Coordinate Calibration & Privacy Verification

| Property | Edinburgh Informatics Forum (`118` daily zips) | SDU Occupancy & Trajectories (Zenodo `3451537`) |
|---|---|---|
| Raw records processed | `118` daily `.zip` files (`tracks.Aug01.zip`..`tracks.Sep30.zip`) | `5,485,349` readings across `3` Xovis PC2 3D stereo cams (`cam0`, `cam1`, `cam2`), `13` days, summer 2019, `105 m²` public building (Denmark) |
| Valid anonymous tracks/sessions (`>=3` pts) | **`108,939`** (`0` skipped) | **`41,746`** (`25,830` `<3`-point sessions skipped) |
| Spatial coordinates & calibration | **Uncalibrated image pixels (`px`)**: `x=[2, 635]`, `y=[2, 457]` — **NOT metres!** | **Uncalibrated Xovis `coord_units`** (`README.txt`: `[Number]`, `x=[110, 529]`, `y=[61, 320]`) — **NOT verified metres!** |
| Time units & frame rate | **Integer frame index** (`fps` NOT verified in local files — **NOT converted to m/s!**) | **Clock seconds** (from timestamp column) |
| Identity / sensitive fields | Anonymous track IDs used ephemerally for grouping only; never scored | **`height` excluded at read time**; `occupant_id` used ephemerally to reconstruct sessions & audit duplicates, then **strictly dropped** before saving parquets |
| Leakage-safe temporal split | `baseline_train` (`Aug–Dec`, `58` days, `51,879` tracks) → `purge_gap` (`Jan`, `16` days, `12,666` tracks) → `temporal_eval` (`May–Jul`, `43` days, `44,394` tracks) | `baseline_train` (`day 0–9`, `36,075` sessions) → `purge_gap` (`day 10`, `3,054`) → `temporal_eval` (`day 11–12`, `2,617`) |

---

## 2. Exact Root-Cause Resolution: SDU's 73.5% Duplicate Rows

Auditing the raw CSV inside `sdu_occupancy_trajectory_zenodo_3451537.zip` resolved the discrepancy **to the exact single row**:

- Raw total readings: **`5,485,349`**
- Raw exact duplicate readings (with `occupant_id`): **`0` (`0.0000%`)**
- Raw duplicate readings if `occupant_id` dropped: **`45`**
- True unique `(day_id, camera_id, occupant_id)` sessions: **`67,576`**
- Existing `sdu_session_dwell_aggregates.parquet` rows / exact duplicates: **`67,576` / `49,667` (`73.5%`)**
- Collapsed identical `(day_id, camera_id, duration_sec, n_obs)` tuples after dropping `occupant_id`: **`49,667` (`73.5%`)** *(of which **`34,828`** are brief `<= 1s` pass-through sessions)*

**Conclusion:** The `73.5%` duplicate rows in the earlier aggregate table were **NOT** accidental duplicate log records. They were **genuinely separate anonymous sessions** that collapsed to identical rounded aggregate tuples once `occupant_id` was removed for privacy.

---

## 3. Isolation Forest vs Statistical Baselines (`phase24b_results.json`)

All scalers (`RobustScaler` and Median/MAD) were fit **strictly on `baseline_train`**. Primary config: `IsolationForest(n_estimators=200, max_samples=512, contamination=0.05)`, 3 seeds (`42`, `123`, `2026`).

| Metric | Edinburgh (`108,939` tracks) | SDU (`41,746` sessions) |
|---|---:|---:|
| `eval_outlier_rate` (IF seed 42 vs `5.0%` prior) | **`4.84%`** (`2,150 / 44,394`) | **`5.81%`** (`152 / 2,617`) |
| 3-seed stability (`mean Jaccard / mean Spearman ρ`) | **`0.8250 / 0.9919`** | **`0.9183 / 0.9797`** |
| `Robust MAD max |z|` baseline (rate / ρ / Jaccard vs IF) | `7.55%` / `0.9302` / `0.4829` | `5.58%` / `0.6509` / `0.3607` |
| `Clipped Euclidean z L2` baseline (rate / ρ / Jaccard vs IF) | `5.86%` / `0.9700` / `0.5739` | `6.15%` / `0.7256` / `0.6051` |
| Single-row `score_samples` latency | `18.65 ms` | `19.06 ms` |
| 1,000-row batch latency | `31.50 ms` | `31.13 ms` |
| Peak inference memory (`tracemalloc`) | `630.4 KB` | `631.7 KB` |

![Anomaly Score Distributions](plots/phase24b_score_distributions.png)

### Hyperparameter Sensitivity & Feature-Group Ablations
- **Hyperparameters (`n_estimators ∈ {100, 200}`, `max_samples ∈ {256, 512}`, `contamination ∈ {0.01, 0.05}`):** Ranking remained exceptionally stable vs primary (`Spearman ρ`: **`0.9867–0.9961`** Edinburgh, **`0.9821–0.9931`** SDU).
- **Highest-impact feature groups (lowest Jaccard overlap when dropped):**
  - **Edinburgh:** `without_stationary` (`Jaccard = 0.540`), `without_speed` (`0.605`), `without_temporal_persistence` (`0.611`), `without_geometry` (`0.691`), `without_duration` (`0.856`).
  - **SDU:** `without_geometry` (`Jaccard = 0.576`), `without_speed` (`0.628`), `without_stationary` (`0.769`), `without_duration` (`0.868`), `without_temporal_persistence` (`0.869`).

![Feature Ablations](plots/phase24b_feature_ablations.png)

---

## 4. Synthetic Perturbation Tests *(Explicitly Synthetic — NOT Real Threat Labels)*

| Synthetic Perturbation (`n=150` each) | Edinburgh IF / MAD | Edinburgh Score Shift | SDU IF / MAD | SDU Score Shift |
|---|---:|---:|---:|---:|
| `extreme_stationary_dwell` | **`100.0%`** / `100.0%` | `+0.229` | **`94.7%`** / `3.3%` | `+0.172` |
| `rapid_sprint` | **`100.0%`** / `5.3%` | `+0.228` | **`100.0%`** / `100.0%` | `+0.277` |
| `tight_circling_pacing` | **`100.0%`** / `6.0%` | `+0.213` | **`100.0%`** / `100.0%` | `+0.176` |
| `erratic_zigzag` | **`100.0%`** / `100.0%` | `+0.279` | **`100.0%`** / `100.0%` | `+0.257` |

**Key takeaway:** Multivariate `IsolationForest` reliably catches compound kinematic anomalies where univariate Median-MAD `max |z|` breaks down (`Edinburgh rapid_sprint: 100% vs 5.3%`, `Edinburgh tight_circling: 100% vs 6.0%`, `SDU stationary_dwell: 94.7% vs 3.3%`).

![Synthetic Perturbations](plots/phase24b_synthetic_perturbations.png)

---

## 5. Stability, Ordinary-Movement Sensitivity & Cross-Site Domain Shift

- **SDU leave-one-camera-out (same building):** `holdout_cam0 = 5.72%`, `holdout_cam1 = 5.92%`, `holdout_cam2 = 3.97%` (tight ±1.0% around `5%` prior!).
- **Ordinary-movement slices (honest caveat):**
  - Edinburgh: `middle_third` duration `0.58%` vs **`long_third` `10.85%`**; `month_Jun` `2.33%` vs `month_Jul` `7.67%`.
  - SDU: `non_workday_or_holiday` `1.59%` vs **`workday` `7.33%`**; `short_third` `1.85%` vs `long_third` `7.75%`.
  - → Ordinary long stops and busy workdays trigger higher rarity scores — confirming rarity must **never** be equated with threat severity!
- **Cross-site domain shift (even on dimensionless scale-free kinematics: `straightness`, `turn_angle`, `stationary_ratio`, `log1p_duration`):**
  - **Train Edinburgh → Eval SDU:** **`83.88%`** outlier rate (vs `5.0%` prior!)
  - **Train SDU → Eval Edinburgh:** **`91.91%`** outlier rate (vs `5.0%` prior!)
  - → **Decision:** **Do NOT combine Edinburgh and SDU into one uncalibrated model.** Site/camera-specific baselines are mandatory for any future deployment.

![SDU Cross-Camera Shift](plots/phase24b_sdu_cross_camera.png)

---

## 6. Feature-Level Explanations (Top Unlabeled Outliers — Robust Z-Score Attribution)

- **Edinburgh #1 (`eval_row=4690`, `score=0.761`):** `stationary_run_count (z=+4470.6)`, `path_length_px (z=+60.6)`, `stationary_ratio (z=+57.7)` — extreme stop-start persistent track.
- **SDU #1 (`eval_row=709`, `score=0.696`):** `stationary_run_count (z=+1423.5)`, `path_length_units (z=+471.7)`, `net_displacement_units (z=+6.6)` — prolonged meandering/stop-start session.
- **SDU #4 (`eval_row=1235`, `score=0.661`):** `net_displacement_units (z=+63.4)`, `mean_speed_units_per_sec (z=+23.8)`, `p95_speed_units_per_sec (z=+13.2)` — rapid straight traversal.

---

## 7. Parallel Preparation: Blinded Human Annotation Protocol

Saved in [`BLINDED_ANNOTATION_PROTOCOL.md`](BLINDED_ANNOTATION_PROTOCOL.md). All proposed sample counts (`>=200` real/controlled CV events, dual-review on `100%` of `held_out_test` + `>=20%` of `dev`, planning `κ/α >= 0.70`) are explicitly framed as **research planning targets, not guarantees of sufficient calibration**.

---

## 8. Reproducible Artifacts & Restrictions Verified

- **Scripts:** [`prepare_kinematics.py`](prepare_kinematics.py), [`train_and_evaluate.py`](train_and_evaluate.py)
- **Stats & Results:** [`phase24b_feature_stats.json`](phase24b_feature_stats.json), [`phase24b_results.json`](phase24b_results.json), [`phase24b_model_metadata.json`](phase24b_model_metadata.json)
- **Protocol & Plots:** [`BLINDED_ANNOTATION_PROTOCOL.md`](BLINDED_ANNOTATION_PROTOCOL.md), `plots/*.png` (`4` PNGs)
- **Tests:** `ai_service/tests/test_phase24b_anomaly.py` (`3 passed`)
- **Large raw/processed files excluded from Git:** `ai_service/data/processed/phase24b/*.parquet` are gitignored; zero model binaries committed.
- **Unchanged:** `provisional-v0.2` active scoring policy, frozen Ollama `v1.4` module (`e9f3a85`), `.env`, API contracts, review safeguards, live OSINT (deferred per Aryan's request), and all teammate files.
