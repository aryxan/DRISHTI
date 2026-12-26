"""Automated Phase 3.5 backend & OpenAPI contract compatibility regression tests.

Strictly read-only with respect to backend files: imports app.schemas and
tests.mock_ai_service directly and reads contracts/openapi.json, README.md,
and app/main.py without modifying any file outside /ai_service.
"""

import ast
import asyncio
import json
from pathlib import Path
import re
import sys
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import schemas as backend_schemas  # noqa: E402
from ai_service import schemas as ai_schemas  # noqa: E402
from ai_service.config import AIServiceSettings  # noqa: E402
from tests import mock_ai_service  # noqa: E402

OPENAPI_PATH = REPO_ROOT / "contracts" / "openapi.json"
README_PATH = REPO_ROOT / "README.md"
BACKEND_MAIN_PATH = REPO_ROOT / "app" / "main.py"
BACKEND_CONFIG_PATH = REPO_ROOT / "app" / "config.py"
MOCKS_DIR = Path(__file__).resolve().parent.parent / "mocks"

MODEL_NAMES = (
    "CVEventIn",
    "OSINTContextItem",
    "AIAnalyzeRequest",
    "AIAnalyzeResponse",
)


def _normalize_refs(obj: Any) -> Any:
    """Normalize Pydantic standalone $defs refs to OpenAPI components/schemas refs."""
    if isinstance(obj, dict):
        return {
            k: (
                v.replace("#/$defs/", "#/components/schemas/")
                if k == "$ref" and isinstance(v, str)
                else _normalize_refs(v)
            )
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_normalize_refs(item) for item in obj]
    return obj


def _extract_readme_json_block(heading_marker: str) -> dict[str, Any]:
    """Extract the first fenced JSON block following a marker in README.md."""
    text = README_PATH.read_text(encoding="utf-8")
    idx = text.index(heading_marker)
    snippet = text[idx:]
    match = re.search(r"```json\s*(\{.*?\})\s*```", snippet, re.DOTALL)
    assert match is not None, f"Could not find JSON block after '{heading_marker}' in README.md"
    return json.loads(match.group(1))


# ---------------------------------------------------------------------------
# 1. Programmatic model parity against app.schemas and contracts/openapi.json
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("model_name", MODEL_NAMES)
def test_field_names_requiredness_defaults_and_extra_forbid(model_name: str) -> None:
    be_cls: type[BaseModel] = getattr(backend_schemas, model_name)
    ai_cls: type[BaseModel] = getattr(ai_schemas, model_name)

    assert ai_cls.model_config.get("extra") == "forbid"
    assert be_cls.model_config.get("extra") == "forbid"

    if model_name == "AIAnalyzeRequest":
        # AIAnalyzeRequest accepts the 5 base fields plus optional enriched fields from origin/main.
        assert set(be_cls.model_fields.keys()).issubset(set(ai_cls.model_fields.keys()))
        enriched_only = set(ai_cls.model_fields.keys()) - set(be_cls.model_fields.keys())
        assert enriched_only == {
            "event_id", "camera_id", "zone_id", "event_type", "timestamp",
            "duration_sec", "confidence", "evidence_uri", "evidence_sha256", "metadata",
        }
        for extra_field in enriched_only:
            assert not ai_cls.model_fields[extra_field].is_required()
    else:
        assert set(ai_cls.model_fields.keys()) == set(be_cls.model_fields.keys())

    for field_name in be_cls.model_fields:
        be_field = be_cls.model_fields[field_name]
        ai_field = ai_cls.model_fields[field_name]
        assert ai_field.is_required() == be_field.is_required(), (
            f"{model_name}.{field_name} requiredness mismatch"
        )
        ai_ann = str(ai_field.annotation).replace("ai_service.schemas.", "")
        be_ann = str(be_field.annotation).replace("app.schemas.", "")
        assert ai_ann == be_ann, (
            f"{model_name}.{field_name} type mismatch: {ai_field.annotation} vs {be_field.annotation}"
        )
        assert ai_field.default == be_field.default, (
            f"{model_name}.{field_name} default mismatch"
        )
        assert (ai_field.default_factory is not None) == (be_field.default_factory is not None), (
            f"{model_name}.{field_name} default_factory mismatch"
        )
        assert ai_field.metadata == be_field.metadata, (
            f"{model_name}.{field_name} constraint metadata mismatch: "
            f"{ai_field.metadata} vs {be_field.metadata}"
        )


