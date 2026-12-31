"""Asynchronous HTTPX client for local Ollama structured JSON generation.

The LLM generates **narrative fields only** (``summary``, ``explanation``,
``recommended_review``). It must never calculate or override deterministic
``threat_score``, ``confidence``, ``reason_codes``, or ``human_review_required``.

Internal models in this module (``LLMNarrativeOutput``,
``OllamaGenerationResult``) are intentionally kept separate from canonical
external API schemas in ``ai_service/schemas.py``.
"""

from dataclasses import dataclass
import json
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ai_service.config import AIServiceSettings

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class OllamaClientError(RuntimeError):
    """Base exception for Ollama client failures."""


class OllamaConfigurationError(OllamaClientError):
    """Raised when Ollama client configuration is invalid or unsafe."""


class OllamaConnectionError(OllamaClientError):
    """Raised when the local Ollama server cannot be reached."""


class OllamaTimeoutError(OllamaClientError):
    """Raised when an Ollama request exceeds the configured timeout."""


class OllamaResponseError(OllamaClientError):
    """Raised when Ollama returns HTTP errors, malformed JSON, or invalid schema."""


class LLMNarrativeOutput(BaseModel):
    """Internal schema constraining local LLM output to narrative fields only.

    Explicitly forbids extra keys so the LLM cannot inject or override
    threat_score, confidence, reason_codes, or human_review_required.
    """

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(..., min_length=1)
    explanation: str = Field(..., min_length=1)
    recommended_review: str = Field(..., min_length=1)


@dataclass(frozen=True)
class OllamaGenerationResult:
    """Internal structured result with timing metadata from Ollama."""

    narrative: LLMNarrativeOutput
    model: str
    prompt_eval_count: int | None
    eval_count: int | None
    total_duration_ms: float | None
    load_duration_ms: float | None
    prompt_eval_duration_ms: float | None
    eval_duration_ms: float | None
    done_reason: str | None


