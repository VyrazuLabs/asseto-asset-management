"""
Google Gemini provider implementation using the official ``google-genai`` SDK.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from django.conf import settings

from ..base import (
    BaseLLMProvider,
    LLMConfigurationError,
    LLMServiceError,
    _clean_secret,
)

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


class GeminiProvider(BaseLLMProvider):
    """Google Gemini implementation of ``BaseLLMProvider``."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        client: Any | None = None,
    ):
        self.api_key = _clean_secret(
            api_key
            if api_key is not None
            else getattr(settings, "GEMINI_API_KEY", None)
        )
        self.model = (
            model or getattr(settings, "GEMINI_MODEL", None) or DEFAULT_GEMINI_MODEL
        )
        self._client = client

    def _get_client(self):
        if self._client is None:
            if not self.api_key:
                raise LLMConfigurationError(
                    "Gemini API key is not configured. Set GEMINI_API_KEY in .env / settings."
                )
            try:
                from google import genai
            except ImportError as exc:
                raise LLMConfigurationError(
                    "The 'google-genai' package is not installed. "
                    "Install it with: pip install google-genai"
                ) from exc
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def generate_response(
        self,
        context: Any = None,
        message: str = "",
        *,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> str:
        clean_message = message.strip() if isinstance(message, str) else ""
        if not clean_message:
            raise ValueError("message must be a non-empty string.")

        system_parts, contents = self._build_contents(context)
        contents.append({"role": "user", "parts": [{"text": clean_message}]})

        config_kwargs: dict[str, Any] = {}
        if system_parts:
            config_kwargs["system_instruction"] = "\n\n".join(system_parts)
        if temperature is not None:
            config_kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            config_kwargs["max_output_tokens"] = max_output_tokens

        try:
            from google.genai import types

            config = types.GenerateContentConfig(**config_kwargs)
            response = self._get_client().models.generate_content(
                model=self.model,
                contents=contents,
                config=config,
            )
        except LLMServiceError:
            raise
        except Exception as exc:
            raise LLMServiceError(f"Gemini request failed: {exc}") from exc

        text = getattr(response, "text", None)
        if not text or not text.strip():
            raise LLMServiceError("Gemini returned an empty response.")
        return text.strip()

    @classmethod
    def _build_contents(cls, context: Any) -> tuple[list[str], list[dict[str, Any]]]:
        """Convert provider-neutral context into Gemini system text + contents."""
        system_parts: list[str] = []
        contents: list[dict[str, Any]] = []

        if context is None:
            return system_parts, contents

        if isinstance(context, str):
            if context.strip():
                system_parts.append(context.strip())
            return system_parts, contents

        if isinstance(context, Mapping):
            system_text = context.get("system") or context.get("system_instruction")
            if isinstance(system_text, str) and system_text.strip():
                system_parts.append(system_text.strip())
            messages = context.get("messages") or context.get("history") or []
            cls._extend_history(messages, system_parts, contents)
            return system_parts, contents

        if isinstance(context, Sequence):
            cls._extend_history(context, system_parts, contents)
            return system_parts, contents

        raise ValueError(
            "context must be None, a string, a list of messages, or a dict "
            "with 'system'/'messages' keys."
        )

    @classmethod
    def _extend_history(
        cls,
        history: Sequence[Any],
        system_parts: list[str],
        contents: list[dict[str, Any]],
    ) -> None:
        if not isinstance(history, Sequence) or isinstance(history, (str, bytes)):
            raise ValueError("context messages/history must be a list of messages.")

        for item in history:
            role, text = cls._extract_role_and_text(item)
            if not text:
                continue
            if role == "system":
                system_parts.append(text)
                continue
            gemini_role = "model" if role in ("assistant", "model", "bot") else "user"
            contents.append({"role": gemini_role, "parts": [{"text": text}]})

    @staticmethod
    def _extract_role_and_text(item: Any) -> tuple[str, str]:
        if isinstance(item, str):
            return "user", item.strip()

        if isinstance(item, Mapping):
            role = str(item.get("role") or item.get("sender") or "user").lower()
            raw_text = (
                item.get("text") or item.get("content") or item.get("message") or ""
            )
            return role, str(raw_text).strip() if raw_text else ""

        if (
            isinstance(item, Sequence)
            and not isinstance(item, (str, bytes))
            and len(item) == 2
        ):
            role, text = item
            return str(role).lower(), str(text or "").strip()

        raise ValueError(f"Unsupported message item in context: {item!r}")
