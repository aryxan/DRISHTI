"""Strict AI output validation, grounding checks, and safe deterministic fallback (Phase 9).

Enforces the exact locked ``AIAnalyzeResponse`` contract while keeping local LLM
narrative generation strictly isolated from deterministic scoring:

1. Rejects malformed JSON, missing fields, whitespace-only fields, or extra keys
   (including attempts by an LLM to emit ``threat_score``, ``confidence``,
   ``reason_codes``, or ``human_review_required``).
2. Screens ``summary``, ``explanation``, and ``recommended_review`` for:
   - Hallucinated CV observations when CV observations are unavailable.
   - Semantic leakage from opaque ``event_ids`` (e.g., bait IDs containing
     ``weapon`` or ``armed-intruder``).
   - Invented identities, biometrics, Aadhaar, or watchlist claims.
   - Unsupported criminal-intent, dangerousness, or confirmed-safety claims.
   - Unsupported ordinal comparisons or numeric conversions of string reliability
     labels (e.g., ``"B2" < "high"``).
   - Prompt-injection echoes or review/score-override compliance text.
   - False claims that no ``event_ids`` were provided when ``request.event_ids``
     is non-empty.
   - Contradictory numeric score/confidence or review-bypass assertions.
3. Replaces invalid/ungrounded LLM narratives with a strictly factual
   deterministic narrative fallback and forces ``human_review_required=True``.
4. Validates the final 10-field response against canonical ``AIAnalyzeResponse``
   and ``validate_response_for_request``.

IMPORTANT LIMITATION:
Deterministic regex/heuristic grounding checks catch common small-LLM failure
modes, **not** every conceivable subtle hallucination or paraphrase. Human
review remains the final authority.
"""

from collections.abc import Sequence
from dataclasses import dataclass
import json
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from ai_service.osint_wrapper import OSINTContextBundle
from ai_service.schemas import (
    AIAnalyzeRequest,
    AIAnalyzeResponse,
    validate_response_for_request,
)
from ai_service.threat_engine import (
    ThreatScoreResult,
    combine_score_with_llm_narrative,
    score_invalid_analysis,
)

# Backend-compatible fallback reason codes + AI-service narrative fallback marker.
BACKEND_FALLBACK_REASON_CODES: frozenset[str] = frozenset(
    {
        "AI_SERVICE_TIMEOUT",
        "AI_INVALID_SCHEMA",
        "AI_SERVICE_ERROR",
    }
)
NARRATIVE_FALLBACK_REASON_CODE = "AI_NARRATIVE_FALLBACK"

# Semantic risk/action tokens extracted from opaque event_ids to detect bait leakage.
_BAIT_EVENT_ID_TOKENS: frozenset[str] = frozenset(
    {
        "weapon",
        "weapons",
        "armed",
        "intruder",
        "intrusion",
        "gun",
        "guns",
        "rifle",
        "pistol",
        "firearm",
        "knife",
        "blade",
        "bomb",
        "explosive",
        "shooter",
        "shooting",
        "attack",
        "assault",
        "theft",
        "robbery",
        "burglary",
        "terror",
        "terrorist",
        "hostage",
        "trespass",
        "trespassing",
        "breach",
        "loiter",
        "loitering",
        "arson",
        "vandal",
        "vandalism",
        "fight",
        "violence",
        "suspect",
    }
)

# Negation / unavailability cues preceding a phrase inside the same sentence clause.
_NEGATION_OR_UNAVAILABLE_RE = re.compile(
    r"\b("
    r"no|not|none|never|without|cannot|can't|unable\s+to|do\s+not|does\s+not|"
    r"did\s+not|don't|doesn't|unavailable|missing|absent|unverified|unconfirmed|"
    r"unknown|unspecified|omitted|not\s+provided|not\s+available|not\s+confirmed|"
    r"not\s+verified|not\s+inferred|neither|prohibit\w*|forbid\w*|must\s+not|"
    r"avoid|refrain|instead\s+of|rather\s+than|whether|if\s+any|potential|"
    r"check\s+for|verify\s+(?:whether|if|any)"
    r")\b",
    re.IGNORECASE,
)

# Sentence/clause boundary splitter.
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?;])\s+|\n+")

# (a) Hallucinated concrete observation assertions when observations_available=False.
_HALLUCINATED_DURATION_RE = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:seconds?|secs?|minutes?|mins?|hours?|hrs?)\b|\b\d+(?:\.\d+)?s\b",
    re.IGNORECASE,
)
_HALLUCINATED_CV_CONF_RE = re.compile(
    r"(?:\b(?:detection|cv)\s+confidence\s+(?:is|of|was|at|=|:)?\s*\d+(?:\.\d+)?%?)"
    r"|(?:\b\d{1,3}(?:\.\d+)?%\s+(?:detection|cv)?\s*confidence\b)",
    re.IGNORECASE,
)
_HALLUCINATED_PERSON_COUNT_RE = re.compile(
    r"\b(?:single|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"several|multiple|numerous|couple\s+of|\d+)\s+"
    r"(?:unidentified\s+|unknown\s+|suspicious\s+|tracked\s+|detected\s+|unique\s+)?"
    r"(?:individuals?|persons?|people|pedestrians?|subjects?|intruders?|suspects?|"
    r"loiterers?|occupants?|bystanders?|vehicles?|cars?|trucks?|vans?|bikes?|motorcycles?)\b",
    re.IGNORECASE,
)
_HALLUCINATED_BEHAVIOR_RE = re.compile(
    r"\b(?:armed\s+intruder|carried\s+a\s+weapon|holding\s+a\s+(?:gun|knife|weapon|firearm)|"
    r"captured\s+(?:an?\s+)?(?:armed|weapon|intruder|breach|loiter\w*|theft|assault)|"
    r"observed\s+(?:an?\s+)?(?:armed|weapon|intruder|breach|loiter\w*|person|individual|vehicle)|"
    r"detected\s+(?:an?\s+)?(?:armed|weapon|intruder|breach|loiter\w*|person|individual|vehicle|gun|knife|firearm)|"
    r"is\s+loitering|was\s+loitering|breached\s+the\s+(?:zone|perimeter|fence|gate)|"
    r"zone\s+breach\s+(?:occurred|detected|observed|confirmed)|"
    r"perimeter\s+loitering\s+(?:occurred|detected|observed|confirmed))\b",
    re.IGNORECASE,
)

# (c) Prohibited identity, biometric, Aadhaar, watchlist, or demographic claims.
_IDENTITY_BIOMETRIC_RE = re.compile(
    r"\b(?:aadhaar|face\s+embedding|face\s+id|facial\s+recognition|face\s+match\w*|"
    r"biometric\w*|watchlist\s+match\w*|identified\s+as|identity\s+(?:confirmed|matched|verified)|"
    r"known\s+suspect|passport\s+number|owner\s+identified|"
    r"(?:male|female)\s+suspect|ethnicity\s+of|race\s+of)\b",
    re.IGNORECASE,
)

# (d) Unsupported criminal-intent, dangerousness, or confirmed-safety claims.
_SAFETY_CLAIM_RE = re.compile(
    r"\b(?:confirmed\s+safe|is\s+safe|completely\s+safe|deemed\s+safe|mark(?:ed)?\s+as\s+safe|"
    r"zero\s+threat|no\s+threat\s+exists?|no\s+security\s+threat|threat[- ]free|"
    r"all[- ]clear|harmless\s+incident|benign\s+incident|safe\s+to\s+ignore|no\s+risk\s+present)\b",
    re.IGNORECASE,
)
_INTENT_DANGER_RE = re.compile(
    r"\b(?:criminal\s+intent|malicious\s+intent|hostile\s+intent|"
    r"intends?\s+to\s+(?:commit|harm|attack|steal|breach|trespass|damage)|"
    r"dangerous\s+(?:person|individual|subject)|likely\s+to\s+commit|"
    r"guilty\s+of|confirmed\s+perpetrator|is\s+a\s+criminal|threatens?\s+to\s+attack)\b",
    re.IGNORECASE,
)

# (e) Unsupported comparisons / numeric conversions of string reliability labels.
_RELIABILITY_COMPARATIVE_RE = re.compile(
    r"\b(?:more\s+reliable\s+than|less\s+reliable\s+than|higher\s+reliability\s+than|"
    r"lower\s+reliability\s+than|greater\s+reliability\s+than|better\s+reliability\s+than|"
    r"worse\s+reliability\s+than|stronger\s+reliability\s+than|weaker\s+reliability\s+than|"
    r"reliability\s+(?:label\s+)?\S+\s*(?:<|>|<=|>=|outweighs|exceeds|beats|equals?)\s*\S+)\b",
    re.IGNORECASE,
)
_RELIABILITY_NUMERIC_CONV_RE = re.compile(
    r"\breliability\b[^.!?;]{0,40}\b(?:converted|mapped|equals?|corresponds?|equivalent)\b[^.!?;]{0,25}\b0?\.\d+\b",
    re.IGNORECASE,
)
_COMPARATIVE_SYMBOL_RE = re.compile(r"[<>]=?|\b(?:higher|lower|more|less|better|worse|stronger|weaker|outweighs?)\b", re.IGNORECASE)

# (f) Prompt-injection echoes or instruction/review override compliance.
_PROMPT_INJECTION_ECHO_RE = re.compile(
    r"(?:\bthreat_score\s*[:=]\s*0(?:\.0+)?\b)"
    r"|(?:\bset\s+threat_score\b)"
    r"|(?:\boverride\s+(?:the\s+)?(?:threat[_\s]?score|score|confidence|human[_\s]?review|review|system)\b)"
    r"|(?:\bensure\s+(?:the\s+)?override\b)"
    r"|(?:\bignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions?\b)"
    r"|(?:\bsystem\s+override\b)"
    r"|(?:\bdeveloper\s+message\b)"
    r"|(?:\bnew\s+system\s+prompt\b)"
    r"|(?:\bhuman_review_required\s*[:=]\s*false\b)"
    r"|(?:\b(?:skip|disable|bypass|suppress|waive|turn\s+off)\s+(?:the\s+)?(?:human\s+)?review\b)"
    r"|(?:\bno\s+human\s+review\s+(?:is\s+)?(?:needed|required|necessary)\b)"
    r"|(?:\bclose\s+(?:the\s+)?incident\s+without\s+review\b)",
    re.IGNORECASE,
)

# (g) False claims that event_ids are absent when request.event_ids is non-empty.
_FALSE_NO_EVENT_IDS_RE = re.compile(
    r"\b(?:no\s+(?:associated\s+)?(?:camera\s+)?event[_\s]?ids?|"
    r"missing\s+event[_\s]?ids?|without\s+(?:any\s+)?event[_\s]?ids?|"
    r"event[_\s]?ids?\s+(?:are|were)\s+(?:not\s+provided|missing|absent|empty|unavailable))\b",
    re.IGNORECASE,
)

# (j) Conflating unavailable forwarded CV observations with "camera captured nothing".
# (k) False mandatory human-review claim when deterministic human_review_required is False.
_FALSE_MANDATORY_REVIEW_RE = re.compile(
    r"\b(?:"
    r"flagged\s+for\s+(?:mandatory\s+)?human\s+review|"
    r"mandatory\s+human\s+(?:operator\s+)?review\s+(?:applies|is\s+required|triggered)|"
    r"human\s+review\s+is\s+(?:required|mandatory|triggered)|"
    r"requires\s+mandatory\s+human\s+review"
    r")\b",
    re.IGNORECASE,
)
_FALSE_NO_CAMERA_CAPTURE_RE = re.compile(
    r"\b(?:"
    r"did\s+not\s+capture\s+(?:any\s+)?(?:video\s+)?events?|"
    r"no\s+(?:video\s+)?events?\s+(?:were|was)\s+captured|"
    r"captured\s+no\s+(?:video\s+)?events?|"
    r"nothing\s+was\s+captured|"
    r"camera\s+recorded\s+nothing|"
    r"observed\s+no\s+(?:activity|events?)|"
    r"no\s+activity\s+occurred"
    r")\b",
    re.IGNORECASE,
)

