"""Deterministic builder for the Phase 21 200-case evaluation dataset.

Creates:
- eval_dataset_200.jsonl: 200 structured synthetic evaluation cases with
  grouped dev (140) / held_out_test (60) splits, baseline provisional-v0.2
  outputs, clear provenance labels, and strictly NULL human_label fields.
- reviewer_annotation_template.csv: blank template for independent human
  reviewers (ZERO fabricated ground-truth severity labels).
- controlled_real_cv_events.jsonl: empty schema-documented placeholder
  showing how real Diamond CVEventIn exports stay segregated from synthetic.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

from ai_service.feature_builder import build_features_from_ai_request, build_features_from_cv_events
from ai_service.threat_engine import DEFAULT_PROVISIONAL_POLICY, score_feature_bundle

OUT_DIR = Path(__file__).resolve().parent

ZONE_MAPS = {
    "none": {},
    "low_0_3": {"zone-eval-a": ("open", 0.3), "zone-eval-b": ("open", 0.3)},
    "ctrl_0_6": {"zone-eval-a": ("controlled", 0.6), "zone-eval-b": ("controlled", 0.6)},
    "high_1_0": {"zone-eval-a": ("restricted", 1.0), "zone-eval-b": ("restricted", 1.0)},
}
AREA_MAPS = {
    "none": {},
    "sqm_10": {"zone-eval-a": 10.0, "zone-eval-b": 10.0},
    "sqm_25": {"zone-eval-a": 25.0, "zone-eval-b": 25.0},
}
LIGHT_MAPS = {
    "none": {},
    "daylight": {"daylight": 0.0},
    "dim": {"dim": 0.6},
    "low_light": {"low_light": 1.0},
}


def _cv_event(
    event_id: str,
    event_type: str,
    duration_sec: float,
    confidence: float,
    zone_id: str = "zone-eval-a",
    camera_id: str = "cam-eval-01",
    metadata: dict[str, Any] | None = None,
    timestamp: str = "2026-12-30T14:00:00Z",
) -> dict[str, Any]:
    return {
        "event_id": event_id,
        "camera_id": camera_id,
        "zone_id": zone_id,
        "event_type": event_type,
        "timestamp": timestamp,
        "duration_sec": duration_sec,
        "confidence": confidence,
        "evidence_uri": f"local://synthetic-phase21/{event_id}",
        "evidence_sha256": "0" * 64,
        "metadata": metadata or {},
    }


def _ai_req(case_id: str, cv: dict[str, Any], extra_event_ids: list[str] | None = None) -> dict[str, Any]:
    eids = [cv["event_id"], *(extra_event_ids or [])]
    return {
        "incident_id": f"inc-{case_id}",
        "event_ids": eids,
        "event_id": cv["event_id"],
        "camera_id": cv["camera_id"],
        "zone_id": cv["zone_id"],
        "event_type": cv["event_type"],
        "timestamp": cv["timestamp"],
        "duration_sec": cv["duration_sec"],
        "confidence": cv["confidence"],
        "evidence_uri": cv["evidence_uri"],
        "evidence_sha256": cv["evidence_sha256"],
        "metadata": cv["metadata"],
        "osint_context": [],
        "camera_context": {},
        "requested_output": [],
    }


def build_200_cases() -> list[dict[str, Any]]:
    """Build exactly 200 structured, leakage-free grouped evaluation cases.

    Counts:
    - perimeter_loitering:     36 cases (9 groups x 4 variants)
    - zone_intrusion:          36 cases (9 groups x 4 variants)
    - crowd_density:           36 cases (9 groups x 4 variants)
    - abandoned_object:        32 cases (8 groups x 4 variants)
    - restricted_area_presenc: 32 cases (8 groups x 4 variants)
    - incomplete / edge / multi-event / legacy / unknown: 28 cases (7 groups x 4 variants)
    Total = 200 cases across 50 distinct scenario groups:
      dev = 35 groups (140 cases), held_out_test = 15 groups (60 cases).
    """
    cases: list[dict[str, Any]] = []
    group_defs: list[tuple[str, str, list[dict[str, Any]]]] = []

    def _add_canonical_family(event_type: str, n_groups: int, durations: list[float]) -> None:
        confs_cycle = [0.45, 0.59, 0.78, 0.92, 0.97]
        zone_keys = ["none", "low_0_3", "ctrl_0_6", "high_1_0"]
        area_keys = ["none", "sqm_25", "sqm_10"]
        light_keys = ["none", "daylight", "dim", "low_light"]
        track_counts = [1, 2, 6, 18, 25]

        for g in range(n_groups):
            gid = f"grp-{event_type[:10]}-{g+1:02d}"
            # Assign groups deterministically: ~70% dev, ~30% held_out_test (per event family)
            split = "held_out_test" if g in (2, 5, 8)[: (3 if n_groups == 9 else 2)] else "dev"
            variants: list[dict[str, Any]] = []
            for v in range(4):
                cid = f"p21-{event_type[:8]}-g{g+1:02d}-v{v+1}"
                dur = durations[(g + v) % len(durations)]
                conf = confs_cycle[(g * 2 + v) % len(confs_cycle)]
                zkey = zone_keys[(g + v) % len(zone_keys)]
                akey = area_keys[(g + v) % len(area_keys)]
                lkey = light_keys[(g + v) % len(light_keys)]
                tc = track_counts[(g + v) % len(track_counts)]
                meta: dict[str, Any] = {"track_count": tc}
                if lkey != "none":
                    meta["lighting"] = lkey
                cv = _cv_event(f"evt-{cid}", event_type, dur, conf, metadata=meta)
                req = _ai_req(cid, cv)
                variants.append(
                    {
                        "case_id": cid,
                        "scenario_group_id": gid,
                        "split": split,
                        "category": event_type,
                        "input_mode": "ai_request",
                        "data_origin": "synthetic",
                        "request_payload": req,
                        "context_config": {
                            "zone_key": zkey,
                            "area_key": akey,
                            "light_key": lkey,
                        },
                        "description": f"{event_type} dur={dur}s conf={conf} zone={zkey} area={akey} light={lkey} tracks={tc}",
                    }
                )
            group_defs.append((gid, split, variants))

    _add_canonical_family("perimeter_loitering", 9, [2.5, 5.0, 18.5, 30.0, 45.0, 60.0, 90.0, 120.0])
    _add_canonical_family("zone_intrusion", 9, [5.0, 15.0, 30.0, 45.0, 60.0, 90.0, 120.0, 150.0])
    _add_canonical_family("crowd_density", 9, [5.0, 12.0, 15.0, 20.0, 30.0, 45.0, 60.0, 90.0])
    _add_canonical_family("abandoned_object", 8, [5.0, 15.0, 30.0, 45.0, 60.0, 90.0, 120.0, 180.0])
    _add_canonical_family("restricted_area_presenc", 8, [5.0, 10.0, 20.0, 30.0, 45.0, 60.0, 90.0, 120.0])

    # 7 edge / incomplete / legacy / multi-event groups x 4 variants = 28 cases
    # (5 dev = 20 cases, 2 held_out_test = 8 cases -> total groups: 35 dev = 140, 15 test = 60)
    edge_groups: list[tuple[str, str, list[dict[str, Any]]]] = [
        (
            "grp-missing-obs-01",
            "dev",
            [
                {
                    "case_id": f"p21-miss-0{i+1}",
                    "scenario_group_id": "grp-missing-obs-01",
                    "split": "dev",
                    "category": "missing_observations",
                    "input_mode": "ai_request",
                    "data_origin": "synthetic",
                    "request_payload": {
                        "incident_id": f"inc-p21-miss-0{i+1}",
                        "event_ids": [f"evt-opaque-0{i+1}"],
                        "osint_context": [],
                        "camera_context": {"camera_id": "cam-eval-01", "zone_id": "zone-eval-a"} if i % 2 == 0 else {},
                        "requested_output": [],
                    },
                    "context_config": {"zone_key": "none", "area_key": "none", "light_key": "none"},
                    "description": f"Missing CV observations variant {i+1}",
                }
                for i in range(4)
            ],
        ),
        (
            "grp-missing-obs-02",
            "held_out_test",
            [
                {
                    "case_id": f"p21-miss-t0{i+1}",
                    "scenario_group_id": "grp-missing-obs-02",
                    "split": "held_out_test",
                    "category": "missing_observations",
                    "input_mode": "ai_request",
                    "data_origin": "synthetic",
                    "request_payload": {
                        "incident_id": f"inc-p21-miss-t0{i+1}",
                        "event_ids": [f"evt-opaque-t0{i+1}", f"evt-opaque-t1{i+1}"],
                        "osint_context": [],
                        "camera_context": {},
                        "requested_output": [],
                    },
                    "context_config": {"zone_key": "ctrl_0_6", "area_key": "sqm_10", "light_key": "none"},
                    "description": f"Missing CV observations multi-id test variant {i+1}",
                }
                for i in range(4)
            ],
        ),
        (
            "grp-partial-multievt-01",
            "dev",
            [
                {
                    "case_id": f"p21-partial-0{i+1}",
                    "scenario_group_id": "grp-partial-multievt-01",
                    "split": "dev",
                    "category": "partial_multievent",
                    "input_mode": "ai_request",
                    "data_origin": "synthetic",
                    "request_payload": _ai_req(
                        f"p21-partial-0{i+1}",
                        _cv_event(f"evt-part-a-{i+1}", ["perimeter_loitering", "crowd_density"][i % 2], [5.0, 20.0, 45.0, 75.0][i], 0.94, metadata={"track_count": 2}),
                        extra_event_ids=[f"evt-part-b-{i+1}"],
                    ),
                    "context_config": {"zone_key": "ctrl_0_6", "area_key": "sqm_10", "light_key": "none"},
                    "description": f"Partially forwarded multi-event variant {i+1}",
                }
                for i in range(4)
            ],
        ),
        (
            "grp-unknown-event-01",
            "dev",
            [
                {
                    "case_id": f"p21-unknown-0{i+1}",
                    "scenario_group_id": "grp-unknown-event-01",
                    "split": "dev",
                    "category": "unknown_event",
                    "input_mode": "ai_request",
                    "data_origin": "synthetic",
                    "request_payload": _ai_req(
                        f"p21-unknown-0{i+1}",
                        _cv_event(f"evt-unk-{i+1}", f"unseen_cv_label_{i+1}", [5.0, 20.0, 60.0, 120.0][i], [0.45, 0.72, 0.88, 0.95][i]),
                    ),
                    "context_config": {"zone_key": ["none", "ctrl_0_6"][i % 2], "area_key": "none", "light_key": "none"},
                    "description": f"Unknown event label variant {i+1}",
                }
                for i in range(4)
            ],
        ),
        (
            "grp-legacy-aliases-01",
            "dev",
            [
                {
                    "case_id": f"p21-legacy-0{i+1}",
                    "scenario_group_id": "grp-legacy-aliases-01",
                    "split": "dev",
                    "category": "legacy_alias",
                    "input_mode": "ai_request",
                    "data_origin": "synthetic",
                    "request_payload": _ai_req(
                        f"p21-legacy-0{i+1}",
                        _cv_event(f"evt-leg-{i+1}", ["zone_breach", "intrusion", "perimeter_proximity", "restricted_area_presence"][i], [18.5, 45.0, 30.0, 60.0][i], 0.93),
                    ),
                    "context_config": {"zone_key": ["none", "ctrl_0_6"][i % 2], "area_key": "none", "light_key": "none"},
                    "description": f"Legacy alias variant {i+1}",
                }
                for i in range(4)
            ],
        ),
        (
            "grp-low-conf-edge-01",
            "dev",
            [
                {
                    "case_id": f"p21-lowc-0{i+1}",
                    "scenario_group_id": "grp-low-conf-edge-01",
                    "split": "dev",
                    "category": "low_confidence",
                    "input_mode": "ai_request",
                    "data_origin": "synthetic",
                    "request_payload": _ai_req(
                        f"p21-lowc-0{i+1}",
                        _cv_event(f"evt-lowc-{i+1}", "perimeter_loitering", [5.0, 15.0, 30.0, 60.0][i], [0.25, 0.45, 0.58, 0.599][i]),
                    ),
                    "context_config": {"zone_key": "ctrl_0_6", "area_key": "sqm_10", "light_key": "none"},
                    "description": f"Low CV confidence boundary variant {i+1}",
                }
                for i in range(4)
            ],
        ),
        (
            "grp-batch-multievt-01",
            "held_out_test",
            [
                {
                    "case_id": f"p21-batch-t0{i+1}",
                    "scenario_group_id": "grp-batch-multievt-01",
                    "split": "held_out_test",
                    "category": "multievent_batch",
                    "input_mode": "cv_batch",
                    "data_origin": "synthetic",
                    "cv_events": [
                        _cv_event(f"evt-ba-{i+1}", "perimeter_loitering", [10.0, 45.0, 90.0, 120.0][i], 0.95),
                        _cv_event(f"evt-bb-{i+1}", ["zone_intrusion", "abandoned_object", "restricted_area_presenc", "perimeter_loitering"][i], 5.0, [0.95, 0.90, 0.90, 0.45][i]),
                    ],
                    "context_config": {"zone_key": "ctrl_0_6", "area_key": "sqm_10", "light_key": "none"},
                    "description": f"Multi-event batch safety-invariant variant {i+1}",
                }
                for i in range(4)
            ],
        ),
    ]
    group_defs.extend(edge_groups)

    for _, _, variants in group_defs:
        for item in variants:
            cc = item["context_config"]
            zmap = ZONE_MAPS[cc["zone_key"]]
            amap = AREA_MAPS[cc["area_key"]]
            lmap = LIGHT_MAPS[cc["light_key"]]
            if item["input_mode"] == "cv_batch":
                bundle = build_features_from_cv_events(
                    item["cv_events"],
                    incident_id=f"inc-{item['case_id']}",
                    zone_risk_map=zmap,
                    zone_area_sqm_map=amap,
                    lighting_risk_map=lmap,
                )
            else:
                bundle = build_features_from_ai_request(
                    item["request_payload"],
                    zone_risk_map=zmap,
                    zone_area_sqm_map=amap,
                    lighting_risk_map=lmap,
                )
            sr = score_feature_bundle(bundle, policy=DEFAULT_PROVISIONAL_POLICY)
            item["baseline_output"] = {
                "policy_version": sr.policy_version,
                "threat_score": sr.threat_score,
                "analysis_confidence": sr.analysis_confidence,
                "analysis_completeness_score": sr.analysis_completeness_score,
                "cv_detection_confidence": sr.cv_detection_confidence,
                "human_review_required": sr.human_review_required,
                "reason_codes": list(sr.reason_codes),
                "human_review_triggers": list(sr.human_review_triggers),
                "missing_features": list(sr.missing_features),
                "selected_event_id": sr.selected_event_id,
                "contributions": {
                    c.feature: {
                        "raw_value": c.raw_value,
                        "normalized_value": c.normalized_value,
                        "weight_max": c.weight_max,
                        "weighted_points": c.weighted_points,
                        "available": c.available,
                    }
                    for c in sr.contributions
                },
            }
            # Explicitly blank — NEVER fabricate ground-truth human labels!
            item["human_label"] = None
            item["label_source"] = "unlabeled_pending_independent_review"
            cases.append(item)

    assert len(cases) == 200, f"Expected 200 cases, got {len(cases)}"
    return cases


def write_dataset_and_template(cases: list[dict[str, Any]], out_dir: Path = OUT_DIR) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    ds_path = out_dir / "eval_dataset_200.jsonl"
    with ds_path.open("w", encoding="utf-8") as f:
        for c in cases:
            f.write(json.dumps(c, separators=(",", ":"), ensure_ascii=False) + "\n")

    # Separate empty placeholder for controlled real CV events (provenance isolation)
    real_path = out_dir / "controlled_real_cv_events.jsonl"
    if not real_path.exists():
        real_path.write_text("", encoding="utf-8")

    # Blank reviewer annotation template (ZERO pre-filled labels)
    tpl_path = out_dir / "reviewer_annotation_template.csv"
    fieldnames = [
        "case_id",
        "scenario_group_id",
        "split",
        "data_origin",
        "category",
        "description",
        "reviewer_id",
        "review_timestamp_utc",
        "priority_tier_0_to_3",
        "mandatory_human_review_label",
        "evidence_sufficient",
        "reviewer_confidence_1_to_5",
        "rationale",
    ]
    with tpl_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for c in cases:
            w.writerow(
                {
                    "case_id": c["case_id"],
                    "scenario_group_id": c["scenario_group_id"],
                    "split": c["split"],
                    "data_origin": c["data_origin"],
                    "category": c["category"],
                    "description": c["description"],
                    "reviewer_id": "",
                    "review_timestamp_utc": "",
                    "priority_tier_0_to_3": "",
                    "mandatory_human_review_label": "",
                    "evidence_sufficient": "",
                    "reviewer_confidence_1_to_5": "",
                    "rationale": "",
                }
            )

    splits = Counter(c["split"] for c in cases)
    cats = Counter(c["category"] for c in cases)
    dev_groups = {c["scenario_group_id"] for c in cases if c["split"] == "dev"}
    test_groups = {c["scenario_group_id"] for c in cases if c["split"] == "held_out_test"}
    assert not (dev_groups & test_groups), "Leakage detected between dev and held_out_test!"
    print(json.dumps({
        "dataset_path": str(ds_path),
        "template_path": str(tpl_path),
        "total_cases": len(cases),
        "splits": dict(splits),
        "dev_groups": len(dev_groups),
        "held_out_test_groups": len(test_groups),
        "group_overlap": len(dev_groups & test_groups),
        "categories": dict(cats),
        "human_labels_populated": sum(1 for c in cases if c["human_label"] is not None),
    }, indent=2))


if __name__ == "__main__":
    write_dataset_and_template(build_200_cases())