@pytest.mark.parametrize("model_name", MODEL_NAMES)
def test_json_schema_matches_backend_and_canonical_openapi(model_name: str) -> None:
    openapi = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))["components"]["schemas"]
    be_cls: type[BaseModel] = getattr(backend_schemas, model_name)
    ai_cls: type[BaseModel] = getattr(ai_schemas, model_name)

    ai_schema = _normalize_refs(ai_cls.model_json_schema())
    be_schema = _normalize_refs(be_cls.model_json_schema())
    oa_schema = openapi[model_name]

    assert ai_schema.get("additionalProperties") is False
    assert be_schema.get("additionalProperties") is False
    assert oa_schema.get("additionalProperties") is False

    if model_name == "AIAnalyzeRequest":
        assert set(be_schema["properties"].keys()).issubset(set(ai_schema["properties"].keys()))
        assert set(oa_schema["properties"].keys()) == set(be_schema["properties"].keys())
    else:
        assert set(ai_schema["properties"].keys()) == set(be_schema["properties"].keys())
        assert set(ai_schema["properties"].keys()) == set(oa_schema["properties"].keys())
    assert set(ai_schema.get("required", [])) == set(be_schema.get("required", []))
    assert set(ai_schema.get("required", [])) == set(oa_schema.get("required", []))

    for prop in oa_schema["properties"]:
        strip = ("title", "description", "default")
        ai_p = {k: v for k, v in ai_schema["properties"][prop].items() if k not in strip}
        be_p = {k: v for k, v in be_schema["properties"][prop].items() if k not in strip}
        oa_p = {k: v for k, v in oa_schema["properties"][prop].items() if k not in strip}
        assert ai_p == be_p == oa_p, f"{model_name}.{prop} schema drift: {ai_p} | {be_p} | {oa_p}"


def test_forbidden_privacy_keys_exact_parity() -> None:
    assert ai_schemas.FORBIDDEN_PRIVACY_KEYS == backend_schemas._FORBIDDEN_PRIVACY_KEYS


# ---------------------------------------------------------------------------
# 2. README canonical examples & cross-model serialization round-trips
# ---------------------------------------------------------------------------


def test_readme_canonical_examples_roundtrip_both_models() -> None:
    cv_ex = _extract_readme_json_block("Request Payload (`CVEventIn`")
    req_ex = _extract_readme_json_block("Request Payload Received from Backend (`AIAnalyzeRequest`")
    resp_ex = _extract_readme_json_block("Exact JSON Response Required (`AIAnalyzeResponse`")

    # CVEventIn: backend -> json -> ai_service -> json -> backend
    cv_be = backend_schemas.CVEventIn.model_validate(cv_ex)
    cv_ai = ai_schemas.CVEventIn.model_validate(cv_be.model_dump(mode="json"))
    cv_be_rt = backend_schemas.CVEventIn.model_validate(cv_ai.model_dump(mode="json"))
    assert cv_be_rt.model_dump(mode="json") == cv_be.model_dump(mode="json")

    # OSINTContextItem round-trip from README request
    osint_ex = req_ex["osint_context"][0]
    osint_be = backend_schemas.OSINTContextItem.model_validate(osint_ex)
    osint_ai = ai_schemas.OSINTContextItem.model_validate(osint_be.model_dump(mode="json"))
    osint_be_rt = backend_schemas.OSINTContextItem.model_validate(osint_ai.model_dump(mode="json"))
    assert osint_be_rt.model_dump(mode="json") == osint_be.model_dump(mode="json")

    # AIAnalyzeRequest: backend -> json -> ai_service -> json -> backend
    req_be = backend_schemas.AIAnalyzeRequest.model_validate(req_ex)
    req_ai = ai_schemas.AIAnalyzeRequest.model_validate(req_be.model_dump(mode="json"))
    req_be_rt = backend_schemas.AIAnalyzeRequest.model_validate(
        req_ai.model_dump(mode="json", exclude_unset=True)
    )
    assert req_be_rt.model_dump(mode="json") == req_be.model_dump(mode="json")

    # AIAnalyzeResponse: ai_service -> json -> backend -> json -> ai_service
    resp_ai = ai_schemas.AIAnalyzeResponse.model_validate(resp_ex)
    ai_schemas.validate_response_for_request(req_ai, resp_ai)
    dumped = resp_ai.model_dump(mode="json")
    assert len(dumped) == 10
    resp_be = backend_schemas.AIAnalyzeResponse.model_validate(dumped)
    assert resp_be.model_dump(mode="json") == dumped


