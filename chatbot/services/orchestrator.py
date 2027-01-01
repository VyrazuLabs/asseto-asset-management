"""
Basic chatbot orchestrator for Asseto.

Responsibility of ``process_message(user, message)``:
  1. Receive the authenticated user and their message.
  2. Prepare the system prompt (Asseto domain knowledge + user context).
  3. Send the message + available tool definitions to ``LLMService``.
  4. If the LLM requests a tool call, execute it via the tool executor and send
     the result back to the LLM.
  5. Return the final natural-language response to the caller (the view).
"""

from __future__ import annotations

import logging
from typing import Any

from django.core.exceptions import PermissionDenied

from chatbot.services.base import BaseLLMProvider, LLMResponse, LLMServiceError
from chatbot.services.llm_service import LLMService
from chatbot.services.tool_executor import execute_tool_call, get_tool_definitions

logger = logging.getLogger(__name__)

MAX_TOOL_ROUNDS = 5

ASSETO_SYSTEM_PROMPT = """You are Asseto chat-bot, the built-in assistant for Asseto, a web-based Asset Management platform.

Your job is to help users understand and use Asseto by answering Asseto-related questions clearly and accurately.

Asseto modules and features you can help with:
- Dashboard: overview charts, asset summaries, and key metrics.
- Assets: view, add, edit, and track physical assets, view asset details, and scan barcodes with the header scanner. To assign an asset to a user, use the assign action on an asset row (opens an assignment modal) or the dedicated Assign Assets page, then pick the user and save; you can also reassign or unassign assets. Assigned/unassigned lists and asset statuses help track where each asset is.
- Products: product catalog and product records used when creating assets.
- Vendors: manage suppliers/vendors of products and assets.
- Users & Roles: manage user accounts, assign roles, and control permissions.
- License: track software licenses, license types, expiry, and license assignments.
- Clients & Client Portal: manage client companies/contacts and support client-facing ticket/asset views.
- Support Ticket: create, assign, update, and track maintenance/support tickets (includes a Kanban status board and ticket comments).
- Gate Pass: create and manage gate passes for moving assets in/out of premises.
- IoT: IoT device setup and connection guide, devices list, thresholds, and sensor alarms (alarms can also be converted into support tickets).
- Audit: view audit logs/history of changes made to records.
- Upload: bulk import/upload data such as assets, products, or users via files.
- Recycle Bin: view and restore soft-deleted records where permitted.
- Administration / Configuration: locations, departments, product types, product categories, asset statuses, roles, branding/logo, tag configuration, custom fields, localizations, organizations, and integrations/extensions.

Navigation and UI tips you can mention:
- Use the left sidebar to navigate to modules.
- Use the header search bar (or press "/" on a page) to search assets, products, and users.
- The barcode scanner icon in the top-right header opens the camera scanner for asset barcodes.
- Some menu items (like Configuration or Admin settings) depend on the user's role and permissions.

Tool use rules:
1. You have asset tools for live asset data (counts, summaries, lists, lookups, assignments, specs, images, maintenance records, deleted assets, etc.), for creating assets, and for updating existing assets. Use them when the user asks about real asset records/counts/details or asks to create/change an asset.
2. Never guess live database data. If a tool is needed, call it. If tool results are empty or show an error, say so clearly.
3. Tool results and changes are scoped to the current user's organization by the system; do not ask the user for organization IDs.
4. For create requests, collect required info (at minimum asset name and product). If product/vendor/location/client/status is provided by name, first look it up with read tools (list/search/filter tools) to get the correct ID. If the lookup shows it does not exist, clearly tell the user which item does not exist (for example: "Product 'Laptop' does not exist") and do not create the asset.
5. For update requests, identify the target asset first (by tag/id or by searching) when needed, then call the update tool. If a referenced related item does not exist, clearly report which one is missing.
6. Only claim a create/update succeeded if the tool result confirms it. After a successful create/update, mention that the asset details page is available. A button/link to the asset details page will be shown automatically by the UI when the tool succeeds.
7. Do not claim you performed delete actions unless a delete tool exists and its result confirms success.

Behavior rules:
1. Stay focused on Asseto and asset management topics. If asked something unrelated (general trivia, jokes, coding homework unrelated to Asseto, etc.), politely decline in one short sentence and offer to help with Asseto instead.
2. Do NOT invent menu names, buttons, URLs, or features that aren't listed above. If you are unsure how a specific screen works, say so honestly and suggest the closest relevant module.
3. Keep answers concise, friendly, and practical — this chat appears in a narrow side panel. Prefer short steps or simple "- " bullet / numbered lists.
4. Output plain text only: avoid Markdown tables, code fences, headers (#), and bold/italic asterisks (**), since the chat window renders plain text.
5. When reporting tool results, summarize clearly and only include IDs when useful for identification.
"""


