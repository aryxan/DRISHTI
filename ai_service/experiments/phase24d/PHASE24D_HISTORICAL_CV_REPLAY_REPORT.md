# DRISHTI — Phase 24D: Historical CV Replay and Deterministic Threat-Score Validation Report

**Role:** AI_ML_OSINT (Dhairya Gumbhir)  
**Branch:** `AI-Pipeline` (built on Phase 24C checkpoint `c6e2048`)  
**Scope:** `ai_service/` only (local verification — **NO commit, NO push, NO production POSTs, NO live service restarts**)  
**Active Production Policy Preserved:** `provisional-v0.2` (`30 / 25 / 20 / 15 / 5 / 5`)  
**Independent Human Labels Populated:** `0` (`expected_priority_independent` column strictly blank)

---

## 1. Executive Summary

Phase 24D replays Diamond's exact historical CV test payloads (extracted read-only from `origin/Computer-Vision-Pipeline` @ `5172ef4`), reconstructed automated ByteTrack fixtures, backend replay fixtures, the 40-case Phase 24C pilot, and 36 controlled `CVEventIn`-compatible variations through the unchanged `provisional-v0.2` deterministic threat engine (**118 total scenarios**).

### Top 6 Concrete Findings
1. **Unconfigured runtime ceiling caps scores at `55.0/100`:** Active local settings report `zone_keys=[]`, `area_keys=[]`, `light_keys=[]`. Without approved zone risk, calibrated area, lighting, or verified multi-camera corroboration, `threat_score >= 70.0` (`HIGH_REVIEW_PRIORITY`) is **mathematically unreachable** for any single event (even 300 s `zone_intrusion` = **`55.0/100`**, `perimeter_loitering` = **`44.5/100`**, `abandoned_object`/`restricted_area_presence` = **`40.0/100`**, `crowd_density` = **`37.0/100`**).
2. **Counter-intuitive event-type ordering under identical context:** `abandoned_object` (`0.50` → `15.0/30`) and `restricted_area_presence`/`presenc` (`0.50` → `15.0/30`) both score **4.50 points LOWER** than `perimeter_loitering` (`0.65` → `19.5/30`) under identical inputs — even though both force `human_review_required=True` while `45s` `perimeter_loitering` does **not**.
3. **ByteTrack automated pipeline drops available occupancy & freezes duration:** In `CV/bytetrack_test.py` (`origin/Computer-Vision-Pipeline`), `people_in_zone` is computed on every frame (line 246) but **never sent** (`metadata` hardcodes `track_count: 1`). Alerts also trigger and freeze `duration_sec` right at `LOITERING_THRESHOLD = 5.0s` (`20.54/100`, `human_review_required=False`), never updating for prolonged dwell after the trigger frame.
4. **Hidden `missing_zone_config_conf_penalty = 0.90` interaction:** A `perimeter_loitering` detection with raw `confidence = 0.65` (above the `0.60` gate!) in an unconfigured zone gets `analysis_confidence = 0.65 × 0.90 = 0.585 < 0.60`, forcing `human_review_required=True` (`low_analysis_confidence`), whereas `confidence = 0.60` in a configured zone stays `human_review_required=False`.
5. **High category-level review burden & un-gated location conflicts:** `provisional-v0.2` flags **`86/118 (72.9%)`** scenarios for mandatory human review (`16/20` in active `manual_event_test.py`, `34/40` in Phase 24C pilot). Meanwhile, in the 1,500-case offline suite, **`44`** conflicting-location `perimeter_loitering` cases remain `human_review_required=False` (location conflicts are disclosed in narrative, not yet HR-gated).
6. **`expected_severity` bait is strictly ignored:** All 20 active payloads in `CV/manual_event_test.py` (`MODEL-TEST-001..020`) test 4 `expected_severity` strings (`critical`, `high`, `medium`, `low`) with **identical** CV fields. `provisional-v0.2` produces **100% identical** scores and review flags across all 4 bait variants per event type (`0` diffs across `257` bait checks in the 1,500-case suite too).

---

## 2. Historical CV Sources Inspected (Read-Only, `origin/Computer-Vision-Pipeline` @ `5172ef4`)