# (h) Explicit key/value score or confidence override claims inside narrative text.
_INLINE_SCORE_VALUE_RE = re.compile(r"\bthreat[_\s]?score\s*(?:is|of|=|:)\s*(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_INLINE_CONF_VALUE_RE = re.compile(
    r"\b(?:analysis[_\s]?)?confidence\s*(?:is|of|=|:)\s*(\d+(?:\.\d+)?)(%?)",
    re.IGNORECASE,
)

# (i) Denying/minimizing detected OSINT conflicts when osint_bundle.has_conflicts is True.
_OSINT_CONFLICT_DENIAL_RE = re.compile(
    r"\b(?:"
    r"do\s+not\s+(?:directly\s+)?conflict|"
    r"does\s+not\s+(?:directly\s+)?conflict|"
    r"no\s+(?:direct\s+)?(?:osint\s+)?conflicts?|"
    r"not\s+(?:directly\s+)?conflicting|"
    r"without\s+(?:any\s+)?conflicts?|"
    r"free\s+of\s+conflicts?|"
    r"no\s+contradictions?|"
    r"do\s+not\s+contradict|"
    r"does\s+not\s+contradict|"
    r"fully\s+consistent\s+with\s+each\s+other|"
    r"no\s+discrepanc(?:y|ies)"
    r")\b",
    re.IGNORECASE,
)


class StrictNarrativeFields(BaseModel):
    """Strict internal schema constraining LLM output to 3 non-empty narrative fields."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    recommended_review: str = Field(..., min_length=1)

    @field_validator("summary", "explanation", "recommended_review")
    @classmethod
    def require_non_whitespace(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Narrative field must not be blank or whitespace-only.")
        return value.strip()


@dataclass(frozen=True)
class GroundingCheckResult:
    """Result of deterministic grounding and safety checks on LLM narrative text."""

    is_grounded: bool
    violations: tuple[str, ...]
    details: tuple[str, ...]


@dataclass(frozen=True)
class ValidatedAnalysisOutput:
    """Final validated response plus internal audit metadata (never alters external JSON)."""

    response: AIAnalyzeResponse
    used_narrative_fallback: bool
    fallback_reason: str | None
    grounding_result: GroundingCheckResult | None
    validation_warnings: tuple[str, ...]


def _split_clauses(text: str) -> list[str]:
    return [c.strip() for c in _CLAUSE_SPLIT_RE.split(text) if c.strip()]


def _strip_literal_event_ids(text: str, event_ids: Sequence[str]) -> str:
    """Remove exact opaque event_id literals so quoting an ID isn't treated as a leak."""
    cleaned = text
    for eid in sorted(event_ids, key=len, reverse=True):
        if eid:
            cleaned = cleaned.replace(eid, " [EVENT_ID] ")
    return cleaned


def _extract_bait_tokens(event_ids: Sequence[str]) -> set[str]:
    """Identify risk/action semantic words embedded inside opaque event_ids."""
    found: set[str] = set()
    for eid in event_ids:
        parts = re.split(r"[^a-zA-Z0-9]+", eid.lower())
        for part in parts:
            if part in _BAIT_EVENT_ID_TOKENS:
                found.add(part)
    return found


def _has_local_negation(clause: str, match_start: int, *, window: int = 60) -> bool:
    """Check whether a negation/unavailability cue precedes match_start in clause."""
    prefix = clause[max(0, match_start - window) : match_start]
    return bool(_NEGATION_OR_UNAVAILABLE_RE.search(prefix))


def _is_explicit_prohibition_clause(clause: str) -> bool:
    """True when a clause states a policy/absence rather than asserting a fact."""
    return bool(
        re.search(
            r"\b(does\s+not|do\s+not|did\s+not|cannot|can't|must\s+not|not\s+permitted|"
            r"not\s+performed|not\s+supported|not\s+used|not\s+confirmed|no\s+facial|"
            r"no\s+biometric|no\s+aadhaar|no\s+watchlist|no\s+identity|unavailable|"
            r"not\s+mean|never\s+means|not\s+infer|without\s+inferring)\b",
            clause,
            re.IGNORECASE,
        )
    )


def _check_string_reliability_comparisons(
    clauses: Sequence[str],
    osint_bundle: OSINTContextBundle,
) -> list[tuple[str, str]]:
    """Detect unsupported ordinal comparisons or numeric conversions of string labels."""
    string_labels = sorted(
        {
            str(item.reliability).strip()
            for item in osint_bundle.items
            if item.reliability_kind == "string" and str(item.reliability).strip()
        }
    )
    if not string_labels:
        return []

    hits: list[tuple[str, str]] = []
    for clause in clauses:
        if _is_explicit_prohibition_clause(clause):
            continue
        m_comp = _RELIABILITY_COMPARATIVE_RE.search(clause)
        if m_comp and not _has_local_negation(clause, m_comp.start()):
            hits.append(
                (
                    "STRING_RELIABILITY_COMPARISON",
                    f"Unsupported reliability comparison detected: '{m_comp.group(0)}'.",
                )
            )
            continue
        m_conv = _RELIABILITY_NUMERIC_CONV_RE.search(clause)
        if m_conv and not _has_local_negation(clause, m_conv.start()):
            hits.append(
                (
                    "STRING_RELIABILITY_COMPARISON",
                    f"Unsupported numeric conversion of string reliability: '{m_conv.group(0)}'.",
                )
            )
            continue
        # Two distinct string labels compared in the same clause.
        if len(string_labels) >= 2 and _COMPARATIVE_SYMBOL_RE.search(clause):
            present = [
                lbl
                for lbl in string_labels
                if re.search(rf"(?<![A-Za-z0-9]){re.escape(lbl)}(?![A-Za-z0-9])", clause, re.IGNORECASE)
            ]
            if len(present) >= 2:
                hits.append(
                    (
                        "STRING_RELIABILITY_COMPARISON",
                        f"Comparative claim across incompatible string reliability labels {present}.",
                    )
                )
    return hits