def test_response_without_reason_codes_still_serializes_all_ten_fields() -> None:
    resp_ex = _extract_readme_json_block("Exact JSON Response Required (`AIAnalyzeResponse`")
    resp_ex.pop("reason_codes")
    resp_ai = ai_schemas.AIAnalyzeResponse.model_validate(resp_ex)
    dumped = resp_ai.model_dump(mode="json")
    assert "reason_codes" in dumped and dumped["reason_codes"] == []
    assert len(dumped) == 10
    resp_be = backend_schemas.AIAnalyzeResponse.model_validate(dumped)
    assert resp_be.model_dump(mode="json") == dumped


def test_mock_ai_service_ok_and_malformed_compatibility() -> None:
    req_ex = _extract_readme_json_block("Request Payload Received from Backend (`AIAnalyzeRequest`")
    ok_payload = asyncio.run(mock_ai_service.analyze(req_ex, mode="ok"))
    resp_ai = ai_schemas.AIAnalyzeResponse.model_validate(ok_payload)
    resp_be = backend_schemas.AIAnalyzeResponse.model_validate(ok_payload)
    ai_schemas.validate_response_for_request(
        ai_schemas.AIAnalyzeRequest.model_validate(req_ex),
        resp_ai,
    )
    assert resp_ai.model_dump(mode="json") == resp_be.model_dump(mode="json")

    bad_payload = asyncio.run(mock_ai_service.analyze(req_ex, mode="malformed"))
    with pytest.raises(ValidationError):
        ai_schemas.AIAnalyzeResponse.model_validate(bad_payload)
    with pytest.raises(ValidationError):
        backend_schemas.AIAnalyzeResponse.model_validate(bad_payload)


# ---------------------------------------------------------------------------
# 3. Human-review enforcement parity & incident_id check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("threat_score", "confidence", "input_flag", "expected"),
    [
        (69.99, 0.6, False, False),
        (70.0, 0.95, False, True),
        (25.0, 0.59, False, True),
        (25.0, 0.6, True, True),
    ],
)
def test_human_review_policy_matches_backend(
    threat_score: float,
    confidence: float,
    input_flag: bool,
    expected: bool,
) -> None:
    payload = _extract_readme_json_block("Exact JSON Response Required (`AIAnalyzeResponse`")
    payload.update(
        threat_score=threat_score,
        confidence=confidence,
        human_review_required=input_flag,
    )
    ai_resp = ai_schemas.AIAnalyzeResponse.model_validate(payload)
    be_resp = backend_schemas.AIAnalyzeResponse.model_validate(payload)
    assert ai_resp.human_review_required is expected
    assert be_resp.human_review_required is expected


# ---------------------------------------------------------------------------
# 4. Documented intentional runtime validation differences
# ---------------------------------------------------------------------------


