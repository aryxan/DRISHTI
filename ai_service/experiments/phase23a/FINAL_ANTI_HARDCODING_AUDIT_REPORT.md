# DRISHTI `v1.4` — Final Anti-Hardcoding & Contextual-Response Audit Report

**Scope:** `ai_service/` only (`AI-Pipeline`, uncommitted pending review)  
**Model & Policy (Unchanged):** `qwen3:4b`, `think=false`, fixed `num_predict=260`, `4.2s` deadline, `provisional-v0.2` (`30/25/20/15/5/5`), `.env` active baseline `v1.3`  
**Date:** 2026-12-31  
**Data Origin:** **100% synthetic** (`Synthetic Campus Delta`, `63` live calls: `55` matrix scenarios across `11` categories × `5` diverse profiles + `8` invariance/contrast/repetition checks).

---

## 1. Legitimate Deterministic Rendering vs Overly Rigid Templates

| Layer | Examples | Classification |
|---|---|---|
| Scoring & safety | `threat_score`, `analysis_confidence`, `reason_codes`, `human_review_required`, `provisional-v0.2` breakdown | **Legitimate deterministic** (must stay deterministic) |
| Verified location | Priority order (`incident GPS → camera → zone → address → landmark → FOV`), camera-GPS vs unknown-incident-position warning, `Location uncertainty disclosure:`, `Source reference:` | **Legitimate deterministic** (prevents hallucination & truncation) |
| Capability metadata | `Detector status:` line (moved out of LLM prose) | **Legitimate deterministic** (keeps honesty separate from reasoning) |
| Contextual impact | `format_v14_surrounding_impact` (now filters `surrounding_features` & consequences by event/zone context) | **Bounded deterministic template** (remaining phrase reuse disclosed in Section 5) |
| LLM operational prose | Event meaning, conditional consequences, operator verification steps | **Generative contextual** (Ollama `qwen3:4b`) |
| *Previously rigid templates (FIXED)* | `"approved zone dwell rules"` copied onto `crowd_density`; stock `"Detection confidence reflects detector reliability, not threat severity"` on `11/11` reports; unfiltered `emergency vehicle lane` on loitering; `"dwell"` on `infrastructure_hazard`; synthetic/detector meta-text inside `explanation` prose | **Removed / fixed** |

---

## 2. All 5 Audit Fixes Verified (`ai_service/`)

1. **`crowd_density` vs `perimeter_loitering` routine monitoring (`prompts/v1_4.py`, `validator.py`):** Removed `"approved zone dwell rules"` from Few-Shot #1, instructed event-specific optional checks, and added `WRONG_EVENT_RECOMMENDATION` rejecting `"dwell rules"` on `crowd_density`. **Result: `0 / 63` occurrences.**
2. **Repetitive stock confidence disclaimer (`prompts/v1_4.py`):** Kept the factual distinction (never equate detection confidence with threat severity) while removing the stock boilerplate sentence from Few-Shot #1 and instructing natural variation (emphasizing explicitly when `<60%`). **Result: `0 / 63` (`0.0%`, down from `11/11 = 100.0%`).**
3. **Relevant, supported surrounding impact (`validator.py`):** Added `_relevant_surrounding_features(...)` and `_build_contextual_conditional_impact(...)` filtering features/consequences to event and zone context (tightened vehicle-context trigger to avoid matching `"lane"` in `"emergency access lane"`). **Result: `0 / 63` `emergency vehicle lane` leaks on `perimeter_loitering`.**
4. **Non-dwell events mislabeled as `"dwell"` (`prompt_builder.py`, `prompts/v1_4.py`, `validator.py`):** Added `REVIEW_STATE.is_dwell_event` and strict `NON_DWELL_MISLABEL` guard rejecting `"short/brief/moderate/extended/prolonged dwell"` or `"loitering"` on `infrastructure_hazard`, `fire_smoke`, `medical_emergency`, `physical_altercation`, `vehicle_accident`, `abandoned_object`, `crowd_density`, and `crowd_congestion`. **Result: `0 / 63` mislabels.**
5. **Detector-implementation metadata separated from operational prose (`prompt_builder.py`, `prompts/v1_4.py`, `validator.py`):** Removed `CAPABILITY_STATUS=` and `"(future synthetic category — no automated detector implemented)"` from the LLM prompt; appended a crisp separate deterministic `Detector status:` note instead. **Result: `0 / 63` meta-leaks in operational LLM prose.**

---

## 3. Live 63-Call Contextual Audit Results (`contextual_audit_summary.json`)

