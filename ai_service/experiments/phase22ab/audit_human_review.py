"""Phase 22A/22B Task 5 — Human-review trigger audit & offline candidate comparison.

Evaluates offline ONLY (production provisional-v0.2 remains unchanged):
1. Review rates by event category and individual/overlapping triggers on 600 + 240 unseen cases.
2. Internal 3-tier triage classification (routine_monitoring, verification_required, priority_review).
3. Compares:
   - baseline_v0.2 (active production)
   - cand_combined_70 (preferred offline: abandoned/restricted=0.70 + dwell gate >=60s @ zone>=0.6)
   - cand_relaxed_brief_open (tests relaxing unconditional gate ONLY for brief <15s open-zone
     abandoned_object/zone_intrusion/restricted_area_presenc — measures FN safety risk honestly!)
4. Repeated-observation dedup analysis (exact duplicate event_id vs repeated quantized fields).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any

from ai_service.experiments.phase21a.build_synthetic_600 import (
    AREA_MAPS as P21A_AREA,
    LIGHT_MAPS as P21A_LIGHT,
    ZONE_MAPS as P21A_ZONE,
)
from ai_service.experiments.phase21b.evaluate_candidates import (
    UNSEEN_AREAS,
    UNSEEN_LIGHTS,
    UNSEEN_ZONES,
)
from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, ScoringPolicy, score_feature_bundle

OUT_DIR = Path(__file__).resolve().parent
P21A_DS = OUT_DIR.parent / "phase21a" / "synthetic_600_cases.jsonl"
UNSEEN_DS = OUT_DIR.parent / "phase21b" / "unseen_240_cases.jsonl"


def _cand70_policy() -> ScoringPolicy:
    factors = tuple(
        (k, 0.70) if k in ("abandoned_object", "restricted_area_presenc", "restricted_area_presence") else (k, v)
        for k, v in DEFAULT_PROVISIONAL_POLICY.event_type_factors
    )
    return replace(DEFAULT_PROVISIONAL_POLICY, version="cand_combined_70", event_type_factors=factors)


def _score_suite(cases: list[dict[str, Any]], zmaps, amaps, lmaps, mode: str) -> dict[str, Any]:
    pol = _cand70_policy() if mode == "cand_combined_70" else DEFAULT_PROVISIONAL_POLICY
    trig_counts: Counter[str] = Counter()
    overlap_counts: Counter[int] = Counter()
    tier_counts: Counter[str] = Counter()
    by_cat: dict[str, dict[str, int]] = defaultdict(lambda: {"n": 0, "hr_true": 0, "routine": 0, "verify": 0, "priority": 0})
    tp = fn = fp = tn = 0

    for c in cases:
        cc = c["context_config"]
        zmap, amap, lmap = zmaps[cc["zone_key"]], amaps[cc["area_key"]], lmaps[cc["light_key"]]
        if c["input_mode"] == "cv_batch":
            fov = {k: frozenset(v) for k, v in c["camera_fov_groups"].items()} if c.get("camera_fov_groups") is not None else None
            assoc = [tuple(p) for p in c["verified_event_associations"]] if c.get("verified_event_associations") is not None else None
            bundle = build_features_from_cv_events(
                c["cv_events"], incident_id=f"inc-{c['case_id']}",
                zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap,
                camera_fov_groups=fov, verified_event_associations=assoc,
            )
        else:
            bundle = build_features_from_ai_request(c["request_payload"], zone_risk_map=zmap, zone_area_sqm_map=amap, lighting_risk_map=lmap)
        sr = score_feature_bundle(bundle, policy=pol)
        trigs = list(sr.human_review_triggers)
        hr = sr.human_review_required

        if mode == "cand_combined_70" and bundle.observations_available:
            for ev in bundle.events:
                if ev.event_type == "perimeter_loitering" and ev.duration_sec >= 60.0 and ev.zone_risk_score is not None and ev.zone_risk_score >= 0.6:
                    hr = True
                    if "prolonged_dwell_sensitive_zone" not in trigs:
                        trigs.append("prolonged_dwell_sensitive_zone")
        elif mode == "cand_relaxed_brief_open" and bundle.observations_available:
            # Test relaxing ONLY unconditional reported_event_requires_verification when ALL safe context conditions hold:
            # brief (<15s), open zone (zone_risk <= 0.2), high CV conf (>= 0.80), single event, score < 70, no other trigger!
            if trigs == ["reported_event_requires_verification"] and len(bundle.events) == 1:
                ev = bundle.events[0]
                if ev.duration_sec < 15.0 and ev.zone_risk_score is not None and ev.zone_risk_score <= 0.2 and ev.cv_detection_confidence >= 0.80 and sr.threat_score < 70.0:
                    hr = False
                    trigs = []

        exp_hr = bool(c["independent_expectation"]["expected_mandatory_review"])
        if exp_hr and hr:
            tp += 1
        elif exp_hr and not hr:
            fn += 1
        elif not exp_hr and hr:
            fp += 1
        else:
            tn += 1

        if not hr:
            internal_tier = "routine_monitoring"
        elif sr.threat_score >= 70.0 or ("unknown_event_type" in trigs) or ("missing_essential_cv_observations" in trigs):
            internal_tier = "priority_review"
        else:
            internal_tier = "verification_required"

        tier_counts[internal_tier] += 1
        overlap_counts[len(trigs)] += 1
        for t in trigs:
            trig_counts[t] += 1
        row = by_cat[c["category"]]
        row["n"] += 1
        row["hr_true"] += int(hr)
        row["routine" if internal_tier == "routine_monitoring" else ("priority" if internal_tier == "priority_review" else "verify")] += 1

    rec = round(tp / (tp + fn), 4) if (tp + fn) else None
    prec = round(tp / (tp + fp), 4) if (tp + fp) else None
    f1 = round(2 * prec * rec / (prec + rec), 4) if (prec and rec) else None
    workload_pct = round(100.0 * (tp + fp) / len(cases), 1)
    return {
        "mode": mode,
        "n": len(cases),
        "tp": tp, "fn": fn, "fp": fp, "tn": tn,
        "precision": prec, "recall": rec, "f1": f1,
        "operator_review_workload_pct": workload_pct,
        "internal_tiers": dict(tier_counts),
        "trigger_counts": dict(trig_counts.most_common()),
        "overlap_trigger_histogram": {str(k): v for k, v in sorted(overlap_counts.items())},
        "by_category": {k: dict(v) for k, v in sorted(by_cat.items())},
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    p21a = [json.loads(l) for l in P21A_DS.read_text(encoding="utf-8").splitlines() if l.strip()]
    unseen = [json.loads(l) for l in UNSEEN_DS.read_text(encoding="utf-8").splitlines() if l.strip()]

    modes = ("baseline_v0.2", "cand_combined_70", "cand_relaxed_brief_open")
    summary = {
        "phase": "22AB_HUMAN_REVIEW_AUDIT",
        "disclaimer": "OFFLINE SYNTHETIC AUDIT ONLY — production provisional-v0.2 unchanged.",
        "suite_600": {m: _score_suite(p21a, P21A_ZONE, P21A_AREA, P21A_LIGHT, m) for m in modes},
        "unseen_240": {m: _score_suite(unseen, UNSEEN_ZONES, UNSEEN_AREAS, UNSEEN_LIGHTS, m) for m in modes},
        "dedup_policy_note": {
            "exact_duplicate_event_id": "Deduplicated inside threat_engine.score_feature_bundle() with DUPLICATE_EVENT_ID_DEDUPED; zero score inflation.",
            "repeated_quantized_observations": "Distinct event_ids with identical (camera_id, zone_id, event_type, rounded_duration, rounded_conf) within 60s can be collapsed ONLY at the UI notification layer as 'grouped monitoring alerts' — never dropped from audit DB or threat scoring.",
        },
    }
    out_path = OUT_DIR / "phase22ab_hr_audit.json"
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    compact = {
        suite: {
            m: {k: v for k, v in res.items() if k not in ("by_category", "trigger_counts")}
            for m, res in blocks.items()
        }
        for suite, blocks in (("suite_600", summary["suite_600"]), ("unseen_240", summary["unseen_240"]))
    }
    print(json.dumps(compact, indent=2))
    print("BASELINE_600_TRIGGERS:", json.dumps(summary["suite_600"]["baseline_v0.2"]["trigger_counts"], indent=2))


if __name__ == "__main__":
    main()