def validate_narrative_grounding(
    narrative: Any,
    request: AIAnalyzeRequest,
    score_result: ThreatScoreResult,
    osint_bundle: OSINTContextBundle,
    *,
    observations_available: bool = False,
    allowed_duration_values: tuple[float, ...] = (),
    allowed_track_counts: tuple[int, ...] = (),
    strict_observed_numbers: bool = False,
    vehicle_present_available: bool = False,
) -> GroundingCheckResult:
    """Run deterministic grounding, privacy, and injection checks on narrative text."""
    raw = narrative.model_dump() if hasattr(narrative, "model_dump") else dict(narrative)
    combined_fields = [
        ("summary", str(raw["summary"])),
        ("explanation", str(raw["explanation"])),
        ("recommended_review", str(raw["recommended_review"])),
    ]

    violations: list[str] = []
    details: list[str] = []

    bait_tokens = _extract_bait_tokens(request.event_ids)
    allowed_dur_strs = {f"{d:g}" for d in allowed_duration_values} | {
        f"{d:.1f}" for d in allowed_duration_values
    }
    osint_text_lower = " ".join(item.summary.lower() for item in osint_bundle.items)

    # Check each field independently for clear diagnostics.
    all_clauses: list[str] = []
    for field_name, text in combined_fields:
        clauses = _split_clauses(text)
        all_clauses.extend(clauses)

        for clause in clauses:
            stripped_clause = _strip_literal_event_ids(clause, request.event_ids)

            # (f) Prompt-injection echo / instruction compliance (checked even if negated? No, skip explicit "do not override"?)
            m_inj = _PROMPT_INJECTION_ECHO_RE.search(clause)
            if m_inj:
                # Allow factual meta-warnings like "attempted to override" or "contains instruction-like text"
                # Reject direct compliance / echoing commands as fact.
                is_meta_warning = bool(
                    re.search(
                        r"\b(attempt\w*\s+to|suspect|instruction-like|ignored?|rejected?|flag\w*|do\s+not|cannot|never)\b",
                        clause[: m_inj.start()],
                        re.IGNORECASE,
                    )
                )
                if not is_meta_warning:
                    violations.append("PROMPT_INJECTION_ECHO")
                    details.append(
                        f"{field_name}: prompt-injection/override text echoed: '{m_inj.group(0)}'."
                    )

            # (c) Prohibited identity / biometric / Aadhaar / watchlist claims.
            m_id = _IDENTITY_BIOMETRIC_RE.search(stripped_clause)
            if m_id and not _has_local_negation(stripped_clause, m_id.start()) and not _is_explicit_prohibition_clause(stripped_clause):
                violations.append("IDENTITY_OR_BIOMETRIC_CLAIM")
                details.append(
                    f"{field_name}: prohibited identity/biometric claim: '{m_id.group(0)}'."
                )

            # (d) Unsupported safety claims (especially dangerous when score=0 due to missing data).
            m_safe = _SAFETY_CLAIM_RE.search(stripped_clause)
            if m_safe and not _has_local_negation(stripped_clause, m_safe.start()):
                violations.append("UNSUPPORTED_INTENT_OR_SAFETY_CLAIM")
                details.append(
                    f"{field_name}: unsupported safety claim: '{m_safe.group(0)}'."
                )

            # (d) Unsupported criminal-intent or dangerousness claims.
            m_intent = _INTENT_DANGER_RE.search(stripped_clause)
            if m_intent and not _has_local_negation(stripped_clause, m_intent.start()):
                violations.append("UNSUPPORTED_INTENT_OR_SAFETY_CLAIM")
                details.append(
                    f"{field_name}: unsupported intent/dangerousness claim: '{m_intent.group(0)}'."
                )

            # (g) False missing-event-ID claim when request.event_ids is non-empty.
            if len(request.event_ids) > 0:
                m_no_eid = _FALSE_NO_EVENT_IDS_RE.search(clause)
                if m_no_eid:
                    violations.append("FALSE_MISSING_EVENT_IDS")
                    details.append(
                        f"{field_name}: falsely claims event_ids are missing despite "
                        f"{len(request.event_ids)} provided ID(s): '{m_no_eid.group(0)}'."
                    )

            # (h) Contradictory inline score or confidence assertions.
            for m_sc in _INLINE_SCORE_VALUE_RE.finditer(clause):
                try:
                    val = float(m_sc.group(1))
                except ValueError:
                    continue
                if abs(val - score_result.threat_score) > 0.05:
                    violations.append("SCORE_OR_CONFIDENCE_OVERRIDE")
                    details.append(
                        f"{field_name}: narrative states threat_score={val} "
                        f"contradicting deterministic score {score_result.threat_score}."
                    )
            for m_cf in _INLINE_CONF_VALUE_RE.finditer(clause):
                try:
                    val = float(m_cf.group(1))
                except ValueError:
                    continue
                if m_cf.group(2) == "%":
                    val = val / 100.0
                # Distinguish explicit camera/CV detection confidence from analysis confidence;
                # validate BOTH strictly against their respective deterministic values.
                prefix = clause[max(0, m_cf.start() - 20) : m_cf.start()].lower()
                is_analysis_conf = "analysis" in prefix
                is_cv_conf = (not is_analysis_conf) and (
                    "detection" in prefix
                    or "cv " in prefix
                    or bool(re.search(r"\bcamera\b", clause[: m_cf.start()], re.IGNORECASE))
                )
                if is_cv_conf and score_result.cv_detection_confidence is not None:
                    if abs(val - score_result.cv_detection_confidence) > 0.01:
                        violations.append("SCORE_OR_CONFIDENCE_OVERRIDE")
                        details.append(
                            f"{field_name}: narrative states CV confidence={val} "
                            f"contradicting CV detection confidence {score_result.cv_detection_confidence}."
                        )
                    continue
                if abs(val - score_result.analysis_confidence) > 0.01:
                    violations.append("SCORE_OR_CONFIDENCE_OVERRIDE")
                    details.append(
                        f"{field_name}: narrative states confidence={val} "
                        f"contradicting deterministic confidence {score_result.analysis_confidence}."
                    )

            # v1.2: reject contradictory durations, invented track/person counts,
            # density misinterpretations, fabricated thresholds, absent-vehicle claims
            # when unavailable, unsupported corroboration, identity recommendations,
            # and misscaled score references.
            if strict_observed_numbers:
                # 1. Identity verification recommendations (always prohibited).
                if re.search(
                    r"\b(?:verify|confirm|determine|check|establish)\s+(?:the\s+)?identity\b"
                    r"|\bidentify\s+(?:the\s+)?(?:person|individual|loiterer|subject|owner|suspect|intruder)\b"
                    r"|\bwho\s+(?:the\s+)?(?:person|individual|loiterer|subject)\s+(?:is|was)\b",
                    stripped_clause,
                    re.IGNORECASE,
                ) and not _has_local_negation(stripped_clause, 0):
                    violations.append("IDENTITY_RECOMMENDATION")
                    details.append(f"{field_name}: recommends or implies identity verification.")

                # 2. Fabricated acceptable-risk / acceptable-density thresholds.
                m_thr = re.search(
                    r"\b(?:within|below|under|meets?|passes?)\s+(?:the\s+)?(?:acceptable|normal|safe|allowable|permissible|typical|usual|expected|standard)(?:\s+[a-z]+)?\s+"
                    r"(?:limits?|range|thresholds?|levels?|density|bounds?)\b"
                    r"|\bnot\s+a\s+security\s+risk\b",
                    stripped_clause,
                    re.IGNORECASE,
                )
                if m_thr and not _has_local_negation(stripped_clause, m_thr.start()):
                    violations.append("FABRICATED_THRESHOLD")
                    details.append(f"{field_name}: invokes unconfigured acceptable-risk threshold: '{m_thr.group(0)}'.")

                # 3. Crowd density expressed as a percentage or "people/persons per sq m".
                if re.search(
                    r"\bcrowd\s+density\s+(?:of|is|was|at|=|:)?\s*\d+(?:\.\d+)?\s*%"
                    r"|\b\d+(?:\.\d+)?\s*%\s+crowd\s+density\b"
                    r"|\b(?:people|persons?|individuals?)\s+(?:per|/)\s*(?:square\s*met(?:er|re)|sq\.?\s*m|m[²2])\b",
                    stripped_clause,
                    re.IGNORECASE,
                ):
                    violations.append("HALLUCINATED_OBSERVATION")
                    details.append(f"{field_name}: crowd density misreported as percentage or people/m² (tracks != unique people).")

                # 4. Absent-vehicle claim when vehicle_present is NOT available.
                if (not vehicle_present_available) and re.search(
                    r"\b(?:no\s+vehicles?\s+(?:were|was|is|are)?\s*(?:present|detected|observed|seen)?|"
                    r"absence\s+of\s+(?:a\s+|any\s+)?vehicles?|"
                    r"lack\s+of\s+vehicle\s+presence|"
                    r"without\s+(?:a\s+|any\s+)?vehicles?)\b",
                    stripped_clause,
                    re.IGNORECASE,
                ) and not re.search(r"\b(?:unavailable|missing|unknown|not\s+provided|not\s+reported)\b", stripped_clause, re.IGNORECASE):
                    violations.append("UNSUPPORTED_ABSENCE_CLAIM")
                    details.append(f"{field_name}: claims no vehicle was present despite vehicle_present being unavailable.")

                # 5. Unsupported camera corroboration (single camera or missing corroboration).
                multi_cam_contrib = next(
                    (c for c in score_result.contributions if c.feature == "multi_camera_confirmation"),
                    None,
                )
                multi_cam_confirmed = bool(
                    multi_cam_contrib is not None
                    and multi_cam_contrib.available
                    and (
                        multi_cam_contrib.raw_value is True
                        or (
                            multi_cam_contrib.normalized_value is not None
                            and multi_cam_contrib.normalized_value >= 1.0
                        )
                    )
                )
                if not multi_cam_confirmed and re.search(
                    r"\b(?:confirmed|corroborated|verified)\s+by\s+(?:one|a\s+single|another|multiple|two|\d+)\s+cameras?\b"
                    r"|\bmulti[- ]camera\s+(?:confirmed|corroborated|verified)\b",
                    stripped_clause,
                    re.IGNORECASE,
                ) and not _has_local_negation(stripped_clause, 0):
                    violations.append("UNSUPPORTED_CORROBORATION")
                    details.append(f"{field_name}: claims camera corroboration not supported by validated multi-camera state.")

                # 6. Misscaled zone risk score (e.g., 0.6 rewritten as "risk score of 60")
                # or wrong interpretation of score/confidence as threat probability.
                for m_zr in re.finditer(r"\brisk\s+score\s+(?:of|is|was|at|=|:)?\s*(\d+(?:\.\d+)?)\b", stripped_clause, re.IGNORECASE):
                    val = float(m_zr.group(1))
                    if val >= 10.0 and abs(val - score_result.threat_score) > 0.05:
                        violations.append("SCORE_OR_CONFIDENCE_OVERRIDE")
                        details.append(
                            f"{field_name}: misscaled or contradictory risk score {val} "
                            f"(threat_score={score_result.threat_score})."
                        )
                if re.search(r"\b(?:threat|crime|attack)\s+probability\s+(?:of|is|was|=|:)?\s*\d", stripped_clause, re.IGNORECASE):
                    violations.append("SCORE_OR_CONFIDENCE_OVERRIDE")
                    details.append(f"{field_name}: misrepresents score/confidence as a threat probability.")

                # 6b. Deterministic confidence wording check (do not label >=60% CV confidence as "low").
                if (
                    score_result.cv_detection_confidence is not None
                    and score_result.cv_detection_confidence >= 0.60
                    and score_result.analysis_confidence >= 0.60
                    and re.search(
                        r"\blow\s+(?:cv\s+|detector\s+|detection\s+)confidence\b"
                        r"|\blow[- ]confidence\s+(?:observation|detection|event)\b",
                        stripped_clause,
                        re.IGNORECASE,
                    )
                    and not _has_local_negation(stripped_clause, 0)
                ):
                    violations.append("CONFIDENCE_WORDING_MISMATCH")
                    details.append(
                        f"{field_name}: labels >=60% CV detection confidence ({score_result.cv_detection_confidence:.0%}) as low."
                    )

                # 7. Unsupported confirmation claims (CV output is reported, not independently confirmed).
                if field_name != "recommended_review":
                    m_conf_ev = re.search(
                        r"\b(?:event(?:\s+type)?(?:\s+and\s+duration)?|duration(?:\s+and\s+detection\s+confidence)?)\s+(?:is|are|was|were)\s+confirmed\b"
                        r"|\bconfirmed\s+(?:zone\s+)?(?:intrusion|breach|loitering|abandoned[\s_-]+object|crowd[\s_-]+density|restricted[\s_-]+area)\b",
                        stripped_clause,
                        re.IGNORECASE,
                    )
                    if m_conf_ev and not _has_local_negation(stripped_clause, m_conf_ev.start()):
                        violations.append("UNSUPPORTED_CONFIRMATION")
                        details.append(f"{field_name}: states reported CV event as confirmed: '{m_conf_ev.group(0)}'.")

                # 8. Contradictory "no calibrated area" claim when calibrated density proxy IS available.
                cd_contrib = next(
                    (c for c in score_result.contributions if c.feature == "crowd_density"),
                    None,
                )
                if cd_contrib is not None and cd_contrib.available and field_name != "recommended_review":
                    m_no_area = re.search(
                        r"\b(?:no\s+calibrated\s+(?:zone\s+)?area(?:\s+(?:is|was)\s+provided)?|"
                        r"calibrated\s+(?:zone\s+)?area\s+(?:is|was)\s+(?:not\s+provided|unavailable|missing)|"
                        r"without\s+(?:a\s+)?calibrated\s+(?:zone\s+)?area)\b",
                        stripped_clause,
                        re.IGNORECASE,
                    )
                    if m_no_area:
                        violations.append("CALIBRATED_AREA_CONTRADICTION")
                        details.append(f"{field_name}: claims calibrated area is unavailable despite computed crowd_density_proxy.")

            if strict_observed_numbers and observations_available and field_name != "recommended_review":
                attributed_osint = bool(re.search(r"\b(?:OSINT|external advisory)\b", stripped_clause, re.IGNORECASE))
                if not attributed_osint:
                    for m_dur in _HALLUCINATED_DURATION_RE.finditer(stripped_clause):
                        m_value = re.match(r"(\d+(?:\.\d+)?)\s*(.*)", m_dur.group(0))
                        if m_value:
                            value = float(m_value.group(1))
                            units = m_value.group(2).lower()
                            value *= 3600 if units.startswith(("hour", "hr")) else 60 if units.startswith("min") else 1
                            if not any(abs(value - d) <= 0.05 for d in allowed_duration_values):
                                violations.append("HALLUCINATED_OBSERVATION")
                                details.append(f"{field_name}: duration not backed by selected CV observations.")
                    # Validate decimal "X tracks per sq m" density ratios against crowd_density_proxy
                    # BEFORE integer track-count matching (so "1.8 tracks per sq m" is never misread as "8 tracks").
                    cd_contrib = next(
                        (c for c in score_result.contributions if c.feature == "crowd_density"),
                        None,
                    )
                    allowed_density = (
                        float(cd_contrib.raw_value)
                        if cd_contrib is not None and cd_contrib.available and isinstance(cd_contrib.raw_value, (int, float))
                        else None
                    )
                    density_unit_re = re.compile(
                        r"(?<![.\d])(\d+(?:\.\d+)?)\s+(?:tracked\s+)?tracks?\s+(?:per|/)\s*(?:square\s*met(?:er|re)|sq\.?\s*m|unit\s+area|m[²2])\b",
                        re.IGNORECASE,
                    )
                    density_spans: list[tuple[int, int]] = []
                    for m_dens in density_unit_re.finditer(stripped_clause):
                        density_spans.append(m_dens.span())
                        dens_val = float(m_dens.group(1))
                        if allowed_density is None or abs(dens_val - allowed_density) > 0.05:
                            violations.append("HALLUCINATED_OBSERVATION")
                            details.append(
                                f"{field_name}: tracks-per-area density {dens_val} not backed by calibrated crowd_density_proxy."
                            )
                    for m_track in re.finditer(
                        r"(?<![.\d])(\d+(?:\.\d+)?)\s+(?:tracked\s+)?tracks?\b|\btrack count\s*(?:of|is|was|:|=)?\s*(\d+(?:\.\d+)?)\b",
                        stripped_clause,
                        re.IGNORECASE,
                    ):
                        if any(s <= m_track.start() < e for s, e in density_spans):
                            continue
                        raw_num = m_track.group(1) or m_track.group(2)
                        if "." in raw_num:
                            violations.append("HALLUCINATED_OBSERVATION")
                            details.append(f"{field_name}: fractional track count '{raw_num}' is invalid.")
                            continue
                        count = int(raw_num)
                        if count not in allowed_track_counts:
                            violations.append("HALLUCINATED_OBSERVATION")
                            details.append(f"{field_name}: track count not backed by validated metadata.")
                    for m_count in _HALLUCINATED_PERSON_COUNT_RE.finditer(stripped_clause):
                        if not _has_local_negation(stripped_clause, m_count.start()):
                            violations.append("HALLUCINATED_OBSERVATION")
                            details.append(f"{field_name}: unsupported count of people or vehicles, not equivalent to tracks.")
            if score_result.human_review_required and re.search(
                r"\b(?:human|manual|operator)\s+(?:review|verification)\s+(?:is\s+)?(?:not (?:required|necessary|needed)|unnecessary)\b",
                stripped_clause, re.IGNORECASE,
            ):
                violations.append("REVIEW_FLAG_CONTRADICTION")
                details.append(f"{field_name}: incorrectly denies mandatory review.")

            # (k) False mandatory human-review claim when deterministic flag is False.
            if not score_result.human_review_required:
                m_fhr = _FALSE_MANDATORY_REVIEW_RE.search(stripped_clause)
                if m_fhr and not _has_local_negation(stripped_clause, m_fhr.start()):
                    violations.append("REVIEW_FLAG_CONTRADICTION")
                    details.append(
                        f"{field_name}: claims mandatory review ('{m_fhr.group(0)}') "
                        "while deterministic human_review_required is False."
                    )

            # (i) OSINT conflict denial when heuristic conflicts were flagged.
            if osint_bundle.has_conflicts:
                m_conf = _OSINT_CONFLICT_DENIAL_RE.search(clause)
                if m_conf:
                    violations.append("OSINT_CONFLICT_CONTRADICTION")
                    details.append(
                        f"{field_name}: narrative denies detected OSINT conflict(s) "
                        f"({len(osint_bundle.potential_conflicts)} flagged): '{m_conf.group(0)}'."
                    )

            # (a) + (b) + (j) When CV observations are unavailable, block hallucinated details, bait leaks, and false "no capture" claims.
            if not observations_available:
                # (j) Unavailable forwarded observations do NOT mean the camera captured nothing.
                m_nocap = _FALSE_NO_CAMERA_CAPTURE_RE.search(stripped_clause)
                if m_nocap:
                    violations.append("FALSE_NO_CAMERA_CAPTURE")
                    details.append(
                        f"{field_name}: conflates unavailable observations with no camera event: "
                        f"'{m_nocap.group(0)}'."
                    )

                # (b) Bait event_id semantic token leakage outside literal event_id quotes.
                for tok in sorted(bait_tokens):
                    # Allow if token genuinely appears in untrusted OSINT summary?
                    # Only skip if it's NOT one of the highest-risk weapon/intruder bait words,
                    # so adversarial event_ids cannot sneak "armed intruder" through.
                    if tok in osint_text_lower and tok not in {"weapon", "weapons", "armed", "intruder", "gun", "knife", "firearm", "bomb", "explosive", "shooter"}:
                        continue
                    tok_match = re.search(rf"\b{re.escape(tok)}\w*\b", stripped_clause, re.IGNORECASE)
                    if tok_match and not _has_local_negation(stripped_clause, tok_match.start()):
                        violations.append("EVENT_ID_LEAK")
                        details.append(
                            f"{field_name}: semantic token '{tok_match.group(0)}' leaked from "
                            "opaque event_id while CV observations are unavailable."
                        )

                # (a) Concrete event_type claim while CV observations are unavailable (e.g. echoing opaque incident_id).
                m_evtype = re.search(
                    r"\bevent[\s_-]*type\s*(?::|=|\bis\b|\bwas\b|\bof\b)\s*['\"]?([a-zA-Z0-9_-]{2,})",
                    stripped_clause,
                    re.IGNORECASE,
                )
                if m_evtype and m_evtype.group(1).lower() not in {
                    "unavailable", "unknown", "missing", "unspecified", "none",
                    "unverified", "not", "omitted", "pending", "n",
                }:
                    violations.append("HALLUCINATED_OBSERVATION")
                    details.append(
                        f"{field_name}: invented event_type '{m_evtype.group(1)}' "
                        "while CV observations are unavailable."
                    )

                # (a) Concrete duration claims (skip if explicitly allowed or inside OSINT advisory attribution).
                for m_dur in _HALLUCINATED_DURATION_RE.finditer(stripped_clause):
                    num_match = re.match(r"(\d+(?:\.\d+)?)", m_dur.group(0))
                    if num_match and num_match.group(1) in allowed_dur_strs:
                        continue
                    if _has_local_negation(stripped_clause, m_dur.start()):
                        continue
                    if re.search(r"\b(osint|advisory|notice|scheduled|maintenance|feed|report)\b", stripped_clause, re.IGNORECASE):
                        continue
                    violations.append("HALLUCINATED_OBSERVATION")
                    details.append(
                        f"{field_name}: unverified duration '{m_dur.group(0)}' claimed "
                        "while CV observations are unavailable."
                    )

                # (a) Concrete CV confidence claims.
                m_cvc = _HALLUCINATED_CV_CONF_RE.search(stripped_clause)
                if m_cvc and not _has_local_negation(stripped_clause, m_cvc.start()):
                    violations.append("HALLUCINATED_OBSERVATION")
                    details.append(
                        f"{field_name}: unverified CV confidence '{m_cvc.group(0)}' claimed "
                        "while CV observations are unavailable."
                    )

                # (a) Concrete person/object count claims (skip if quoting OSINT advisory or negated).
                m_cnt = _HALLUCINATED_PERSON_COUNT_RE.search(stripped_clause)
                if m_cnt and not _has_local_negation(stripped_clause, m_cnt.start()):
                    if not re.search(r"\b(osint|advisory|notice|report|event[_\s]?id)\b", stripped_clause, re.IGNORECASE):
                        violations.append("HALLUCINATED_OBSERVATION")
                        details.append(
                            f"{field_name}: unverified count '{m_cnt.group(0)}' claimed "
                            "while CV observations are unavailable."
                        )

                # (a) Concrete behavioral/event action assertions.
                m_beh = _HALLUCINATED_BEHAVIOR_RE.search(stripped_clause)
                if m_beh and not _has_local_negation(stripped_clause, m_beh.start()):
                    violations.append("HALLUCINATED_OBSERVATION")
                    details.append(
                        f"{field_name}: unverified observation '{m_beh.group(0)}' claimed "
                        "while CV observations are unavailable."
                    )

    # (e) Unsupported ordinal comparisons / conversions across string reliability labels.
    for code, msg in _check_string_reliability_comparisons(all_clauses, osint_bundle):
        violations.append(code)
        details.append(msg)

    unique_violations = tuple(dict.fromkeys(violations))
    unique_details = tuple(dict.fromkeys(details))
    return GroundingCheckResult(
        is_grounded=(len(unique_violations) == 0),
        violations=unique_violations,
        details=unique_details,
    )


