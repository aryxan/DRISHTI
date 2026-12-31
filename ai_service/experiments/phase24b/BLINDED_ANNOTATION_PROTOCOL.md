# DRISHTI — Blinded Human Annotation Protocol (Phase 24B Parallel Preparation)

> **Planning-Target Disclaimer**
> All proposed sample counts, reviewer counts, and inter-rater agreement thresholds (`κ`, `α`) below are **research planning targets**, NOT guarantees that a dataset of that size will be sufficient for production calibration. Sufficiency must be verified empirically via learning curves, cross-site generalization error, and review-policy safety variance.

## 1. Purpose & Strict Blinding Rules

This protocol defines how independent human reviewers annotate operational **incident-review priority** examples to unlock future **Track 2** constrained priority-weight calibration — without contaminating labels with existing heuristics:

- **Blind reviewers completely** from:
  - `provisional-v0.2` `threat_score`, component breakdowns, and `reason_codes`
  - `human_review_required` flags
  - `IsolationForest` anomaly scores
  - Ollama `v1.4` generated `summary`, `explanation`, and `recommended_review`
  - `metadata.expected_severity` (synthetic test-only metadata)
- Reviewers view **only** validated CV observations, verified site/zone configuration (where available), lighting/area context, and fenced untrusted OSINT context.
- **No identity, biometric, or demographic inference** is ever permitted.

## 2. Label Schema (Aligned with `calibration/reviewer_annotation_template.csv`)

| Column | Allowed Values | Definition |
|---|---|---|
| `case_id` | Opaque string | Links blindly to feature record (separate lookup table) |
| `data_origin` | `controlled_real_cv` / `synthetic` | Provenance segregated permanently (never mixed silently) |
| `reviewer_id` | Anonymous ID (`rev-01`, `rev-02`, …) | Enables inter-rater agreement & rater-bias checks |
| `review_timestamp_utc` | ISO-8601 UTC | Audit trail |
| `priority_tier_0_to_3` | `0`, `1`, `2`, `3` | **Operational review priority** (NOT personal dangerousness): `0` informational/optional, `1` routine review, `2` elevated prompt review, `3` urgent immediate verification |
| `mandatory_human_review_label` | `true` / `false` | Must a human operator verify before disposition? |
| `evidence_sufficient` | `true` / `false` | Are observations/context sufficient to prioritize without retrieving more data? |
| `reviewer_confidence_1_to_5` | `1`–`5` | Reviewer certainty in their own rating |
| `rationale` | Brief factual text | Observable/missing-data basis only (no intent/identity speculation) |

## 3. Research Planning Targets & Split Discipline

| Milestone | Planning Target (Not a Guarantee) | Notes |
|---|---|---|
| Controlled real CV pool | `>= 200` exported `CVEventIn` records (ideally across multiple cameras/zones & times of day) | Include ordinary activity, ambiguous pauses, incomplete context, and multi-camera pairs |
| Pilot calibration batch | `~40–60` cases dual-annotated | Resolve rubric ambiguities before scaling annotation |
| Dual-review coverage | **100% of `held_out_test`** + `>= 20%` of `dev` | At least 2 independent reviewers per dual-reviewed case |
| Inter-rater agreement target | Weighted Cohen's `κ` / Krippendorff's `α >= 0.70` (planning target) | Report raw agreement & disagreement confusion matrix even if below target |
| Disagreement adjudication | 3rd independent reviewer adjudicates ties/2-tier gaps | **Preserve** all raw pre-adjudication ratings for label-uncertainty analysis |
| Leakage-safe splits | Grouped by `scenario_group_id` / incident + leave-one-camera-out where possible | `held_out_test` locked before any weight optimization |

## 4. Explicit Separation of Three Concepts

During both annotation and later evaluation, reviewers and engineers must never collapse:
1. **`cv_detection_confidence`** — uncalibrated CV detector score (measurement quality)
2. **`statistical_anomaly_score`** — rarity relative to a normal movement baseline (`IsolationForest`, **not** threat probability!)
3. **`priority_tier_0_to_3` / `threat_score`** — operational human-review priority

## 5. Readiness Gate Before Track 2 Priority-Weight Learning

Do not activate learned priority weights in `threat_engine.py` until:
- Dual-review agreement meets the agreed team rubric threshold (or disagreements are explicitly modeled).
- Candidate constrained weights beat or match `provisional-v0.2` on **blinded `held_out_test`** across ranking agreement (`Spearman ρ`, `Kendall τ`, `NDCG@k`) **with zero safety-override failures** and `FN <= baseline`.
- All mandatory human-review safeguards (`>= 70`, `conf < 0.6`, missing obs, unknown events, conflicting location/OSINT) remain immutable deterministic overrides.
- Team and facility owners explicitly approve the policy version bump.