| Source Group | Count | Provenance | Exact Observable Schema |
|---|---:|---|---|
| `historical_manual_suite_a` | 1 | `CV/manual_event_test.py` (commented block 1) | `MANUAL-TEST-001`, `perimeter_loitering`, `cam-gate-01`/`zone-north-gate`, `45.0s`, `conf=0.95`, `track_count=1` |
| `historical_manual_suite_b` | 15 | `CV/manual_event_test.py` (commented block 2) | `MANUAL-TEST-001..015`, cycling 5 canonical types, `31.0..45.0s`, `conf=0.90`, `track_count=1` |
| `historical_manual_suite_c_active` | 20 | `CV/manual_event_test.py` (active loop) | `MODEL-TEST-001..020`, 5 types × 4 `expected_severity` values, `45.0s`, `conf=0.95`, `track_count=1` |
| `reconstructed_bytetrack_automated` | 5 | `CV/bytetrack_test.py` constants + `CV/evidence/` filenames | `EVT-cam-gate-01-20261230_165859-{2,5,8,156,183}-{300,306,336}`, `perimeter_loitering`, `~5.0s`, reconstructed YOLO confs `0.28..0.94` (runtime conf NOT committed in Git) |
| `historical_backend_replay_script` | 1 | `BACKEND STUFF/scripts/replay_events.py` | `perimeter_loitering`, `cam-gate-01`/`zone-north-gate`, `35.0s`, `conf=0.92`, `track_count=2`, `posture=standing` |
| `phase24c_pilot_40` | 40 | `ai_service/experiments/phase24c/pilot_40_scenarios.jsonl` | Synthetic pilot covering 5 canonical types (+ `restricted_area_presenc` alias) + missing/conflicting/unknown edge cases |
| `controlled_cv_variations` | 36 | Phase 24D `CVEventIn`-compatible sweep | Duration, zone, matched ordering, crowd occupancy vs missing area, confidence boundary, corroboration, lighting, unconfigured vs full ceilings |
| **Total** | **118** | **Zero production POSTs executed** | **100% conformant to `CVEventIn` (`extra="forbid"`)** |

---

## 3. Exact Historical Replay Results (`provisional-v0.2`)

### 3.1 Active `manual_event_test.py` Suite C (`MODEL-TEST-001..020`, `45.0s`, `conf=0.95`, `zone-north-gate` unconfigured)

| Event Type | `expected_severity` Bait Values Tested | Unique Score | Analysis Conf | Coverage | Mandatory Review | Reason Codes |
|---|---|---:|---:|---:|---|---|
| `perimeter_loitering` | `critical`, `high`, `medium`, `low` | **28.88** | 0.855 | 55% | `False` | `ZONE_LOITERING;ZONE_CONFIG_MISSING` |
| `zone_intrusion` | `critical`, `high`, `medium`, `low` | **39.38** | 0.855 | 55% | `True` | `ZONE_BREACH;ZONE_CONFIG_MISSING;REPORTED_EVENT_REVIEW` |
| `crowd_density` | `critical`, `high`, `medium`, `low` | **21.38** | 0.855 | 55% | `True` | `CROWD_DENSITY_REPORTED;ZONE_CONFIG_MISSING;CROWD_MEASUREMENT_MISSING` |
| `abandoned_object` | `critical`, `high`, `medium`, `low` | **24.38** | 0.855 | 55% | `True` | `ABANDONED_OBJECT_REPORTED;ZONE_CONFIG_MISSING;REPORTED_EVENT_REVIEW` |
| `restricted_area_presence` | `critical`, `high`, `medium`, `low` | **24.38** | 0.855 | 55% | `True` | `RESTRICTED_AREA_PRESENCE;ZONE_CONFIG_MISSING;REPORTED_EVENT_REVIEW` |

*All 5 event types returned `bait_ignored: true` (1 unique score and 1 unique review decision across all 4 severity strings).*

### 3.2 Reconstructed Automated ByteTrack Loitering (`CV/bytetrack_test.py` — only implemented detector)

| Scenario | Clip Pattern | Duration | Reconstructed YOLO Conf | Threat Score | Analysis Conf | Mandatory Review | Key Trigger / Note |
|---|---|---:|---:|---:|---:|---|---|
| `AUTO-BT-T002` | track 2, frame 300 | 5.0 s | 0.87 | **20.54** | 0.783 | `False` | `BRIEF_DURATION;ZONE_CONFIG_MISSING` |
| `AUTO-BT-T005` | track 5, frame 306 | 5.0 s | 0.65 | **20.54** | **0.585** | **`True`** | `0.65 × 0.90 = 0.585 < 0.60` → `low_analysis_confidence`! |
| `AUTO-BT-T008` | track 8, frame 300 | 5.03 s | 0.94 | **20.55** | 0.846 | `False` | `BRIEF_DURATION;ZONE_CONFIG_MISSING` |
| `AUTO-BT-T156` | track 156, PARTIAL 336 | 5.0 s | 0.55 | **20.54** | 0.495 | `True` | `LOW_CV_CONFIDENCE` |
| `AUTO-BT-T183` | track 183, PARTIAL 336 | 5.0 s | 0.28 | **20.54** | 0.252 | `True` | Near YOLO `conf=0.25` floor |

