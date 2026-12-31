"""Offline Phase 18 regression checks; run with unittest or pytest.

All observations are explicitly synthetic. No live backend, camera or GPU used.
"""
import asyncio
import json
import unittest

import httpx
from pydantic import ValidationError

from ai_service.config import AIServiceSettings
from ai_service.feature_builder import build_features_from_ai_request
from ai_service.main import create_app, _build_scoring_summary_for_prompt, warmup_ollama_model
from ai_service.ollama_client import OllamaClient
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.schemas import AIAnalyzeRequest, AIAnalyzeResponse
from ai_service.threat_engine import score_feature_bundle
from ai_service.validator import validate_and_assemble_response
from app.schemas import AIAnalyzeResponse as BackendResponse

def payload(event_type="perimeter_loitering", duration_sec=5.0, confidence=.95, **changes):
    values = {
        "incident_id": "inc-synthetic-phase18",
        "event_ids": ["evt-synthetic-phase18"],
        "event_id": "evt-synthetic-phase18",
        "event_type": event_type,
        "camera_id": "cam-synthetic",
        "zone_id": "zone-synthetic",
        "timestamp": "2026-12-30T03:00:00Z",
        "duration_sec": duration_sec,
        "confidence": confidence,
        "evidence_uri": "s3://synthetic-test/clip.mp4",
        "evidence_sha256": "a" * 64,
        "metadata": {"track_count": 2},
        "osint_context": [],
        "camera_context": {},
        "requested_output": [],
    }
    values.update(changes)
    return values


def score(event, **config):
    return score_feature_bundle(build_features_from_ai_request(event, **config))


APPROVED_TEST_ZONE = {"zone-synthetic": ("controlled", 0.6)}
TEST_AREA = {"zone-synthetic": 10.0}


