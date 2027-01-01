# DRISHTI Phase 24C — Blinded Independent Reviewer Instructions

Thank you for participating in DRISHTI's **pilot operational incident-review priority annotation**. Your independent judgments will help evaluate and calibrate future explainable priority-scoring rules.

## 1. Blinded Review Rules (Critical)
- Annotate **`pilot_40_annotation_form.csv`** independently **before** discussing any case with the second reviewer.
- Annotate **`experimental_future_12_annotation_form.csv`** separately — do **not** mix future unsupported emergency categories with the core 40 scenarios.
- You are **intentionally NOT shown** any existing `threat_score`, model prediction, `human_review_required` flag, `reason_codes`, candidate policy output, LLM narrative, or `expected_severity` tag. Do not try to guess how the system scores cases.
- **Never** use an LLM or automated scoring formula to fill in reviewer labels.

## 2. How to Separate Facts from Assumptions
- Base your assessment **strictly** on the reported observations, duration, confidence, zone context, occupancy, lighting, corroboration, location, and available evidence.
- **Ordinary movement, waiting, presence, or appearance is NOT proof of dangerousness or malicious intent.**
- Do **not** assume unconfigured zones, missing observations, or absent corroboration mean "safe" — treat missing data as **uncertainty**.
- Never infer identities, demographics, motives, weapons, or injuries that are not explicitly reported.

## 3. Exact Fields to Fill In

| Column | Allowed Values | Guidance |
|---|---|---|
| `reviewer_id` | Anonymous ID (e.g., `rev-01`, `rev-02`) | Consistent across all rows you annotate |
| `review_timestamp_utc` | ISO-8601 UTC (`2027-01-05T10:00:00Z`) | Time of rating |
| `operational_priority_0_to_3_or_insufficient` | `0`, `1`, `2`, `3`, or `insufficient_information` | **`0`** = Informational / routine optional glance · **`1`** = Standard routine review · **`2`** = Elevated prompt operator review · **`3`** = Urgent immediate human verification · **`insufficient_information`** = Evidence is missing or contradictory enough that assigning a numeric priority would be unjustified |
| `immediate_assessment_warranted` | `true`, `false`, or `insufficient_information` | Independent judgment on whether an operator should check immediately |
| `mandatory_review_opinion` | `true` or `false` | **Separate from priority!** Even a low-priority or ambiguous event may warrant mandatory human verification due to missing data, low confidence, or conflicting metadata |
| `contributing_factors` | Semicolon-separated list (e.g., `duration;zone_sensitivity;corroboration;low_confidence;missing_area;location_conflict`) | Only facts present in the row |
| `assessment_uncertainty_1_to_5` | `1` (very certain) to `5` (very uncertain) | Reflects your confidence given available evidence |
| `brief_reasoning` | 1–2 factual sentences | Reference observed facts and key unknowns only |

## 4. Handling Mandatory Safety Rules Separately
Existing system safety overrides (e.g., low CV confidence `< 0.60`, missing essential observations, unknown event types) remain **immutable downstream rules**. Do **not** inflate your `operational_priority` score just to force a safety check — use `mandatory_review_opinion` separately so we can evaluate **ranking** and **safety-gate recall** independently.

## 5. Two-Reviewer Disagreement & Adjudication Process
1. Both reviewers save their completed CSV separately (e.g., `pilot_40_rev01.csv` and `pilot_40_rev02.csv`).
2. Run `evaluate_agreement.py` **BEFORE any discussion or adjudication** to record raw agreement, Cohen's `κ`, weighted `κ`, `insufficient_information` agreement, and the exact list of disagreements.
3. Review every disagreement case jointly (with a 3rd reviewer if needed) to produce a separate adjudicated file — **never overwrite** the raw individual reviewer CSVs.
