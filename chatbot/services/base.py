"""
Shared provider-agnostic contracts and exceptions for LLM services.

Kept separate from ``llm_service.py`` and individual providers so both can
import these without circular dependencies.
"""

from abc import ABC, abstractmethod
from typing import Any


class LLMServiceError(Exception):
    """Provider-neutral error raised when an LLM call fails."""


class LLMConfigurationError(LLMServiceError):
    """Raised when provider configuration (API key, provider name, etc.) is invalid."""


class BaseLLMProvider(ABC):
    """Interface every LLM provider implementation must follow."""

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