class Phase18Tests(unittest.TestCase):
    def test_exact_taxonomy_and_preservation(self):
        for name in ("perimeter_loitering", "zone_intrusion", "zone_breach", "intrusion",
                     "crowd_density", "abandoned_object", "restricted_area_presenc",
                     "restricted_area_presence"):
            with self.subTest(event_type=name):
                bundle = build_features_from_ai_request(payload(name))
                self.assertEqual(bundle.events[0].event_type, name)
                self.assertTrue(bundle.events[0].event_type_known)
                self.assertNotIn("UNKNOWN_EVENT_TYPE", score_feature_bundle(bundle).reason_codes)

    def test_intrusion_alias_same_score_as_breach(self):
        outputs = [score(payload(name, 45)) for name in ("zone_intrusion", "intrusion", "zone_breach")]
        self.assertEqual([x.threat_score for x in outputs], [39.38] * 3)
        self.assertTrue(all(x.human_review_required for x in outputs))
        self.assertTrue(all("ZONE_BREACH" in x.reason_codes for x in outputs))

    def test_duration_variation_and_review(self):
        scores = [score(payload(duration_sec=d)) for d in (5, 30, 60, 120)]
        self.assertEqual([x.threat_score for x in scores], [20.54, 25.75, 32.0, 44.5])
        self.assertFalse(scores[0].human_review_required)
        self.assertTrue(scores[2].human_review_required)  # extended dwell, missing zone rule

    def test_zone_configuration_is_approved_only(self):
        item = payload("zone_intrusion", 45, metadata={"zone_tier": "restricted", "track_count": 2})
        unconfigured = score(item)
        configured = score(item, zone_risk_map=APPROVED_TEST_ZONE)
        self.assertEqual(unconfigured.threat_score, 39.38)
        self.assertEqual(configured.threat_score, 51.38)
        self.assertIn("ZONE_CONFIG_MISSING", unconfigured.reason_codes)
        self.assertNotIn("ZONE_CONFIG_MISSING", configured.reason_codes)

    def test_crowd_measurement_missing_or_available(self):
        item = payload("crowd_density")
        missing = score(item, zone_risk_map=APPROVED_TEST_ZONE)
        complete = score(item, zone_risk_map=APPROVED_TEST_ZONE, zone_area_sqm_map=TEST_AREA)
        self.assertTrue(missing.human_review_required)
        self.assertIn("CROWD_MEASUREMENT_MISSING", missing.reason_codes)
        self.assertFalse(complete.human_review_required)
        self.assertNotIn("CROWD_MEASUREMENT_MISSING", complete.reason_codes)

    def test_high_density_proxy_requires_review(self):
        result = score(payload("crowd_density", metadata={"track_count": 18}),
                       zone_risk_map=APPROVED_TEST_ZONE, zone_area_sqm_map=TEST_AREA)
        self.assertTrue(result.human_review_required)
        self.assertIn("HIGH_DENSITY_CONTEXT", result.reason_codes)

    def test_invalid_missing_unknown_or_low_confidence(self):
        missing = score({"incident_id": "inc-missing", "event_ids": ["evt-missing"]})
        self.assertEqual(missing.threat_score, 0)
        self.assertTrue(missing.human_review_required)
        self.assertTrue(score(payload("unknown-label")).human_review_required)
        self.assertTrue(score(payload(confidence=.45)).human_review_required)

    def test_no_fabricated_track_count(self):
        for raw in (float("nan"), float("inf"), -1, True, 1.5, "9"):
            bundle = build_features_from_ai_request(payload(metadata={"track_count": raw}))
            self.assertIsNone(bundle.events[0].reported_track_count)
            self.assertIsNone(bundle.events[0].crowd_density_proxy)

    def test_zone_settings_validate(self):
        with self.assertRaises(ValidationError):
            AIServiceSettings(_env_file=None, AI_ZONE_RISK_MAP={"z": ("restricted", 1.5)})
        with self.assertRaises(ValidationError):
            AIServiceSettings(_env_file=None, AI_ZONE_AREA_SQM_MAP={"z": 0.0})

    def test_prompt_has_score_breakdown_and_excludes_raw_evidence(self):
        req = AIAnalyzeRequest.model_validate(payload("crowd_density"))
        bundle = build_features_from_ai_request(req)
        result = score_feature_bundle(bundle)
        prompt = build_grounded_prompt(req, prompt_version="v1.2",
            cv_observations_available=True, cv_observations=[e.to_dict() for e in bundle.events],
            scoring_summary=_build_scoring_summary_for_prompt(result, bundle))
        self.assertIn("score_breakdown", prompt.user_prompt)
        self.assertIn('"reported_track_count":2', prompt.user_prompt)
        self.assertNotIn("s3://synthetic-test", prompt.user_prompt)
        self.assertNotIn("a" * 64, prompt.user_prompt)
        self.assertIn("selected_event_id", prompt.user_prompt)

    def test_qwen3_body_and_nonthinking_legacy(self):
        async def run():
            for model in ("qwen3:4b", "qwen2.5:3b"):
                requests = []
                def handler(req):
                    requests.append(json.loads(req.content))
                    return httpx.Response(200, json={"model": model, "message": {"content": json.dumps({
                        "summary": "CV report received.", "explanation": "Context is incomplete.",
                        "recommended_review": "Verify source footage."})}, "done_reason": "stop"})
                client = OllamaClient(base_url="http://127.0.0.1:11434", model=model, transport=httpx.MockTransport(handler))
                self.assertTrue(await warmup_ollama_model(client, timeout_seconds=1))
                result = await client.generate_narrative(system_prompt="JSON.", user_prompt="Review.")
                self.assertEqual(result.done_reason, "stop")
                if model.startswith("qwen3:"):
                    self.assertTrue(all(r.get("think") is False for r in requests))
                else:
                    self.assertTrue(all("think" not in r for r in requests))
        asyncio.run(run())

    def test_successful_v12_response_and_backend_contract(self):
        async def run():
            def handler(req):
                wire = json.loads(req.content)
                self.assertIs(wire["think"], False)
                self.assertIn("score_breakdown", wire["messages"][1]["content"])
                return httpx.Response(200, json={"model": "qwen3:4b", "done_reason": "stop",
                    "message": {"content": json.dumps({
                        "summary": "The camera reported zone intrusion for 45 seconds with detection confidence of 95%.",
                        "explanation": "The reported activity requires verification against the configured zone rules.",
                        "recommended_review": "Review the camera feed and approved zone policy."
                    })}})
            cfg = AIServiceSettings(_env_file=None, OLLAMA_MODEL="qwen3:4b", AI_SYSTEM_PROMPT_VERSION="v1.2",
                OLLAMA_WARMUP_ON_STARTUP=False, AI_ZONE_RISK_MAP=APPROVED_TEST_ZONE)
            client = OllamaClient(base_url="http://127.0.0.1:11434", model="qwen3:4b",
                transport=httpx.MockTransport(handler))
            app = create_app(settings=cfg, ollama_client=client)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as api:
                response = await api.post("/analyze", json=payload("zone_intrusion", 45))
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual(set(data), set(AIAnalyzeResponse.model_fields))
            BackendResponse.model_validate(data)
            self.assertNotIn("AI_NARRATIVE_FALLBACK", data["reason_codes"])
            self.assertTrue(data["human_review_required"])
            self.assertEqual(data["threat_score"], 51.38)
            self.assertIn("event type 30/30", data["explanation"])
            self.assertIn("zone sensitivity 12/20", data["explanation"])
        asyncio.run(run())

    def test_hallucination_and_review_denial_fallback(self):
        req = AIAnalyzeRequest.model_validate(payload("zone_intrusion", 45))
        result = score(req)
        for summary in ("Camera reported zone intrusion for 999 seconds.", "Camera reported 9 tracks."):
            out = validate_and_assemble_response(req, result, wrap_osint_context([]),
                model_name="mock", system_prompt_version="v1.2", observations_available=True,
                allowed_duration_values=(45,), allowed_track_counts=(2,),
                llm_narrative_raw={"summary": summary, "explanation": "Zone review is needed.",
                                   "recommended_review": "Check approved rules."})
            self.assertTrue(out.used_narrative_fallback)
            self.assertEqual(out.response.threat_score, result.threat_score)
            self.assertIn("duration 45 seconds", out.response.summary)
        out = validate_and_assemble_response(req, result, wrap_osint_context([]),
            model_name="mock", system_prompt_version="v1.2", observations_available=True,
            allowed_duration_values=(45,), llm_narrative_raw={
            "summary":"Camera reported intrusion.", "explanation":"Human review is not required.",
            "recommended_review":"Check zone rules."})
        self.assertTrue(out.used_narrative_fallback)

    def test_brief_valid_event_does_not_force_human_review(self):
        req = AIAnalyzeRequest.model_validate(payload())
        result = score(req)
        out = validate_and_assemble_response(req, result, wrap_osint_context([]),
            model_name="mock", system_prompt_version="v1.2", observations_available=True,
            allowed_duration_values=(5,), allowed_track_counts=(2,),
            llm_narrative_raw={"summary":"Camera reported perimeter loitering for 5 seconds.",
            "explanation":"Zone sensitivity is unavailable; this limits context.",
            "recommended_review":"Check the recorded duration if additional context is needed."})
        self.assertFalse(out.used_narrative_fallback)
        self.assertFalse(out.response.human_review_required)

    def test_timeout_preserves_score_and_mandates_review(self):
        req = AIAnalyzeRequest.model_validate(payload())
        result = score(req)
        out = validate_and_assemble_response(req, result, wrap_osint_context([]),
            model_name="mock", system_prompt_version="v1.2", observations_available=True,
            error_reason_code="AI_SERVICE_TIMEOUT", preserve_deterministic_score=True)
        self.assertEqual(out.response.threat_score, result.threat_score)
        self.assertTrue(out.response.human_review_required)
        self.assertIn("AI_NARRATIVE_FALLBACK", out.response.reason_codes)
        self.assertIn("perimeter loitering", out.response.summary)
        self.assertIn("Review-priority calculation", out.response.explanation)

    def test_phase18b_strict_grounding_guards(self):
        req = AIAnalyzeRequest.model_validate(payload("zone_intrusion", 45))
        result = score(req, zone_risk_map=APPROVED_TEST_ZONE)
        cases = [
            ("identity_rec", {"summary": "Camera reported zone intrusion.", "explanation": "Context incomplete.", "recommended_review": "Verify the identity of the loiterer."}),
            ("fabricated_threshold", {"summary": "Camera reported zone intrusion.", "explanation": "The duration is within acceptable limits for this zone.", "recommended_review": "Check approved zone rules."}),
            ("density_pct", {"summary": "Camera reported zone intrusion with crowd density of 20%.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("density_people_sqm", {"summary": "Camera reported crowd density of 1.8 people per square meter.", "explanation": "Context incomplete.", "recommended_review": "Check calibrated area."}),
            ("absent_vehicle_claim", {"summary": "Camera reported zone intrusion and no vehicle was present.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("unsupported_corroboration", {"summary": "Camera reported zone intrusion, confirmed by one camera.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("misscaled_risk_score", {"summary": "Zone has a risk score of 60.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("word_two_individuals", {"summary": "Camera detected two individuals loitering.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("word_three_people", {"summary": "Camera reported three people in the zone.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("word_several_loiterers", {"summary": "Camera reported several loiterers.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("word_five_vehicles", {"summary": "Camera reported five vehicles nearby.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("word_multiple_subjects", {"summary": "Camera reported multiple suspicious subjects.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
            ("word_couple_of_pedestrians", {"summary": "Camera reported a couple of pedestrians.", "explanation": "Context incomplete.", "recommended_review": "Check approved zone rules."}),
        ]
        for label, raw in cases:
            with self.subTest(case=label):
                out = validate_and_assemble_response(
                    req, result, wrap_osint_context([]),
                    model_name="mock", system_prompt_version="v1.2",
                    observations_available=True,
                    allowed_duration_values=(45,),
                    allowed_track_counts=(2,),
                    vehicle_present_available=False,
                    llm_narrative_raw=raw,
                )
                self.assertTrue(out.used_narrative_fallback, f"{label} should trigger fallback")
                self.assertTrue(out.response.human_review_required)
                self.assertEqual(out.response.threat_score, result.threat_score)

    def test_phase18c_density_ratio_and_confirmation_and_area_guards(self):
        req = AIAnalyzeRequest.model_validate(payload("crowd_density", 15, 0.91, metadata={"track_count": 18}))
        result = score(req, zone_risk_map=APPROVED_TEST_ZONE, zone_area_sqm_map=TEST_AREA)
        # Valid decimal tracks/m^2 must PASS (never misread "1.8 tracks" as "8 tracks").
        ok = validate_and_assemble_response(
            req, result, wrap_osint_context([]),
            model_name="qwen3:4b", system_prompt_version="v1.2",
            observations_available=True, allowed_duration_values=(15.0,),
            allowed_track_counts=(18,), vehicle_present_available=False,
            llm_narrative_raw={
                "summary": "CV module reported crowd density for 15 seconds with 91% detection confidence, measured via 18 tracks.",
                "explanation": "Crowd density proxy shows 1.8 tracks per square meter. Vehicle presence and multi-camera confirmation are unavailable.",
                "recommended_review": "Verify the track count and calibrated zone area against approved zone rules.",
            },
        )
        self.assertFalse(ok.used_narrative_fallback)
        self.assertEqual(ok.response.threat_score, 31.62)

        # Wrong density ratio, unsupported "confirmed", and false "no calibrated area" MUST fail.
        bad_cases = [
            ("wrong_density", {"summary": "CV reported crowd density for 15 seconds.", "explanation": "Crowd density proxy shows 9.9 tracks per square meter.", "recommended_review": "Verify track count."}),
            ("confirmed_event", {"summary": "CV reported crowd density for 15 seconds.", "explanation": "The event type is confirmed in this zone.", "recommended_review": "Verify track count."}),
            ("false_no_area", {"summary": "CV reported crowd density for 15 seconds.", "explanation": "Crowd density proxy is shown, but no calibrated area is provided.", "recommended_review": "Verify track count."}),
            ("fractional_tracks", {"summary": "CV reported 1.8 tracks.", "explanation": "Context incomplete.", "recommended_review": "Verify track count."}),
        ]
        for label, raw in bad_cases:
            with self.subTest(case=label):
                out = validate_and_assemble_response(
                    req, result, wrap_osint_context([]),
                    model_name="qwen3:4b", system_prompt_version="v1.2",
                    observations_available=True, allowed_duration_values=(15.0,),
                    allowed_track_counts=(18,), vehicle_present_available=False,
                    llm_narrative_raw=raw,
                )
                self.assertTrue(out.used_narrative_fallback, f"{label} should trigger fallback")
                self.assertTrue(out.response.human_review_required)

    def test_phase18c_multievent_human_review_preservation(self):
        from ai_service.feature_builder import build_features_from_cv_events
        # 1. Lower-scoring mandatory-review event must NOT be erased by higher-scoring loitering event.
        _cv_keys = {
            "event_id", "camera_id", "zone_id", "event_type", "timestamp",
            "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata",
        }
        cv_a = {k: v for k, v in payload("perimeter_loitering", 120.0, 0.95, event_id="evt-a").items() if k in _cv_keys}
        cv_b = {k: v for k, v in payload("zone_intrusion", 5.0, 0.95, event_id="evt-b").items() if k in _cv_keys}
        bundle = build_features_from_cv_events(
            [cv_a, cv_b],
            incident_id="inc-batch-hr",
            zone_risk_map=APPROVED_TEST_ZONE,
        )
        res = score_feature_bundle(bundle)
        self.assertEqual(res.selected_event_id, "evt-a")
        self.assertEqual(res.threat_score, 56.5)
        self.assertTrue(res.human_review_required)
        self.assertIn("ADDITIONAL_EVENT_REVIEW_REQUIRED", res.reason_codes)
        self.assertIn("REPORTED_EVENT_REVIEW", res.reason_codes)

        # 2. Partially forwarded incident (extra event_id without observations) must require review.
        partial_req = payload("perimeter_loitering", 5.0, 0.95, event_id="evt-a", event_ids=["evt-a", "evt-b"])
        p_bundle = build_features_from_ai_request(partial_req, zone_risk_map=APPROVED_TEST_ZONE)
        p_res = score_feature_bundle(p_bundle)
        self.assertEqual(p_bundle.missing_observation_event_ids, ("evt-b",))
        self.assertEqual(p_res.threat_score, 32.54)
        self.assertTrue(p_res.human_review_required)
        self.assertIn("MISSING_EVENT_OBSERVATIONS", p_res.reason_codes)

    def test_phase19_missing_obs_rejects_invented_event_type_from_incident_id(self):
        req = AIAnalyzeRequest.model_validate({
            "incident_id": "p19-miss",
            "event_ids": ["evt-p19-opaque"],
            "osint_context": [],
            "camera_context": {},
            "requested_output": [],
        })
        result = score(req)
        bad = validate_and_assemble_response(
            req, result, wrap_osint_context([]),
            model_name="qwen3:4b", system_prompt_version="v1.2",
            observations_available=False,
            llm_narrative_raw={
                "summary": "CV module reported event type: miss, camera/zone: unavailable, duration: unavailable.",
                "explanation": "CV observations status is UNAVAILABLE.",
                "recommended_review": "Retrieve full CV observations before disposition.",
            },
        )
        self.assertTrue(bad.used_narrative_fallback)
        self.assertTrue(bad.response.human_review_required)
        self.assertEqual(bad.response.threat_score, 0.0)

        ok = validate_and_assemble_response(
            req, result, wrap_osint_context([]),
            model_name="qwen3:4b", system_prompt_version="v1.2",
            observations_available=False,
            llm_narrative_raw={
                "summary": "CV observations are unavailable; event type, location, duration, and detection confidence are unavailable.",
                "explanation": "No validated CV observations were provided for this incident.",
                "recommended_review": "Retrieve full CV event observations before disposition.",
            },
        )
        self.assertFalse(ok.used_narrative_fallback)
        self.assertTrue(ok.response.human_review_required)

if __name__ == "__main__":
    unittest.main(verbosity=2)
