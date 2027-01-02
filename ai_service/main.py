"""FastAPI microservice for DRISHTI AI/ML & OSINT Intelligence (Phase 10).

Exposes the locked ``POST /analyze`` contract expected by Aryan's central
backend (``app/main.py`` -> ``POST {AI_SERVICE_URL}/analyze``), plus a minimal
read-only ``GET /health`` liveness probe.

Pipeline per request:
1. Canonical request validation (``AIAnalyzeRequest``, recursive privacy guard).
2. OSINT provenance wrapping & untrusted-data fencing (``wrap_osint_context``).
3. Feature construction (``build_features_from_ai_request`` by default — NEVER
   fabricates CV observations or reads unapproved ``camera_context`` extensions).
4. Deterministic weighted scoring (``score_feature_bundle``, provisional policy).
5. Grounded versioned prompt assembly (``build_grounded_prompt``).
6. Local Ollama narrative generation (``OllamaClient`` behind semaphore guard).
7. Strict output validation, OSINT-conflict/hallucination/injection screening,
   and deterministic narrative fallback preserving deterministic scoring and
   forcing ``human_review_required=True`` on any failure (``validator.py``).

AUTHENTICATION COMPATIBILITY NOTE:
Aryan's central backend authenticates end-users on ``POST /api/v1/ai/analyze``
via JWT and calls ``POST {AI_SERVICE_URL}/analyze`` with plain JSON and NO
``Authorization`` header. Accordingly, this microservice does NOT invent a new
auth header contract; keep it bound to loopback (``127.0.0.1:8001``) or a
private network segment.
"""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import partial
import logging
from pathlib import Path
import time
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
import httpx

from ai_service.config import AIServiceSettings, get_settings
from ai_service.feature_builder import (
    IncidentFeatureBundle,
    build_features_from_ai_request,
)
from ai_service.ollama_client import (
    OllamaClient,
    OllamaClientError,
    OllamaConfigurationError,
    OllamaConnectionError,
    OllamaResponseError,
    OllamaTimeoutError,
)
from ai_service.location_resolver import resolve_verified_location
from ai_service.osint_wrapper import wrap_osint_context
from ai_service.pdf_reporter import generate_incident_pdf_bytes
from ai_service.prompt_builder import build_grounded_prompt
from ai_service.report_store import PDFReportStore
from ai_service.schemas import (
    AIAnalyzeRequest,
    AIAnalyzeResponse,
)
from ai_service.threat_engine import (
    DEFAULT_PROVISIONAL_POLICY,
    ScoringPolicy,
    ThreatScoreResult,
    resolve_scoring_policy,
    score_feature_bundle,
    score_invalid_analysis,
)
from ai_service.validator import validate_and_assemble_response

logger = logging.getLogger("drishti.ai_service")

FeatureBuilderFn = Callable[[AIAnalyzeRequest], IncidentFeatureBundle]


def _build_scoring_summary_for_prompt(
    score_result: Any,
    bundle: IncidentFeatureBundle,
) -> dict[str, Any] | None:
    """Summarize deterministic scoring for the prompt when observations are available."""
    if not bundle.observations_available:
        return None
    return {
        "policy_version": score_result.policy_version,
        "threat_score": score_result.threat_score,
        "analysis_confidence": score_result.analysis_confidence,
        "analysis_completeness_score": score_result.analysis_completeness_score,
        "cv_detection_confidence": score_result.cv_detection_confidence,
        "reason_codes": list(score_result.reason_codes),
        "human_review_triggers": list(score_result.human_review_triggers),
        "human_review_required": score_result.human_review_required,
        "is_calibrated_probability": False,
        "missing_features": list(score_result.missing_features),
        "selected_event_id": score_result.selected_event_id,
        "missing_referenced_event_count": len(bundle.missing_observation_event_ids),
        "score_breakdown": [
            {"feature": c.feature, "points": c.weighted_points,
             "max_points": c.weight_max, "available": c.available}
            for c in score_result.contributions
        ],
    }


