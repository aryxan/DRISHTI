# DRISHTI `/ai_service/experiments` — Offline Research Infrastructure (Phase 4B)

This directory contains **offline** dataset acquisition, data-quality auditing, provenance tracking, and dataset-preparation code kept strictly separate from the live `/analyze` microservice runtime.

## Environment Isolation

- Runtime service env: `ai_service/.venv` (`ai_service/requirements.txt`)
- Offline research env: `ai_service/experiments/.venv` (`ai_service/experiments/requirements.txt`)

All downloaded datasets (`ai_service/data/`), Parquet files, CSVs, and generated plots (`ai_service/experiments/reports/plots/`) are **gitignored**.

## Phase 4B Boundary

- **Included:** Resumable acquisition, SHA-256 provenance manifests, chunked preprocessing, missing/duplicate/distribution audits, leakage analysis, grouped/temporal split preparation, sensor join validation, and unit tests.
- **Excluded (deferred):** Model training (Logistic Regression, Random Forest, XGBoost, Isolation Forest), SHAP computation, probability calibration, and operational scoring weights.

## Privacy & Scientific Integrity Rules

- Demographic/individual columns (`susp_*`, `vic_*`, `perp_*`) are excluded at the API `$select` layer and guarded programmatically.
- Unrelated datasets (NYC crime vs. MOT17 vs. NariSafe) are **never** merged into a single training table.
- NariSafe `risk_level` is a **rule-based proxy label** (`risk_score` dropped to prevent direct target leakage), never real-world threat ground truth.
- Historical crime rates, pedestrian counts, or vehicle presence must **never** be used to infer individual dangerousness or criminal intent.
