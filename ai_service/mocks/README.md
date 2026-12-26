# DRISHTI `/ai_service/mocks` — Synthetic Fixtures Guide

All JSON files in this directory are **clearly labeled synthetic test fixtures** (`"synthetic": true`). They are **not** real camera observations, **not** ML training data, and contain **no** ground-truth threat labels.

## Files

| File | Schema Target | Valid/Invalid | Scenarios | Purpose |
| --- | --- | --- | :---: | --- |
| `cv_events.json` | `CVEventIn` | Valid | 8 | Provisional event types, durations, confidence values, missing optional `metadata`, `0.0` duration & `0.6` confidence boundaries, uppercase SHA-256 normalization, duplicate `event_id` replay |
| `osint_context.json` | `OSINTContextItem` | Valid | 5 | Numeric reliability, string reliability (`"high"`, `"B2"`), conflicting advisories, untrusted prompt-injection text |
| `ai_requests.json` | `AIAnalyzeRequest` | Valid | 6 | Full request, minimal required fields only, explicit empty OSINT, multiple `event_ids` + mixed OSINT, conflicting OSINT, prompt-injection payload |
| `invalid_cases.json` | All 4 schemas | Invalid | 11 | Negative duration, invalid SHA-256, top-level & nested forbidden privacy keys, missing required field, `bool` reliability, invalid datetime, empty `event_ids`, extra top-level CV field, out-of-range `threat_score` |

**Total:** 30 scenarios (19 valid, 11 invalid).

## Envelope Convention

Provenance metadata (`scenario_id`, `synthetic`, `provenance`, `description`, etc.) is stored **outside** each canonical `"payload"` object so every `"payload"` can be validated directly against the strict `extra="forbid"` Pydantic v2 models in `ai_service/schemas.py`.

## Separating Real vs. Synthetic Records

- **Never** mix real CV team exports into `ai_service/mocks/`.
- When authorized structured `CVEventIn` JSON exports arrive from Diamond, place them in a separate, gitignored local directory (e.g., `ai_service/data/real/` — add to `.gitignore` before importing) and validate them using the procedure in [DATASET_COMPATIBILITY.md](DATASET_COMPATIBILITY.md).
- Run fixture validation tests with:

```powershell
.\ai_service\.venv\Scripts\python.exe -m pytest ai_service\tests\test_fixtures.py -v
```