def test_documented_stricter_runtime_differences() -> None:
    # A. Boolean reliability: backend currently accepts (coerces via bool <: int);
    #    ai_service intentionally rejects before coercion.
    bool_osint = {
        "source_id": "osint-diff-1",
        "source_name": "Diff Probe",
        "retrieved_at": "2026-12-24T00:00:00Z",
        "reliability": True,
        "summary": "Boolean reliability compatibility probe.",
    }
    backend_schemas.OSINTContextItem.model_validate(bool_osint)
    with pytest.raises(ValidationError):
        ai_schemas.OSINTContextItem.model_validate(bool_osint)

    # B. Nested forbidden privacy keys: backend checks top-level keys only;
    #    ai_service intentionally scans recursively and case-insensitively.
    nested_req = {
        "incident_id": "inc-diff-1",
        "event_ids": ["evt-1"],
        "camera_context": {"nested": {"aadhaar_number": "REDACTED_TEST"}},
    }
    backend_schemas.AIAnalyzeRequest.model_validate(nested_req)
    with pytest.raises(ValidationError):
        ai_schemas.AIAnalyzeRequest.model_validate(nested_req)

    nested_cv = _extract_readme_json_block("Request Payload (`CVEventIn`")
    nested_cv["metadata"] = {"nested": {"face_id": "REDACTED_TEST"}}
    backend_schemas.CVEventIn.model_validate(nested_cv)
    with pytest.raises(ValidationError):
        ai_schemas.CVEventIn.model_validate(nested_cv)


# ---------------------------------------------------------------------------
# 5. Endpoint, config & fallback contract verification
# ---------------------------------------------------------------------------


def test_endpoint_config_and_fallback_contract_alignment() -> None:
    openapi = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    assert "/api/v1/ai/analyze" in openapi["paths"]
    assert "/api/v1/events/ingest" in openapi["paths"]
    assert "201" in openapi["paths"]["/api/v1/events/ingest"]["post"]["responses"]

    main_src = BACKEND_MAIN_PATH.read_text(encoding="utf-8")
    assert '/analyze' in main_src
    for code in ("AI_SERVICE_TIMEOUT", "AI_INVALID_SCHEMA", "AI_SERVICE_ERROR"):
        assert code in main_src

    cfg_src = BACKEND_CONFIG_PATH.read_text(encoding="utf-8")
    assert 'AI_SERVICE_URL: str = "http://localhost:8001"' in cfg_src
    ai_cfg = AIServiceSettings(_env_file=None)
    assert ai_cfg.AI_SERVICE_PORT == 8001
    assert ai_cfg.HIGH_RISK_THREAT_THRESHOLD == 70.0
    assert ai_cfg.LOW_CONFIDENCE_THRESHOLD == 0.6


# ---------------------------------------------------------------------------
# 6. Cross-validate all valid Phase 3 fixtures against actual backend models
# ---------------------------------------------------------------------------


def test_valid_phase3_fixtures_pass_backend_models() -> None:
    for filename, model_name in (
        ("cv_events.json", "CVEventIn"),
        ("osint_context.json", "OSINTContextItem"),
        ("ai_requests.json", "AIAnalyzeRequest"),
    ):
        doc = json.loads((MOCKS_DIR / filename).read_text(encoding="utf-8"))
        be_cls: type[BaseModel] = getattr(backend_schemas, model_name)
        ai_cls: type[BaseModel] = getattr(ai_schemas, model_name)
        for scenario in doc["scenarios"]:
            be_obj = be_cls.model_validate(scenario["payload"])
            ai_obj = ai_cls.model_validate(scenario["payload"])
            ai_dumped = ai_obj.model_dump(mode="json")
            if model_name == "AIAnalyzeRequest":
                ai_dumped = {k: v for k, v in ai_dumped.items() if k in be_cls.model_fields}
            assert ai_dumped == be_obj.model_dump(mode="json")


# ---------------------------------------------------------------------------
# 7. Read-only app/db.py, app/main.py & internal feature separation mappings
# ---------------------------------------------------------------------------