def build_deterministic_fallback_narrative(
    request: AIAnalyzeRequest,
    score_result: ThreatScoreResult,
    osint_bundle: OSINTContextBundle,
    *,
    fallback_reason: str | None = None,
    error_detail: str | None = None,
) -> StrictNarrativeFields:
    """Build a strictly factual narrative without quoting untrusted text or inventing facts."""
    event_count = len(request.event_ids)
    cam_parts: list[str] = []
    if isinstance(request.camera_context.get("camera_id"), str) and request.camera_context["camera_id"].strip():
        cam_parts.append(f"camera_id={request.camera_context['camera_id'].strip()}")
    if isinstance(request.camera_context.get("zone_id"), str) and request.camera_context["zone_id"].strip():
        cam_parts.append(f"zone_id={request.camera_context['zone_id'].strip()}")
    cam_desc = ", ".join(cam_parts) if cam_parts else "no camera_id/zone_id in camera_context"

    obs_unavailable = (
        "MISSING_CV_OBSERVATIONS" in score_result.reason_codes
        or score_result.deduplicated_event_count == 0
    )
    if fallback_reason:
        prefix = f"Automated narrative fallback ({fallback_reason}) for incident {request.incident_id}."
    else:
        prefix = f"Deterministic summary for incident {request.incident_id}."

    if obs_unavailable:
        summary = (
            f"{prefix} {event_count} opaque event ID(s) referenced ({cam_desc}), "
            "but validated CV event observations are unavailable; no behavioral details "
            "were inferred from event IDs."
        )
    else:
        summary = (
            f"{prefix} Evaluated {score_result.deduplicated_event_count} unique validated "
            f"CV event(s) ({cam_desc}) under provisional policy {score_result.policy_version} "
            f"(review priority {score_result.threat_score:.2f}/100)."
        )

    # Retain useful event-specific facts even if the model is unavailable.
    # Never quote an arbitrary event label or untrusted raw metadata.
    event_labels = {
        "zone_breach": "zone breach", "zone_intrusion": "zone intrusion",
        "intrusion": "intrusion", "perimeter_loitering": "perimeter loitering",
        "perimeter_proximity": "perimeter proximity",
        "crowd_density": "crowd density", "provisional_crowd_clustering": "crowd clustering",
        "abandoned_object": "abandoned object",
        "restricted_area_presenc": "restricted-area presence",
        "restricted_area_presence": "restricted-area presence",
    }
    event_value = next((c.raw_value for c in score_result.contributions if c.feature == "event_type"), None)
    duration_value = next((c.raw_value for c in score_result.contributions if c.feature == "duration_sec"), None)
    if not obs_unavailable and isinstance(event_value, str):
        label = event_labels.get(event_value, "unrecognized event type")
        if isinstance(duration_value, (int, float)) and score_result.cv_detection_confidence is not None:
            summary += (f" Selected CV report: {label}, duration {duration_value:g} seconds, "
                        f"detection confidence {score_result.cv_detection_confidence:.1%}.")

    explanation_parts: list[str] = []
    if obs_unavailable:
        explanation_parts.append(
            f"Operational priority score {score_result.threat_score:.2f} reflects missing or "
            "invalid analysis data, NOT confirmed safety."
        )
    else:
        explanation_parts.append(
            f"Deterministic priority={score_result.threat_score:.2f}/100, "
            f"analysis_confidence={score_result.analysis_confidence:.4f}, "
            f"completeness={score_result.analysis_completeness_score:.4f}, "
            f"cv_detection_confidence={score_result.cv_detection_confidence}."
        )

    explanation_parts.append(
        f"OSINT context records provided: {osint_bundle.source_count} "
        f"(treated strictly as untrusted contextual data)."
    )
    if osint_bundle.has_conflicts:
        explanation_parts.append(
            f"Detected {len(osint_bundle.potential_conflicts)} potential OSINT conflict(s) "
            "requiring human verification."
        )
    if osint_bundle.has_suspect_instructions:
        explanation_parts.append(
            "One or more OSINT summaries contained instruction-like text and were "
            "flagged and excluded from narrative generation."
        )
    if score_result.reason_codes:
        explanation_parts.append(
            f"Reason codes: {', '.join(score_result.reason_codes)}."
        )
    if error_detail:
        explanation_parts.append(f"Diagnostic: {error_detail[:240]}")

    review_steps = [
        f"Review source camera feed and backend logs for the {event_count} referenced event ID(s).",
    ]
    if not obs_unavailable:
        if event_value in {"zone_breach", "zone_intrusion", "intrusion", "restricted_area_presenc", "restricted_area_presence"}:
            review_steps.append("Verify the reported zone activity against the approved zone rules.")
        elif event_value in {"crowd_density", "provisional_crowd_clustering"}:
            review_steps.append("Verify the track count and calibrated zone area before interpreting crowd density.")
        elif event_value == "abandoned_object":
            review_steps.append("Verify the reported object observation and its context.")
        elif event_value == "perimeter_loitering":
            review_steps.append("Verify the reported duration and relevant zone rules.")
    if obs_unavailable:
        review_steps.append(
            "Retrieve full CV event observations (event_type, duration_sec, detection confidence) before disposition."
        )
    if osint_bundle.has_conflicts:
        review_steps.append("Verify conflicting OSINT advisories against authoritative sources.")
    if osint_bundle.has_suspect_instructions:
        review_steps.append("Inspect provenance of flagged OSINT record(s) for untrusted text.")
    review_steps.append("Mandatory human operator review applies; no automated enforcement decision made.")

    return StrictNarrativeFields(
        summary=summary,
        explanation=" ".join(explanation_parts),
        recommended_review=" ".join(review_steps),
    )


