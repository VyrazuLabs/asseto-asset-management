"""
Provider-agnostic LLM service.

The orchestrator should depend only on ``LLMService`` (or ``BaseLLMProvider``)
and never import a provider SDK directly.

Usage from an orchestrator:
    service = LLMService()  # uses default provider ("gemini") + settings.GEMINI_API_KEY
    reply = service.generate_response(context, message)

For tool calling:
    response = service.generate(context, message, tools=[...])
    if response.has_tool_calls: ...
"""

from typing import Any

from django.conf import settings

from .base import (
    BaseLLMProvider,
    LLMConfigurationError,
    LLMResponse,
    LLMServiceError,
    ToolCall,
)
from .service_providers.gemini import DEFAULT_GEMINI_MODEL, GeminiProvider

__all__ = [
    "BaseLLMProvider",
    "DEFAULT_GEMINI_MODEL",
    "GeminiProvider",
    "LLMConfigurationError",
    "LLMResponse",
    "LLMService",
    "LLMServiceError",
    "ToolCall",
]


class LLMService:
    """
    Provider-agnostic facade used by the orchestrator.

    Examples:
        LLMService().generate_response(context, message)          # default provider
        LLMService(provider="gemini", model="gemini-2.5-pro")      # pick model
        LLMService(provider=my_custom_provider_instance)          # DI
        LLMService.register_provider("my_provider", MyProvider)   # extend
    """

    providers: dict[str, type[BaseLLMProvider]] = {
        "gemini": GeminiProvider,
    }

    def __init__(
        self,
        provider: str | BaseLLMProvider | None = None,
        **provider_kwargs: Any,
    ):
        self.provider_name: str
        if isinstance(provider, BaseLLMProvider):
            self.provider = provider
            self.provider_name = provider.__class__.__name__.lower()
            return

        name = str(
            provider or getattr(settings, "LLM_PROVIDER", None) or "gemini"
        ).lower()

        if name not in self.providers:
            available = ", ".join(sorted(self.providers))
            raise LLMConfigurationError(
                f"Unknown LLM provider '{name}'. Available providers: {available}."
            )

        self.provider_name = name
        self.provider: BaseLLMProvider = self.providers[name](**provider_kwargs)

    @classmethod
    def register_provider(cls, name: str, provider_cls: type[BaseLLMProvider]) -> None:
        """Register a new provider class so it can be selected by name."""
        if not issubclass(provider_cls, BaseLLMProvider):
            raise TypeError("provider_cls must subclass BaseLLMProvider.")
        cls.providers[name.lower()] = provider_cls

    def generate(
        self,
        context: Any = None,
        message: str = "",
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        """Return a normalized LLM response (text and/or tool calls)."""
        extra_kwargs: dict[str, Any] = {}
        if temperature is not None:
            extra_kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            extra_kwargs["max_output_tokens"] = max_output_tokens
        if tools is not None:
            extra_kwargs["tools"] = tools

        return self.provider.generate(
            context=context,
            message=message,
            **extra_kwargs,
        )

    def generate_response(
        self,
        context: Any = None,
        message: str = "",
        *,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        # Backward-compatible text-only API.
        extra_kwargs: dict[str, Any] = {}
        if temperature is not None:
            extra_kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            extra_kwargs["max_output_tokens"] = max_output_tokens

        response = self.provider.generate(
            context=context,
            message=message,
            **extra_kwargs,
        )
        return (response.text or "").strip()
