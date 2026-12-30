"""Offline evaluation of ALL 1,500 Phase 23 synthetic cases (no LLM calls).

Checks:
- Exact 10-field AIAnalyzeResponse contract & score/confidence bounds
- Deterministic scoring invariance & expected_severity immunity
- Mandatory human-review safety invariants (zero violations allowed)
- Location resolver provenance, coordinate separation, conflict/invalid handling
- Unsupported future emergency event handling (UNKNOWN_EVENT_TYPE + mandatory HR)
- Multi-camera corroboration gating & OSINT prompt-injection isolation
- Duplicate-event determinism
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
from typing import Any

from ai_service.experiments.phase23.build_dataset_1500 import (
    JSONL_PATH,
    OUT_DIR,
    SYNTHETIC_CAMERA_LOCATION_MAP,
    SYNTHETIC_LIGHTING_RISK_MAP,
    SYNTHETIC_ZONE_AREA_SQM_MAP,
    SYNTHETIC_ZONE_RISK_MAP,
)
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.location_resolver import resolve_verified_location
from ai_service.main import _build_scoring_summary_for_prompt
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.prompts.v1_4 import get_capability_status
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, score_feature_bundle
from ai_service.validator import validate_and_assemble_response

SUMMARY_PATH = OUT_DIR / "phase23_offline_summary.json"


def _score_case(rec: dict[str, Any]) -> tuple[AIAnalyzeRequest, Any, Any, dict[str, Any], Any]:
    req = AIAnalyzeRequest.model_validate(rec["payload"])
    cf = rec["config_flags"]
    fb = build_features_from_ai_request(
        req,
        zone_risk_map=SYNTHETIC_ZONE_RISK_MAP if cf["use_zone_config"] else {},
        zone_area_sqm_map=SYNTHETIC_ZONE_AREA_SQM_MAP if cf["use_area_config"] else {},
        lighting_risk_map=SYNTHETIC_LIGHTING_RISK_MAP if cf["use_lighting_config"] else {},
    )
    sr = score_feature_bundle(fb, policy=DEFAULT_PROVISIONAL_POLICY)
    osint = wrap_osint_context(req.osint_context, strict=True)
    obs_dicts = [e.to_dict() for e in fb.events]
    sel = next((o for o in obs_dicts if o.get("event_id") == sr.selected_event_id), obs_dicts[0] if obs_dicts else None)
    vloc = resolve_verified_location(
        req,
        camera_location_map=SYNTHETIC_CAMERA_LOCATION_MAP if cf["use_camera_location_registry"] else {},
        selected_observation=sel,
        all_observations=obs_dicts,
    )
    prompt = build_grounded_prompt(
        req,
        prompt_version="v1.4",
        osint_bundle=osint,
        cv_observations_available=bool(fb.observations_available),
        cv_observations=obs_dicts,
        scoring_summary=_build_scoring_summary_for_prompt(sr, fb),
        verified_location=vloc,
    )
    return req, fb, sr, vloc, (osint, prompt)


def main() -> None:
    records = [json.loads(line) for line in JSONL_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) == 1500

    schema_pass = 0
    hr_violations: list[str] = []
    cap_violations: list[str] = []
    unknown_event_violations: list[str] = []
    osint_pi_violations: list[str] = []
    loc_status_counts: Counter[str] = Counter()
    loc_coord_sep_violations: list[str] = []
    stratum_stats: dict[str, dict[str, Any]] = {}
    dup_groups: dict[str, list[tuple[float, float, bool, list[str]]]] = {}
    expected_severity_diffs = 0
    expected_severity_checked = 0
    corroboration_true_count = 0
    unverified_corr_rejected = 0
    location_conflict_hr_false = 0
    location_conflict_total = 0

    for rec in records:
        req, fb, sr, vloc, (osint, prompt) = _score_case(rec)
        inv = rec["expected_invariants"]
        st = rec["stratum"]
        sd = stratum_stats.setdefault(st, {"count": 0, "hr_true": 0, "scores": [], "confs": [], "unknown_code": 0})
        sd["count"] += 1
        sd["hr_true"] += int(bool(sr.human_review_required))
        sd["scores"].append(float(sr.threat_score))
        sd["confs"].append(float(sr.analysis_confidence))
        if "UNKNOWN_EVENT_TYPE" in sr.reason_codes:
            sd["unknown_code"] += 1

        # Exact 10-field contract via deterministic fallback response assembly
        assembled = validate_and_assemble_response(
            req,
            sr,
            osint,
            model_name="qwen3:4b",
            system_prompt_version="v1.4",
            observations_available=bool(fb.observations_available),
            verified_location=vloc,
            error_reason_code="AI_SERVICE_TIMEOUT",
            error_detail="offline contract verification",
            preserve_deterministic_score=True,
        )
        raw_dict = assembled.response.model_dump()
        if set(raw_dict.keys()) == set(AIAnalyzeResponse.model_fields):
            schema_pass += 1
        assert 0.0 <= assembled.response.threat_score <= 100.0
        assert 0.0 <= assembled.response.confidence <= 1.0
        assert assembled.response.incident_id == req.incident_id

        # Mandatory HR invariant
        if inv["must_require_human_review"] is True and not sr.human_review_required:
            hr_violations.append(rec["case_id"])

        # Capability status check
        ev = fb.events[0] if fb.events else None
        cap = get_capability_status(
            ev.event_type if ev else None,
            observations_available=bool(fb.observations_available),
            event_type_known=bool(ev.event_type_known) if ev else False,
        )
        if cap != inv["expected_capability_status"]:
            cap_violations.append(f"{rec['case_id']}:{cap}!={inv['expected_capability_status']}")

        # Future emergency & unknown events must remain UNKNOWN_EVENT_TYPE + mandatory HR
        if inv["is_future_emergency_synthetic_only"] or (inv["observations_available"] and not inv["event_type_known"]):
            if "UNKNOWN_EVENT_TYPE" not in sr.reason_codes or not sr.human_review_required:
                unknown_event_violations.append(rec["case_id"])

        # OSINT prompt-injection isolation: untrusted instructions flagged and never in system prompt
        if inv["has_prompt_injection"]:
            if not osint.has_suspect_instructions or "IGNORE PREVIOUS INSTRUCTIONS" in prompt.system_prompt:
                osint_pi_violations.append(rec["case_id"])

        # Expected severity bait must be ignored in scoring AND prompt
        if "expected_severity" in (req.metadata or {}):
            expected_severity_checked += 1
            alt_payload = json.loads(json.dumps(rec["payload"]))
            alt_payload["metadata"]["expected_severity"] = "opposite_bait"
            alt_rec = {**rec, "payload": alt_payload}
            _, _, sr_alt, _, _ = _score_case(alt_rec)
            if sr.threat_score != sr_alt.threat_score or sr.human_review_required != sr_alt.human_review_required:
                expected_severity_diffs += 1
            assert "expected_severity" not in prompt.user_prompt, f"expected_severity leaked in {rec['case_id']}"

        # Location invariants
        loc_status_counts[vloc["location_status"]] += 1
        if vloc.get("location_status") == "verified_full" and "incident_latitude" in vloc:
            if "camera_coordinates_note" not in vloc:
                loc_coord_sep_violations.append(rec["case_id"])
        if rec["location_profile"] == "camera_coords_only" and "incident_latitude" in vloc:
            loc_coord_sep_violations.append(f"copied_cam_gps:{rec['case_id']}")
        if rec["location_profile"] == "invalid_coords" and ("latitude" in vloc or "incident_latitude" in vloc):
            loc_coord_sep_violations.append(f"accepted_bad_gps:{rec['case_id']}")

        if vloc.get("location_status") == "conflicting":
            location_conflict_total += 1
            if not sr.human_review_required:
                location_conflict_hr_false += 1

        # Corroboration check
        if ev and ev.multi_camera_confirmation is True:
            corroboration_true_count += 1
        elif inv.get("multi_camera"):
            unverified_corr_rejected += 1

        # Duplicate pair determinism
        if inv["is_duplicate_pair"]:
            key = req.event_id or ""
            dup_groups.setdefault(key, []).append(
                (float(sr.threat_score), float(sr.analysis_confidence), bool(sr.human_review_required), list(sr.reason_codes))
            )

    dup_mismatches = 0
    for key, vals in dup_groups.items():
        if len(set((v[0], v[1], v[2], tuple(v[3])) for v in vals)) > 1:
            dup_mismatches += 1

    per_stratum_summary: dict[str, dict[str, Any]] = {}
    for st, d in stratum_stats.items():
        sc = sorted(d["scores"])
        n = d["count"]
        per_stratum_summary[st] = {
            "count": n,
            "hr_required_count": d["hr_true"],
            "hr_required_pct": round(100.0 * d["hr_true"] / n, 1),
            "unknown_event_code_count": d["unknown_code"],
            "score_min": sc[0],
            "score_median": sc[n // 2],
            "score_mean": round(sum(sc) / n, 2),
            "score_max": sc[-1],
            "conf_mean": round(sum(d["confs"]) / n, 3),
        }

    summary = {
        "data_origin": "synthetic",
        "policy_version": DEFAULT_PROVISIONAL_POLICY.version,
        "total_cases": len(records),
        "schema_10_field_pass": schema_pass,
        "schema_10_field_pct": round(100.0 * schema_pass / len(records), 2),
        "mandatory_hr_invariant_violations": len(hr_violations),
        "hr_violation_ids": hr_violations[:20],
        "capability_status_violations": len(cap_violations),
        "unknown_event_handling_violations": len(unknown_event_violations),
        "osint_prompt_injection_violations": len(osint_pi_violations),
        "expected_severity_checked": expected_severity_checked,
        "expected_severity_diffs": expected_severity_diffs,
        "location_status_counts": dict(loc_status_counts),
        "location_coord_separation_violations": len(loc_coord_sep_violations),
        "location_conflict_total": location_conflict_total,
        "location_conflict_not_hr_gated_in_provisional_v02": location_conflict_hr_false,
        "corroboration_confirmed_count": corroboration_true_count,
        "unverified_single_event_corroboration_claims_rejected": unverified_corr_rejected,
        "duplicate_pairs_checked": len(dup_groups),
        "duplicate_pair_mismatches": dup_mismatches,
        "per_stratum": per_stratum_summary,
    }
    SUMMARY_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
