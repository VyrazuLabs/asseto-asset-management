"""
Shared provider-agnostic contracts and exceptions for LLM services.

Kept separate from ``llm_service.py`` and individual providers so both can
import these without circular dependencies.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMServiceError(Exception):
    """Provider-neutral error raised when an LLM call fails."""


class LLMConfigurationError(LLMServiceError):
    """Raised when provider configuration (API key, provider name, etc.) is invalid."""


@dataclass
class ToolCall:
    """Normalized tool/function call requested by an LLM."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    id: str | None = None
    # Provider-specific metadata (e.g. Gemini thought_signature). Kept opaque.
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = {"id": self.id, "name": self.name, "arguments": self.arguments}
        if self.extra:
            data["extra"] = self.extra
        return data


@dataclass
class LLMResponse:
    """Normalized LLM response.

    `text` contains the assistant text when present.
    `tool_calls` contains provider-normalized tool calls when the model wants to
    use tools.
    `raw` may contain the provider-native response object.
    """

    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None

    @property
    def has_tool_calls(self) -> bool:
        return bool(self.tool_calls)


class BaseLLMProvider(ABC):
    """Interface every LLM provider implementation must follow."""

    def generate(
        self,
        context: Any = None,
        message: str = "",
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        """
        Generate a normalized response.

        Providers should override this method to support tool calling. The default
        implementation preserves backward compatibility for providers that only
        implement ``generate_response()``.
        """
        # Backward-compat: older providers implement generate_response() only.
        if type(self).generate_response is not BaseLLMProvider.generate_response:
            text = self.generate_response(
                context=context,
                message=message,
                temperature=temperature,
                max_output_tokens=max_output_tokens,
            )
            return LLMResponse(text=text or "")
        raise NotImplementedError("LLM providers must implement generate() or generate_response().")

    @abstractmethod
    def generate_response(
        self,
        context: Any = None,
        message: str = "",
        *,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        """Generate and return a text response for ``message`` given ``context``."""
        raise NotImplementedError


def _clean_secret(value: Any) -> str:
    """Strip whitespace and surrounding quotes from an API key value."""
    if not value or not isinstance(value, str):
        return ""
    return value.strip().strip("\"'").strip()