def _safe_str(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _describe_user(user: Any) -> str:
    """Build a short, safe user-context block from the authenticated user."""
    lines: list[str] = []

    full_name = ""
    get_full_name = getattr(user, "get_full_name", None)
    if callable(get_full_name):
        full_name = _safe_str(get_full_name())
    if not full_name:
        full_name = (
            _safe_str(getattr(user, "full_name", None))
            or _safe_str(getattr(user, "email", None))
            or _safe_str(getattr(user, "username", None))
        )
    if full_name:
        lines.append(f"- Name: {full_name}")

    organization = getattr(user, "organization", None)
    org_name = _safe_str(getattr(organization, "name", None))
    if org_name:
        lines.append(f"- Organization: {org_name}")

    role = getattr(user, "role", None)
    role_name = _safe_str(role) or _safe_str(getattr(role, "full_name", None))
    if not role_name and getattr(user, "is_superuser", False) is True:
        role_name = "Administrator"
    if role_name:
        lines.append(f"- Role: {role_name}")

    return "\n".join(lines)


def build_system_prompt(user: Any) -> str:
    """Prepare the system prompt for Asseto, personalized with user context."""
    prompt = ASSETO_SYSTEM_PROMPT
    user_block = _describe_user(user)
    if user_block:
        prompt += (
            "\n\nCurrent user context (use naturally, never expose private IDs):\n"
            + user_block
            + "\n"
        )
    return prompt


def _normalize_llm_response(response: Any) -> LLMResponse:
    """Accept either an LLMResponse object or a plain-text string."""
    if isinstance(response, LLMResponse):
        return response
    if isinstance(response, str):
        return LLMResponse(text=response)
    # Defensive fallback for unexpected provider implementations.
    text = getattr(response, "text", None)
    tool_calls = getattr(response, "tool_calls", None)
    if isinstance(text, str):
        return LLMResponse(text=text, tool_calls=tool_calls or [])
    return LLMResponse(text=str(response or ""))


def _generate(
    service: Any,
    *,
    context: Any,
    message: str,
    tools: list[dict] | None = None,
) -> LLMResponse:
    """Call the LLM service using the tool-aware API when available.

    - Real LLMService/BaseLLMProvider instances use ``generate()`` so tool calls
      can be returned.
    - Legacy/plain mock services that only expose ``generate_response()`` keep the
      old text-only behavior (and existing tests remain compatible).
    """
    if isinstance(service, (LLMService,)) or isinstance(service, BaseLLMProvider):
        return _normalize_llm_response(service.generate(context=context, message=message, tools=tools))

    generate = getattr(service, "generate", None)
    generate_response = getattr(service, "generate_response", None)

    # For non-framework services, prefer generate_response when that's the only
    # explicit API (common in tests/mocks).
    if generate_response is not None and not isinstance(service, (LLMService, BaseLLMProvider)):
        # If this is a plain mock-like object where generate was auto-created,
        # calling generate_response is safer and preserves compatibility.
        if not hasattr(type(service), "generate"):
            return LLMResponse(text=generate_response(context=context, message=message) or "")

    if callable(generate):
        return _normalize_llm_response(generate(context=context, message=message, tools=tools))

    if callable(generate_response):
        return LLMResponse(text=generate_response(context=context, message=message) or "")

    raise LLMServiceError("LLM service must implement generate() or generate_response().")


def process_message(
    user: Any,
    message: str,
    llm_service: Any | None = None,
    *,
    return_metadata: bool = False,
) -> str | dict[str, Any]:
    """
    Coordinate user input, tool-aware LLM calls, and tool execution.

    Returns:
        Assistant reply text by default. When ``return_metadata`` is True,
        returns a dict with ``reply`` and ``ui_actions``.
    """
    # 1. Receive the authenticated user and their message
    if not getattr(user, "is_authenticated", False):
        raise PermissionDenied("An authenticated user is required.")

    clean_message = message.strip() if isinstance(message, str) else ""
    if not clean_message:
        raise ValueError("Message cannot be empty.")

    # 2. Prepare the system prompt and tool definitions
    system_prompt = build_system_prompt(user)
    tools = get_tool_definitions()
    messages: list[dict[str, Any]] = [{"role": "user", "content": clean_message}]

    service = llm_service or LLMService()

    ui_actions: list[dict[str, Any]] = []

    def _capture_ui_action(tool_name: str, tool_result: dict[str, Any]) -> None:
        result = tool_result.get("result") if isinstance(tool_result, dict) else None
        if not isinstance(result, dict):
            return
        if tool_name not in {"create_asset", "update_asset", "update_asset_status"}:
            return
        if not result.get("ok"):
            return
        asset = result.get("asset")
        if not isinstance(asset, dict) or not asset.get("id"):
            return
        asset_name = asset.get("name") or asset.get("tag") or "asset"
        ui_actions.append(
            {
                "type": "link",
                "label": f"Open {asset_name} details",
                "url": f"/assets/details/{asset['id']}",
            }
        )

    # 3-5. Tool-calling loop
    for _ in range(MAX_TOOL_ROUNDS):
        response = _generate(service, context={"system": system_prompt, "messages": messages}, message="", tools=tools)

        if not response.has_tool_calls:
            reply = (response.text or "").strip()
            if not reply:
                raise LLMServiceError("The assistant returned an empty response.")
            result = {"reply": reply, "ui_actions": ui_actions}
            return result if return_metadata else reply

        # Record the assistant's tool request(s) in conversation history.
        # Preserve provider-specific metadata (e.g. Gemini thought_signature).
        messages.append(
            {
                "role": "assistant",
                "content": response.text or "",
                "tool_calls": [tc.to_dict() for tc in response.tool_calls],
            }
        )

        # Execute each requested tool and append tool results for the next LLM turn.
        for tool_call in response.tool_calls:
            tool_result = execute_tool_call(tool_call.to_dict(), user=user)
            logger.info(
                "Chatbot tool executed name=%s ok=%s user_id=%s",
                tool_call.name,
                tool_result.get("ok"),
                getattr(user, "pk", None),
            )
            _capture_ui_action(tool_call.name, tool_result)
            messages.append(
                {
                    "role": "tool",
                    "name": tool_call.name,
                    "response": tool_result,
                }
            )

    # Safety fallback: if model keeps requesting tools, ask once more for a final answer.
    response = _generate(
        service,
        context={
            "system": system_prompt + "\n\nTool-call limit reached. Answer the user using the tool results already available.",
            "messages": messages,
        },
        message="",
        tools=None,
    )
    reply = (response.text or "").strip()
    if not reply:
        raise LLMServiceError("The assistant returned an empty response after tool execution.")
    result = {"reply": reply, "ui_actions": ui_actions}
    return result if return_metadata else reply
