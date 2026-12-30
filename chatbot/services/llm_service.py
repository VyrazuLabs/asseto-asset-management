"""
Provider-agnostic LLM service.

The orchestrator should depend only on ``LLMService`` (or ``BaseLLMProvider``)
and never import a provider SDK directly.

Usage from an orchestrator:
    service = LLMService()  # uses default provider ("gemini") + settings.GEMINI_API_KEY
    reply = service.generate_response(context, message)

Provider implementations live in ``chatbot/services/service_provider/``
(e.g. ``GeminiProvider`` in ``service_provider/gemini_service.py``) and are
registered in ``LLMService.providers``.

``context`` can be:
  - ``None``
  - a string of background / system instructions
  - a list of prior chat turns, e.g. ``[{"role": "user", "content": "..."},
    {"role": "assistant", "content": "..."}]`` (roles: user/model/assistant/system)
  - ``{"system": "...", "messages": [...]}`` combining instructions + history
"""

from typing import Any

from django.conf import settings

from .base import BaseLLMProvider, LLMConfigurationError, LLMServiceError
from .service_providers.gemini import DEFAULT_GEMINI_MODEL, GeminiProvider

__all__ = [
    "BaseLLMProvider",
    "DEFAULT_GEMINI_MODEL",
    "GeminiProvider",
    "LLMConfigurationError",
    "LLMService",
    "LLMServiceError",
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

    def generate_response(
        self,
        context: Any = None,
        message: str = "",
        *,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        # Send message and context to LLM
        # Return generated response
        extra_kwargs: dict[str, Any] = {}
        if temperature is not None:
            extra_kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            extra_kwargs["max_output_tokens"] = max_output_tokens

        return self.provider.generate_response(
            context=context,
            message=message,
            **extra_kwargs,
        )
