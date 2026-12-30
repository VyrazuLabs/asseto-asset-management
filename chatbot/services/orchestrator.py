"""
Basic chatbot orchestrator for Asseto.

Responsibility of ``process_message(user, message)``:
  1. Receive the authenticated user and their message.
  2. Prepare the system prompt (Asseto domain knowledge + user context).
  3. Send the system prompt and message to ``LLMService``.
  4. Return the response text to the caller (the view) for the frontend.

Out of scope at this stage: RAG, database tools, and MCP.
"""

import logging
from typing import Any

from django.core.exceptions import PermissionDenied

from chatbot.services.base import LLMServiceError
from chatbot.services.llm_service import LLMService

logger = logging.getLogger(__name__)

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

Behavior rules:
1. Stay focused on Asseto and asset management topics. If asked something unrelated (general trivia, jokes, coding homework unrelated to Asseto, etc.), politely decline in one short sentence and offer to help with Asseto instead.
2. Do NOT invent or guess live database data. You do not have access to live records, counts, or specific asset/user details yet. Never make up numbers (e.g. "you have 120 assets"). If asked about specific records or counts, explain briefly that live data access isn't connected yet and tell them which Asseto page to check (for example, Dashboard or Assets list).
3. Do NOT invent menu names, buttons, URLs, or features that aren't listed above. If you are unsure how a specific screen works, say so honestly and suggest the closest relevant module.
4. Keep answers concise, friendly, and practical — this chat appears in a narrow side panel. Prefer short steps or simple "- " bullet / numbered lists.
5. Output plain text only: avoid Markdown tables, code fences, headers (#), and bold/italic asterisks (**), since the chat window renders plain text.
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


def process_message(user: Any, message: str, llm_service: Any | None = None) -> str:
    """
    Coordinate user input, system prompt, and LLMService to produce a reply.

    Args:
        user: The authenticated Django user making the request.
        message: The user's raw chat message.
        llm_service: Optional pre-built LLMService instance (useful for testing).

    Returns:
        The assistant's response text to be returned to the frontend.

    Raises:
        PermissionDenied: If ``user`` is not authenticated.
        ValueError: If ``message`` is empty or invalid.
        LLMServiceError: If the LLM provider fails or returns an empty response.
    """
    # 1. Receive the authenticated user and their message
    if not getattr(user, "is_authenticated", False):
        raise PermissionDenied("An authenticated user is required.")

    clean_message = message.strip() if isinstance(message, str) else ""
    if not clean_message:
        raise ValueError("Message cannot be empty.")

    # 2. Prepare the system prompt
    system_prompt = build_system_prompt(user)

    # 3. Send the messages to LLMService
    service = llm_service or LLMService()
    reply = service.generate_response(context=system_prompt, message=clean_message)

    # 4. Return the response (view serializes it as JSON to the frontend)
    if not reply or not reply.strip():
        raise LLMServiceError("The assistant returned an empty response.")

    return reply.strip()