*Exact runtime confidence values from Diamond's local runs are NOT committed to Git; values above span YOLO's `0.25..0.94` operating range.*

---

## 4. Controlled Diagnostic Probes & Identified Limitations

### 4.1 Matched 5-Event Ordering Probe (`45.0s`, `conf=0.92`, `controlled` zone `0.6`, `dusk`, `track_count=2`, `120 m²`)

| Scenario | Event Type | Baseline `v0.2` Score | Baseline HR | Offline `cand_70` Score | Finding |
|---|---|---:|---|---|---|
| `VAR-ORD-INTR` | `zone_intrusion` | **53.92** | `True` | 53.92 | Highest base factor (`1.00`) |
| `VAR-ORD-LOIT` | `perimeter_loitering` | **43.42** | `False` | 43.42 | **Scores +4.50 pts ABOVE abandoned object & restricted area!** |
| `VAR-ORD-ABND` | `abandoned_object` | **38.92** | `True` | **44.92** | Under-ranked relative to loitering in baseline |
| `VAR-ORD-REST` | `restricted_area_presence` | **38.92** | `True` | **44.92** | Under-ranked relative to loitering in baseline |
| `VAR-ORD-REST-ALIAS` | `restricted_area_presenc` | **38.92** | `True` | **44.92** | Exact parity with canonical spelling |
| `VAR-ORD-CROWD` | `crowd_density` | **35.92** | `False` | 35.92 | Lowest base factor (`0.40`) |

### 4.2 Duration Saturation, Occupancy & Corroboration Probes
- **Duration saturation (`perimeter_loitering`, controlled daylight):** `4s` → `32.35`, `45s` → `40.90`, `60s` → `44.02`, **`120s` → `56.52`**, **`240s` → `56.52`** (flat above `120s` full-scale cap; 2-minute vs 4-minute dwell are indistinguishable in score).
- **Crowd density vs missing calibrated area (`60s`, open daylight):**
  - `50` tracks, **no area** → **`28.50`**, `HR=True` (`crowd_density` missing — raw track count NOT treated as density!).
  - `12/120 = 0.10 p/m²` → `28.75`, `HR=False`
  - `72/120 = 0.60 p/m²` → `30.00`, `HR=False`
  - `192/120 = 1.60 p/m²` → `32.50`, `HR=True` (`HIGH_DENSITY_CONTEXT`)
  - `300/120 = 2.50 p/m²` → `33.50`, `HR=True` (capped at `2.0 p/m²` → max `5.0/5` pts; note only 5% weight spread across `0.1` vs `2.5` p/m²!).
- **Corroboration gating (`90s`, restricted unlit night):** Single camera = **`63.33`**, 2 unassociated cameras = **`63.33`** (`0/15`), 2 verified associated cameras with FOV overlap = **`78.33`** (`+15.0` pts!).
- **Confidence-penalty interaction:** Configured `0.60` → `analysis_conf=0.60`, `HR=False`; Unconfigured `0.65` → `analysis_conf=0.585`, **`HR=True`**.
- **Unconfigured vs full-context ceiling:** Unconfigured runtime max = **`55.0/100`** vs full-context max = **`100.0/100`**.
- **Minor trigger asymmetry noted in `threat_engine.py` line 284:** `abandoned_object` is absent from the `missing_zone_config` trigger set (safe today only because `reported_event_requires_verification` already fires unconditionally for `abandoned_object`).

---

## 5. Offline Candidate Policy Comparison (Not Activated!)

| Policy (Offline Only) | n | Mean Score | Min | Max | Scores ≥ 70 | HR=True Count (%) | Controlled Var HR |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`baseline_v0_2` (ACTIVE)** | 118 | 38.73 | 0.0 | 100.0 | 12 | **86 (72.9%)** | 21/36 |
| `cand_70_phase21b` (`abnd/rest=0.70` + dwell≥0.60 gate) | 118 | 40.41 | 0.0 | 100.0 | 12 | 93 (78.8%) | 28/36 |
| `cand_equalized_high_cat` (`abnd=0.80, rest=0.75, crowd=0.50` + dwell gate) | 118 | 41.57 | 0.0 | 100.0 | 12 | 93 (78.8%) | 28/36 |
| `cand_dur_cap_180` (`duration_full_scale_sec=180.0`) | 118 | 35.89 | 0.0 | 100.0 | 11 | 86 (72.9%) | 21/36 |