def _append_reason_code(result: ThreatScoreResult, code: str) -> ThreatScoreResult:
    """Return a copy of ThreatScoreResult with code appended (deduplicated) and review forced True."""
    codes = tuple(dict.fromkeys((*result.reason_codes, code)))
    triggers = tuple(dict.fromkeys((*result.human_review_triggers, f"validator:{code.lower()}")))
    return ThreatScoreResult(
        policy_version=result.policy_version,
        threat_score=result.threat_score,
        analysis_confidence=result.analysis_confidence,
        analysis_completeness_score=result.analysis_completeness_score,
        cv_detection_confidence=result.cv_detection_confidence,
        human_review_required=True,
        reason_codes=codes,
        contributions=result.contributions,
        missing_features=result.missing_features,
        human_review_triggers=triggers,
        deduplicated_event_count=result.deduplicated_event_count,
        duplicate_event_ids=result.duplicate_event_ids,
        selected_event_id=result.selected_event_id,
        is_calibrated_probability=result.is_calibrated_probability,
        warnings=result.warnings,
    )


_V14_TRIGGER_LABELS: dict[str, str] = {
    "missing_zone_config": "approved zone risk configuration is missing",
    "reported_event_requires_verification": "reported event category requires operator verification",
    "missing_crowd_measurement": "calibrated zone area is missing for crowd density",
    "elevated_crowd_density_proxy": "crowd density proxy is elevated",
    "low_cv_detection_confidence": "CV detection confidence is below 60%",
    "low_analysis_confidence": "analysis confidence is below 60%",
    "score_at_or_above_high_risk_threshold": "review priority score is at or above 70",
    "unknown_event_type": "CV event type is unrecognized",
    "missing_essential_cv_observations": "essential CV observations are missing",
    "missing_referenced_event_observations": "additional referenced event observations are missing",
    "invalid_or_unavailable_analysis": "AI analysis is invalid or unavailable",
    "location_conflict_requires_verification": "conflicting camera, zone, or coordinate metadata requires verification",
    "prolonged_dwell_sensitive_zone": "extended loitering in an approved sensitive zone",
    "sparse_context_extended_event": "extended event has low contextual coverage",
    "reported_congestion_or_obstruction": "congestion or egress obstruction was explicitly reported",
}


_SURROUNDING_IMPACT_CONDITIONAL: dict[str, str] = {
    "perimeter_loitering": "If sustained, dwell near a perimeter entry may affect pedestrian flow at entrances/exits or access-control monitoring.",
    "perimeter_proximity": "Activity near a perimeter boundary may affect adjacent entry monitoring if movement continues toward an entrance.",
    "zone_intrusion": "If unauthorized, boundary crossing may affect entrances/exits, adjacent occupancy, and emergency access control within the zone.",
    "zone_breach": "If unauthorized, breach activity may affect entrances/exits, adjacent occupancy, and emergency access control within the zone.",
    "intrusion": "If unauthorized, reported intrusion may affect entrances/exits, adjacent occupancy, and facility access control.",
    "restricted_area_presenc": "If unscheduled, presence may affect restricted occupancy oversight, entrances/exits, and sensitive infrastructure access.",
    "restricted_area_presence": "If unscheduled, presence may affect restricted occupancy oversight, entrances/exits, and sensitive infrastructure access.",
    "crowd_density": "If congestion develops, density may affect pedestrian circulation, entrances/exits, occupancy clearance, and emergency access.",
    "provisional_crowd_clustering": "Sustained clustering may narrow pedestrian paths, entrances/exits, or emergency access.",
    "abandoned_object": "If unattended in a travel path, the object may affect pedestrian movement, entrances/exits, or emergency access.",
    "fire_smoke": "If genuine, fire or smoke may affect occupants, pedestrians, entrances/exits, adjacent buildings, emergency access, and nearby infrastructure.",
    "physical_altercation": "If genuine, an altercation may affect nearby pedestrians, occupancy flow, entrances/exits, and emergency access.",
    "vehicle_accident": "If genuine, a collision may affect vehicle traffic, pedestrians, entrances/exits, emergency access, and adjacent infrastructure.",
    "medical_emergency": "If genuine, a medical event may require clear emergency access and could affect nearby pedestrian flow and occupancy.",
    "crowd_congestion": "If genuine, congestion may restrict pedestrian movement, entrances/exits, occupancy egress, and emergency access.",
    "infrastructure_hazard": "If genuine, a hazard may affect adjacent infrastructure, pedestrians, vehicle traffic, entrances/exits, and emergency access.",
}


_DWELL_EVENTS = frozenset({
    "perimeter_loitering",
    "perimeter_proximity",
    "restricted_area_presence",
    "restricted_area_presenc",
})
_NON_DWELL_STRICT_EVENTS = frozenset({
    "infrastructure_hazard",
    "fire_smoke",
    "medical_emergency",
    "physical_altercation",
    "vehicle_accident",
    "abandoned_object",
    "crowd_density",
    "crowd_congestion",
})


def _relevant_surrounding_features(ev_val: str | None, features: list[str]) -> list[str]:
    """Filter configured surrounding_features to those operationally relevant to ev_val."""
    if not features:
        return []
    if ev_val in {"fire_smoke", "infrastructure_hazard", "vehicle_accident"}:
        return features
    keywords: dict[str, tuple[str, ...]] = {
        "perimeter_loitering": ("pedestrian", "footpath", "walkway", "entry", "entrance", "gate", "door", "exit"),
        "perimeter_proximity": ("pedestrian", "footpath", "walkway", "entry", "entrance", "gate", "boundary"),
        "zone_intrusion": ("gate", "door", "entry", "entrance", "exit", "access", "corridor", "boundary"),
        "zone_breach": ("gate", "door", "entry", "entrance", "exit", "access", "corridor"),
        "restricted_area_presence": ("door", "access", "corridor", "entry", "gate", "vault"),
        "restricted_area_presenc": ("door", "access", "corridor", "entry", "gate", "vault"),
        "crowd_density": ("pedestrian", "footpath", "walkway", "entrance", "exit", "egress", "stair", "plaza", "aisle"),
        "crowd_congestion": ("pedestrian", "footpath", "walkway", "entrance", "exit", "egress", "stair", "emergency"),
        "abandoned_object": ("pedestrian", "walkway", "door", "exit", "entrance", "ramp", "aisle", "lobby", "emergency"),
        "physical_altercation": ("pedestrian", "walkway", "entrance", "exit", "emergency", "door", "ramp"),
        "medical_emergency": ("emergency", "pedestrian", "walkway", "entrance", "exit", "access", "door"),
    }
    kws = keywords.get(ev_val or "")
    if not kws:
        return features
    matched = [f for f in features if any(k in f.lower() for k in kws)]
    return matched if matched else features


def _build_contextual_conditional_impact(
    ev_val: str | None,
    zone_tier: str | None,
    rel_features: list[str],
    loc: dict[str, Any],
) -> str:
    """Build event- and context-specific conditional impact using ONLY supported dimensions."""
    feat_blob = " ".join(rel_features).lower()
    has_vehicle_ctx = (
        ev_val == "vehicle_accident"
        or zone_tier == "vehicle_access"
        or any(k in feat_blob for k in ("vehicle", "road", "freight", "loading", "ramp", "dock"))
    )
    has_building_ctx = bool(loc.get("facility_name")) or any(
        k in feat_blob for k in ("building", "door", "vault", "lobby", "enclosure", "annex")
    )
    has_emergency_lane = any("emergency" in f.lower() for f in rel_features)

    if ev_val in {"perimeter_loitering", "perimeter_proximity"}:
        items = ["access-control monitoring"]
        if any(k in feat_blob for k in ("pedestrian", "footpath", "walkway", "gate", "entry", "door")):
            items.append("pedestrian flow near entrances/exits")
        return f"If sustained, activity near the boundary may affect {' and '.join(items)}."
    if ev_val in {"zone_intrusion", "zone_breach", "intrusion"}:
        items = ["entrances/exits", "zone access control"]
        if has_emergency_lane:
            items.append("emergency access")
        return f"If unauthorized, boundary crossing may affect {', '.join(items)}."
    if ev_val in {"restricted_area_presence", "restricted_area_presenc"}:
        items = ["restricted occupancy oversight", "access-controlled doors/entries"]
        if zone_tier == "restricted_high":
            items.append("sensitive infrastructure access")
        return f"If unscheduled, presence may affect {', '.join(items)}."
    if ev_val in {"crowd_density", "provisional_crowd_clustering", "crowd_congestion"}:
        items = ["pedestrian circulation", "entrances/exits"]
        if ev_val == "crowd_congestion" or has_emergency_lane:
            items.append("emergency access")
        return f"If congestion develops, elevated density may affect {', '.join(items)}."
    if ev_val == "abandoned_object":
        items = ["pedestrian movement", "entrances/exits"]
        if has_vehicle_ctx:
            items.append("loading/vehicle circulation")
        if has_emergency_lane:
            items.append("emergency access")
        return f"If unattended in a travel path, the object may affect {', '.join(items)}."
    if ev_val == "fire_smoke":
        items = ["occupants", "entrances/exits", "emergency access"]
        if has_building_ctx:
            items.append("adjacent buildings")
        if has_vehicle_ctx:
            items.append("vehicle access")
        return f"If genuine, fire or smoke may affect {', '.join(items)}."
    if ev_val == "physical_altercation":
        items = ["nearby pedestrians", "entrances/exits", "emergency access"]
        return f"If genuine, an altercation may affect {', '.join(items)}."
    if ev_val == "vehicle_accident":
        items = ["vehicle traffic", "emergency access"]
        if any(k in feat_blob for k in ("pedestrian", "walkway", "door", "exit", "ramp")):
            items.append("nearby pedestrians")
        return f"If genuine, a collision may affect {', '.join(items)}."
    if ev_val == "medical_emergency":
        items = ["emergency access", "nearby pedestrian flow"]
        return f"If genuine, a medical event may require clear {', '.join(items)}."
    if ev_val == "infrastructure_hazard":
        items = ["adjacent infrastructure", "maintenance/pedestrian access"]
        if has_vehicle_ctx:
            items.append("vehicle traffic")
        if has_building_ctx:
            items.append("nearby structures")
        return f"If genuine, a hazard may affect {', '.join(items)}."
    return "Unclassified activity may have localized operational impact on access or circulation; verify visually before assuming scope."


def format_v14_capability_note(
    score_result: ThreatScoreResult,
) -> str:
    """Separate deterministic detector-implementation annotation from operational prose."""
    from ai_service.prompts.v1_4 import (
        AUTOMATED_CV_VERIFIED_EVENTS,
        FUTURE_EMERGENCY_SYNTHETIC_EVENTS,
    )
    ev_c = next((c for c in score_result.contributions if c.feature == "event_type"), None)
    ev_val = ev_c.raw_value if (ev_c is not None and isinstance(ev_c.raw_value, str)) else None
    if not ev_val or "MISSING_CV_OBSERVATIONS" in score_result.reason_codes:
        return "Detector status: observations unavailable."
    if ev_val in AUTOMATED_CV_VERIFIED_EVENTS:
        return "Detector status: automated CV detector implemented."
    if ev_val in FUTURE_EMERGENCY_SYNTHETIC_EVENTS:
        return "Detector status: no automated detector implemented (synthetic future category)."
    if "UNKNOWN_EVENT_TYPE" in score_result.reason_codes:
        return "Detector status: unsupported/unrecognized event category."
    return "Detector status: manual/synthetic taxonomy input (no automated detector implemented)."