def _ns_to_ms(value: Any) -> float | None:
    """Convert Ollama nanosecond duration values to milliseconds."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return round(float(value) / 1_000_000.0, 2)
    return None


def _validate_base_url(base_url: str, *, allow_non_loopback: bool) -> str:
    """Ensure Ollama base URL is valid and localhost-bound by default."""
    cleaned = base_url.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise OllamaConfigurationError(f"Invalid OLLAMA_BASE_URL: '{base_url}'.")
    if not allow_non_loopback and parsed.hostname.lower() not in _LOOPBACK_HOSTS:
        raise OllamaConfigurationError(
            f"Refusing non-loopback OLLAMA_BASE_URL host '{parsed.hostname}'. "
            "Keep Ollama bound to localhost."
        )
    return cleaned


class OllamaClient:
    """Async HTTPX client calling Ollama ``/api/chat`` with JSON schema output."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: float = 4.0,
        num_ctx: int = 2048,
        num_predict: int = 350,
        temperature: float = 0.0,
        keep_alive: str = "10m",
        allow_non_loopback: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not model or not model.strip():
            raise OllamaConfigurationError(
                "OLLAMA_MODEL is not configured; refusing to fall back to a hardcoded model."
            )
        if timeout_seconds <= 0:
            raise OllamaConfigurationError("timeout_seconds must be > 0.")
        if num_ctx < 256:
            raise OllamaConfigurationError("num_ctx must be >= 256.")
        if num_predict < 16:
            raise OllamaConfigurationError("num_predict must be >= 16.")

        self.base_url = _validate_base_url(base_url, allow_non_loopback=allow_non_loopback)
        self.model = model.strip()
        self.timeout_seconds = timeout_seconds
        self.num_ctx = num_ctx
        self.num_predict = num_predict
        self.temperature = temperature
        self.keep_alive = keep_alive
        self._transport = transport

    @classmethod
    def from_settings(
        cls,
        settings: AIServiceSettings,
        *,
        num_ctx: int = 2048,
        num_predict: int = 350,
        temperature: float = 0.0,
        keep_alive: str = "10m",
        allow_non_loopback: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> "OllamaClient":
        """Construct an ``OllamaClient`` from typed ``AIServiceSettings``."""
        return cls(
            base_url=settings.OLLAMA_BASE_URL,
            model=settings.OLLAMA_MODEL,
            timeout_seconds=settings.OLLAMA_TIMEOUT_SECONDS,
            num_ctx=num_ctx,
            num_predict=num_predict,
            temperature=temperature,
            keep_alive=keep_alive,
            allow_non_loopback=allow_non_loopback,
            transport=transport,
        )

    @property
    def chat_thinking_options(self) -> dict[str, bool]:
        """Qwen3 supports explicit non-thinking mode; older models keep prior payload."""
        family = self.model.rsplit("/", 1)[-1].split(":", 1)[0].lower()
        return {"think": False} if family == "qwen3" else {}

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout_seconds,
            transport=self._transport,
        )

    async def health_check(self) -> bool:
        """Return True if the local Ollama server responds 200 to ``GET /api/tags``."""
        try:
            async with self._build_client() as client:
                resp = await client.get("/api/tags")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    async def generate_narrative(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
    ) -> OllamaGenerationResult:
        """Request strictly schema-constrained narrative JSON from Ollama.

        Raises typed ``OllamaClientError`` subclasses on connection errors,
        timeouts, HTTP errors, malformed JSON, or invalid output fields.
        Never fabricates replacement analysis.
        """
        if not system_prompt.strip():
            raise OllamaConfigurationError("system_prompt must not be empty.")
        if not user_prompt.strip():
            raise OllamaConfigurationError("user_prompt must not be empty.")

        effective_timeout = (
            float(timeout_seconds)
            if timeout_seconds is not None
            else self.timeout_seconds
        )
        if effective_timeout <= 0:
            raise OllamaTimeoutError("Request deadline exhausted before Ollama call.")

        request_body: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            **self.chat_thinking_options,
            "format": LLMNarrativeOutput.model_json_schema(),
            "keep_alive": self.keep_alive,
            "options": {
                "temperature": self.temperature,
                "num_ctx": self.num_ctx,
                "num_predict": self.num_predict,
            },
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }

        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=effective_timeout,
                transport=self._transport,
            ) as client:
                resp = await client.post("/api/chat", json=request_body)
        except httpx.TimeoutException as exc:
            raise OllamaTimeoutError(
                f"Ollama request timed out after {effective_timeout:.2f}s."
            ) from exc
        except httpx.ConnectError as exc:
            raise OllamaConnectionError(
                f"Unable to connect to Ollama at {self.base_url}."
            ) from exc
        except httpx.HTTPError as exc:
            raise OllamaConnectionError(
                f"HTTP transport error communicating with Ollama: {type(exc).__name__}."
            ) from exc

        if resp.status_code >= 400:
            raise OllamaResponseError(
                f"Ollama returned HTTP {resp.status_code}: {resp.text[:240]}"
            )

        try:
            envelope = resp.json()
        except ValueError as exc:
            raise OllamaResponseError("Ollama response body is not valid JSON.") from exc

        if not isinstance(envelope, dict):
            raise OllamaResponseError("Ollama response envelope must be a JSON object.")

        message = envelope.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise OllamaResponseError("Ollama response missing non-empty message.content.")

        try:
            narrative_raw = json.loads(content)
        except ValueError as exc:
            raise OllamaResponseError(
                "Ollama message.content is not valid JSON."
            ) from exc

        try:
            narrative = LLMNarrativeOutput.model_validate(narrative_raw)
        except ValidationError as exc:
            raise OllamaResponseError(
                f"Ollama JSON failed LLMNarrativeOutput validation: {exc}"
            ) from exc

        return OllamaGenerationResult(
            narrative=narrative,
            model=str(envelope.get("model", self.model)),
            prompt_eval_count=envelope.get("prompt_eval_count"),
            eval_count=envelope.get("eval_count"),
            total_duration_ms=_ns_to_ms(envelope.get("total_duration")),
            load_duration_ms=_ns_to_ms(envelope.get("load_duration")),
            prompt_eval_duration_ms=_ns_to_ms(envelope.get("prompt_eval_duration")),
            eval_duration_ms=_ns_to_ms(envelope.get("eval_duration")),
            done_reason=envelope.get("done_reason"),
        )