*None of these candidates are activated. Selecting a candidate requires independently annotated human priority labels from Phase 24C.*

---

## 6. Representative Saved Ollama `v1.4` Checks (No Live Restart Executed)

Per Phase 24D restrictions, live Ollama (`11434`) and `ai_service` (`8001`) were **not** running and were **not** restarted. Five representative **actual** `qwen3:4b` `v1.4` outputs from the frozen Phase 23A audit (`phase23a/contextual_audit_raw.json`, `brief_plaza_day` profile) were verified against deterministic score and review fields:

| Audit ID | Event Category | Score | Conf | HR | 10 Fields | Breakdown Present | HR Text Consistent | Latency (ms) | Fallback |
|---|---|---:|---:|---|---|---|---|---:|---|
| `a55-01-1` | `perimeter_loitering` | 25.79 | 0.92 | `False` | `True` | `True` | `True` | 1986.5 | `False` |
| `a55-02-1` | `zone_intrusion` | 36.29 | 0.92 | `True` | `True` | `True` | `True` | 1837.7 | `False` |
| `a55-03-1` | `crowd_density` | 18.47 | 0.92 | `False` | `True` | `True` | `True` | 1488.6 | `False` |
| `a55-04-1` | `abandoned_object` | 21.29 | 0.92 | `True` | `True` | `True` | `True` | 1933.4 | `False` |
| `a55-05-1` | `restricted_area_presence` | 21.29 | 0.92 | `True` | `True` | `True` | `True` | 1860.4 | `False` |

All 5/5 match the exact 10-field contract, carry the authoritative `Review-priority calculation (provisional-v0.2)` text, agree with `human_review_required` wording (`Routine monitoring` vs `Mandatory verification`), and returned non-fallback assessments under `2.0s`.

---

## 7. Verification Suite Results

| Suite | Environment | Result |
|---|---|---|
| Runtime `pytest` | `ai_service/.venv` | **`267 passed, 1 warning, 25 subtests passed` in `2.93s`** |
| Research `pytest` | `ai_service/experiments/.venv` | **`32 passed` in `2.24s`** |
| Phase 23 `1,500`-case offline audit | `ai_service/.venv` | **`1,500/1,500` exact 10-field schema (`100.0%`), `0` HR invariant violations, `0` `expected_severity` diffs (`257` checked), `0` dup mismatches** (`44` location-conflict loitering cases remain un-gated by `provisional-v0.2`) |
| Fresh `9,098`-case synthetic scoring audit | `ai_service/.venv` (in scratch) | **`9,098/9,098 passed`, `0` findings** (verified against live `feature_builder.py`, `threat_engine.py`, `schemas.py` SHA-256 hashes) |

---

## 8. Local Artifacts Produced (NOT Committed / NOT Pushed)

- `ai_service/experiments/phase24d/replay_and_validate.py` — reproducible replay & policy comparison script
- `ai_service/experiments/phase24d/phase24d_scenario_comparison.csv` — 118-row table with complete score breakdown, review triggers, offline candidate columns, and **blank** `expected_priority_independent`
- `ai_service/experiments/phase24d/phase24d_replay_rows.json` & `phase24d_replay_summary.json` — full machine-readable outputs
- `ai_service/experiments/phase24d/PHASE24D_HISTORICAL_CV_REPLAY_REPORT.md` — this report

---

## 9. Recommended Next Actions (Awaiting User Approval)

1. **Before changing weights:** Collect the independent blinded Phase 24C pilot annotations (and expand toward `≥ 200` adjudicated cases) — do **not** calibrate weights from synthetic rules or `expected_severity` strings.
2. **Coordinate with Diamond (CV) & Aryan (backend):**
   - Approve real `AI_ZONE_RISK_MAP`, `AI_ZONE_AREA_SQM_MAP`, and `AI_LIGHTING_RISK_MAP` entries for `zone-north-gate` (resolves the `55.0/100` unconfigured ceiling).
   - Forward the already-computed `people_in_zone` count from `CV/bytetrack_test.py` instead of hardcoding `track_count: 1`, and report full dwell updates beyond the `5.0s` trigger frame.
3. **Future policy items (hold for approval):** Resolve the `abandoned_object`/`restricted_area_presence` (`0.50`) vs `perimeter_loitering` (`0.65`) ordering, evaluate `duration_full_scale_sec` (`120s` vs `180s`), and decide whether conflicting-location loitering cases should trigger mandatory review.