| Metric | Result |
|---|---:|
| Total live calls | **63** (`55` matrix + `8` invariance/contrast/repeat) |
| Accepted / Fallback | **54 / 63 (`85.71%`)** / **9 / 63 (`14.29%`)** |
| Fallback reasons (read from `Diagnostic:` field) | **`TOKEN_GLITCH`: 9 / 9 (`100%`)** |
| Over `4.2s` deadline | **0 / 63** |
| Latency `p50 / p95 / max` | **1,848.1 / 2,094.8 / 2,236.5 ms** |
| `crowd_density` `"dwell rules"` leaks | **0 / 63** |
| Non-dwell `"dwell"`/`"loitering"` mislabels | **0 / 63** |
| Detector/synthetic meta-leaks in LLM prose | **0 / 63** |
| `emergency vehicle lane` on `perimeter_loitering` | **0 / 63** |
| Stock boilerplate disclaimer rate | **0 / 63 (0.0%)** |
| Within-category semantic differentiation (avg Jaccard distance on LLM prose) | **`0.423`** (range: `medical_emergency` `0.155`, `fire_smoke` `0.179` → `crowd_density` `0.676`, `abandoned_object` `0.565`, `perimeter_loitering` `0.526`) |
| Missing vs full context (`zone_intrusion`) | `score 35.83 → 44.83`, Jaccard **`0.895`** |
| Opaque-ID invariance (`OPAQUE-ID-ALPHA-99` vs `OPAQUE-ID-ZETA-FIRE-BOMB`) | `score_equal=True`, `hr_equal=True`, Jaccard **`0.027`** |
| Repeated identical inputs (`3× infrastructure_hazard`) | Jaccard **`0.068`** |

### Honest Root-Cause Finding on the `9 / 63` `TOKEN_GLITCH` Fallbacks (Plus 2 Colon Glitches)
- **Every single fallback (`9/9`)** was `TOKEN_GLITCH` (`a55-02-1`, `a55-02-2`, `a55-03-3`, `a55-04-3`, `a55-05-4`, `a55-07-3`, `a55-08-1`, `a55-10-1`, `ctx-full`).
- Unedited inspection of `a55-01-1` (`"at cam-plaza-0:2"`) and `a55-03-1` (`"at cam-plaza-0:02"`) confirmed the exact same root cause we just eliminated from `recommended_review`: **asking `qwen3:4b` to reproduce opaque hyphenated `camera_id` / `zone_id` inside `summary` causes occasional stray colons/truncations** (while `recommended_review` itself had **0 / 63** truncations after our structural fix!).
- **Recommended follow-up (if approved, zero validator weakening):** Apply the exact same decoupling pattern to `summary` (render the verified location/ID clause deterministically in Python while keeping the event description natural), which directly eliminates `TOKEN_GLITCH` in `summary` just as `Source reference:` eliminated it in `recommended_review`.

---

## 4. Actual Unedited Comparative Excerpts (`contextual_audit_raw.json`)

- **`perimeter_loitering` (`a55-01-1`, `score=25.79`, `hr=False`):**
  > *LLM prose:* "A brief stay near a perimeter boundary may reflect ordinary passage or pausing rather than sustained concern. Under current rules, routine monitoring is appropriate without escalating immediately. Routine monitoring: optionally check recorded footage for the source camera against approved perimeter access expectations if additional context is needed."
  > *Detector status:* `automated CV detector implemented.`
- **`crowd_density` (`a55-03-1`, `score=18.47`, `hr=False`):**
  > *LLM prose:* "A low track count in a calibrated area may indicate ordinary gathering rather than congestion. Under current rules, routine monitoring is appropriate without escalating immediately. Routine monitoring: optionally check recorded footage for the source camera against approved crowd density expectations if additional context is needed."
  > *Detector status:* `manual/synthetic taxonomy input (no automated detector implemented).`
- **`zone_intrusion` missing context (`ctx-miss`, `score=35.83`, `hr=True`):**
  > *Verified nearby:* `none configured (not fabricated).` · *Zone configuration:* `missing (not assumed safe).` · *Coverage:* `55%.`
- **`zone_intrusion` full context (`ctx-full`, `score=44.83`, `hr=True`, caught honestly by `TOKEN_GLITCH` fallback):**
  > *Verified nearby:* `landmark: Synthetic Reception Block; facility: Synthetic Campus Delta; site features: main entry gate.` · *Observed affected area:* `North Entry Apron (zone-north-entry), FOV position: entry threshold.` · *Coverage:* `75%.`

*(Full raw JSON for all 63 runs: [`contextual_audit_raw.json`](contextual_audit_raw.json).)*

---

## 5. Remaining Template-Derived Content (Candid Disclosure)

1. Deterministic `explanation` footers (`Location status:`, `Zone configuration:`, `Review mode:`, `Detector status:`, `Surrounding impact:`, `Review-priority calculation (provisional-v0.2):`).
2. Deterministic `Source reference:` tail in `recommended_review`.
3. Event-category `Conditional impact:` sentences inside `_build_contextual_conditional_impact` (intentionally conservative and bounded to verified site dimensions).
4. Moderate prose similarity across repeated profiles within `medical_emergency` (`0.155`) and `fire_smoke` (`0.179`) — expected because those high-consequence categories share tight, safety-constrained emergency guidance.

---

## 6. Test Suites & Stopping Conditions

- **Runtime `pytest` (`ai_service\.venv`):** **`266 passed, 0 failed`** (`25 subtests passed`)
- **Research `pytest` (`ai_service\experiments\.venv`):** **`24 passed, 0 failed`**
- **Unchanged:** `.env` remains `v1.3`, `qwen3:4b`, `think=false`, `num_predict=260`, `4.2s` deadline, `provisional-v0.2`, human-review rules, and live services (`11434`, `8001`, `4040`). No commits, pushes, or deploys performed.