def _build_retry_feedback(reason: str | None) -> str:
    """Build a concise, non-weakening correction hint for a single LLM retry."""
    code = (reason or "").strip()
    hints = {
        "UNSUPPORTED_CONFIRMATION": "Remove the word 'confirmed'; write 'reported' or 'available/provided' instead.",
        "HALLUCINATED_OBSERVATION": "Quote ONLY exact numbers from VERIFIED_CV_OBSERVATIONS. Use 'tracks' (never 'people/persons/individuals') and '<value> tracks per square meter' for density.",
        "CALIBRATED_AREA_CONTRADICTION": "Do not claim calibrated area is missing when calibrated_area_status is AVAILABLE.",
        "FABRICATED_THRESHOLD": "Remove phrases like 'acceptable limits/range' or 'not a security risk'.",
        "IDENTITY_RECOMMENDATION": "Remove any recommendation to verify or determine identity.",
        "UNSUPPORTED_ABSENCE_CLAIM": "Do not claim no vehicle was present; say vehicle_present is unavailable.",
        "UNSUPPORTED_CORROBORATION": "Do not claim camera corroboration; say multi_camera_confirmation is unavailable.",
        "SCORE_OR_CONFIDENCE_OVERRIDE": "Do not quote numeric threat scores, risk scores, or probability percentages.",
        "CONFIDENCE_WORDING_MISMATCH": "CV detection confidence is >= 60%; do NOT call it low confidence — state only that it is not threat probability.",
        "UNSAFE_AUTONOMOUS_ACTION": "Never claim automatic dispatch, quarantine, alarm activation, or evacuation; recommend human-authorized coordination only if visually verified.",
        "UNSUPPORTED_EMERGENCY_CLAIM": "Never fabricate weapons, injuries, explosives, or criminal intent; express potential consequences strictly conditionally ('may'/'could').",
        "REVIEW_FLAG_CONTRADICTION": "Match human_review_required exactly (optional when false, mandatory when true).",
    }
    hint = next((msg for tag, msg in hints.items() if tag in code), "Fix schema/grounding strictly using only VERIFIED_CV_OBSERVATIONS.")
    return f"\nCORRECTION_REQUIRED (attempt 2/2): Previous output failed validation ({code[:80]}). {hint} Keep explanation concise (do not repeat full missing-field lists) and return JSON only."


def _extract_observation_dicts_for_prompt(
    bundle: IncidentFeatureBundle,
) -> list[dict[str, Any]] | None:
    """Serialize validated operational feature dicts for prompt grounding."""
    if not bundle.observations_available or not bundle.events:
        return None
    return [ev.to_dict() for ev in bundle.events]


def _extract_allowed_durations(bundle: IncidentFeatureBundle) -> tuple[float, ...]:
    if not bundle.observations_available or not bundle.events:
        return ()
    return tuple(ev.duration_sec for ev in bundle.events)


async def warmup_ollama_model(
    client: OllamaClient,
    *,
    timeout_seconds: float,
) -> bool:
    """Trigger a lightweight local Ollama load/warmup so first request avoids cold start.

    Never raises — returns False if Ollama is unreachable or model is not loaded.
    """
    body: dict[str, Any] = {
        "model": client.model,
        "stream": False,
        **client.chat_thinking_options,
        "keep_alive": client.keep_alive,
        # Match client.num_ctx so Ollama pre-allocates the exact KV cache used by /analyze.
        "options": {"temperature": 0.0, "num_ctx": client.num_ctx, "num_predict": 1},
        "messages": [{"role": "user", "content": "ping"}],
    }
    try:
        async with httpx.AsyncClient(
            base_url=client.base_url,
            timeout=timeout_seconds,
            transport=client._transport,  # noqa: SLF001
        ) as http_client:
            resp = await http_client.post("/api/chat", json=body)
            if resp.status_code == 200:
                logger.info("Ollama warmup succeeded for model=%s", client.model)
                return True
            logger.warning(
                "Ollama warmup returned HTTP %s for model=%s",
                resp.status_code,
                client.model,
            )
            return False
    except httpx.HTTPError as exc:
        logger.warning(
            "Ollama warmup skipped/failed for model=%s (%s); service will use fallback until ready.",
            client.model,
            type(exc).__name__,
        )
        return False


