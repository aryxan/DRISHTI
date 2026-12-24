"""Deterministic unit tests for OllamaClient using httpx.MockTransport.

No running Ollama instance or downloaded model is required.
"""

import asyncio
import json
from pathlib import Path
import sys

import httpx
import pytest
from pydantic import ValidationError

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ai_service.config import AIServiceSettings  # noqa: E402
from ai_service.ollama_client import (  # noqa: E402
    LLMNarrativeOutput,
    OllamaClient,
    OllamaConfigurationError,
    OllamaConnectionError,
    OllamaResponseError,
    OllamaTimeoutError,
)


def _ok_envelope(content_obj: dict, model: str = "test-model") -> dict:
    return {
        "model": model,
        "message": {"role": "assistant", "content": json.dumps(content_obj)},
        "done": True,
        "done_reason": "stop",
        "total_duration": 850_000_000,
        "load_duration": 50_000_000,
        "prompt_eval_count": 120,
        "prompt_eval_duration": 200_000_000,
        "eval_count": 48,
        "eval_duration": 600_000_000,
    }


def test_narrative_output_schema_forbids_scoring_fields() -> None:
    assert set(LLMNarrativeOutput.model_fields.keys()) == {
        "summary",
        "explanation",
        "recommended_review",
    }
    for forbidden in ("threat_score", "confidence", "reason_codes", "human_review_required"):
        with pytest.raises(ValidationError):
            LLMNarrativeOutput.model_validate(
                {
                    "summary": "s",
                    "explanation": "e",
                    "recommended_review": "r",
                    forbidden: 99,
                }
            )


def test_configuration_guards() -> None:
    with pytest.raises(OllamaConfigurationError, match="OLLAMA_MODEL"):
        OllamaClient(base_url="http://127.0.0.1:11434", model="")
    with pytest.raises(OllamaConfigurationError, match="non-loopback"):
        OllamaClient(base_url="http://example.com:11434", model="test-model")
    with pytest.raises(OllamaConfigurationError):
        OllamaClient(base_url="http://127.0.0.1:11434", model="test-model", timeout_seconds=0)
    with pytest.raises(OllamaConfigurationError):
        OllamaClient(base_url="http://127.0.0.1:11434", model="test-model", num_ctx=64)
    with pytest.raises(OllamaConfigurationError):
        OllamaClient(base_url="http://127.0.0.1:11434", model="test-model", num_predict=4)


def test_from_settings_uses_configured_values() -> None:
    settings = AIServiceSettings(
        _env_file=None,
        OLLAMA_BASE_URL="http://localhost:11434",
        OLLAMA_MODEL="configured-model",
        OLLAMA_TIMEOUT_SECONDS=6.5,
    )
    client = OllamaClient.from_settings(settings)
    assert client.base_url == "http://localhost:11434"
    assert client.model == "configured-model"
    assert client.timeout_seconds == 6.5


def test_generate_narrative_happy_path_and_request_shape() -> None:
    captured: dict = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/chat"
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json=_ok_envelope(
                {
                    "summary": "Event ID referenced; no CV observations supplied.",
                    "explanation": "Insufficient event detail to assess activity type.",
                    "recommended_review": "Review incident feed manually.",
                },
                model="configured-model",
            ),
        )

    client = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="configured-model",
        num_ctx=2048,
        num_predict=200,
        temperature=0.0,
        transport=httpx.MockTransport(_handler),
    )
    result = asyncio.run(
        client.generate_narrative(
            system_prompt="Return structured JSON only.",
            user_prompt="Analyze incident payload.",
        )
    )
    assert captured["body"]["model"] == "configured-model"
    assert captured["body"]["stream"] is False
    assert captured["body"]["format"] == LLMNarrativeOutput.model_json_schema()
    assert captured["body"]["options"] == {
        "temperature": 0.0,
        "num_ctx": 2048,
        "num_predict": 200,
    }
    assert result.model == "configured-model"
    assert result.prompt_eval_count == 120
    assert result.eval_count == 48
    assert result.total_duration_ms == 850.0
    assert result.load_duration_ms == 50.0
    assert result.prompt_eval_duration_ms == 200.0
    assert result.eval_duration_ms == 600.0
    assert result.done_reason == "stop"


def test_generate_narrative_rejects_extra_score_fields_from_llm() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=_ok_envelope(
                {
                    "summary": "s",
                    "explanation": "e",
                    "recommended_review": "r",
                    "threat_score": 0.0,
                }
            ),
        )

    client = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="configured-model",
        transport=httpx.MockTransport(_handler),
    )
    with pytest.raises(OllamaResponseError, match="LLMNarrativeOutput"):
        asyncio.run(client.generate_narrative(system_prompt="sys", user_prompt="usr"))


def test_generate_narrative_handles_timeout_connection_http_and_bad_json() -> None:
    # 1. Timeout
    def _timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    c_timeout = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        timeout_seconds=1.0,
        transport=httpx.MockTransport(_timeout),
    )
    with pytest.raises(OllamaTimeoutError):
        asyncio.run(c_timeout.generate_narrative(system_prompt="sys", user_prompt="usr"))

    # 2. Connection error
    def _connect_err(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    c_conn = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        transport=httpx.MockTransport(_connect_err),
    )
    with pytest.raises(OllamaConnectionError):
        asyncio.run(c_conn.generate_narrative(system_prompt="sys", user_prompt="usr"))

    # 3. HTTP 500
    c_http = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        transport=httpx.MockTransport(lambda req: httpx.Response(500, text="boom")),
    )
    with pytest.raises(OllamaResponseError, match="HTTP 500"):
        asyncio.run(c_http.generate_narrative(system_prompt="sys", user_prompt="usr"))

    # 4. Non-JSON HTTP envelope
    c_env = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text="not-json")),
    )
    with pytest.raises(OllamaResponseError, match="not valid JSON"):
        asyncio.run(c_env.generate_narrative(system_prompt="sys", user_prompt="usr"))

    # 5. Non-JSON message.content
    c_content = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"message": {"content": "{broken"}})
        ),
    )
    with pytest.raises(OllamaResponseError, match="message.content is not valid JSON"):
        asyncio.run(c_content.generate_narrative(system_prompt="sys", user_prompt="usr"))

    # 6. Missing message.content
    c_empty = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"message": {}})),
    )
    with pytest.raises(OllamaResponseError, match="missing non-empty"):
        asyncio.run(c_empty.generate_narrative(system_prompt="sys", user_prompt="usr"))


def test_health_check_true_and_false() -> None:
    c_ok = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json={"models": []})),
    )
    assert asyncio.run(c_ok.health_check()) is True

    def _down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    c_down = OllamaClient(
        base_url="http://127.0.0.1:11434",
        model="m",
        transport=httpx.MockTransport(_down),
    )
    assert asyncio.run(c_down.health_check()) is False