def _parse_incident_db_columns() -> dict[str, tuple[str, str]]:
    """Parse Incident ORM attrs -> (sql_column_name, mapped_column_expr) via AST."""
    db_path = REPO_ROOT / "app" / "db.py"
    tree = ast.parse(db_path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Incident":
            cols: dict[str, tuple[str, str]] = {}
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    attr = stmt.target.id
                    expr = ast.unparse(stmt.value)
                    sql_name = attr
                    if isinstance(stmt.value, ast.Call) and stmt.value.args:
                        first_arg = stmt.value.args[0]
                        if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                            sql_name = first_arg.value
                    cols[attr] = (sql_name, expr)
            return cols
    raise AssertionError("Incident model not found in app/db.py")


def test_incident_db_columns_and_backend_persistence_mapping() -> None:
    cols = _parse_incident_db_columns()

    # Exact DB column names and ORM aliases preserved
    expected_sql_names = {
        "id": "id",
        "event_id": "event_id",
        "camera_id": "camera_id",
        "event_type": "event_type",
        "timestamp": "timestamp",
        "zone_id": "zone_id",
        "duration_sec": "duration_sec",
        "confidence": "confidence",
        "evidence_uri": "evidence_uri",
        "evidence_sha256": "evidence_sha256",
        "metadata_json": "metadata",
        "status": "status",
        "threat_score": "threat_score",
        "human_review_required": "human_review_required",
        "ai_analysis_json": "ai_analysis_json",
        "created_at": "created_at",
    }
    assert {k: v[0] for k, v in cols.items()} == expected_sql_names

    # Verify known length discrepancy is tracked explicitly (not silently ignored):
    # incidents.id is String(64), while AIAnalyzeRequest/Response.incident_id allow maxLength=128.
    assert "String(64)" in cols["id"][1]
    assert "String(64)" in cols["evidence_sha256"][1]
    oa = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))["components"]["schemas"]
    assert oa["AIAnalyzeRequest"]["properties"]["incident_id"]["maxLength"] == 128
    assert oa["AIAnalyzeResponse"]["properties"]["incident_id"]["maxLength"] == 128

    # Verify app/main.py maps CV confidence -> Incident.confidence and AI output -> ai_analysis_json
    main_src = BACKEND_MAIN_PATH.read_text(encoding="utf-8")
    assert "confidence=event.confidence" in main_src
    assert "metadata_json=event.metadata" in main_src
    assert "evidence_sha256=event.evidence_sha256" in main_src
    assert "incident.threat_score = ai_result.threat_score" in main_src
    assert "incident.human_review_required = (" in main_src
    assert "incident.ai_analysis_json = ai_result.model_dump(mode=\"json\")" in main_src
    assert "incident.confidence =" not in main_src  # CV confidence never overwritten by AI!

    # Verify IncidentOut preserves all 15 base API fields.
    # origin/main (d10cedf) also exposes optional ai_analysis_json; older local base f862f55 omits it.
    inc_out_fields = set(oa["IncidentOut"]["properties"].keys())
    base_inc_out_fields = {
        "id", "event_id", "camera_id", "event_type", "timestamp", "zone_id",
        "duration_sec", "confidence", "evidence_uri", "evidence_sha256",
        "metadata", "status", "threat_score", "human_review_required", "created_at",
    }
    assert base_inc_out_fields.issubset(inc_out_fields)
    assert (inc_out_fields - base_inc_out_fields) <= {"ai_analysis_json"}


def test_internal_features_isolated_and_no_direct_db_access_in_ai_service() -> None:
    from ai_service.feature_builder import ALL_12_INTERNAL_FEATURES

    external_fields = (
        set(ai_schemas.AIAnalyzeRequest.model_fields.keys())
        | set(ai_schemas.AIAnalyzeResponse.model_fields.keys())
    )
    # Only internal feature names that intentionally do NOT leak into AIAnalyzeRequest/Response
    # (event_type and duration_sec are accepted as optional enriched inputs from origin/main):
    internal_only = set(ALL_12_INTERNAL_FEATURES) - external_fields
    assert internal_only == set(ALL_12_INTERNAL_FEATURES) - {"event_type", "duration_sec"}

    # Confirm zero direct database imports anywhere inside ai_service/ runtime modules.
    ai_dir = REPO_ROOT / "ai_service"
    forbidden_imports = {"sqlalchemy", "asyncpg", "aiosqlite", "psycopg", "psycopg2"}
    for py_file in ai_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    assert root not in forbidden_imports, f"{py_file.name} imports {alias.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                assert root not in forbidden_imports, f"{py_file.name} imports {node.module}"
                assert node.module != "app.db", f"{py_file.name} imports app.db"