def _create_default_ollama_client(settings: AIServiceSettings) -> OllamaClient | None:
    """Instantiate OllamaClient from settings, returning None if OLLAMA_MODEL is unset."""
    if not settings.OLLAMA_MODEL or not settings.OLLAMA_MODEL.strip():
        logger.warning(
            "OLLAMA_MODEL is empty; /analyze will run with deterministic narrative fallback."
        )
        return None
    try:
        return OllamaClient.from_settings(
            settings,
            num_ctx=settings.OLLAMA_NUM_CTX,
            num_predict=settings.OLLAMA_NUM_PREDICT,
            temperature=settings.OLLAMA_TEMPERATURE,
            keep_alive=settings.OLLAMA_KEEP_ALIVE,
        )
    except OllamaConfigurationError as exc:
        logger.error("Invalid Ollama configuration (%s); running fallback-only mode.", exc)
        return None


def _extract_selected_event_meta(
    payload: AIAnalyzeRequest,
    bundle: IncidentFeatureBundle | None,
    score_result: ThreatScoreResult,
) -> dict[str, Any]:
    """Extract only genuinely supplied event metadata for PDF reporting (never fabricated)."""
    sel_id = score_result.selected_event_id
    ev_ts: str | None = None
    last_ts: str | None = None
    dur: float | None = None
    if bundle is not None and bundle.events:
        sel_feat = next((e for e in bundle.events if e.event_id == sel_id), None)
        if sel_feat is not None:
            dur = sel_feat.duration_sec
            ev_ts = sel_feat.timestamp_iso or None
        all_ts = sorted({e.timestamp_iso for e in bundle.events if e.timestamp_iso})
        if len(all_ts) >= 2:
            ev_ts = all_ts[0]
            last_ts = all_ts[-1]
    if ev_ts is None and payload.timestamp is not None:
        ev_ts = payload.timestamp.isoformat()
    if dur is None and payload.duration_sec is not None:
        dur = payload.duration_sec
    return {
        "event_timestamp_iso": ev_ts,
        "last_observed_timestamp_iso": last_ts,
        "duration_sec": dur,
        "event_ids": list(payload.event_ids or ()),
        "evidence_uri": payload.evidence_uri,
        "evidence_sha256": payload.evidence_sha256,
    }


def _render_and_store_pdf(
    store: PDFReportStore,
    response: AIAnalyzeResponse,
    score_result: ThreatScoreResult,
    verified_location: dict[str, Any] | None,
    pdf_meta: dict[str, Any],
) -> float:
    """Synchronous worker executed in a background thread outside /analyze deadline."""
    t_pdf = time.monotonic()
    pdf_bytes = generate_incident_pdf_bytes(
        response,
        score_result,
        verified_location=verified_location,
        event_timestamp_iso=pdf_meta.get("event_timestamp_iso"),
        last_observed_timestamp_iso=pdf_meta.get("last_observed_timestamp_iso"),
        duration_sec=pdf_meta.get("duration_sec"),
        event_ids=pdf_meta.get("event_ids"),
        evidence_uri=pdf_meta.get("evidence_uri"),
        evidence_sha256=pdf_meta.get("evidence_sha256"),
    )
    audit_record = {
        "event_ids": pdf_meta.get("event_ids"),
        "evidence_uri": pdf_meta.get("evidence_uri"),
        "evidence_sha256": pdf_meta.get("evidence_sha256"),
        "event_timestamp_iso": pdf_meta.get("event_timestamp_iso"),
        "last_observed_timestamp_iso": pdf_meta.get("last_observed_timestamp_iso"),
        "threat_score": score_result.threat_score,
        "analysis_confidence": score_result.analysis_confidence,
        "analysis_completeness_score": score_result.analysis_completeness_score,
        "cv_detection_confidence": score_result.cv_detection_confidence,
        "human_review_required": response.human_review_required,
        "human_review_triggers": list(score_result.human_review_triggers),
        "reason_codes": list(response.reason_codes),
        "missing_features": list(score_result.missing_features),
        "contributions": [
            {
                "feature": c.feature,
                "raw_value": c.raw_value,
                "normalized_value": c.normalized_value,
                "weight_max": c.weight_max,
                "weighted_points": c.weighted_points,
                "available": c.available,
            }
            for c in score_result.contributions
        ],
    }
    store.save_report(
        incident_id=response.incident_id,
        pdf_bytes=pdf_bytes,
        model_name=response.model_name,
        prompt_version=response.system_prompt_version,
        policy_version=score_result.policy_version,
        response_json=response.model_dump(),
        audit_record=audit_record,
    )
    return (time.monotonic() - t_pdf) * 1000.0


