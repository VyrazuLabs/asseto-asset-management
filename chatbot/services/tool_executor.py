"""
Tool execution layer for chatbot LLM tool calls.

Maps an LLM-requested tool name to the actual Python function and executes it
with validated arguments. Organization scope is injected server-side so the LLM
never controls tenant boundaries.
"""

from __future__ import annotations

import inspect
import json
import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)


class ToolExecutionError(Exception):
    """Raised when a tool cannot be resolved or executed safely."""


def get_tool_registry() -> dict[str, Callable[..., Any]]:
    """
    Return the available tool name -> callable mapping.

    Registers asset read, create, and update tools. Extend this function when
    adding tools for other modules.
    """
    from chatbot.tools.asset_tools.read_tools import get_asset_tool_functions
    from chatbot.tools.asset_tools.create_tools import get_asset_create_tool_functions
    from chatbot.tools.asset_tools.update_tools import get_asset_update_tool_functions

    registry: dict[str, Callable[..., Any]] = {}
    registry.update(get_asset_tool_functions())
    registry.update(get_asset_create_tool_functions())
    registry.update(get_asset_update_tool_functions())
    return registry


def get_tool_definitions() -> list[dict]:
    """Return LLM-facing tool definitions for all registered tools."""
    from chatbot.tools.definations.asset.read_definations import get_asset_tool_definitions
    from chatbot.tools.definations.asset.create_definations import get_asset_create_tool_definitions
    from chatbot.tools.definations.asset.update_definations import get_asset_update_tool_definitions

    return [
        *get_asset_tool_definitions(),
        *get_asset_create_tool_definitions(),
        *get_asset_update_tool_definitions(),
    ]


def _resolve_organization_id(*, user: Any = None, organization_id: Any = None) -> Any:
    """Resolve organization_id from explicit arg or authenticated user."""
    if organization_id is not None:
        return organization_id
    if user is None:
        return None
    # Common shapes: request.user.organization_id, request.user.organization.id
    org_id = getattr(user, "organization_id", None)
    if org_id is not None:
        return org_id
    org = getattr(user, "organization", None)
    return getattr(org, "id", None) if org is not None else None


def _coerce_arguments(arguments: Any) -> dict[str, Any]:
    """Normalize tool arguments to a dict."""
    if arguments is None:
        return {}
    if isinstance(arguments, dict):
        return dict(arguments)
    if isinstance(arguments, str):
        text = arguments.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ToolExecutionError(f"Tool arguments must be valid JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ToolExecutionError("Tool arguments JSON must decode to an object.")
        return parsed
    raise ToolExecutionError("Tool arguments must be a dict/object or JSON object string.")


def _filter_supported_kwargs(func: Callable[..., Any], arguments: dict[str, Any]) -> dict[str, Any]:
    """
    Pass only kwargs accepted by the tool function.

    This keeps the executor tolerant to provider-specific extra fields while
    still allowing strict tools (keyword-only signatures) to run.
    """
    try:
        signature = inspect.signature(func)
    except (TypeError, ValueError):
        return arguments

    params = signature.parameters
    accepts_var_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())
    if accepts_var_kwargs:
        return arguments

    allowed = {
        name
        for name, p in params.items()
        if p.kind in (inspect.Parameter.KEYWORD_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    }
    return {key: value for key, value in arguments.items() if key in allowed}


def execute_tool(
    tool_name: str,
    arguments: Any = None,
    *,
    user: Any = None,
    organization_id: Any = None,
    registry: dict[str, Callable[..., Any]] | None = None,
) -> dict[str, Any]:
    """
    Execute a tool requested by the LLM.

    Args:
        tool_name: LLM-provided tool/function name.
        arguments: Dict (or JSON object string) of tool arguments.
        user: Authenticated user; used to derive organization scope when needed.
        organization_id: Explicit organization scope override.
        registry: Optional custom registry (useful for tests).

    Returns:
        A JSON-serializable dict containing either the tool result or an error.
    """
    name = (tool_name or "").strip()
    if not name:
        return {"ok": False, "error": "Tool name is required."}

    tools = registry if registry is not None else get_tool_registry()
    func = tools.get(name)
    if func is None:
        logger.warning("Chatbot requested unknown tool: %s", name)
        return {
            "ok": False,
            "error": f"Unknown tool '{name}'.",
            "available_tools": sorted(tools.keys()),
        }

    try:
        kwargs = _coerce_arguments(arguments)
    except ToolExecutionError as exc:
        return {"ok": False, "tool": name, "error": str(exc)}

    # Enforce tenant scope server-side.
    resolved_org_id = _resolve_organization_id(user=user, organization_id=organization_id)
    if resolved_org_id is not None:
        kwargs.setdefault("organization_id", resolved_org_id)

    # Never allow caller/LLM to override organization scope when a user context exists.
    if user is not None and getattr(user, "organization_id", None) is not None:
        kwargs["organization_id"] = user.organization_id

    filtered_kwargs = _filter_supported_kwargs(func, kwargs)

    try:
        result = func(**filtered_kwargs)
    except TypeError as exc:
        # Common case: missing required args or bad arg names.
        logger.info("Tool argument error for %s: %s", name, exc)
        return {"ok": False, "tool": name, "error": f"Invalid arguments for '{name}': {exc}"}
    except Exception:
        logger.exception("Tool execution failed for %s", name)
        return {"ok": False, "tool": name, "error": f"Tool '{name}' execution failed."}

    return {"ok": True, "tool": name, "result": result}


def execute_tool_call(
    tool_call: dict[str, Any],
    *,
    user: Any = None,
    organization_id: Any = None,
    registry: dict[str, Callable[..., Any]] | None = None,
) -> dict[str, Any]:
    """
    Execute a normalized tool-call payload.

    Accepts common shapes:
    - {"name": "tool_name", "arguments": {...}}
    - {"function": {"name": "...", "arguments": "..."}}
    """
    if not isinstance(tool_call, dict):
        return {"ok": False, "error": "Tool call must be an object."}

    function_payload = tool_call.get("function")
    if isinstance(function_payload, dict):
        name = function_payload.get("name") or tool_call.get("name")
        arguments = function_payload.get("arguments", tool_call.get("arguments"))
    else:
        name = tool_call.get("name")
        arguments = tool_call.get("arguments", tool_call.get("input", tool_call.get("parameters")))

    return execute_tool(
        str(name or ""),
        arguments,
        user=user,
        organization_id=organization_id,
        registry=registry,
    )
