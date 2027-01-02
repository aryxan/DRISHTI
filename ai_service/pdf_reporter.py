"""Deterministic 2-page A4 Incident Intelligence PDF generator for DRISHTI (Phase 26).

Builds a publication-grade A4 PDF report strictly from validated `AIAnalyzeResponse`,
`ThreatScoreResult`, and `verified_location` data using ReportLab Platypus:
- Page 1: Spacious Executive Incident Report (larger typography, clear reading flow,
  zero internal diagnostic codes, zero alphabetical prefixes).
- Page 2: Technical Appendix & Audit Record (Evidence Limitations, Technical Scoring
  Breakdown, Audit Information & Fallback Diagnostics, Safeguards Notice).
- Zero HTML/JS execution; XML-escapes every dynamic value to prevent markup injection.
- Pure institutional monochrome design (white background, black text/headings,
  light-grey table headers, thin grey dividers — zero decorative colour).
- Optional explicit `is_synthetic=True` test-data banner for evaluation/sample PDFs.
- Review-status badges only — NO arbitrary severity labels.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import re
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from ai_service.operational_intelligence import (
    EXPERIMENTAL_EMERGENCY_TEMPLATES,
    build_operational_intelligence,
)
from ai_service.prompts.v1_5 import (
    FUTURE_EMERGENCY_SYNTHETIC_EVENTS,
    REVIEW_CATEGORY_GUIDANCE,
    natural_event_label,
    select_review_category,
)
from ai_service.schemas import AIAnalyzeResponse
from ai_service.threat_engine import ThreatScoreResult

# Strict institutional monochrome palette (grayscale-safe, print-ready)
NAVY = colors.HexColor("#111111")         # primary black ink
SLATE_BLUE = colors.HexColor("#333333")   # dark charcoal accent
STEEL_BG = colors.HexColor("#E8E8E8")     # light-grey table headers / bands
LIGHT_BG = colors.HexColor("#F5F5F5")     # subtle alternating rows / callouts
BORDER = colors.HexColor("#999999")       # thin grey outer borders
GRID_LINE = colors.HexColor("#D0D0D0")    # thin grey inner dividers
TEXT_DARK = colors.HexColor("#1A1A1A")    # body text
TEXT_MUTED = colors.HexColor("#555555")   # secondary labels & footers

# Monochrome test-data & experimental banner palette
SYNTH_FG = colors.HexColor("#111111")
SYNTH_BG = colors.HexColor("#F2F2F2")
SYNTH_BORDER = colors.HexColor("#444444")

# Monochrome review-status styles differentiated by border weight & text (NO colour reliance!)
STATUS_STYLES = {
    "ROUTINE MONITORING": (colors.HexColor("#555555"), colors.white),
    "VERIFICATION REQUIRED": (colors.HexColor("#111111"), colors.HexColor("#EFEFEF")),
    "PRIORITY ASSESSMENT": (colors.HexColor("#000000"), colors.HexColor("#E2E2E2")),
}

_LOC_STATUS_LABELS = {
    "verified_full": "Verified (full geographic metadata)",
    "verified_partial": "Partially verified (camera registry)",
    "id_only_no_geo_config": "ID-only (no geographic registry configured)",
    "partial_invalid": "Partial / invalid location metadata",
    "missing": "Unavailable (not reported)",
}

_TRIGGER_LABELS = {
    "missing_essential_cv_observations": "essential CV observations are missing",
    "location_conflict_requires_verification": "conflicting camera, zone, or coordinate metadata",
    "reported_congestion_or_obstruction": "reported egress obstruction or congestion",
    "elevated_crowd_density_proxy": "elevated calibrated crowd density",
    "low_cv_detection_confidence": "CV detection confidence below 60%",
    "low_analysis_confidence": "overall analysis confidence below 60%",
    "missing_crowd_measurement": "calibrated zone area unavailable for crowd density",
    "missing_zone_config": "approved zone risk configuration is missing",
    "sparse_context_extended_event": "extended event with limited contextual coverage",
    "reported_event_requires_verification": "reported event category warrants operator verification",
    "prolonged_dwell_sensitive_zone": "prolonged dwell in a sensitive zone",
    "unknown_event_type": "unrecognized event classification",
    "high_threat_score": "review-priority score at or above 70",
    "missing_referenced_event_observations": "referenced event observations are incomplete",
}

_PAGE_W, _PAGE_H = A4
_MARGIN_X = 15 * mm
_MARGIN_TOP = 11 * mm
_MARGIN_BOT = 14 * mm
_CONTENT_W = _PAGE_W - 2 * _MARGIN_X


def _e(value: Any) -> str:
    """Escape arbitrary text safely for ReportLab Paragraph XML."""
    return escape(str(value if value is not None else "Unavailable"))


class _NumberedCanvas(pdf_canvas.Canvas):
    """Two-pass canvas adding subtle running header/footer with Page X of Y."""

    def __init__(self, *args: Any, incident_id: str = "", is_synthetic: bool = False, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict[str, Any]] = []
        self._incident_id = incident_id
        self._is_synthetic = is_synthetic

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_chrome(total)
            super().showPage()
        super().save()

    def _draw_chrome(self, total_pages: int) -> None:
        page_num = self._pageNumber
        self.saveState()
        self.setStrokeColor(BORDER)
        self.setLineWidth(0.55)
        self.line(_MARGIN_X, 11.5 * mm, _PAGE_W - _MARGIN_X, 11.5 * mm)
        self.setFont("Helvetica", 7.4)
        self.setFillColor(TEXT_MUTED)
        left_note = (
            "DRISHTI AI-assisted incident assessment — Not proof of criminal intent or calibrated probability."
            + ("  |  Synthetic test sample." if self._is_synthetic else "")
        )
        self.drawString(_MARGIN_X, 7.6 * mm, left_note)
        self.setFont("Helvetica-Bold", 7.4)
        self.drawRightString(_PAGE_W - _MARGIN_X, 7.6 * mm, f"Page {page_num} of {total_pages}")
        self.restoreState()


def _styles() -> dict[str, ParagraphStyle]:
    return {
        "banner_kicker": ParagraphStyle("bk", fontName="Helvetica-Bold", fontSize=7.4, leading=9.5, textColor=TEXT_MUTED),
        "banner_kicker_r": ParagraphStyle("bkr", fontName="Helvetica-Bold", fontSize=7.4, leading=9.5, textColor=NAVY, alignment=2),
        "banner_title": ParagraphStyle("bt", fontName="Helvetica-Bold", fontSize=17.5, leading=21.0, textColor=NAVY),
        "banner_sub": ParagraphStyle("bs", fontName="Helvetica", fontSize=8.3, leading=11.0, textColor=TEXT_DARK),
        "banner_sub_r": ParagraphStyle("bsr", fontName="Helvetica", fontSize=7.8, leading=10.3, textColor=TEXT_MUTED, alignment=2),
        "mini_title": ParagraphStyle("mti", fontName="Helvetica-Bold", fontSize=11.0, leading=13.5, textColor=NAVY),
        "mini_sub": ParagraphStyle("msu", fontName="Helvetica", fontSize=7.8, leading=10.0, textColor=TEXT_MUTED, alignment=2),
        "sec_head": ParagraphStyle("sh", fontName="Helvetica-Bold", fontSize=9.2, leading=11.4, textColor=NAVY, spaceBefore=6.2, spaceAfter=1.5),
        "body": ParagraphStyle("bd", fontName="Helvetica", fontSize=8.7, leading=12.0, textColor=TEXT_DARK),
        "body_sm": ParagraphStyle("bsm", fontName="Helvetica", fontSize=8.0, leading=10.8, textColor=TEXT_DARK),
        "body_bold": ParagraphStyle("bb", fontName="Helvetica-Bold", fontSize=8.5, leading=11.5, textColor=NAVY),
        "muted": ParagraphStyle("mt", fontName="Helvetica", fontSize=7.9, leading=10.8, textColor=TEXT_MUTED),
        "lbl": ParagraphStyle("lb", fontName="Helvetica-Bold", fontSize=7.0, leading=9.0, textColor=TEXT_MUTED),
        "val": ParagraphStyle("vl", fontName="Helvetica-Bold", fontSize=9.0, leading=11.8, textColor=NAVY),
        "kpi_val": ParagraphStyle("kv", fontName="Helvetica-Bold", fontSize=15.0, leading=18.5, textColor=NAVY, alignment=1),
        "kpi_lbl": ParagraphStyle("kl", fontName="Helvetica-Bold", fontSize=6.8, leading=8.8, textColor=TEXT_MUTED, alignment=1),
        "kpi_sub": ParagraphStyle("ks", fontName="Helvetica", fontSize=6.9, leading=9.0, textColor=TEXT_MUTED, alignment=1),
        "tbl_hdr": ParagraphStyle("th", fontName="Helvetica-Bold", fontSize=7.9, leading=10.2, textColor=NAVY),
        "tbl_hdr_r": ParagraphStyle("thr", fontName="Helvetica-Bold", fontSize=7.9, leading=10.2, textColor=NAVY, alignment=2),
        "tbl_num": ParagraphStyle("tn", fontName="Helvetica", fontSize=8.2, leading=11.0, textColor=TEXT_DARK, alignment=2),
        "tbl_num_b": ParagraphStyle("tnb", fontName="Helvetica-Bold", fontSize=8.4, leading=11.2, textColor=NAVY, alignment=2),
        "badge_txt": ParagraphStyle("bgt", fontName="Helvetica-Bold", fontSize=8.8, leading=11.0, alignment=1),
        "synth_txt": ParagraphStyle("syt", fontName="Helvetica-Bold", fontSize=7.6, leading=9.8, textColor=SYNTH_FG, alignment=1),
    }


def _section_header(title: str, st: dict[str, ParagraphStyle], *, space_before: float = 8.0) -> list[Any]:
    style = st["sec_head"] if space_before == 8.0 else ParagraphStyle(
        f"sh_{int(space_before)}", parent=st["sec_head"], spaceBefore=space_before
    )
    return [
        Paragraph(_e(title.upper()), style),
        HRFlowable(width="100%", thickness=0.75, color=SLATE_BLUE, spaceBefore=0, spaceAfter=3.0),
    ]


def _extract_section_from_text(text: str, start_marker: str, end_markers: tuple[str, ...]) -> str | None:
    idx = text.find(start_marker)
    if idx == -1:
        return None
    sub = text[idx + len(start_marker):]
    cut = len(sub)
    for em in end_markers:
        eidx = sub.find(em)
        if eidx != -1 and eidx < cut:
            cut = eidx
    val = sub[:cut].strip().rstrip(".")
    return val if val else None


def _is_fallback_response(response: AIAnalyzeResponse) -> bool:
    return (
        "AI_NARRATIVE_FALLBACK" in response.reason_codes
        or response.summary.strip().startswith("Automated narrative fallback")
        or response.explanation.strip().startswith("Deterministic priority=")
    )


def _extract_fallback_diagnostics(response: AIAnalyzeResponse) -> tuple[str | None, str | None]:
    """Extract internal fallback code & diagnostic text strictly for the Audit Appendix."""
    code: str | None = None
    m_code = re.search(r"Automated narrative fallback \(([^)]+)\)", response.summary)
    if m_code:
        code = m_code.group(1).strip()
    diag = _extract_section_from_text(
        response.explanation,
        "Diagnostic:",
        ("Location status:", "Zone configuration:", "Review mode:", "Detector status:", "Surrounding impact:"),
    )
    return code, diag


def _split_analyst_prose(explanation: str) -> str:
    """Extract clean operational narrative before deterministic metadata footers."""
    markers = (
        "Location status:",
        "Zone configuration:",
        "Review mode:",
        "Detector status:",
        "Surrounding impact:",
        "Review-priority calculation",
        "Incident priority cannot",
    )
    txt = explanation.strip()
    cut = len(txt)
    for m in markers:
        idx = txt.find(m)
        if idx != -1 and idx < cut:
            cut = idx
    prose = txt[:cut].strip()
    return prose


def _soften_summary_for_exec(summary: str) -> str:
    """Keep executive summary readable without duplicate Location footer clutter."""
    s = summary.strip()
    idx = s.find(" Location:")
    if idx != -1:
        s = s[:idx].strip()
    return s


def _build_readable_fallback_executive_copy(
    *,
    ev_raw: str | None,
    eff_dur: float | None,
    cv_conf: float | None,
    obs_available: bool,
    human_review_required: bool,
    score_result: ThreatScoreResult,
    loc: dict[str, Any],
    rev_cat: str,
) -> tuple[str, str, str]:
    """Build calm, readable, evidence-grounded executive prose when LLM narrative fell back.

    NEVER fabricates facts, never prints internal validator codes (those move to Audit),
    never implies mandatory intervention for routine cases, and avoids unsupported certainty.
    """
    if not obs_available or not ev_raw:
        summary = "Validated computer-vision observations were unavailable for this incident."
        analysis = (
            "Event classification, reported duration, camera details, and detector confidence were not supplied, "
            "so the situation could not be evaluated from sensor evidence. Missing observations are not evidence of safety."
        )
        action = (
            "Missing-data follow-up: retrieve the complete CV event record before making any operational disposition."
        )
        return summary, analysis, action

    ev_natural = natural_event_label(ev_raw)
    dur_part = f" for {eff_dur:.1f} seconds" if eff_dur is not None else ""
    conf_part = f" with {cv_conf * 100:.0f}% detection confidence" if cv_conf is not None else ""
    cam_ref = str(loc.get("camera_name") or loc.get("camera_id") or "the source camera")
    zone_ref = (
        "an unresolved zone (conflicting metadata)"
        if loc.get("location_status") == "conflicting"
        else str(loc.get("zone_name") or loc.get("zone_id") or "the reported zone")
    )
    summary = f"The CV pipeline reported {ev_natural} at {cam_ref} ({zone_ref}){dur_part}{conf_part}."

    trigs = set(score_result.human_review_triggers)
    analysis_sentences: list[str] = []
    if ev_raw in {"zone_intrusion", "zone_breach", "intrusion"}:
        analysis_sentences.append(
            "A reported boundary crossing may reflect authorized temporary access or an unintended crossing, "
            "and authorization cannot be determined from camera metadata alone."
        )
    elif ev_raw == "restricted_area_presence" or ev_raw == "restricted_area_presenc":
        analysis_sentences.append(
            "Reported presence in a restricted area may align with scheduled maintenance or unscheduled access; "
            "visual review is needed before characterizing authorization."
        )
    elif ev_raw == "abandoned_object":
        analysis_sentences.append(
            "An item reported as unattended may belong to someone nearby or have been left behind; "
            "contents and potential risk cannot be inferred from metadata alone."
        )
    elif ev_raw == "crowd_density":
        analysis_sentences.append(
            "Reported crowd density activity may reflect ordinary gathering or developing congestion; "
            "raw track counts alone cannot confirm pedestrian comfort or doorway clearance."
        )
    elif ev_raw == "perimeter_loitering":
        analysis_sentences.append(
            "Reported presence near a perimeter boundary may reflect ordinary passage, waiting, or sustained dwell "
            "depending on duration and site context."
        )
    else:
        analysis_sentences.append(
            "Because this event category is not yet fully calibrated, operational significance cannot be inferred "
            "automatically from the reported label alone."
        )

    if "location_conflict_requires_verification" in trigs:
        analysis_sentences.append(
            "Conflicting location metadata was detected across inputs, so the reported zone and coordinates should "
            "not be treated as resolved until verified."
        )
    if "low_cv_detection_confidence" in trigs:
        analysis_sentences.append(
            "Low CV detection confidence introduces substantial detection uncertainty and may indicate a false detection."
        )
    if "reported_congestion_or_obstruction" in trigs:
        analysis_sentences.append(
            "Explicit egress obstruction or congestion metadata was reported and should be checked directly on live footage."
        )
    if "missing_zone_config" in trigs:
        analysis_sentences.append(
            "Approved zone sensitivity rules are not configured for this zone; unavailable context is not treated as evidence of safety."
        )
    if "missing_crowd_measurement" in trigs:
        analysis_sentences.append(
            "Calibrated zone area was unavailable, limiting interpretation of the reported track count."
        )
    analysis_sentences.append(
        "The automated narrative did not pass quality checks and was replaced with this structured summary "
        "(diagnostic details appear in the Technical Appendix)."
    )
    analysis = " ".join(analysis_sentences)

    if not human_review_required:
        action = (
            "Routine monitoring: retain in normal camera monitoring; review recorded footage only if recurring activity "
            "or additional context emerges."
        )
    elif not score_result.human_review_triggers:
        action = (
            "Operator verification: inspect the source camera footage and event record directly because the automated "
            "narrative did not pass quality validation."
        )
    elif rev_cat == "location_conflict_resolution":
        action = (
            "Location conflict review: verify the camera and zone metadata mismatch before relying on location details "
            "or initiating any security follow-up."
        )
    elif rev_cat == "detection_uncertainty":
        action = (
            "Detection uncertainty review: inspect the source camera clip to determine whether the low-confidence "
            "report reflects an actual event before treating it as an operational issue."
        )
    elif rev_cat == "reported_operational_hazards":
        action = (
            "Hazard verification: inspect live footage from the source camera to check pedestrian flow and egress "
            "clearance before coordinating crowd-safety personnel."
        )
    elif rev_cat == "missing_critical_observations":
        action = (
            "Missing-data follow-up: retrieve the missing zone configuration or CV measurement before making an "
            "operational disposition."
        )
    elif rev_cat == "higher_priority_operator_assessment":
        action = (
            "Priority operator assessment: promptly inspect the source camera feed and event logs to determine "
            "whether human-authorized response coordination is warranted."
        )
    else:
        action = (
            "Access verification: inspect the source camera footage against approved access schedules and zone rules "
            "before taking any human-authorized security action."
        )
    return summary, analysis, action


def _review_status_label(response: AIAnalyzeResponse, score_result: ThreatScoreResult, event_type: str | None) -> str:
    if not response.human_review_required:
        return "ROUTINE MONITORING"
    is_fut = bool(event_type and event_type in FUTURE_EMERGENCY_SYNTHETIC_EVENTS)
    if (
        response.threat_score >= 70.0
        or not score_result.contributions
        or is_fut
        or "UNKNOWN_EVENT_TYPE" in response.reason_codes
    ):
        return "PRIORITY ASSESSMENT"
    return "VERIFICATION REQUIRED"


def _clean_recommended_action(rec: str) -> str:
    idx = rec.find("Source reference:")
    return (rec[:idx].strip() if idx != -1 else rec.strip())


def _friendly_trigger_summary(
    response: AIAnalyzeResponse,
    score_result: ThreatScoreResult,
    *,
    is_fallback: bool,
) -> str:
    labels = [
        _TRIGGER_LABELS.get(t, t.replace("_", " "))
        for t in score_result.human_review_triggers
    ]
    if is_fallback and response.human_review_required and not labels:
        return "Automated narrative failed quality validation; operator verification applies (see Technical Appendix)."
    if is_fallback and response.human_review_required:
        labels.append("automated narrative failed quality validation (see Technical Appendix)")
    if not labels:
        return "No mandatory review trigger fired under the active policy."
    joined = "; ".join(labels)
    return (joined[0].upper() + joined[1:] if joined else "") + "."


def _build_briefing_and_surrounding(
    *,
    exec_summary: str,
    exec_analysis: str,
    response: AIAnalyzeResponse,
    score_result: ThreatScoreResult,
    loc: dict[str, Any],
    obs_available: bool,
    zone_disp: str,
) -> tuple[str, str]:
    """Assemble cohesive, non-repetitive Incident Briefing & Surrounding Assessment prose.

    - Strictly grounded: NEVER fabricates nearby activity, facilities, distances, or intent.
    - Explicitly identifies unavailable surrounding observations.
    """
    # 1. Incident briefing: single flowing narrative (avoids repeating summary + activity separately)
    s_clean = exec_summary.strip()
    a_clean = exec_analysis.strip()
    if s_clean and a_clean and a_clean.lower() not in s_clean.lower():
        incident_briefing = f"{s_clean} {a_clean}"
    else:
        incident_briefing = s_clean or a_clean or "Operational details were unavailable for this incident."

    # 2. Surrounding assessment: affected area, nearby activity/corroboration, verified infrastructure,
    #    conditional consequences, and explicit unknowns.
    if not obs_available:
        return (
            incident_briefing,
            "Surrounding activity, affected areas, nearby infrastructure, and conditional consequences "
            "cannot be assessed because validated CV observations and geographic context were unavailable. "
            "Adjacent camera activity, occupancy, off-camera spread, and exact incident coordinates remain unknown.",
        )

    parts: list[str] = []
    loc_status = str(loc.get("location_status") or "missing")
    if loc_status == "conflicting":
        parts.append(
            "The observed affected area is currently unresolved because location metadata conflicts across inputs; "
            "no single zone or coordinate set should be treated as verified."
        )
    else:
        obs_area = _extract_section_from_text(response.explanation, "Observed affected area:", ("Verified nearby:",)) or zone_disp
        if obs_area.lower() == "unavailable":
            parts.append("The specific affected area could not be confirmed from the supplied camera metadata.")
        else:
            parts.append(f"Reported activity is localized to {obs_area}.")

    # Verified nearby infrastructure / landmarks (only from trusted config)
    infra_bits: list[str] = []
    if loc.get("facility_name"):
        infra_bits.append(f"facility {loc['facility_name']}")
    if loc.get("nearby_landmark"):
        infra_bits.append(f"landmark {loc['nearby_landmark']}")
    raw_feats = list(loc.get("surrounding_features") or [])
    if raw_feats:
        infra_bits.append("configured site features: " + ", ".join(str(f) for f in raw_feats))
    if infra_bits:
        parts.append("Verified nearby infrastructure includes " + "; ".join(infra_bits) + ".")
    else:
        parts.append("No nearby facilities, landmarks, or adjacent structures are registered for this camera.")

    # Available nearby / multi-camera corroborating activity
    mc_c = next((c for c in score_result.contributions if c.feature == "multi_camera_confirmation"), None)
    if mc_c is not None and mc_c.available and mc_c.raw_value:
        parts.append("Verified multi-camera corroboration was reported from supporting camera coverage.")
    else:
        parts.append("Nearby activity from adjacent cameras and multi-camera corroboration were unavailable.")

    # Conditional consequences (strictly grounded from deterministic footer)
    cond_imp = _extract_section_from_text(response.explanation, "Conditional impact:", ("Impact unknowns:",))
    if cond_imp:
        parts.append(cond_imp.rstrip(".") + ".")

    # Unavailable surrounding observations
    unk_bits: list[str] = []
    if not ("incident_latitude" in loc and "incident_longitude" in loc):
        unk_bits.append("exact incident coordinates")
    unk_bits.append("off-camera movement or spread")
    cd_c = next((c for c in score_result.contributions if c.feature == "crowd_density"), None)
    if cd_c is None or not cd_c.available:
        unk_bits.append("calibrated occupancy/density")
    if not loc.get("incident_position_in_fov") or str(loc.get("incident_position_in_fov")).startswith("not reported"):
        unk_bits.append("position within the camera field of view")
    parts.append("Unavailable surrounding observations: " + ", ".join(unk_bits) + ".")

    return incident_briefing, " ".join(parts)


def _format_recommended_action_with_reason(
    *,
    exec_action: str,
    response: AIAnalyzeResponse,
    st_reason: str,
) -> str:
    """Include precise review reason ONLY when validated policy requires human verification."""
    base = exec_action.strip()
    if not response.human_review_required:
        return base
    # Avoid duplicating if the fallback copy already explicitly mentions the exact reason
    if "review reason:" in base.lower():
        return base
    return f"{base} Review reason: {st_reason}"


def _should_include_appendix(
    response: AIAnalyzeResponse,
    score_result: ThreatScoreResult,
    loc: dict[str, Any],
    *,
    is_fallback: bool,
    obs_available: bool,
) -> bool:
    """Adaptively expand report with a Technical Appendix when context justifies it.

    Routine low-priority incidents without conflicts, fallback diagnostics, or rich
    geographic metadata stay concise on 1 crisp A4 page while preserving their full
    audit record in companion `.meta.json`.
    """
    if response.human_review_required or is_fallback or not obs_available:
        return True
    if response.threat_score >= 40.0:
        return True
    if loc.get("location_status") in {"conflicting", "verified_full", "verified_partial"}:
        return True
    if any(
        t in score_result.human_review_triggers
        for t in ("reported_congestion_or_obstruction", "location_conflict_requires_verification")
    ):
        return True
    return False


_PLAIN_MISSING_LABELS = {
    "event_type": "event type",
    "duration_sec": "duration",
    "detection_confidence": "detection confidence",
    "zone_risk": "zone risk rules",
    "crowd_density": "crowd density",
    "multi_camera_confirmation": "corroboration from other cameras",
    "lighting_risk": "lighting conditions",
}


def _build_evidence_limitations_text(response: AIAnalyzeResponse, score_result: ThreatScoreResult) -> str:
    miss_list = list(score_result.missing_features)
    if miss_list:
        items = [_PLAIN_MISSING_LABELS.get(m, m.replace("_", " ")) for m in miss_list]
        if len(items) == 1:
            joined = items[0]
        elif len(items) == 2:
            joined = f"{items[0]} and {items[1]}"
        else:
            joined = ", ".join(items[:-1]) + f", and {items[-1]}"
        lim_txt = f"Unavailable information: {joined}. Missing information does not mean the area is safe."
    else:
        lim_txt = "All expected contextual information was provided for this event."
    if "ZONE_CONFIG_MISSING" in response.reason_codes:
        lim_txt += " Approved zone risk rules are not configured for this zone."
    if "CROWD_MEASUREMENT_MISSING" in response.reason_codes:
        lim_txt += " Calibrated floor area is unavailable, so track count alone cannot measure crowding."
    return lim_txt


_IST_TZ = timezone(timedelta(hours=5, minutes=30))


def _format_utc_and_ist(value: str | datetime | None) -> str:
    """Format timestamp consistently with full dates in both UTC and IST."""
    if value is None:
        return "Not provided"
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return "Not provided"
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return raw
    else:
        dt = value
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt_utc = dt.astimezone(timezone.utc)
    dt_ist = dt.astimezone(_IST_TZ)
    return f"{dt_utc.strftime('%Y-%m-%d %H:%M UTC')} ({dt_ist.strftime('%Y-%m-%d %H:%M IST')})"


def _build_verification_status_text(
    *,
    obs_available: bool,
    score_result: ThreatScoreResult,
    loc: dict[str, Any],
) -> str:
    """Summarize CV-reported, corroborated, and unverified/conflicting status honestly."""
    cv_part = "CV-reported: observations provided" if obs_available else "CV-reported: unavailable"
    mc_c = next((c for c in score_result.contributions if c.feature == "multi_camera_confirmation"), None)
    if mc_c is not None and mc_c.available and mc_c.raw_value:
        corr_part = "Corroborated: multi-camera verified"
    else:
        corr_part = "Corroborated: none (single-camera / unavailable)"

    unv: list[str] = []
    if loc.get("location_status") == "conflicting":
        unv.append("conflicting location metadata")
    if "low_cv_detection_confidence" in score_result.human_review_triggers:
        unv.append("low CV confidence (<60%)")
    if "missing_zone_config" in score_result.human_review_triggers:
        unv.append("unconfigured zone rules")
    if "missing_crowd_measurement" in score_result.human_review_triggers:
        unv.append("missing calibrated area")
    if not obs_available:
        unv.append("missing essential observations")
    unv_part = "Unverified/conflicting: " + (", ".join(unv) if unv else "none flagged beyond missing context")
    return f"{cv_part}  ·  {corr_part}  ·  {unv_part}"


def generate_incident_pdf_bytes(
    response: AIAnalyzeResponse,
    score_result: ThreatScoreResult,
    *,
    verified_location: dict[str, Any] | None = None,
    event_timestamp_iso: str | None = None,
    last_observed_timestamp_iso: str | None = None,
    duration_sec: float | None = None,
    generated_at_utc: str | None = None,
    event_ids: Sequence[str] | None = None,
    evidence_uri: str | None = None,
    evidence_sha256: str | None = None,
    evidence_retrieval_verified: bool = False,
    event_type_override: str | None = None,
    is_synthetic: bool = False,
    redact_sensitive_details: bool = False,
    include_appendix: bool | None = None,
) -> bytes:
    """Render an adaptive-length A4 DRISHTI PDF report and return raw PDF bytes.

    Page 1 always carries all essential operator decision-making information,
    including the actual review reason and key evidence limitations.
    - Routine, low-priority incidents stay concise on 1 crisp A4 page.
    - Review-required, fallback, missing-observation, conflicting, or high-context
      incidents automatically expand with Page 2 (Technical Appendix).
    """
    st = _styles()
    loc = verified_location or {}
    now_dt = datetime.now(timezone.utc)
    now_iso = generated_at_utc or now_dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    assessed_disp = _format_utc_and_ist(generated_at_utc or now_dt)
    detected_disp = _format_utc_and_ist(event_timestamp_iso)
    last_obs_disp = _format_utc_and_ist(last_observed_timestamp_iso)

    ev_c = next((c for c in score_result.contributions if c.feature == "event_type"), None)
    ev_raw = (
        event_type_override.strip()
        if (event_type_override and event_type_override.strip())
        else (str(ev_c.raw_value) if (ev_c is not None and ev_c.raw_value is not None) else None)
    )
    ev_label = (
        EXPERIMENTAL_EMERGENCY_TEMPLATES[ev_raw]["label"]
        if (ev_raw and ev_raw in EXPERIMENTAL_EMERGENCY_TEMPLATES)
        else (natural_event_label(ev_raw).title() if ev_raw else "Unavailable Event")
    )
    dur_c = next((c for c in score_result.contributions if c.feature == "duration_sec"), None)
    eff_dur = (
        duration_sec
        if duration_sec is not None
        else (float(dur_c.raw_value) if (dur_c is not None and isinstance(dur_c.raw_value, (int, float))) else None)
    )
    cv_conf = score_result.cv_detection_confidence
    obs_available = (
        score_result.deduplicated_event_count > 0
        and "MISSING_CV_OBSERVATIONS" not in score_result.reason_codes
    )
    is_fut = bool(ev_raw and ev_raw in FUTURE_EMERGENCY_SYNTHETIC_EVENTS)

    status_label = _review_status_label(response, score_result, ev_raw)
    st_fg, st_bg = STATUS_STYLES[status_label]
    rev_cat = select_review_category(
        human_review_required=response.human_review_required,
        human_review_triggers=score_result.human_review_triggers,
        threat_score=response.threat_score,
        is_future_emergency=is_fut,
        observations_available=obs_available,
    )
    rev_cat_label, _ = REVIEW_CATEGORY_GUIDANCE[rev_cat]

    is_fallback = _is_fallback_response(response)
    fb_code, fb_diag = _extract_fallback_diagnostics(response)

    if is_fallback and response.human_review_required and not score_result.human_review_triggers:
        rev_cat_label = "Narrative fallback verification"

    op_intel = build_operational_intelligence(
        response,
        score_result,
        verified_location=loc,
        event_type_raw=ev_raw,
        duration_sec=eff_dur,
        event_timestamp_iso=event_timestamp_iso,
        last_observed_timestamp_iso=last_observed_timestamp_iso,
        obs_available=obs_available,
        is_fallback=is_fallback,
        evidence_sha256=evidence_sha256,
    )
    show_intel_annex = bool(op_intel.include_intelligence_annex)

    show_appendix = (
        include_appendix
        if include_appendix is not None
        else _should_include_appendix(
            response,
            score_result,
            loc,
            is_fallback=is_fallback,
            obs_available=obs_available,
        ) or show_intel_annex
    )
    resp_hash = hashlib.sha256(json.dumps(response.model_dump(), sort_keys=True).encode("utf-8")).hexdigest()[:24]
    lim_txt = _build_evidence_limitations_text(response, score_result)

    if is_fallback:
        exec_summary, exec_analysis, exec_action = _build_readable_fallback_executive_copy(
            ev_raw=ev_raw,
            eff_dur=eff_dur,
            cv_conf=cv_conf,
            obs_available=obs_available,
            human_review_required=response.human_review_required,
            score_result=score_result,
            loc=loc,
            rev_cat=rev_cat,
        )
    else:
        exec_summary = _soften_summary_for_exec(response.summary)
        exec_analysis = _split_analyst_prose(response.explanation) or (
            "Operational narrative was not returned for this incident."
        )
        exec_action = _clean_recommended_action(response.recommended_review)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=_MARGIN_X,
        rightMargin=_MARGIN_X,
        topMargin=_MARGIN_TOP,
        bottomMargin=_MARGIN_BOT,
        title=f"DRISHTI Incident Intelligence Report - {response.incident_id}",
        author="DRISHTI AI Service",
        subject=f"{ev_label} ({status_label})",
    )

    story: list[Any] = []

    # =========================================================================
    # PAGE 1 — EXECUTIVE INCIDENT REPORT
    # =========================================================================

    # Header Banner
    banner_tbl = Table(
        [
            [
                Paragraph("TEAM NETRAVYUH &nbsp;·&nbsp; DRISHTI", st["banner_kicker"]),
                Paragraph("AI-assisted incident assessment", st["banner_kicker_r"]),
            ],
            [
                Paragraph("Incident Intelligence Report", st["banner_title"]),
                Paragraph(f"Assessed: {_e(assessed_disp)}", st["banner_sub_r"]),
            ],
            [
                Paragraph(
                    "Structured assessment generated from reported observations. "
                    "Human authorization is required for any enforcement decision.",
                    st["banner_sub"],
                ),
                Paragraph(f"Incident: {_e(response.incident_id)}", st["banner_sub_r"]),
            ],
        ],
        colWidths=[_CONTENT_W * 0.66, _CONTENT_W * 0.34],
    )
    banner_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("LINEABOVE", (0, 0), (-1, 0), 1.6, NAVY),
        ("LINEBELOW", (0, -1), (-1, -1), 1.2, NAVY),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, 0), 6.0),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 6.0),
        ("TOPPADDING", (0, 1), (-1, -1), 1.5),
        ("BOTTOMPADDING", (0, 0), (-1, -2), 1.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    story.append(banner_tbl)

    if is_synthetic:
        story.append(Spacer(1, 4))
        synth_tbl = Table(
            [[Paragraph("SYNTHETIC TEST DATA &nbsp;—&nbsp; GENERATED FOR EVALUATION ONLY; NOT A LIVE PRODUCTION INCIDENT", st["synth_txt"])]],
            colWidths=[_CONTENT_W],
        )
        synth_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), SYNTH_BG),
            ("BOX", (0, 0), (-1, -1), 0.75, SYNTH_BORDER),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ]))
        story.append(synth_tbl)

    if op_intel.experimental_banner:
        story.append(Spacer(1, 3))
        exp_tbl = Table(
            [[Paragraph(_e(op_intel.experimental_banner), ParagraphStyle("exptxt", parent=st["synth_txt"], textColor=NAVY))]],
            colWidths=[_CONTENT_W],
        )
        exp_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), STEEL_BG),
            ("BOX", (0, 0), (-1, -1), 1.2, NAVY),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ]))
        story.append(exp_tbl)

    story.append(Spacer(1, 5))

    # Incident Metadata Strip
    cam_disp = str(loc.get("camera_id") or "Unavailable")
    if loc.get("camera_name"):
        cam_disp = f"{loc['camera_name']} ({cam_disp})"
    zone_disp = (
        "Unresolved (conflicting metadata)"
        if loc.get("location_status") == "conflicting"
        else str(loc.get("zone_id") or "Unavailable")
    )
    if loc.get("zone_name") and loc.get("location_status") != "conflicting":
        zone_disp = f"{loc['zone_name']} ({zone_disp})"

    ts_disp = event_timestamp_iso or "Not provided"
    if ts_disp.endswith("+00:00"):
        ts_disp = ts_disp.replace("T", " ").replace("+00:00", " UTC")

    meta_tbl = Table(
        [
            [Paragraph("INCIDENT ID", st["lbl"]), Paragraph("EVENT CLASSIFICATION", st["lbl"]), Paragraph("REPORTED TIMESTAMP", st["lbl"])],
            [Paragraph(_e(response.incident_id), st["val"]), Paragraph(_e(ev_label), st["val"]), Paragraph(_e(ts_disp), st["val"])],
            [Paragraph("CAMERA", st["lbl"]), Paragraph("REPORTED ZONE", st["lbl"]), Paragraph("REVIEW CATEGORY", st["lbl"])],
            [Paragraph(_e(cam_disp), st["body_sm"]), Paragraph(_e(zone_disp), st["body_sm"]), Paragraph(_e(rev_cat_label), st["body_sm"])],
        ],
        colWidths=[_CONTENT_W * 0.36, _CONTENT_W * 0.31, _CONTENT_W * 0.33],
    )
    meta_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
        ("BOX", (0, 0), (-1, -1), 0.65, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 4.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.0),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 5))

    # Review Status Banner — non-colour distinction via border weight, fill, and bold prefix!
    st_reason = _friendly_trigger_summary(response, score_result, is_fallback=is_fallback)
    st_box_w = 0.7 if not response.human_review_required else (2.0 if status_label == "PRIORITY ASSESSMENT" else 1.4)
    st_left_w = 1.2 if not response.human_review_required else (4.2 if status_label == "PRIORITY ASSESSMENT" else 3.2)
    st_prefix = "NO MANDATORY REVIEW" if not response.human_review_required else "HUMAN REVIEW REQUIRED"
    status_tbl = Table(
        [[
            Paragraph(
                f"<b>{_e(status_label)}</b><br/><font size='6.4'>{_e(st_prefix)}</font>",
                ParagraphStyle("stbadge", parent=st["badge_txt"], textColor=NAVY if response.human_review_required else TEXT_DARK),
            ),
            Paragraph(f"<b>Review Requirement:</b> {_e(st_reason)}", st["body_sm"]),
        ]],
        colWidths=[_CONTENT_W * 0.32, _CONTENT_W * 0.68],
    )
    status_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), st_bg),
        ("BOX", (0, 0), (-1, -1), st_box_w, st_fg),
        ("LINEBEFORE", (0, 0), (0, -1), st_left_w, NAVY if response.human_review_required else BORDER),
        ("LINEBEFORE", (1, 0), (1, 0), 0.6, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 5.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
    ]))
    story.append(status_tbl)
    story.append(Spacer(1, 5))

    # Compact secondary 3-metric context bar (Threat Score, Detection Confidence, Duration — no weight coverage!)
    conf_txt = f"{cv_conf * 100:.0f}%" if cv_conf is not None else "N/A"
    dur_txt = f"{eff_dur:g} s" if eff_dur is not None else "N/A"
    kpi_tbl = Table(
        [
            [
                Paragraph("THREAT SCORE (REVIEW PRIORITY)", st["kpi_lbl"]),
                Paragraph("DETECTION CONFIDENCE", st["kpi_lbl"]),
                Paragraph("DURATION", st["kpi_lbl"]),
            ],
            [
                Paragraph(f"<b>{response.threat_score:g} / 100</b>", ParagraphStyle("ksm", fontName="Helvetica-Bold", fontSize=11.5, leading=14.0, textColor=NAVY, alignment=1)),
                Paragraph(f"<b>{_e(conf_txt)}</b>", ParagraphStyle("ksm2", fontName="Helvetica-Bold", fontSize=11.5, leading=14.0, textColor=NAVY, alignment=1)),
                Paragraph(f"<b>{_e(dur_txt)}</b>", ParagraphStyle("ksm3", fontName="Helvetica-Bold", fontSize=11.5, leading=14.0, textColor=NAVY, alignment=1)),
            ],
        ],
        colWidths=[_CONTENT_W * 0.42, _CONTENT_W * 0.31, _CONTENT_W * 0.27],
    )
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
        ("TOPPADDING", (0, 0), (-1, 0), 3.8),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 4.0),
        ("TOPPADDING", (0, 1), (-1, -1), 1.0),
        ("BOTTOMPADDING", (0, 0), (-1, -2), 1.0),
    ]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 8))

    # =========================================================================
    # CENTRAL INTELLIGENCE BRIEFING (primary reading focus of Page 1)
    # =========================================================================
    incident_briefing, surrounding_prose = _build_briefing_and_surrounding(
        exec_summary=exec_summary,
        exec_analysis=exec_analysis,
        response=response,
        score_result=score_result,
        loc=loc,
        obs_available=obs_available,
        zone_disp=zone_disp,
    )
    action_text = _format_recommended_action_with_reason(
        exec_action=exec_action,
        response=response,
        st_reason=st_reason,
    )

    brief_hdr_style = ParagraphStyle("bh", fontName="Helvetica-Bold", fontSize=9.6, leading=12.0, textColor=NAVY)
    brief_body_style = ParagraphStyle("bbp", fontName="Helvetica", fontSize=9.2, leading=13.2, textColor=TEXT_DARK)
    brief_sub_style = ParagraphStyle("bsp", fontName="Helvetica-Bold", fontSize=7.8, leading=9.8, textColor=SLATE_BLUE)

    briefing_tbl = Table(
        [
            [Paragraph("INTELLIGENCE BRIEFING", brief_hdr_style)],
            [Paragraph("INCIDENT BRIEFING", brief_sub_style)],
            [Paragraph(_e(incident_briefing), brief_body_style)],
            [Paragraph("SURROUNDING ASSESSMENT", brief_sub_style)],
            [Paragraph(_e(surrounding_prose), brief_body_style)],
        ],
        colWidths=[_CONTENT_W],
    )
    briefing_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), STEEL_BG),
        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
        ("LINEBEFORE", (0, 0), (0, -1), 3.6, NAVY),
        ("BOX", (0, 0), (-1, -1), 0.65, BORDER),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, SLATE_BLUE),
        ("LINEBELOW", (0, 2), (-1, 2), 0.35, GRID_LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, 0), 5.0),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 4.2),
        ("TOPPADDING", (0, 1), (-1, 1), 6.0),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 1.0),
        ("TOPPADDING", (0, 2), (-1, 2), 1.0),
        ("BOTTOMPADDING", (0, 2), (-1, 2), 6.5),
        ("TOPPADDING", (0, 3), (-1, 3), 6.0),
        ("BOTTOMPADDING", (0, 3), (-1, 3), 1.0),
        ("TOPPADDING", (0, 4), (-1, 4), 1.0),
        ("BOTTOMPADDING", (0, 4), (-1, 4), 7.0),
    ]))
    story.append(briefing_tbl)

    # 3. Recommended Action (part of central briefing decision flow)
    rec_tbl = Table(
        [[Paragraph(_e(action_text), ParagraphStyle("ract", parent=st["body"], fontSize=9.0, leading=12.6))]],
        colWidths=[_CONTENT_W],
    )
    rec_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), st_bg),
        ("LINEBEFORE", (0, 0), (0, -1), 3.4 if response.human_review_required else 1.2, NAVY if response.human_review_required else BORDER),
        ("BOX", (0, 0), (-1, -1), 1.0 if response.human_review_required else 0.5, st_fg),
        ("LEFTPADDING", (0, 0), (-1, -1), 11),
        ("RIGHTPADDING", (0, 0), (-1, -1), 11),
        ("TOPPADDING", (0, 0), (-1, -1), 5.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
    ]))
    story.append(KeepTogether(_section_header("Recommended Action", st, space_before=6.5) + [rec_tbl]))

    # Authorized Evidence Reference (NO raw storage URIs or SHA-256 hashes on Page 1!)
    ev_ids_clean = [str(x).strip() for x in (event_ids or ()) if str(x).strip()]
    ev_id_txt = ", ".join(ev_ids_clean[:4]) + (f" (+{len(ev_ids_clean) - 4} more)" if len(ev_ids_clean) > 4 else "") if ev_ids_clean else "Unavailable"
    if evidence_uri and evidence_uri.strip():
        if evidence_retrieval_verified:
            ev_ref_part = "Available via authorized access"
        else:
            ev_ref_part = "Reference recorded (availability not verified by AI service)"
    else:
        ev_ref_part = "Not provided"
    evidence_line = (
        f"Incident: {response.incident_id} · Event ID(s): {ev_id_txt} · "
        f"Camera: {cam_disp} · Evidence record: {ev_ref_part}"
    )
    timeline_line = (
        f"Detected: {detected_disp} · Last observed: {last_obs_disp} · Assessed: {assessed_disp}"
    )
    verif_line = _build_verification_status_text(
        obs_available=obs_available,
        score_result=score_result,
        loc=loc,
    )

    loc_status = str(loc.get("location_status") or "missing")
    if loc_status == "conflicting":
        loc_ref_txt = "CONFLICTING — " + "; ".join(loc.get("location_conflicts", []))
    elif redact_sensitive_details:
        loc_bits = [_LOC_STATUS_LABELS.get(loc_status, loc_status.replace("_", " ").capitalize())]
        loc_bits.append("Coordinates & street address redacted (distributable copy)")
        if loc.get("facility_name"):
            loc_bits.append(str(loc["facility_name"]))
        loc_ref_txt = " · ".join(loc_bits)
    else:
        loc_bits = [_LOC_STATUS_LABELS.get(loc_status, loc_status.replace("_", " ").capitalize())]
        if "incident_latitude" in loc and "incident_longitude" in loc:
            loc_bits.append(f"Incident GPS: {loc['incident_latitude']}, {loc['incident_longitude']}")
        elif "latitude" in loc and "longitude" in loc:
            loc_bits.append(f"Camera GPS: {loc['latitude']}, {loc['longitude']} (camera only; incident GPS unavailable)")
        else:
            loc_bits.append("GPS unavailable (not fabricated)")
        addr_bits = [str(x) for x in (loc.get("facility_name"), loc.get("street_address"), loc.get("locality")) if x]
        if addr_bits:
            loc_bits.append(", ".join(addr_bits))
        loc_ref_txt = " · ".join(loc_bits)

    ref_lbl_st = ParagraphStyle("rlbl", parent=st["body_sm"], fontSize=7.4, leading=9.6)
    ref_val_st = ParagraphStyle("rval", parent=st["muted"], fontSize=7.2, leading=9.5)
    ref_tbl = Table(
        [
            [Paragraph("<b>Evidence Reference</b>", ref_lbl_st), Paragraph(_e(evidence_line), ref_val_st)],
            [Paragraph("<b>Incident Timeline</b>", ref_lbl_st), Paragraph(_e(timeline_line), ref_val_st)],
            [Paragraph("<b>Verification Status</b>", ref_lbl_st), Paragraph(_e(verif_line), ref_val_st)],
            [Paragraph("<b>Location Reference</b>", ref_lbl_st), Paragraph(_e(loc_ref_txt), ref_val_st)],
            [Paragraph("<b>Evidence Limitations</b>", ref_lbl_st), Paragraph(_e(lim_txt), ref_val_st)],
        ],
        colWidths=[_CONTENT_W * 0.23, _CONTENT_W * 0.77],
    )
    ref_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, GRID_LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 2.8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(Spacer(1, 6))
    story.append(ref_tbl)

    if not show_appendix:
        # Concise 1-page routine layout: calm plain-language footer (all technical metadata stored separately)
        story.append(Spacer(1, 6))
        story.append(
            Paragraph(
                "Technical scoring details, identifiers, hashes, and full audit records are preserved separately in the "
                "access-controlled audit record. Human authorization is required for enforcement decisions; "
                "routine monitoring does not imply mandatory intervention.",
                st["muted"],
            )
        )
    else:
        appendix_page = 3 if show_intel_annex else 2
        story.append(Spacer(1, 4))
        story.append(
            Paragraph(
                (
                    "Operational Intelligence Annex continues on Page 2; technical scoring and audit record follow on Page 3."
                    if show_intel_annex
                    else f"Full technical scoring breakdown, system diagnostics, and audit record follow in the Technical Appendix (Page {appendix_page})."
                ),
                st["muted"],
            )
        )

        # =====================================================================
        # OPTIONAL PAGE 2 — OPERATIONAL INTELLIGENCE ANNEX (complex/significant)
        # =====================================================================
        if show_intel_annex:
            story.append(PageBreak())
            annex_hdr = Table(
                [[
                    Paragraph(f"Operational Intelligence Annex &nbsp;·&nbsp; Incident {_e(response.incident_id)}", st["mini_title"]),
                    Paragraph("AI-assisted incident assessment", st["mini_sub"]),
                ]],
                colWidths=[_CONTENT_W * 0.65, _CONTENT_W * 0.35],
            )
            annex_hdr.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), STEEL_BG),
                ("LINEABOVE", (0, 0), (-1, 0), 1.4, NAVY),
                ("LINEBELOW", (0, -1), (-1, -1), 1.0, NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                ("TOPPADDING", (0, 0), (-1, -1), 6.0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6.0),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]))
            story.append(annex_hdr)
            if op_intel.experimental_banner:
                story.append(Spacer(1, 3.5))
                exp_t2 = Table(
                    [[Paragraph(_e(op_intel.experimental_banner), ParagraphStyle("exptxt2", parent=st["synth_txt"], textColor=NAVY))]],
                    colWidths=[_CONTENT_W],
                )
                exp_t2.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), STEEL_BG),
                    ("BOX", (0, 0), (-1, -1), 1.2, NAVY),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.0),
                ]))
                story.append(exp_t2)

            story.extend(_section_header("Operational Classification & Critical Infrastructure Relevance", st, space_before=9.0))
            cls_tbl = Table(
                [
                    [Paragraph("<b>Operational Tier</b>", st["body_sm"]), Paragraph(_e(op_intel.operational_tier), st["body_bold"])],
                    [Paragraph("<b>Executive Significance</b>", st["body_sm"]), Paragraph(_e(op_intel.executive_significance), st["body_sm"])],
                    [Paragraph("<b>Critical Infrastructure</b>", st["body_sm"]), Paragraph(_e(op_intel.critical_infra_relevance), st["body_sm"])],
                ],
                colWidths=[_CONTENT_W * 0.25, _CONTENT_W * 0.75],
            )
            cls_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), STEEL_BG),
                ("BOX", (0, 0), (-1, -1), 0.55, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 4.0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4.0),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(cls_tbl)

            # Six-Domain Operational Impact Matrix
            dom_labels = {
                "public_safety": "Public safety",
                "essential_service_continuity": "Essential service continuity",
                "facility_operations": "Facility operations",
                "pedestrian_and_traffic_movement": "Pedestrian & traffic movement",
                "emergency_access_and_egress": "Emergency access & egress",
                "nearby_infrastructure": "Nearby infrastructure",
            }
            dom_rows: list[list[Any]] = [[
                Paragraph("Operational Domain", st["tbl_hdr"]),
                Paragraph("Evidence-Grounded Assessment", st["tbl_hdr"]),
            ]]
            for d_key, d_lbl in dom_labels.items():
                dom_rows.append([
                    Paragraph(f"<b>{_e(d_lbl)}</b>", st["body_sm"]),
                    Paragraph(_e(op_intel.domain_impacts.get(d_key, "Unavailable (not reported).")), st["body_sm"]),
                ])
            dom_tbl = Table(dom_rows, colWidths=[_CONTENT_W * 0.30, _CONTENT_W * 0.70], repeatRows=1)
            dom_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), STEEL_BG),
                ("LINEBELOW", (0, 0), (-1, 0), 0.9, NAVY),
                ("BOX", (0, 0), (-1, -1), 0.55, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT_BG]),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 3.6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(KeepTogether(_section_header("Six-Domain Operational Impact Assessment", st, space_before=9.0) + [dom_tbl]))

            # Four-Tier Evidence Separation
            epi_rows = [
                [Paragraph("<b>Confirmed Facts</b>", st["body_sm"]), Paragraph(_e(" ".join(op_intel.confirmed_facts)), st["body_sm"])],
                [Paragraph("<b>CV-Reported Observations</b>", st["body_sm"]), Paragraph(_e(" ".join(op_intel.cv_reported_observations)), st["body_sm"])],
                [Paragraph("<b>Analytical Assessments</b>", st["body_sm"]), Paragraph(_e(" ".join(op_intel.analytical_assessments)), st["body_sm"])],
                [Paragraph("<b>Conditional Consequences</b>", st["body_sm"]), Paragraph(_e(" ".join(op_intel.conditional_consequences)), st["body_sm"])],
            ]
            epi_tbl = Table(epi_rows, colWidths=[_CONTENT_W * 0.27, _CONTENT_W * 0.73])
            epi_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 0.55, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 3.6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(KeepTogether(_section_header("Evidence Separation (Facts vs Observations vs Assessment)", st, space_before=9.0) + [epi_tbl]))

            # Progression, Corroboration & Key Intelligence Gaps
            gaps_txt = "; ".join(op_intel.intelligence_gaps) + "." if op_intel.intelligence_gaps else "None flagged."
            ctx_tbl = Table(
                [
                    [Paragraph("<b>Progression & Persistence</b>", st["body_sm"]), Paragraph(_e(op_intel.progression_status), st["body_sm"])],
                    [Paragraph("<b>Corroboration & Conflicts</b>", st["body_sm"]), Paragraph(_e(op_intel.corroboration_summary), st["body_sm"])],
                    [Paragraph("<b>Key Intelligence Gaps</b>", st["body_sm"]), Paragraph(_e(gaps_txt), st["body_sm"])],
                    [Paragraph("<b>Authorized Procedure</b>", st["body_sm"]), Paragraph(_e(op_intel.authorized_procedure_note), st["body_sm"])],
                ],
                colWidths=[_CONTENT_W * 0.27, _CONTENT_W * 0.73],
            )
            ctx_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 0.55, BORDER),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 3.6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(KeepTogether(_section_header("Progression, Corroboration & Decision Requirements", st, space_before=9.0) + [ctx_tbl]))

        # =====================================================================
        # TECHNICAL SCORING & AUDIT APPENDIX (Page 2 or Page 3)
        # =====================================================================
        story.append(PageBreak())

        mini_hdr = Table(
            [[
                Paragraph(f"Technical Appendix &nbsp;·&nbsp; Incident {_e(response.incident_id)}", st["mini_title"]),
                Paragraph("AI-assisted incident assessment", st["mini_sub"]),
            ]],
            colWidths=[_CONTENT_W * 0.65, _CONTENT_W * 0.35],
        )
        mini_hdr.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), STEEL_BG),
            ("LINEABOVE", (0, 0), (-1, 0), 1.4, NAVY),
            ("LINEBELOW", (0, -1), (-1, -1), 1.0, NAVY),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 6.0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6.0),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(mini_hdr)

        if is_synthetic:
            story.append(Spacer(1, 4))
            synth_tbl2 = Table(
                [[Paragraph("SYNTHETIC TEST DATA &nbsp;—&nbsp; TECHNICAL RECORD FOR EVALUATION ONLY", st["synth_txt"])]],
                colWidths=[_CONTENT_W],
            )
            synth_tbl2.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), SYNTH_BG),
                ("BOX", (0, 0), (-1, -1), 0.75, SYNTH_BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]))
            story.append(synth_tbl2)

        # Evidence Limitations (expanded appendix copy)
        story.extend(_section_header("Evidence Limitations", st, space_before=12))
        story.append(Paragraph(_e(lim_txt), st["body"]))

        # Technical Scoring Breakdown
        feat_labels = {
            "event_type": "Event type",
            "duration_sec": "Duration",
            "zone_risk": "Zone sensitivity",
            "multi_camera_confirmation": "Camera corroboration",
            "lighting_risk": "Lighting context",
            "crowd_density": "Crowd density",
        }
        score_rows: list[list[Any]] = [[
            Paragraph("Scoring Factor", st["tbl_hdr"]),
            Paragraph("Observed Value", st["tbl_hdr"]),
            Paragraph("Norm.", st["tbl_hdr_r"]),
            Paragraph("Max Pts", st["tbl_hdr_r"]),
            Paragraph("Awarded", st["tbl_hdr_r"]),
            Paragraph("Status", st["tbl_hdr"]),
        ]]
        if score_result.contributions:
            for c in score_result.contributions:
                raw_v = "Unavailable" if not c.available else (str(c.raw_value) if c.raw_value is not None else "0")
                norm_v = "—" if c.normalized_value is None else f"{c.normalized_value:.3f}"
                st_v = "Observed" if c.available else "Missing"
                score_rows.append([
                    Paragraph(_e(feat_labels.get(c.feature, c.feature)), st["body_sm"]),
                    Paragraph(_e(raw_v), st["body_sm"]),
                    Paragraph(norm_v, st["tbl_num"]),
                    Paragraph(f"{c.weight_max:g}", st["tbl_num"]),
                    Paragraph(f"{c.weighted_points:g}", st["tbl_num"]),
                    Paragraph(st_v, st["body_sm"]),
                ])
            score_rows.append([
                Paragraph("<b>TOTAL REVIEW PRIORITY</b>", st["body_bold"]),
                Paragraph(f"Weight coverage: {score_result.analysis_completeness_score:.0%}", st["body_sm"]),
                Paragraph("—", st["tbl_num"]),
                Paragraph("100", st["tbl_num_b"]),
                Paragraph(f"{response.threat_score:g}", st["tbl_num_b"]),
                Paragraph("<b>Bounded</b>", st["body_sm"]),
            ])
        else:
            score_rows.append([
                Paragraph("No CV observations", st["body_sm"]),
                Paragraph("Unavailable", st["body_sm"]),
                Paragraph("—", st["tbl_num"]),
                Paragraph("100", st["tbl_num"]),
                Paragraph("0", st["tbl_num"]),
                Paragraph("Missing", st["body_sm"]),
            ])

        score_tbl = Table(
            score_rows,
            colWidths=[_CONTENT_W * 0.25, _CONTENT_W * 0.25, _CONTENT_W * 0.11, _CONTENT_W * 0.12, _CONTENT_W * 0.12, _CONTENT_W * 0.15],
            repeatRows=1,
        )
        ts_cmds = [
            ("BACKGROUND", (0, 0), (-1, 0), STEEL_BG),
            ("LINEBELOW", (0, 0), (-1, 0), 0.9, NAVY),
            ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 4.8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.8),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]
        for r_i in range(1, len(score_rows) - (1 if score_result.contributions else 0)):
            if r_i % 2 == 0:
                ts_cmds.append(("BACKGROUND", (0, r_i), (-1, r_i), LIGHT_BG))
        if score_result.contributions:
            ts_cmds.append(("BACKGROUND", (0, -1), (-1, -1), STEEL_BG))
            ts_cmds.append(("LINEABOVE", (0, -1), (-1, -1), 0.9, NAVY))
        score_tbl.setStyle(TableStyle(ts_cmds))
        story.append(KeepTogether(_section_header("Technical Scoring Breakdown", st, space_before=14) + [score_tbl]))
        story.append(Spacer(1, 4))
        story.append(
            Paragraph(
                f"Note: Deterministic review-priority score computed under provisional policy {_e(score_result.policy_version)}. "
                "Missing factors contribute 0 points and are NOT renormalized upward to inflate priority.",
                st["muted"],
            )
        )

        # Audit Information & Diagnostics
        rc_txt = ", ".join(response.reason_codes) if response.reason_codes else "None"
        narr_source = "Deterministic fallback (validated narrative unavailable)" if is_fallback else "Validated LLM narrative"
        diag_txt = f"{fb_code} — {fb_diag}" if (fb_code and fb_diag) else (fb_code or fb_diag or "None")
        det_note = _extract_section_from_text(
            response.explanation,
            "Detector status:",
            ("Surrounding impact:", "Review-priority calculation"),
        ) or "Not specified"
        data_class = "Synthetic test data (evaluation sample)" if is_synthetic else "Operational input"

        raw_ev_ref = (
            "Redacted (distributable copy)"
            if redact_sensitive_details
            else (evidence_uri.strip() if (evidence_uri and evidence_uri.strip()) else "Not provided")
        )
        ev_hash_disp = (
            f"sha256:{evidence_sha256.strip()[:16]}…"
            if (evidence_sha256 and evidence_sha256.strip())
            else "Not provided"
        )
        audit_rows = [
            [Paragraph("<b>Model</b>", st["body_sm"]), Paragraph(_e(response.model_name), st["body_sm"]), Paragraph("<b>Prompt / Policy</b>", st["body_sm"]), Paragraph(_e(f"{response.system_prompt_version} / {score_result.policy_version}"), st["body_sm"])],
            [Paragraph("<b>Narrative Source</b>", st["body_sm"]), Paragraph(_e(narr_source), st["body_sm"]), Paragraph("<b>Diagnostic Code</b>", st["body_sm"]), Paragraph(_e(diag_txt), st["body_sm"])],
            [Paragraph("<b>Analysis Confidence</b>", st["body_sm"]), Paragraph(f"{response.confidence:.4f}", st["body_sm"]), Paragraph("<b>Calibrated Prob.</b>", st["body_sm"]), Paragraph("False (provisional heuristic)", st["body_sm"])],
            [Paragraph("<b>Detector Capability</b>", st["body_sm"]), Paragraph(_e(det_note), st["body_sm"]), Paragraph("<b>Data Classification</b>", st["body_sm"]), Paragraph(_e(data_class), st["body_sm"])],
            [Paragraph("<b>Generated (UTC)</b>", st["body_sm"]), Paragraph(_e(now_iso), st["body_sm"]), Paragraph("<b>Human Review Flag</b>", st["body_sm"]), Paragraph(str(response.human_review_required), st["body_sm"])],
            [Paragraph("<b>Response / Evidence Hash</b>", st["body_sm"]), Paragraph(_e(f"resp:{resp_hash}…  |  ev:{ev_hash_disp}"), st["body_sm"]), Paragraph("", st["body_sm"]), Paragraph("", st["body_sm"])],
            [Paragraph("<b>Evidence Storage Ref</b>", st["body_sm"]), Paragraph(_e(raw_ev_ref), st["body_sm"]), Paragraph("", st["body_sm"]), Paragraph("", st["body_sm"])],
            [Paragraph("<b>Internal Reason Codes</b>", st["body_sm"]), Paragraph(_e(rc_txt), st["body_sm"]), Paragraph("", st["body_sm"]), Paragraph("", st["body_sm"])],
        ]
        audit_tbl = Table(
            audit_rows,
            colWidths=[_CONTENT_W * 0.23, _CONTENT_W * 0.27, _CONTENT_W * 0.20, _CONTENT_W * 0.30],
        )
        audit_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
            ("BACKGROUND", (2, 0), (2, 4), LIGHT_BG),
            ("SPAN", (1, 5), (3, 5)),
            ("SPAN", (1, 6), (3, 6)),
            ("SPAN", (1, 7), (3, 7)),
            ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, GRID_LINE),
            ("LEFTPADDING", (0, 0), (-1, -1), 6.5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6.5),
            ("TOPPADDING", (0, 0), (-1, -1), 4.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(KeepTogether(_section_header("Audit Information & Diagnostics", st, space_before=14) + [audit_tbl]))

        # Safeguards & Interpretation Notice
        notice_tbl = Table(
            [[Paragraph(
                "<b>Operational Safeguards:</b> This report is an AI-assisted incident assessment designed strictly for "
                "human situational awareness. It does not infer identity, intent, or criminal liability, does not authorize "
                "automated dispatch or enforcement, and does not fabricate unavailable coordinates, facilities, or measurements. "
                "Routine monitoring items do not imply mandatory human intervention. Scores reflect uncalibrated review priority "
                "only and must not be interpreted as probabilities of danger.",
                st["body_sm"],
            )]],
            colWidths=[_CONTENT_W],
        )
        notice_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), STEEL_BG),
            ("BOX", (0, 0), (-1, -1), 0.55, BORDER),
            ("LINEBEFORE", (0, 0), (0, -1), 3.0, NAVY),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 7.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7.5),
        ]))
        story.append(KeepTogether(_section_header("Safeguards & Interpretation Notice", st, space_before=14) + [notice_tbl]))

    def _canvas_factory(*args: Any, **kwargs: Any) -> _NumberedCanvas:
        return _NumberedCanvas(*args, incident_id=response.incident_id, is_synthetic=is_synthetic, **kwargs)

    doc.build(story, canvasmaker=_canvas_factory)
    return buf.getvalue()