def create_app(
    *,
    settings: AIServiceSettings | None = None,
    ollama_client: OllamaClient | None = None,
    feature_builder_fn: FeatureBuilderFn | None = None,
    scoring_policy: ScoringPolicy | None = None,
    report_store: PDFReportStore | None = None,
) -> FastAPI:
    """Factory creating the DRISHTI AI FastAPI application.

    NOTE: Production ``app = create_app()`` strictly uses
    ``build_features_from_ai_request``, which never reads or fabricates
    unapproved ``camera_context`` extensions. ``feature_builder_fn`` is an
    internal testing hook only.
    """
    cfg = settings if settings is not None else get_settings()
    active_policy = (
        scoring_policy
        if scoring_policy is not None
        else resolve_scoring_policy(cfg.AI_SCORING_POLICY_VERSION)
    )
    builder: FeatureBuilderFn = (
        feature_builder_fn
        if feature_builder_fn is not None
        else partial(
            build_features_from_ai_request,
            zone_risk_map=cfg.AI_ZONE_RISK_MAP,
            zone_area_sqm_map=cfg.AI_ZONE_AREA_SQM_MAP,
            lighting_risk_map=cfg.AI_LIGHTING_RISK_MAP,
        )
    )
    resolved_client = (
        ollama_client
        if ollama_client is not None
        else _create_default_ollama_client(cfg)
    )
    resolved_report_store: PDFReportStore | None = report_store
    if resolved_report_store is None and cfg.AI_PDF_ENABLED:
        try:
            resolved_report_store = PDFReportStore(Path(cfg.AI_PDF_REPORTS_DIR))
        except Exception as exc:  # pragma: no cover - defensive startup guard
            logger.error("PDFReportStore initialization failed (%s); PDF generation disabled.", type(exc).__name__)
            resolved_report_store = None
    inference_semaphore = asyncio.Semaphore(cfg.AI_MAX_CONCURRENT_INFERENCE)
    queue_state = {"waiting": 0}
    _post_inference_reserve_sec = 0.28

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):
        fastapi_app.state.ollama_warmed = False
        if resolved_client is not None and cfg.OLLAMA_WARMUP_ON_STARTUP:
            fastapi_app.state.ollama_warmed = await warmup_ollama_model(
                resolved_client,
                timeout_seconds=cfg.OLLAMA_WARMUP_TIMEOUT_SECONDS,
            )
        yield

    fastapi_app = FastAPI(
        title="DRISHTI AI/ML & OSINT Intelligence Service",
        version="0.1.0",
        lifespan=lifespan,
    )
    fastapi_app.state.settings = cfg
    fastapi_app.state.ollama_client = resolved_client
    fastapi_app.state.ollama_warmed = False
    fastapi_app.state.scoring_policy = active_policy
    fastapi_app.state.report_store = resolved_report_store
    fastapi_app.state.pdf_tasks: set[asyncio.Task[None]] = set()
    fastapi_app.state.pdf_metrics: dict[str, Any] = {
        "scheduled": 0,
        "completed": 0,
        "failed": 0,
        "last_duration_ms": None,
    }

    def _schedule_pdf(
        response: AIAnalyzeResponse,
        score_result: ThreatScoreResult,
        verified_location: dict[str, Any] | None,
        payload: AIAnalyzeRequest,
        bundle: IncidentFeatureBundle | None,
    ) -> None:
        if resolved_report_store is None:
            return
        pdf_meta = _extract_selected_event_meta(payload, bundle, score_result)
        fastapi_app.state.pdf_metrics["scheduled"] += 1

        async def _job() -> None:
            try:
                pdf_ms = await asyncio.to_thread(
                    _render_and_store_pdf,
                    resolved_report_store,
                    response,
                    score_result,
                    verified_location,
                    pdf_meta,
                )
                fastapi_app.state.pdf_metrics["completed"] += 1
                fastapi_app.state.pdf_metrics["last_duration_ms"] = round(pdf_ms, 2)
                logger.info(
                    "PDF report generated incident_id=%s pdf_ms=%.1f",
                    response.incident_id,
                    pdf_ms,
                )
            except Exception as exc:
                fastapi_app.state.pdf_metrics["failed"] += 1
                logger.warning(
                    "PDF report generation failed incident_id=%s error=%s",
                    response.incident_id,
                    type(exc).__name__,
                )

        task = asyncio.create_task(_job())
        fastapi_app.state.pdf_tasks.add(task)
        task.add_done_callback(fastapi_app.state.pdf_tasks.discard)

    @fastapi_app.get("/health")
    async def health() -> dict[str, Any]:
        """Lightweight read-only liveness/readiness probe for local operations."""
        return {
            "status": "ok",
            "service": "drishti-ai-service",
            "prompt_version": cfg.AI_SYSTEM_PROMPT_VERSION,
            "scoring_policy_version": active_policy.version,
            "model_configured": bool(resolved_client is not None),
            "ollama_warmed": bool(fastapi_app.state.ollama_warmed),
            "pdf_enabled": bool(resolved_report_store is not None),
        }

    @fastapi_app.get("/reports/{incident_id}.pdf")
    async def get_report_pdf(incident_id: str) -> FileResponse:
        """Loopback/internal-backend-only PDF retrieval.

        NOTE: ngrok traffic policy MUST allow ONLY GET /health and POST /analyze
        so generated PDFs are never exposed publicly without backend JWT/RBAC.
        """
        if resolved_report_store is None:
            raise HTTPException(status_code=404, detail="PDF reporting is disabled.")
        path = resolved_report_store.get_report_path(incident_id)
        if path is None:
            raise HTTPException(status_code=404, detail="PDF report not found.")
        return FileResponse(path, media_type="application/pdf", filename=path.name)

    @fastapi_app.post("/analyze", response_model=AIAnalyzeResponse)
    async def analyze(payload: AIAnalyzeRequest) -> AIAnalyzeResponse:
        """Analyze one canonical AIAnalyzeRequest and return all 10 AIAnalyzeResponse fields."""
        t0 = time.monotonic()
        active_model_name = (
            resolved_client.model if resolved_client is not None else cfg.AI_MODEL_NAME
        )

        # 1. OSINT provenance wrapping (never raises on valid AIAnalyzeRequest items).
        osint_bundle = wrap_osint_context(payload.osint_context, strict=True)

        # 2. Feature construction + verified location conflict check + deterministic scoring.
        verified_loc: dict[str, Any] | None = None
        try:
            feature_bundle = builder(payload)
            obs_dicts_pre = _extract_observation_dicts_for_prompt(feature_bundle)
            if cfg.AI_SYSTEM_PROMPT_VERSION in {"v1.4", "v1.5"} or active_policy.gate_location_conflict:
                sel_pre = obs_dicts_pre[0] if obs_dicts_pre else None
                verified_loc = resolve_verified_location(
                    payload,
                    camera_location_map=cfg.AI_CAMERA_LOCATION_MAP,
                    selected_observation=sel_pre,
                    all_observations=obs_dicts_pre,
                )
            loc_conflict = bool(verified_loc and verified_loc.get("location_status") == "conflicting")
            score_result = score_feature_bundle(
                feature_bundle,
                policy=active_policy,
                location_conflict=loc_conflict,
            )
        except Exception as exc:  # pragma: no cover - defensive fail-closed guard
            logger.exception("Feature/scoring failure for incident_id=%s", payload.incident_id)
            invalid_score = score_invalid_analysis(
                "AI_SERVICE_ERROR",
                policy=active_policy,
                detail=f"Feature/scoring failure ({type(exc).__name__}).",
            )
            fallback = validate_and_assemble_response(
                payload,
                invalid_score,
                osint_bundle,
                model_name=active_model_name,
                system_prompt_version=cfg.AI_SYSTEM_PROMPT_VERSION,
                error_reason_code="AI_SERVICE_ERROR",
                error_detail=f"Feature/scoring failure ({type(exc).__name__}).",
                preserve_deterministic_score=False,
            )
            _schedule_pdf(fallback.response, invalid_score, verified_loc, payload, None)
            return fallback.response

        obs_available = bool(feature_bundle.observations_available)
        allowed_durations = _extract_allowed_durations(feature_bundle)
        if cfg.AI_SYSTEM_PROMPT_VERSION in {"v1.2", "v1.3", "v1.4", "v1.5"} and score_result.selected_event_id:
            selected = [ev for ev in feature_bundle.events if ev.event_id == score_result.selected_event_id][:1]
            allowed_durations = tuple(ev.duration_sec for ev in selected)
            allowed_track_counts = tuple(ev.reported_track_count for ev in selected if ev.reported_track_count is not None)
            vehicle_present_available = bool(selected and selected[0].vehicle_present is not None)
        else:
            allowed_track_counts = ()
            vehicle_present_available = False

        # 3. If Ollama client is unavailable/unconfigured -> deterministic fallback preserving score.
        if resolved_client is None:
            out = validate_and_assemble_response(
                payload,
                score_result,
                osint_bundle,
                model_name=active_model_name,
                system_prompt_version=cfg.AI_SYSTEM_PROMPT_VERSION,
                observations_available=obs_available,
                allowed_duration_values=allowed_durations,
                error_reason_code="AI_SERVICE_ERROR",
                error_detail="Local Ollama model is not configured.",
                preserve_deterministic_score=True,
            )
            _schedule_pdf(out.response, score_result, verified_loc, payload, feature_bundle)
            return out.response

        # 4. Build versioned grounded prompt separating trusted vs untrusted content.
        obs_dicts = _extract_observation_dicts_for_prompt(feature_bundle)
        if cfg.AI_SYSTEM_PROMPT_VERSION in {"v1.4", "v1.5"} and obs_dicts and len(obs_dicts) > 1:
            sel_obs_dict = next((o for o in obs_dicts if o.get("event_id") == score_result.selected_event_id), obs_dicts[0])
            verified_loc = resolve_verified_location(
                payload,
                camera_location_map=cfg.AI_CAMERA_LOCATION_MAP,
                selected_observation=sel_obs_dict,
                all_observations=obs_dicts,
            )
        elif cfg.AI_SYSTEM_PROMPT_VERSION not in {"v1.4", "v1.5"}:
            verified_loc = None
        built_prompt = build_grounded_prompt(
            payload,
            prompt_version=cfg.AI_SYSTEM_PROMPT_VERSION,
            osint_bundle=osint_bundle,
            cv_observations_available=obs_available,
            cv_observations=obs_dicts,
            scoring_summary=_build_scoring_summary_for_prompt(score_result, feature_bundle),
            verified_location=verified_loc,
        )

        # 5. Generate narrative under bounded queue + service-side deadline + concurrency guard.
        llm_narrative_raw: Any | None = None
        error_reason_code: str | None = None
        error_detail: str | None = None
        deadline = t0 + cfg.AI_REQUEST_DEADLINE_SECONDS
        min_inf = cfg.AI_MIN_INFERENCE_BUDGET_SECONDS
        remaining_before_queue = deadline - time.monotonic() - _post_inference_reserve_sec
        max_queue_wait = remaining_before_queue - min_inf

        if queue_state["waiting"] >= cfg.AI_MAX_QUEUE_DEPTH:
            error_reason_code = "AI_SERVICE_TIMEOUT"
            error_detail = f"AI inference queue saturated (max_queue_depth={cfg.AI_MAX_QUEUE_DEPTH})."
            logger.warning(
                "Inference queue saturated for incident_id=%s (waiting=%d)",
                payload.incident_id,
                queue_state["waiting"],
            )
        elif remaining_before_queue <= 0 or (min_inf > 0 and max_queue_wait < 0):
            error_reason_code = "AI_SERVICE_TIMEOUT"
            error_detail = "Insufficient deadline budget to start inference; returning grounded fallback."
        else:
            queue_state["waiting"] += 1
            acquired = False
            try:
                try:
                    await asyncio.wait_for(
                        inference_semaphore.acquire(),
                        timeout=max(0.01, max_queue_wait if min_inf > 0 else remaining_before_queue),
                    )
                    acquired = True
                except asyncio.TimeoutError:
                    error_reason_code = "AI_SERVICE_TIMEOUT"
                    error_detail = (
                        f"Timed out waiting in deadline-aware queue within {cfg.AI_REQUEST_DEADLINE_SECONDS:.2f}s deadline."
                    )
                    logger.warning(
                        "Inference queue deadline exceeded for incident_id=%s after %.1fms",
                        payload.incident_id,
                        (time.monotonic() - t0) * 1000.0,
                    )
                finally:
                    queue_state["waiting"] -= 1

                if acquired:
                    remaining_for_ollama = deadline - time.monotonic() - _post_inference_reserve_sec
                    if remaining_for_ollama <= 0 or (min_inf > 0 and remaining_for_ollama < min_inf):
                        error_reason_code = "AI_SERVICE_TIMEOUT"
                        error_detail = "Insufficient remaining budget after queue wait; skipping inference."
                    else:
                        ollama_budget = min(cfg.OLLAMA_TIMEOUT_SECONDS, remaining_for_ollama)
                        try:
                            gen = await asyncio.wait_for(
                                resolved_client.generate_narrative(
                                    system_prompt=built_prompt.system_prompt,
                                    user_prompt=built_prompt.user_prompt,
                                    timeout_seconds=ollama_budget,
                                ),
                                timeout=ollama_budget + 0.05,
                            )
                            llm_narrative_raw = gen.narrative
                            active_model_name = gen.model or active_model_name
                        except (OllamaTimeoutError, asyncio.TimeoutError) as exc:
                            error_reason_code = "AI_SERVICE_TIMEOUT"
                            error_detail = str(exc) or "Ollama call exceeded deadline budget."
                            logger.warning(
                                "Ollama timeout for incident_id=%s after %.1fms (budget=%.2fs)",
                                payload.incident_id,
                                (time.monotonic() - t0) * 1000.0,
                                ollama_budget,
                            )
                        except OllamaResponseError as exc:
                            error_reason_code = "AI_INVALID_SCHEMA"
                            error_detail = str(exc)
                            logger.warning(
                                "Ollama invalid response for incident_id=%s: %s",
                                payload.incident_id,
                                exc,
                            )
                        except (OllamaConnectionError, OllamaClientError) as exc:
                            error_reason_code = "AI_SERVICE_ERROR"
                            error_detail = str(exc)
                            logger.warning(
                                "Ollama error for incident_id=%s: %s",
                                payload.incident_id,
                                exc,
                            )
            finally:
                if acquired:
                    inference_semaphore.release()

        # 6. Validate narrative & assemble strictly compliant 10-field response.
        #    Deterministic threat_score, confidence, reason_codes, and human_review_required
        #    are always preserved and never overridden by the LLM.
        validated = validate_and_assemble_response(
            payload,
            score_result,
            osint_bundle,
            model_name=active_model_name,
            system_prompt_version=built_prompt.version,
            llm_narrative_raw=llm_narrative_raw,
            observations_available=obs_available,
            allowed_duration_values=allowed_durations,
            allowed_track_counts=allowed_track_counts,
            vehicle_present_available=vehicle_present_available,
            verified_location=verified_loc,
            error_reason_code=error_reason_code,
            error_detail=error_detail,
            preserve_deterministic_score=True,
        )

        # Phase 20: at most ONE bounded corrective retry if validation/schema failed
        # and sufficient deadline budget remains. Never retries timeouts or connection errors.
        can_retry = (
            cfg.AI_MAX_NARRATIVE_RETRIES >= 1
            and built_prompt.version in {"v1.3", "v1.4", "v1.5"}
            and validated.used_narrative_fallback
            and error_reason_code in (None, "AI_INVALID_SCHEMA")
        )
        if can_retry:
            remaining_for_retry = deadline - time.monotonic() - _post_inference_reserve_sec
            attempt1_ms = (time.monotonic() - t0) * 1000.0
            retry_reason = validated.fallback_reason or error_reason_code
            if remaining_for_retry >= cfg.AI_MIN_RETRY_BUDGET_SECONDS and queue_state["waiting"] < cfg.AI_MAX_QUEUE_DEPTH:
                logger.info(
                    "LLM attempt=1 failed incident_id=%s reason=%s elapsed_ms=%.1f remaining_ms=%.1f; starting attempt=2",
                    payload.incident_id,
                    retry_reason,
                    attempt1_ms,
                    remaining_for_retry * 1000.0,
                )
                retry_t0 = time.monotonic()
                retry_prompt = built_prompt.user_prompt + _build_retry_feedback(retry_reason)
                retry_raw: Any | None = None
                retry_err_code: str | None = None
                retry_err_detail: str | None = None
                retry_acquired = False
                queue_state["waiting"] += 1
                try:
                    try:
                        await asyncio.wait_for(
                            inference_semaphore.acquire(),
                            timeout=max(0.05, remaining_for_retry - 0.1),
                        )
                        retry_acquired = True
                    except asyncio.TimeoutError:
                        retry_err_code = "AI_SERVICE_TIMEOUT"
                    finally:
                        queue_state["waiting"] -= 1

                    if retry_acquired:
                        retry_budget = min(
                            cfg.OLLAMA_TIMEOUT_SECONDS,
                            deadline - time.monotonic() - _post_inference_reserve_sec,
                        )
                        if retry_budget >= cfg.AI_MIN_RETRY_BUDGET_SECONDS * 0.5:
                            try:
                                gen2 = await resolved_client.generate_narrative(
                                    system_prompt=built_prompt.system_prompt,
                                    user_prompt=retry_prompt,
                                    timeout_seconds=retry_budget,
                                )
                                retry_raw = gen2.narrative
                                active_model_name = gen2.model or active_model_name
                            except OllamaTimeoutError as exc:
                                retry_err_code = "AI_SERVICE_TIMEOUT"
                                retry_err_detail = str(exc)
                            except OllamaResponseError as exc:
                                retry_err_code = "AI_INVALID_SCHEMA"
                                retry_err_detail = str(exc)
                            except (OllamaConnectionError, OllamaClientError) as exc:
                                retry_err_code = "AI_SERVICE_ERROR"
                                retry_err_detail = str(exc)
                finally:
                    if retry_acquired:
                        inference_semaphore.release()

                if retry_raw is not None:
                    retry_validated = validate_and_assemble_response(
                        payload,
                        score_result,
                        osint_bundle,
                        model_name=active_model_name,
                        system_prompt_version=built_prompt.version,
                        llm_narrative_raw=retry_raw,
                        observations_available=obs_available,
                        allowed_duration_values=allowed_durations,
                        allowed_track_counts=allowed_track_counts,
                        vehicle_present_available=vehicle_present_available,
                        verified_location=verified_loc,
                        preserve_deterministic_score=True,
                    )
                    if not retry_validated.used_narrative_fallback:
                        logger.info(
                            "LLM attempt=2 succeeded incident_id=%s attempt1_ms=%.1f attempt2_ms=%.1f total_ms=%.1f",
                            payload.incident_id,
                            attempt1_ms,
                            (time.monotonic() - retry_t0) * 1000.0,
                            (time.monotonic() - t0) * 1000.0,
                        )
                        _schedule_pdf(retry_validated.response, score_result, verified_loc, payload, feature_bundle)
                        return retry_validated.response
                    logger.info(
                        "LLM attempt=2 fallback incident_id=%s reason=%s attempt1_ms=%.1f attempt2_ms=%.1f total_ms=%.1f",
                        payload.incident_id,
                        retry_validated.fallback_reason,
                        attempt1_ms,
                        (time.monotonic() - retry_t0) * 1000.0,
                        (time.monotonic() - t0) * 1000.0,
                    )
                    validated = retry_validated
            else:
                logger.info(
                    "LLM retry skipped incident_id=%s reason=%s attempt1_ms=%.1f remaining_ms=%.1f min_retry_ms=%.1f queue_waiting=%d",
                    payload.incident_id,
                    retry_reason,
                    attempt1_ms,
                    remaining_for_retry * 1000.0,
                    cfg.AI_MIN_RETRY_BUDGET_SECONDS * 1000.0,
                    queue_state["waiting"],
                )
        elif not validated.used_narrative_fallback and error_reason_code is None:
            logger.info(
                "LLM attempt=1 succeeded incident_id=%s total_ms=%.1f",
                payload.incident_id,
                (time.monotonic() - t0) * 1000.0,
            )

        if validated.used_narrative_fallback:
            logger.info(
                "Narrative fallback used for incident_id=%s reason=%s elapsed_ms=%.1f",
                payload.incident_id,
                validated.fallback_reason,
                (time.monotonic() - t0) * 1000.0,
            )
        _schedule_pdf(validated.response, score_result, verified_loc, payload, feature_bundle)
        return validated.response

    return fastapi_app


app = create_app()