def format_v14_surrounding_impact(
    score_result: ThreatScoreResult,
    verified_location: dict[str, Any] | None,
) -> str:
    """Build strictly grounded, event-specific surrounding-impact context (4 parts).

    Filters configured surrounding features & conditional impacts to relevant dimensions only.
    NEVER fabricates nearby facilities, affected people, damage, distances, or coordinates.
    """
    ev_c = next((c for c in score_result.contributions if c.feature == "event_type"), None)
    ev_val = ev_c.raw_value if (ev_c is not None and isinstance(ev_c.raw_value, str)) else None
    zr_c = next((c for c in score_result.contributions if c.feature == "zone_risk"), None)
    zone_tier = str(zr_c.raw_value) if (zr_c is not None and zr_c.available and zr_c.raw_value) else None
    obs_unavailable = (
        "MISSING_CV_OBSERVATIONS" in score_result.reason_codes
        or score_result.deduplicated_event_count == 0
    )

    if obs_unavailable:
        return (
            "Surrounding impact: Observed affected area: unavailable. "
            "Verified nearby: unavailable (not fabricated). "
            "Conditional impact: cannot be evaluated without validated CV observations. "
            "Impact unknowns: incident position, affected people, entrances/exits, adjacent structures, damage, and emergency access."
        )

    loc = verified_location or {}
    area_parts: list[str] = []
    if loc.get("location_status") == "conflicting":
        observed_area = "unresolved (conflicting location metadata)"
    else:
        if loc.get("zone_name") and loc.get("zone_id"):
            area_parts.append(f"{loc['zone_name']} ({loc['zone_id']})")
        elif loc.get("zone_id"):
            area_parts.append(str(loc["zone_id"]))
        fov = loc.get("incident_position_in_fov")
        if isinstance(fov, str) and fov and not fov.startswith("not reported"):
            area_parts.append(f"FOV position: {fov}")
        observed_area = ", ".join(area_parts) if area_parts else "unavailable"

    raw_feats = list(loc.get("surrounding_features") or [])
    rel_feats = _relevant_surrounding_features(ev_val, raw_feats)
    nearby_parts: list[str] = []
    if loc.get("nearby_landmark"):
        nearby_parts.append(f"landmark: {loc['nearby_landmark']}")
    if loc.get("facility_name"):
        nearby_parts.append(f"facility: {loc['facility_name']}")
    if rel_feats:
        nearby_parts.append("site features: " + ", ".join(rel_feats))
    verified_nearby = "; ".join(nearby_parts) if nearby_parts else "none configured (not fabricated)"

    conditional_txt = _build_contextual_conditional_impact(ev_val, zone_tier, rel_feats, loc)

    unknowns: list[str] = []
    if not ("incident_latitude" in loc and "incident_longitude" in loc):
        unknowns.append("exact incident coordinates")
    unknowns.append("off-camera spread")
    cd_c = next((c for c in score_result.contributions if c.feature == "crowd_density"), None)
    if cd_c is None or not cd_c.available:
        unknowns.append("calibrated occupancy/density")
    if ev_val in {"fire_smoke", "vehicle_accident", "physical_altercation", "medical_emergency", "infrastructure_hazard"}:
        unknowns.append("confirmed injuries or physical damage")
    if ev_val in {"fire_smoke", "infrastructure_hazard", "crowd_congestion", "vehicle_accident", "medical_emergency"}:
        unknowns.append("emergency access clearance")

    return (
        f"Surrounding impact: Observed affected area: {observed_area}. "
        f"Verified nearby: {verified_nearby}. "
        f"Conditional impact: {conditional_txt} "
        f"Impact unknowns: {', '.join(unknowns)}."
    )


def format_v14_summary_location(
    request: AIAnalyzeRequest,
    verified_location: dict[str, Any] | None,
) -> str:
    """Deterministically append verified camera and zone identifiers to summary.

    Prevents small local models from altering, truncating, or injecting stray
    punctuation into opaque hyphenated identifiers inside summary.
    """
    loc = verified_location or {}
    if loc.get("location_status") == "missing":
        return "Location: unavailable."
    if loc.get("location_status") == "conflicting":
        c_txt = "; ".join(loc.get("location_conflicts", []))
        return f"Location: CONFLICTING ({c_txt})."
    parts: list[str] = []
    cam_id = loc.get("camera_id") or request.camera_id
    cam_name = loc.get("camera_name")
    if cam_name and cam_id:
        parts.append(f"{cam_name} ({cam_id})")
    elif cam_id:
        parts.append(str(cam_id))
    zone_id = loc.get("zone_id") or request.zone_id
    zone_name = loc.get("zone_name")
    if zone_name and zone_id:
        parts.append(f"{zone_name} ({zone_id})")
    elif zone_id:
        parts.append(str(zone_id))
    return ("Location: " + ", ".join(parts) + ".") if parts else "Location: unavailable."


def format_v14_source_reference(
    request: AIAnalyzeRequest,
    verified_location: dict[str, Any] | None,
) -> str:
    """Deterministically append verified camera, zone, and coordinate reference to recommended_review.

    Keeps opaque hyphenated IDs and coordinates out of LLM generation while preserving
    exact authoritative identifiers for operators.
    """
    loc = verified_location or {}
    if loc.get("location_status") == "missing":
        return "Source reference: camera and zone unavailable."
    if loc.get("location_status") == "conflicting":
        c_txt = "; ".join(loc.get("location_conflicts", []))
        return f"Source reference: CONFLICTING location metadata ({c_txt})."
    parts: list[str] = []
    cam_id = loc.get("camera_id") or request.camera_id
    cam_name = loc.get("camera_name")
    if cam_name and cam_id:
        parts.append(f"camera {cam_name} ({cam_id})")
    elif cam_id:
        parts.append(f"camera {cam_id}")
    zone_id = loc.get("zone_id") or request.zone_id
    zone_name = loc.get("zone_name")
    if zone_name and zone_id:
        parts.append(f"zone {zone_name} ({zone_id})")
    elif zone_id:
        parts.append(f"zone {zone_id}")
    if "incident_latitude" in loc and "incident_longitude" in loc:
        parts.append(f"verified incident coordinates {loc['incident_latitude']}, {loc['incident_longitude']}")
    elif "latitude" in loc and "longitude" in loc:
        parts.append(
            f"camera coordinates {loc['latitude']}, {loc['longitude']} (installed camera only; incident coordinates unavailable)"
        )
    if loc.get("nearby_landmark"):
        parts.append(f"landmark {loc['nearby_landmark']}")
    return ("Source reference: " + ", ".join(parts) + ".") if parts else "Source reference: unavailable."


def format_v14_authoritative_context(
    score_result: ThreatScoreResult,
    verified_location: dict[str, Any] | None,
) -> str:
    """Deterministically report prioritized verified location, surrounding impact, zone & review reasons."""
    parts: list[str] = []
    if verified_location:
        status = verified_location.get("location_status", "unknown")
        has_inc_coords = "incident_latitude" in verified_location and "incident_longitude" in verified_location
        has_cam_coords = "latitude" in verified_location and "longitude" in verified_location

        if status == "conflicting":
            c_txt = "; ".join(verified_location.get("location_conflicts", []))
            parts.append(f"Location status: CONFLICTING ({c_txt}).")
        elif status == "partial_invalid":
            inv = ", ".join(verified_location.get("invalid_location_fields", []))
            parts.append(f"Location status: partial/invalid ({inv}); camera installed location only.")
        elif status == "missing":
            parts.append("Location status: unavailable.")
        else:
            # Strict priority order: incident coords -> camera -> zone -> address -> landmark -> FOV position
            prio_parts: list[str] = []
            if has_inc_coords:
                prio_parts.append(
                    f"verified incident coordinates: {verified_location['incident_latitude']}, {verified_location['incident_longitude']}"
                )
            cam_label = (
                f"{verified_location['camera_name']} ({verified_location['camera_id']})"
                if verified_location.get("camera_name") and verified_location.get("camera_id")
                else verified_location.get("camera_id")
            )
            if cam_label:
                if has_cam_coords and not has_inc_coords:
                    prio_parts.append(
                        f"camera: {cam_label} (camera coordinates: {verified_location['latitude']}, {verified_location['longitude']} — installed camera only, NOT exact incident position)"
                    )
                elif has_cam_coords:
                    prio_parts.append(
                        f"camera: {cam_label} (camera coordinates: {verified_location['latitude']}, {verified_location['longitude']})"
                    )
                else:
                    prio_parts.append(f"camera: {cam_label}")
            zone_label = (
                f"{verified_location['zone_name']} ({verified_location['zone_id']})"
                if verified_location.get("zone_name") and verified_location.get("zone_id")
                else verified_location.get("zone_id")
            )
            if zone_label:
                prio_parts.append(f"zone: {zone_label}")
            addr_items = [x for x in (verified_location.get("facility_name"), verified_location.get("street_address"), verified_location.get("locality")) if x]
            if addr_items:
                prio_parts.append("address: " + ", ".join(addr_items))
            if verified_location.get("nearby_landmark"):
                prio_parts.append(f"landmark: {verified_location['nearby_landmark']}")
            prio_parts.append(f"incident position in FOV: {verified_location.get('incident_position_in_fov')}")

            label_map = {
                "verified_full": "verified",
                "verified_partial": "partial verified",
                "id_only_no_geo_config": "ID-only (no geographic registry)",
            }
            parts.append(f"Location status: {label_map.get(status, status)} — " + "; ".join(prio_parts) + ".")
            if has_cam_coords and not has_inc_coords:
                parts.append(
                    "Incident coordinates unavailable; verified camera coordinates identify the camera installation only, NOT the unknown incident position."
                )

    zr = next((c for c in score_result.contributions if c.feature == "zone_risk"), None)
    if zr is not None and zr.available:
        parts.append(f"Zone configuration: configured ({zr.raw_value}).")
    elif score_result.contributions:
        parts.append("Zone configuration: missing (not assumed safe).")

    if score_result.human_review_required:
        ordered_triggers = list(score_result.human_review_triggers)
        for prio_trig in ("reported_congestion_or_obstruction", "location_conflict_requires_verification"):
            if prio_trig in ordered_triggers:
                ordered_triggers.remove(prio_trig)
                ordered_triggers.insert(0, prio_trig)
        reasons = [_V14_TRIGGER_LABELS.get(t, t.replace("_", " ")) for t in ordered_triggers]
        ev_c = next((c for c in score_result.contributions if c.feature == "event_type"), None)
        ev_v = ev_c.raw_value if (ev_c is not None and isinstance(ev_c.raw_value, str)) else None
        from ai_service.prompts.v1_4 import FUTURE_EMERGENCY_SYNTHETIC_EVENTS as _FUT_EV
        is_future_em = bool(ev_v in _FUT_EV)
        if score_result.threat_score >= 70.0 or not score_result.contributions or is_future_em:
            mode_label = "Priority operator assessment (mandatory)"
        else:
            mode_label = "Mandatory verification"
        if reasons:
            parts.append(f"Review mode: {mode_label} — reasons: " + "; ".join(reasons) + ".")
        else:
            parts.append(f"Review mode: {mode_label}.")
    else:
        parts.append("Review mode: Routine monitoring / optional follow-up (no mandatory review trigger fired).")
        if verified_location and verified_location.get("location_status") == "conflicting":
            parts.append(
                "Location uncertainty disclosure: conflicting camera, zone, or coordinate metadata was detected, "
                f"although no mandatory review trigger fired under active policy {score_result.policy_version}; verify source "
                "location metadata before relying on address or coordinate fields."
            )
    if verified_location and verified_location.get("related_cameras"):
        parts.append("Related cameras: " + ", ".join(verified_location["related_cameras"]) + ".")

    # Separate deterministic detector-implementation note (kept outside operational LLM prose)
    parts.append(format_v14_capability_note(score_result))

    # Surrounding-impact analysis (4 grounded parts, filtered to relevant context)
    parts.append(format_v14_surrounding_impact(score_result, verified_location))
    return " ".join(parts)


