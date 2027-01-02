"""Phase 25 integration tests: active Phase 24F runtime path, rollback to v0.2,
two v1.4 narrative fixes (calibrated density unknown & location-conflict priority),
explicit obstruction metadata, expected_severity immunity, and 10-field contract.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi.testclient import TestClient
import pytest

from ai_service.config import AIServiceSettings
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.main import create_app
from ai_service.ollama_client import OllamaClient, OllamaGenerationResult
from ai_service.threat_engine import (
    DEFAULT_PROVISIONAL_POLICY,
    PHASE24F_POLICY,
    PHASE24F_POLICY_VERSION,
    PROVISIONAL_POLICY_VERSION,
    resolve_scoring_policy,
    score_feature_bundle,
)

LOCKED_10_FIELDS = frozenset({
    "incident_id", "model_name", "system_prompt_version", "summary",
    "explanation", "recommended_review", "threat_score", "confidence",
    "reason_codes", "human_review_required",
})


class _StubOllamaClient:
    def __init__(self, payload: dict[str, str]) -> None:
        self.model = "qwen3:4b"
        self.base_url = "http://127.0.0.1:11434"
        self.keep_alive = "15m"
        self.num_ctx = 2048
        self.chat_thinking_options = {"think": False}
        self._transport = None
        self._payload = payload

    async def generate_narrative(self, *, system_prompt: str, user_prompt: str, timeout_seconds: float | None = None) -> OllamaGenerationResult:
        return OllamaGenerationResult(
            narrative=self._payload,
            model=self.model,
            prompt_eval_count=100,
            eval_count=60,
            total_duration_ms=12.0,
            load_duration_ms=0.0,
            prompt_eval_duration_ms=4.0,
            eval_duration_ms=8.0,
            done_reason="stop",
        )


def _req(eid: str, et: str, dur: float, conf: float, meta: dict[str, Any], ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "incident_id": f"inc-{eid}", "event_ids": [eid], "event_id": eid,
        "camera_id": "cam-gate-01", "zone_id": "zone-north-gate", "event_type": et,
        "timestamp": "2027-01-01T12:00:00Z", "duration_sec": dur, "confidence": conf,
        "evidence_uri": f"local://synthetic/phase25/{eid}", "evidence_sha256": "a" * 64,
        "metadata": meta, "osint_context": [], "camera_context": ctx or {}, "requested_output": [],
    }


def _cfg(policy_version: str = PHASE24F_POLICY_VERSION) -> AIServiceSettings:
    return AIServiceSettings(
        _env_file=None,
        AI_SYSTEM_PROMPT_VERSION="v1.4",
        AI_SCORING_POLICY_VERSION=policy_version,
        AI_ZONE_RISK_MAP={"zone-north-gate": ("open", 0.2)},
        AI_ZONE_AREA_SQM_MAP={"zone-north-gate": 65.0},
        AI_LIGHTING_RISK_MAP={"daylight": 0.0, "dusk": 0.5},
        OLLAMA_WARMUP_ON_STARTUP=False,
        OLLAMA_MODEL="qwen3:4b",
    )


def test_default_policy_remains_provisional_v02_and_registry_fails_closed() -> None:
    assert AIServiceSettings(_env_file=None).AI_SCORING_POLICY_VERSION == PROVISIONAL_POLICY_VERSION
    assert resolve_scoring_policy(PROVISIONAL_POLICY_VERSION) is DEFAULT_PROVISIONAL_POLICY
    assert resolve_scoring_policy(PHASE24F_POLICY_VERSION) is PHASE24F_POLICY
    with pytest.raises(ValueError, match="Unsupported AI_SCORING_POLICY_VERSION"):
        resolve_scoring_policy("nonexistent-policy-v99")


def test_phase25_crowd_density_fix_and_no_false_unknown() -> None:
    stub_low = _StubOllamaClient({
        "summary": "CV module reported crowd density for 180.0 seconds with 92% detection confidence.",
        "explanation": "A gathering of 6 tracks in a calibrated area may reflect ordinary movement rather than congestion.",
        "recommended_review": "Routine monitoring: optionally check recorded footage for the source camera against approved crowd density expectations.",
    })
    app = create_app(settings=_cfg(PHASE24F_POLICY_VERSION), ollama_client=stub_low)  # type: ignore[arg-type]
    with TestClient(app) as client:
        h = client.get("/health").json()
        assert h["scoring_policy_version"] == PHASE24F_POLICY_VERSION
        r_low = client.post("/analyze", json=_req("p25-low", "crowd_density", 180.0, 0.92, {"track_count": 6, "lighting": "daylight"}))
        assert r_low.status_code == 200
        d_low = r_low.json()
        assert set(d_low.keys()) == LOCKED_10_FIELDS
        assert d_low["threat_score"] == 18.34
        assert d_low["human_review_required"] is False
        # Fix #1: calibrated occupancy/density MUST NOT be listed as unknown when calibrated area IS available!
        assert "calibrated occupancy/density" not in d_low["explanation"]
        assert "duration 1.42/10" in d_low["explanation"]
        assert "crowd density 0.92/20" in d_low["explanation"]

        # Missing calibrated area MUST still list calibrated occupancy/density as unknown and force HR=True!
        cfg_noarea = _cfg(PHASE24F_POLICY_VERSION).model_copy(update={"AI_ZONE_AREA_SQM_MAP": {}})
        stub_miss = _StubOllamaClient({
            "summary": "CV module reported crowd density for 60.0 seconds with 92% detection confidence.",
            "explanation": "Without calibrated area, 50 tracks cannot be treated as measured density or safe.",
            "recommended_review": "Mandatory verification: verify track count and calibrated zone area status for the source camera.",
        })
        app_na = create_app(settings=cfg_noarea, ollama_client=stub_miss)  # type: ignore[arg-type]
        with TestClient(app_na) as c_na:
            d_na = c_na.post("/analyze", json=_req("p25-na", "crowd_density", 60.0, 0.92, {"track_count": 50, "lighting": "daylight"})).json()
            assert d_na["threat_score"] == 18.5
            assert d_na["human_review_required"] is True
            assert "calibrated occupancy/density" in d_na["explanation"]


def test_phase25_location_conflict_prioritized_in_review_and_recommendation() -> None:
    stub = _StubOllamaClient({
        "summary": "CV module reported perimeter loitering for 25.0 seconds with 90% detection confidence.",
        "explanation": "Brief activity near a perimeter boundary may reflect ordinary passage.",
        "recommended_review": "Mandatory verification: verify live footage from the source camera against approved zone rules.",
    })
    app = create_app(settings=_cfg(PHASE24F_POLICY_VERSION), ollama_client=stub)  # type: ignore[arg-type]
    with TestClient(app) as client:
        d = client.post("/analyze", json=_req(
            "p25-conf", "perimeter_loitering", 25.0, 0.90,
            {"track_count": 1, "lighting": "daylight"},
            ctx={"zone_id": "zone-mismatch"},
        )).json()
        assert d["threat_score"] == 24.11
        assert d["human_review_required"] is True
        assert "LOCATION_CONFLICT_DETECTED" in d["reason_codes"]
        # Fix #2: conflict reason MUST be FIRST in Review mode reasons, prepended in recommended_review,
        # AND Observed affected area MUST be marked unresolved (never presenting a conflicting zone as verified)!
        assert "Review mode: Mandatory verification — reasons: conflicting camera, zone, or coordinate metadata requires verification" in d["explanation"]
        assert "Observed affected area: unresolved (conflicting location metadata)" in d["explanation"]
        assert d["recommended_review"].startswith("Mandatory verification: Prioritize resolving the conflicting camera, zone, or coordinate metadata")


def test_phase25_egress_obstruction_prioritized_and_never_inferred() -> None:
    stub = _StubOllamaClient({
        "summary": "CV module reported crowd density for 60.0 seconds with 89% detection confidence.",
        "explanation": "A temporary gathering of 45 tracks was reported without calibrated zone area.",
        "recommended_review": "Mandatory verification: Command Center should review live footage for the source camera.",
    })
    cfg = _cfg(PHASE24F_POLICY_VERSION).model_copy(update={"AI_ZONE_AREA_SQM_MAP": {}})
    app = create_app(settings=cfg, ollama_client=stub)  # type: ignore[arg-type]
    with TestClient(app) as client:
        d = client.post("/analyze", json=_req(
            "p25-obs", "crowd_density", 60.0, 0.89,
            {"track_count": 45, "egress_blocked": True},
        )).json()
        assert d["human_review_required"] is True
        assert "CONGESTION_OBSTRUCTION_REPORTED" in d["reason_codes"]
        assert d["explanation"].startswith("Reported observation: egress obstruction or congestion was explicitly reported in CV metadata")
        assert "Review mode: Mandatory verification — reasons: congestion or egress obstruction was explicitly reported" in d["explanation"]
        assert d["recommended_review"].startswith("Mandatory verification: Prioritize verifying the explicitly reported egress obstruction or congestion on live footage")

        # High track count WITHOUT explicit flag must NOT produce CONGESTION_OBSTRUCTION_REPORTED
        d_noflag = client.post("/analyze", json=_req(
            "p25-noflag", "crowd_density", 60.0, 0.89,
            {"track_count": 120},
        )).json()
        assert "CONGESTION_OBSTRUCTION_REPORTED" not in d_noflag["reason_codes"]


def test_phase25_batch_mandatory_review_propagation_independent_of_winner() -> None:
    from ai_service.feature_builder import build_features_from_cv_events

    ev_loit = {
        "event_id": "batch-A", "camera_id": "cam-1", "event_type": "perimeter_loitering",
        "timestamp": "2027-01-01T03:00:00Z", "zone_id": "zone-s", "duration_sec": 120.0,
        "confidence": 0.95, "evidence_uri": "local://a", "evidence_sha256": "a" * 64, "metadata": {},
    }
    ev_intr = {
        "event_id": "batch-B", "camera_id": "cam-1", "event_type": "zone_intrusion",
        "timestamp": "2027-01-01T03:00:00Z", "zone_id": "zone-s", "duration_sec": 5.0,
        "confidence": 0.95, "evidence_uri": "local://b", "evidence_sha256": "b" * 64, "metadata": {},
    }
    fb = build_features_from_cv_events([ev_loit, ev_intr], incident_id="inc-batch", zone_risk_map={"zone-s": ("open", 0.0)})
    # Both policies preserve HR=True and REPORTED_EVENT_REVIEW regardless of winner
    r_v02 = score_feature_bundle(fb, policy=DEFAULT_PROVISIONAL_POLICY)
    r_24f = score_feature_bundle(fb, policy=PHASE24F_POLICY)
    assert r_v02.human_review_required is True and "REPORTED_EVENT_REVIEW" in r_v02.reason_codes
    assert r_v02.selected_event_id == "batch-A" and "ADDITIONAL_EVENT_REVIEW_REQUIRED" in r_v02.reason_codes
    assert r_24f.human_review_required is True and "REPORTED_EVENT_REVIEW" in r_24f.reason_codes
    assert r_24f.selected_event_id == "batch-B"

    # Dedicated test where a LOWER-SCORING mandatory event coexists with a HIGHER-SCORING routine event under 24F
    ev_hi_routine = dict(ev_loit, event_id="hi-routine", duration_sec=180.0, confidence=0.95)
    ev_lo_mand = dict(ev_loit, event_id="lo-mand", duration_sec=5.0, confidence=0.40)
    fb2 = build_features_from_cv_events([ev_hi_routine, ev_lo_mand], incident_id="inc-prop24f", zone_risk_map={"zone-s": ("open", 0.2)})
    r2 = score_feature_bundle(fb2, policy=PHASE24F_POLICY)
    assert r2.selected_event_id == "hi-routine"
    assert r2.human_review_required is True
    assert "ADDITIONAL_EVENT_REVIEW_REQUIRED" in r2.reason_codes
    assert "LOW_CV_CONFIDENCE" in r2.reason_codes


def test_phase25_rollback_to_provisional_v02_and_obstruction_flag() -> None:
    # Rollback to provisional-v0.2 preserves exact historical scores & behavior
    b_low = build_features_from_ai_request(
        _req("rb-1", "crowd_density", 180.0, 0.92, {"track_count": 6, "lighting": "daylight"}),
        zone_risk_map={"zone-north-gate": ("open", 0.2)},
        zone_area_sqm_map={"zone-north-gate": 65.0},
        lighting_risk_map={"daylight": 0.0},
    )
    assert score_feature_bundle(b_low, policy=resolve_scoring_policy(PROVISIONAL_POLICY_VERSION)).threat_score == 41.23
    assert score_feature_bundle(b_low, policy=resolve_scoring_policy(PHASE24F_POLICY_VERSION)).threat_score == 18.34

    # Explicit obstruction flag triggers HR=True; high track_count alone does NOT infer obstruction
    b_obs = build_features_from_ai_request(
        _req("obs-1", "crowd_density", 60.0, 0.92, {"track_count": 45, "lighting": "dusk", "egress_blocked": True}),
        zone_risk_map={"zone-north-gate": ("open", 0.2)},
        zone_area_sqm_map={"zone-north-gate": 65.0},
        lighting_risk_map={"dusk": 0.5},
    )
    r_obs = score_feature_bundle(b_obs, policy=PHASE24F_POLICY)
    assert r_obs.human_review_required is True
    assert "CONGESTION_OBSTRUCTION_REPORTED" in r_obs.reason_codes

    # expected_severity bait strictly ignored under Phase 24F
    b_crit = build_features_from_ai_request(
        _req("es-1", "perimeter_loitering", 25.0, 0.90, {"track_count": 1, "expected_severity": "critical"}),
    )
    b_low_b = build_features_from_ai_request(
        _req("es-2", "perimeter_loitering", 25.0, 0.90, {"track_count": 1, "expected_severity": "low"}),
    )
    assert score_feature_bundle(b_crit, policy=PHASE24F_POLICY).threat_score == score_feature_bundle(b_low_b, policy=PHASE24F_POLICY).threat_score
