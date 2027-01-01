"""Versioned prompt registry for DRISHTI /ai_service.

Prompt templates are stored in versioned modules separate from application
logic so changes are auditable and reproducible.
"""

from dataclasses import dataclass

from ai_service.prompts import v1_0, v1_1, v1_2, v1_3, v1_4, v1_5


@dataclass(frozen=True)
class PromptSpec:
    """Immutable specification for one versioned system prompt."""

    version: str
    system_prompt: str


DEFAULT_PROMPT_VERSION: str = v1_0.PROMPT_VERSION

PROMPT_REGISTRY: dict[str, PromptSpec] = {
    v1_0.PROMPT_VERSION: PromptSpec(
        version=v1_0.PROMPT_VERSION,
        system_prompt=v1_0.SYSTEM_PROMPT,
    ),
    v1_1.PROMPT_VERSION: PromptSpec(
        version=v1_1.PROMPT_VERSION,
        system_prompt=v1_1.SYSTEM_PROMPT,
    ),
    v1_2.PROMPT_VERSION: PromptSpec(
        version=v1_2.PROMPT_VERSION,
        system_prompt=v1_2.SYSTEM_PROMPT,
    ),
    v1_3.PROMPT_VERSION: PromptSpec(
        version=v1_3.PROMPT_VERSION,
        system_prompt=v1_3.SYSTEM_PROMPT,
    ),
    v1_4.PROMPT_VERSION: PromptSpec(
        version=v1_4.PROMPT_VERSION,
        system_prompt=v1_4.SYSTEM_PROMPT,
    ),
    v1_5.PROMPT_VERSION: PromptSpec(
        version=v1_5.PROMPT_VERSION,
        system_prompt=v1_5.SYSTEM_PROMPT,
    ),
}


def get_prompt_spec(version: str = DEFAULT_PROMPT_VERSION) -> PromptSpec:
    """Return the versioned PromptSpec or raise ValueError if unknown."""
    spec = PROMPT_REGISTRY.get(version)
    if spec is None:
        supported = ", ".join(sorted(PROMPT_REGISTRY.keys()))
        raise ValueError(
            f"Unknown system prompt version '{version}'. Supported versions: {supported}."
        )
    return spec
