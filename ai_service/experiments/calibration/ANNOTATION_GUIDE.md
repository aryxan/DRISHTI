# Phase 21 — Independent Reviewer Annotation Guide

> **Important:** Reviewers must assign labels **independently** without viewing
> `baseline_output.threat_score` or `baseline_output.human_review_required`
> (blinded review prevents anchoring bias). The provided
> `reviewer_annotation_template.csv` intentionally excludes baseline scores.

## Label Definitions

| Column | Allowed Values | Meaning |
|---|---|---|
| `reviewer_id` | Non-empty anonymous ID (e.g. `rev-01`) | Reviewer identifier for inter-rater agreement checks |
| `review_timestamp_utc` | ISO-8601 UTC (`2026-12-30T15:00:00Z`) | When the review was completed |
| `priority_tier_0_to_3` | `0`, `1`, `2`, `3` | Operational **review-priority** tier (NOT personal dangerousness): `0` = Optional / informational, `1` = Standard routine review, `2` = Elevated prompt review, `3` = Urgent immediate verification |
| `mandatory_human_review_label` | `true` / `false` | Whether an operator **must** verify this incident before disposition |
| `evidence_sufficient` | `true` / `false` | Whether the supplied CV observation + context is sufficient to evaluate priority without retrieving missing data |
| `reviewer_confidence_1_to_5` | `1`–`5` | Reviewer confidence in their own label (`1` = very uncertain, `5` = very certain) |
| `rationale` | Short factual text | Brief justification referencing only observed/missing facts |

## Evaluation Protocol
1. Never infer criminal intent, identity, demographics, or watchlist status.
2. Treat missing observations or unconfigured zone rules as **uncertainty**, never as safety.
3. Have **at least two independent reviewers** annotate the `held_out_test` split (`60` cases) so inter-rater agreement (Cohen's κ / Krippendorff's α) can be measured before finalizing any weight changes.
4. Keep `synthetic` fixtures, `controlled_real_cv` records, and `human_reviewed` labels strictly segregated.
5. Do not overwrite `eval_dataset_200.jsonl`; save completed annotations separately and pass `--annotations <path.csv>` to `calibrate_and_evaluate.py`.