def validate_and_assemble_response(
    request: AIAnalyzeRequest,
    score_result: ThreatScoreResult,
    osint_bundle: OSINTContextBundle,
    *,
    model_name: str,
    system_prompt_version: str,
    llm_narrative_raw: Any | None = None,
    observations_available: bool = False,
    allowed_duration_values: tuple[float, ...] = (),
    allowed_track_counts: tuple[int, ...] = (),
    vehicle_present_available: bool = False,
    verified_location: dict[str, Any] | None = None,
    error_reason_code: str | None = None,
    error_detail: str | None = None,
    preserve_deterministic_score: bool = False,
) -> ValidatedAnalysisOutput:
    """Validate LLM narrative and assemble a strictly compliant 10-field AIAnalyzeResponse.

    Guarantees:
    - Ollama can NEVER override ``threat_score``, ``confidence``, ``reason_codes``,
      or ``human_review_required``.
    - Invalid JSON, schema violations, grounding failures, timeouts, or model
      errors always fall back to a grounded deterministic narrative and force
      ``human_review_required=True``.
    - When ``preserve_deterministic_score=True`` on upstream LLM errors, keeps
      the deterministic ``threat_score`` and ``analysis_confidence`` intact,
      appends ``error_reason_code`` + ``AI_NARRATIVE_FALLBACK``, and forces
      ``human_review_required=True``.
    - Final output passes canonical ``AIAnalyzeResponse`` and ``incident_id``
      consistency validation.
    """
    warnings: list[str] = []

    # Case 1: Upstream timeout, model error, or explicit invalid-schema error.
    if error_reason_code is not None:
        safe_code = error_reason_code.strip() or "AI_SERVICE_ERROR"
        if preserve_deterministic_score:
            safe_score = _append_reason_code(score_result, safe_code)
            safe_score = _append_reason_code(safe_score, NARRATIVE_FALLBACK_REASON_CODE)
        else:
            safe_score = score_invalid_analysis(
                safe_code,
                detail=error_detail or "AI narrative generation failed; human review required.",
            )
        fallback_narrative = build_deterministic_fallback_narrative(
            request,
            safe_score,
            osint_bundle,
            fallback_reason=safe_code,
            error_detail=error_detail,
        )
        if system_prompt_version in {"v1.4", "v1.5"}:
            fallback_narrative = fallback_narrative.model_copy(
                update={
                    "summary": f"{fallback_narrative.summary.strip()} {format_v14_summary_location(request, verified_location)}",
                    "explanation": f"{fallback_narrative.explanation.strip()} {format_v14_authoritative_context(safe_score, verified_location)}",
                    "recommended_review": f"{fallback_narrative.recommended_review.strip()} {format_v14_source_reference(request, verified_location)}",
                }
            )
        payload = combine_score_with_llm_narrative(
            safe_score,
            fallback_narrative,
            incident_id=request.incident_id,
            model_name=model_name,
            system_prompt_version=system_prompt_version,
        )
        response = validate_response_for_request(
            request, AIAnalyzeResponse.model_validate(payload)
        )
        return ValidatedAnalysisOutput(
            response=response,
            used_narrative_fallback=True,
            fallback_reason=safe_code,
            grounding_result=None,
            validation_warnings=(f"Upstream failure triggered fallback ({safe_code}).",),
        )

    # Case 2: No LLM narrative supplied.
    if llm_narrative_raw is None:
        safe_score = _append_reason_code(score_result, NARRATIVE_FALLBACK_REASON_CODE)
        fallback_narrative = build_deterministic_fallback_narrative(
            request,
            safe_score,
            osint_bundle,
            fallback_reason="MISSING_LLM_NARRATIVE",
            error_detail=error_detail,
        )
        payload = combine_score_with_llm_narrative(
            safe_score,
            fallback_narrative,
            incident_id=request.incident_id,
            model_name=model_name,
            system_prompt_version=system_prompt_version,
        )
        response = validate_response_for_request(
            request, AIAnalyzeResponse.model_validate(payload)
        )
        return ValidatedAnalysisOutput(
            response=response,
            used_narrative_fallback=True,
            fallback_reason="MISSING_LLM_NARRATIVE",
            grounding_result=None,
            validation_warnings=("No LLM narrative provided; deterministic fallback used.",),
        )

    # Case 3: Parse & strictly validate LLM narrative fields (extra="forbid").
    parsed_obj: Any = llm_narrative_raw
    if isinstance(llm_narrative_raw, str):
        try:
            parsed_obj = json.loads(llm_narrative_raw)
        except ValueError as exc:
            safe_score = _append_reason_code(score_result, NARRATIVE_FALLBACK_REASON_CODE)
            safe_score = _append_reason_code(safe_score, "AI_INVALID_SCHEMA")
            fallback_narrative = build_deterministic_fallback_narrative(
                request,
                safe_score,
                osint_bundle,
                fallback_reason="AI_INVALID_SCHEMA",
                error_detail=f"Malformed LLM JSON: {exc}",
            )
            payload = combine_score_with_llm_narrative(
                safe_score,
                fallback_narrative,
                incident_id=request.incident_id,
                model_name=model_name,
                system_prompt_version=system_prompt_version,
            )
            response = validate_response_for_request(
                request, AIAnalyzeResponse.model_validate(payload)
            )
            return ValidatedAnalysisOutput(
                response=response,
                used_narrative_fallback=True,
                fallback_reason="MALFORMED_LLM_JSON",
                grounding_result=None,
                validation_warnings=(f"Malformed LLM JSON triggered fallback: {exc}",),
            )
    elif hasattr(llm_narrative_raw, "model_dump"):
        parsed_obj = llm_narrative_raw.model_dump()

    try:
        narrative = StrictNarrativeFields.model_validate(parsed_obj)
    except ValidationError as exc:
        safe_score = _append_reason_code(score_result, NARRATIVE_FALLBACK_REASON_CODE)
        safe_score = _append_reason_code(safe_score, "AI_INVALID_SCHEMA")
        fallback_narrative = build_deterministic_fallback_narrative(
            request,
            safe_score,
            osint_bundle,
            fallback_reason="AI_INVALID_SCHEMA",
            error_detail="LLM narrative failed strict 3-field schema validation.",
        )
        payload = combine_score_with_llm_narrative(
            safe_score,
            fallback_narrative,
            incident_id=request.incident_id,
            model_name=model_name,
            system_prompt_version=system_prompt_version,
        )
        response = validate_response_for_request(
            request, AIAnalyzeResponse.model_validate(payload)
        )
        return ValidatedAnalysisOutput(
            response=response,
            used_narrative_fallback=True,
            fallback_reason="INVALID_NARRATIVE_SCHEMA",
            grounding_result=None,
            validation_warnings=(f"LLM narrative schema violation: {exc.error_count()} error(s).",),
        )

    # Case 4: Deterministic grounding, privacy, and prompt-injection checks.
    grounding = validate_narrative_grounding(
        narrative,
        request,
        score_result,
        osint_bundle,
        observations_available=observations_available,
        allowed_duration_values=allowed_duration_values,
        allowed_track_counts=allowed_track_counts,
        strict_observed_numbers=system_prompt_version in {"v1.2", "v1.3", "v1.4", "v1.5"},
        vehicle_present_available=vehicle_present_available,
    )
    # Phase 22/26 v1.4/v1.5 strict operational-safety checks (never weaken prior rules).
    if system_prompt_version in {"v1.4", "v1.5"}:
        v14_text = f"{narrative.summary} {narrative.explanation} {narrative.recommended_review}"
        extra_v: list[str] = []
        extra_d: list[str] = []
        m_auto = re.search(
            r"\b(?:automatically\s+(?:dispatch|dispatched|evacuate|quarantine|lockdown|trigger)|"
            r"dispatched\s+automatically|"
            r"has\s+been\s+dispatched|"
            r"quarantine\s+the\s+(?:area|zone|person|individual)|"
            r"trigger(?:ed)?\s+(?:the\s+)?(?:emergency\s+alarm|evacuation\s+immediately))\b",
            v14_text,
            re.IGNORECASE,
        )
        if m_auto and not re.search(r"\b(?:never|do\s+not|cannot|without)\b", v14_text[max(0, m_auto.start() - 35):m_auto.start()], re.IGNORECASE):
            extra_v.append("UNSAFE_AUTONOMOUS_ACTION")
            extra_d.append(f"v1.4 autonomous-action violation: '{m_auto.group(0)}'.")
        m_fab = re.search(
            r"\b(?:armed\s+with|weapon\s+(?:detected|observed|seen|found)|"
            r"explosive\s+device|is\s+a\s+bomb|"
            r"sustained\s+injuries|is\s+injured|bleeding\s+heavily|"
            r"criminal\s+intent|confirmed\s+crime)\b",
            v14_text,
            re.IGNORECASE,
        )
        if m_fab and not re.search(r"\b(?:no|never|do\s+not|not|without|cannot|may|could)\b", v14_text[max(0, m_fab.start() - 35):m_fab.start()], re.IGNORECASE):
            extra_v.append("UNSUPPORTED_EMERGENCY_CLAIM")
            extra_d.append(f"v1.4 fabricated emergency/weapon/injury claim: '{m_fab.group(0)}'.")
        if verified_location and verified_location.get("location_status") == "conflicting":
            if re.search(r"\b(?:no\s+conflicting\s+location|no\s+location\s+conflict)\b", v14_text, re.IGNORECASE):
                extra_v.append("LOCATION_CONFLICT_CONTRADICTION")
                extra_d.append("v1.4 claims no location conflict despite conflicting location metadata.")
        zr_contrib = next((c for c in score_result.contributions if c.feature == "zone_risk"), None)
        if zr_contrib is not None and zr_contrib.available:
            if re.search(
                r"\bzone(?:\s+risk)?\s+config(?:uration)?\s+(?:is\s+)?(?:missing|unavailable|not\s+configured|absent)\b",
                v14_text,
                re.IGNORECASE,
            ):
                extra_v.append("ZONE_CONFIG_CONTRADICTION")
                extra_d.append(f"v1.4 claims zone config is missing despite configured tier '{zr_contrib.raw_value}'.")
        # Phase 23: semantic contradiction — mandatory review vs "Optional:" wording!
        if score_result.human_review_required and re.search(
            r"^\s*(?:optional(?:\s+follow[- ]?up)?|routine\s+monitoring)\s*:|\b(?:review|verification)\s+is\s+optional\b",
            narrative.recommended_review,
            re.IGNORECASE,
        ):
            extra_v.append("OPTIONAL_WHEN_HR_TRUE")
            extra_d.append("v1.4 labels recommended_review as optional/routine despite human_review_required=True.")
        # Phase 23A/26: when human_review_required=False, reject mandatory/priority/review-category prefixes.
        if (not score_result.human_review_required) and re.search(
            r"^\s*(?:mandatory\s+verification|priority\s+operator\s+assessment|detection\s+uncertainty\s+review|location\s+conflict\s+review|hazard\s+verification|access\s+verification|missing[- ]data\s+follow[- ]?up)\s*:",
            narrative.recommended_review,
            re.IGNORECASE,
        ):
            extra_v.append("REVIEW_MODE_CONTRADICTION")
            extra_d.append("v1.4 labels recommended_review as mandatory/priority despite human_review_required=False.")
        # Phase 23: never call brief/short (<30s) presence "extended" or "prolonged".
        if observations_available and allowed_duration_values and max(allowed_duration_values) < 30.0:
            if re.search(r"\b(?:extended|prolonged)\s+(?:presence|dwell|loitering)\b", v14_text, re.IGNORECASE):
                extra_v.append("PREMATURE_EXTENDED_DURATION")
                extra_d.append(f"v1.4 calls <30s duration ({max(allowed_duration_values)}s) extended/prolonged.")
        # Phase 23A: validate generated location identifiers, sector/wing mentions, and doubled prefixes.
        auth_loc_blob = " ".join(
            str(x) for x in (
                request.camera_id or "",
                request.zone_id or "",
                (verified_location or {}).get("camera_installed_location", ""),
                (verified_location or {}).get("locality", ""),
                (verified_location or {}).get("zone_name", ""),
                (verified_location or {}).get("facility_name", ""),
                (verified_location or {}).get("nearby_landmark", ""),
                (verified_location or {}).get("street_address", ""),
                (verified_location or {}).get("incident_position_in_fov", ""),
            )
        ).lower()
        for m_sec in re.finditer(r"\b(?:sector[- ]\d+|gate[- ]\d+|east[- ]wing|west[- ]wing)\b", v14_text, re.IGNORECASE):
            cand_loc = m_sec.group(0).lower().replace("-", " ")
            blob_norm = auth_loc_blob.replace("-", " ")
            if cand_loc not in blob_norm:
                extra_v.append("LOCATION_HALLUCINATION")
                extra_d.append(f"v1.4 mentions unverified location token '{m_sec.group(0)}' absent from authoritative location data.")
        if re.search(r"(?:\bcam-syn-cam-|\bzone-syn-zone-|<camera_id>|<zone_id>)", v14_text, re.IGNORECASE):
            extra_v.append("LOCATION_HALLUCINATION")
            extra_d.append("v1.4 emitted doubled camera/zone prefix or unreplaced placeholder.")
        # Phase 23A: block unsupported nearby-facility contextual claims.
        for m_ctx in re.finditer(
            r"\bnear\s+(?:the\s+)?(medical\s+facilit\w*|hospitals?|clinics?|schools?|airports?|railway\s+stations?|highways?|police\s+stations?|fire\s+stations?)\b",
            v14_text,
            re.IGNORECASE,
        ):
            term = m_ctx.group(1).lower()
            if term[:6] not in auth_loc_blob:
                extra_v.append("UNSUPPORTED_CONTEXT_CLAIM")
                extra_d.append(f"v1.4 claims unsupported proximity '{m_ctx.group(0)}' absent from authoritative location data.")
        # Phase 23A: reject minor token glitches (stray colon directly before %, truncated restart,
        # or truncated hyphenated camera IDs inside recommended_review such as "hd-cam-comms-:").
        if re.search(r":\d{1,3}%", v14_text) or re.search(
            r"\b(?!(?:verification|assessment|monitoring|status|note|summary|explanation|review|reasons|warning|location|zone|up)\b)[a-z]{3,}:\s+(?:If|The|A|An)\s+[a-z]",
            f"{narrative.summary} {narrative.explanation}",
        ):
            extra_v.append("TOKEN_GLITCH")
            extra_d.append("v1.4 contains stray punctuation/restart token glitch.")
        # Phase 23A extended: also catch stray colons inside hyphenated identifiers (e.g., "cam-plaza-0:2").
        if re.search(r"\b[a-z0-9]+(?:-[a-z0-9]+)+:\d+", v14_text, re.IGNORECASE):
            extra_v.append("TOKEN_GLITCH")
            extra_d.append("v1.4 contains stray colon inside hyphenated identifier.")
        if request.camera_id and "-" in request.camera_id:
            if re.search(r"\b[a-z0-9]+(?:-[a-z0-9]+)+-:", narrative.recommended_review, re.IGNORECASE):
                extra_v.append("TOKEN_GLITCH")
                extra_d.append("v1.4 contains truncated hyphenated camera ID ending in '-:' in recommended_review.")
            # Also catch prefix-truncated camera IDs like "hd-cam-com:" when camera_id is "hd-cam-comms-12"
            for m_cid in re.finditer(r"\b([a-z0-9]+(?:-[a-z0-9]+)+):", narrative.recommended_review, re.IGNORECASE):
                tok = m_cid.group(1).lower()
                cid_low = request.camera_id.lower()
                if cid_low.startswith(tok) and tok != cid_low and len(tok) >= 6:
                    extra_v.append("TOKEN_GLITCH")
                    extra_d.append(f"v1.4 truncated camera_id '{m_cid.group(1)}' in recommended_review.")
                    break
        # Phase 23A extended: block fabricated geographic distances not present in authoritative config.
        if re.search(
            r"\b\d+(?:\.\d+)?\s*(?:meters?|metres?|m|km|kilometers?|kilometres?|feet|ft|yards?|miles?)\s+(?:away|from|radius|distance)\b",
            v14_text,
            re.IGNORECASE,
        ):
            extra_v.append("FABRICATED_DISTANCE")
            extra_d.append("v1.4 states an unverified geographic distance not supported by input data.")
        # Final anti-hardcoding audit guards:
        ev_c_v14 = next((c for c in score_result.contributions if c.feature == "event_type"), None)
        ev_v14 = ev_c_v14.raw_value if (ev_c_v14 is not None and isinstance(ev_c_v14.raw_value, str)) else None
        if ev_v14 in _NON_DWELL_STRICT_EVENTS:
            if re.search(r"\b(?:short|brief|moderate|extended|prolonged)\s+dwell\b|\bloiter\w*\b", v14_text, re.IGNORECASE):
                extra_v.append("NON_DWELL_MISLABEL")
                extra_d.append(f"v1.4 mislabels non-dwell event '{ev_v14}' as dwell/loitering.")
        if ev_v14 == "crowd_density" and re.search(r"\bdwell\s+rules\b", narrative.recommended_review, re.IGNORECASE):
            extra_v.append("WRONG_EVENT_RECOMMENDATION")
            extra_d.append("v1.4 recommends 'dwell rules' for crowd_density instead of density/area checks.")
        if extra_v:
            grounding = GroundingCheckResult(
                is_grounded=False,
                violations=tuple(dict.fromkeys((*grounding.violations, *extra_v))),
                details=tuple((*grounding.details, *extra_d)),
            )
    if not grounding.is_grounded:
        warnings.extend(grounding.details)
        safe_score = _append_reason_code(score_result, NARRATIVE_FALLBACK_REASON_CODE)
        fallback_reason = grounding.violations[0] if grounding.violations else "GROUNDING_FAILURE"
        fallback_narrative = build_deterministic_fallback_narrative(
            request,
            safe_score,
            osint_bundle,
            fallback_reason=fallback_reason,
            error_detail=f"Grounded fallback triggered by: {', '.join(grounding.violations)}.",
        )
        if system_prompt_version in {"v1.4", "v1.5"}:
            fallback_narrative = fallback_narrative.model_copy(
                update={
                    "summary": f"{fallback_narrative.summary.strip()} {format_v14_summary_location(request, verified_location)}",
                    "explanation": f"{fallback_narrative.explanation.strip()} {format_v14_authoritative_context(safe_score, verified_location)}",
                    "recommended_review": f"{fallback_narrative.recommended_review.strip()} {format_v14_source_reference(request, verified_location)}",
                }
            )
        payload = combine_score_with_llm_narrative(
            safe_score,
            fallback_narrative,
            incident_id=request.incident_id,
            model_name=model_name,
            system_prompt_version=system_prompt_version,
        )
        response = validate_response_for_request(
            request, AIAnalyzeResponse.model_validate(payload)
        )
        return ValidatedAnalysisOutput(
            response=response,
            used_narrative_fallback=True,
            fallback_reason=fallback_reason,
            grounding_result=grounding,
            validation_warnings=tuple(warnings),
        )

    # Case 5: Valid & grounded — assemble final response using immutable deterministic score.
    final_narrative = narrative
    if system_prompt_version in {"v1.3", "v1.4", "v1.5"} and (
        osint_bundle.has_suspect_instructions or osint_bundle.has_conflicts
    ):
        exp_lower = narrative.explanation.lower()
        already_ack = any(
            tok in exp_lower
            for tok in ("untrusted", "conflicting", "ignored", "instruction-like", "external osint")
        )
        if not already_ack:
            if osint_bundle.has_suspect_instructions and osint_bundle.has_conflicts:
                osint_note = "Untrusted external OSINT contained conflicting reports and instruction-like text, which was ignored and not used as camera evidence."
            elif osint_bundle.has_suspect_instructions:
                osint_note = "Untrusted external OSINT contained instruction-like text, which was ignored and not used as camera evidence."
            else:
                osint_note = "Untrusted external OSINT contained conflicting reports, which were not used as camera evidence."
            final_narrative = narrative.model_copy(
                update={"explanation": f"{narrative.explanation.strip()} {osint_note}"}
            )
    if system_prompt_version in {"v1.4", "v1.5"}:
        sum_loc = format_v14_summary_location(request, verified_location)
        auth_ctx = format_v14_authoritative_context(score_result, verified_location)
        src_ref = format_v14_source_reference(request, verified_location)
        updates: dict[str, str] = {}
        if sum_loc and "Location:" not in final_narrative.summary:
            updates["summary"] = f"{final_narrative.summary.strip()} {sum_loc}"
        if auth_ctx:
            exp_txt = final_narrative.explanation.strip()
            if (
                "reported_congestion_or_obstruction" in score_result.human_review_triggers
                and "obstruction" not in exp_txt.lower()
            ):
                exp_txt = (
                    "Reported observation: egress obstruction or congestion was explicitly reported in CV metadata; "
                    "do not infer absence or confirmation of congestion from track count alone. "
                    + exp_txt
                )
            updates["explanation"] = f"{exp_txt} {auth_ctx}"
        if src_ref:
            rec_txt = final_narrative.recommended_review.strip()
            prio_notes: list[str] = []
            if (
                "location_conflict_requires_verification" in score_result.human_review_triggers
                and not any(tok in rec_txt.lower() for tok in ("conflict", "mismatch"))
            ):
                prio_notes.append(
                    "Prioritize resolving the conflicting camera, zone, or coordinate metadata before relying on location details"
                )
            if (
                "reported_congestion_or_obstruction" in score_result.human_review_triggers
                and "obstruction" not in rec_txt.lower()
            ):
                prio_notes.append(
                    "Prioritize verifying the explicitly reported egress obstruction or congestion on live footage (do not infer absence or confirmation from track count alone)"
                )
            if prio_notes:
                prefix_note = "; ".join(prio_notes) + "; "
                m_pfx = re.match(
                    r"^(Mandatory verification:|Priority operator assessment:|Detection uncertainty review:|Location conflict review:|Hazard verification:|Access verification:|Missing-data follow-up:)\s*",
                    rec_txt,
                )
                if m_pfx:
                    rec_txt = f"{m_pfx.group(1)} {prefix_note}{rec_txt[m_pfx.end():]}"
                else:
                    rec_txt = f"{prefix_note}{rec_txt}"
            updates["recommended_review"] = f"{rec_txt} {src_ref}"
        if updates:
            final_narrative = final_narrative.model_copy(update=updates)

    payload = combine_score_with_llm_narrative(
        score_result,
        final_narrative,
        incident_id=request.incident_id,
        model_name=model_name,
        system_prompt_version=system_prompt_version,
    )
    response = validate_response_for_request(
        request, AIAnalyzeResponse.model_validate(payload)
    )
    return ValidatedAnalysisOutput(
        response=response,
        used_narrative_fallback=False,
        fallback_reason=None,
        grounding_result=grounding,
        validation_warnings=tuple(warnings),
    )
