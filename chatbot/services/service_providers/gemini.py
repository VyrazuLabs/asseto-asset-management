"""
Google Gemini provider implementation using the official ``google-genai`` SDK.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from django.conf import settings

from ..base import (
    BaseLLMProvider,
    LLMConfigurationError,
    LLMResponse,
    LLMServiceError,
    ToolCall,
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
        response = self.generate(
            context=context,
            message=message,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
        if not response.text.strip():
            raise LLMServiceError("Gemini returned an empty response.")
        return response.text.strip()

    def generate(
        self,
        context: Any = None,
        message: str = "",
        *,
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_output_tokens: int | None = None,
    ) -> LLMResponse:
        clean_message = message.strip() if isinstance(message, str) else ""
        system_parts, contents = self._build_contents(context)

        # Allow tool-only follow-up turns (message may be empty when sending tool results).
        if clean_message:
            contents.append({"role": "user", "parts": [{"text": clean_message}]})

        if not contents and not clean_message:
            raise ValueError("message must be a non-empty string when no context messages are provided.")

        config_kwargs: dict[str, Any] = {}
        if system_parts:
            config_kwargs["system_instruction"] = "\n\n".join(system_parts)
        if temperature is not None:
            config_kwargs["temperature"] = temperature
        if max_output_tokens is not None:
            config_kwargs["max_output_tokens"] = max_output_tokens
        if tools:
            config_kwargs["tools"] = [self._to_gemini_tool_declarations(tools)]

        try:
            from google.genai import types

            config = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None
            request_kwargs: dict[str, Any] = {
                "model": self.model,
                "contents": contents,
            }
            if config is not None:
                request_kwargs["config"] = config

            response = self._get_client().models.generate_content(**request_kwargs)
        except LLMServiceError:
            raise
        except Exception as exc:
            raise LLMServiceError(f"Gemini request failed: {exc}") from exc

        return self._parse_response(response)

    @classmethod
    def _sanitize_schema_for_gemini(cls, value: Any) -> Any:
        """
        Remove JSON-schema fields that Gemini function declarations reject.

        Gemini's function declaration schema is a restricted subset; fields like
        ``additionalProperties`` cause INVALID_ARGUMENT errors.
        """
        unsupported_keys = {
            "additionalProperties",
            "additional_properties",
            "$schema",
            "$id",
            "title",
            "examples",
        }

        if isinstance(value, dict):
            cleaned: dict[str, Any] = {}
            for key, item in value.items():
                if key in unsupported_keys:
                    continue
                cleaned[key] = cls._sanitize_schema_for_gemini(item)
            return cleaned

        if isinstance(value, list):
            return [cls._sanitize_schema_for_gemini(item) for item in value]

        return value

    @classmethod
    def _to_gemini_tool_declarations(cls, tools: list[dict[str, Any]]) -> dict[str, Any]:
        """Convert provider-agnostic tool defs to Gemini function declarations."""
        declarations: list[dict[str, Any]] = []
        for tool in tools or []:
            if not isinstance(tool, dict):
                continue
            # Accept either our internal shape or a Gemini-like {"function_declarations": ...} wrapper.
            if "function_declarations" in tool and isinstance(tool["function_declarations"], list):
                for decl in tool["function_declarations"]:
                    if isinstance(decl, dict):
                        declarations.append(cls._sanitize_schema_for_gemini(decl))
                continue

            fn = tool.get("function") if isinstance(tool.get("function"), dict) else None
            name = (fn or tool).get("name")
            description = (fn or tool).get("description", "")
            parameters = (fn or tool).get("parameters")
            if not name:
                continue
            decl: dict[str, Any] = {"name": str(name), "description": str(description or "")}
            if isinstance(parameters, dict):
                decl["parameters"] = cls._sanitize_schema_for_gemini(parameters)
            declarations.append(decl)
        return {"function_declarations": declarations}

    @classmethod
    def _parse_response(cls, response: Any) -> LLMResponse:
        """Extract normalized text and tool calls from a Gemini response."""
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []

        candidates = getattr(response, "candidates", None) or []
        for candidate in candidates:
            content = getattr(candidate, "content", None)
            parts = getattr(content, "parts", None) or []
            for part in parts:
                function_call = getattr(part, "function_call", None)
                if function_call is not None:
                    name = getattr(function_call, "name", None) or ""
                    args = getattr(function_call, "args", None) or {}
                    if isinstance(args, Mapping):
                        arguments = dict(args)
                    else:
                        # google-genai may return a MapComposite/proto-like object
                        try:
                            arguments = dict(args)
                        except Exception:
                            arguments = {"value": args}
                    if name:
                        extra: dict[str, Any] = {}
                        # Gemini 2.5+ may require thought_signature on function_call parts
                        # when the model's tool-call turn is sent back in history.
                        thought_signature = getattr(part, "thought_signature", None)
                        if thought_signature is None and isinstance(part, Mapping):
                            thought_signature = part.get("thought_signature")
                        if thought_signature:
                            extra["thought_signature"] = thought_signature
                        tool_calls.append(
                            ToolCall(name=str(name), arguments=arguments, extra=extra)
                        )
                    continue

                text = getattr(part, "text", None)
                if isinstance(text, str) and text.strip():
                    text_parts.append(text)

        # Fallback: some SDK responses expose .text even when parts aren't iterated as expected.
        if not text_parts and not tool_calls:
            text = getattr(response, "text", None)
            if isinstance(text, str) and text.strip():
                text_parts.append(text)

        return LLMResponse(text="\n".join(text_parts).strip(), tool_calls=tool_calls, raw=response)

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
            normalized = cls._normalize_history_item(item)
            if normalized is None:
                continue
            role, payload = normalized
            if role == "system":
                if payload.get("text"):
                    system_parts.append(payload["text"])
                continue
            contents.append(payload)

    @classmethod
    def _normalize_history_item(cls, item: Any) -> tuple[str, dict[str, Any]] | None:
        """Normalize a history item into a Gemini content dict."""
        if isinstance(item, str):
            text = item.strip()
            return ("user", {"role": "user", "parts": [{"text": text}]}) if text else None

        if isinstance(item, Mapping):
            role = str(item.get("role") or item.get("sender") or "user").lower()

            # Tool/function result message (provider-neutral shape used by orchestrator).
            if role in {"tool", "function"}:
                name = str(item.get("name") or item.get("tool_name") or "tool")
                response = item.get("response")
                if response is None:
                    response = item.get("content", item.get("result", {}))
                if isinstance(response, str):
                    try:
                        import json as _json

                        parsed = _json.loads(response)
                        response = parsed if isinstance(parsed, (dict, list)) else {"result": response}
                    except Exception:
                        response = {"result": response}
                elif not isinstance(response, Mapping):
                    response = {"result": response}
                return (
                    "user",
                    {
                        "role": "user",
                        "parts": [{"function_response": {"name": name, "response": dict(response)}}],
                    },
                )

            # Assistant message that previously requested tool calls.
            tool_calls = item.get("tool_calls")
            if tool_calls and isinstance(tool_calls, list):
                parts: list[dict[str, Any]] = []
                text = item.get("text") or item.get("content")
                if isinstance(text, str) and text.strip():
                    parts.append({"text": text.strip()})
                for tc in tool_calls:
                    if not isinstance(tc, dict):
                        continue
                    tc_name = tc.get("name") or ((tc.get("function") or {}) if isinstance(tc.get("function"), dict) else {}).get("name")
                    tc_args = tc.get("arguments", {})
                    if tc_name:
                        part: dict[str, Any] = {
                            "function_call": {
                                "name": str(tc_name),
                                "args": tc_args if isinstance(tc_args, dict) else {},
                            }
                        }
                        extra = tc.get("extra") if isinstance(tc.get("extra"), dict) else {}
                        thought_signature = extra.get("thought_signature") or tc.get("thought_signature")
                        # Required by Gemini for tool-call parts when replaying model history.
                        if thought_signature:
                            part["thought_signature"] = thought_signature
                        parts.append(part)
                if parts:
                    return ("model", {"role": "model", "parts": parts})

            # Raw Gemini content dict passthrough.
            if "parts" in item and isinstance(item.get("parts"), list):
                gemini_role = "model" if role in ("assistant", "model", "bot") else "user"
                return (gemini_role, {"role": gemini_role, "parts": item["parts"]})

            text = item.get("text") or item.get("content") or item.get("message") or ""
            text = str(text).strip() if text is not None else ""
            if not text:
                return None
            if role == "system":
                return ("system", {"text": text})
            gemini_role = "model" if role in ("assistant", "model", "bot") else "user"
            return (gemini_role, {"role": gemini_role, "parts": [{"text": text}]})

        if (
            isinstance(item, Sequence)
            and not isinstance(item, (str, bytes))
            and len(item) == 2
        ):
            role, text = item
            role = str(role).lower()
            text = str(text or "").strip()
            if not text:
                return None
            if role == "system":
                return ("system", {"text": text})
            gemini_role = "model" if role in ("assistant", "model", "bot") else "user"
            return (gemini_role, {"role": gemini_role, "parts": [{"text": text}]})

        raise ValueError(f"Unsupported message item in context: {item!r}")
