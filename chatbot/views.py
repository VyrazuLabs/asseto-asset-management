import json
import logging

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import JsonResponse
from django.views.decorators.http import require_POST

from chatbot.services.base import LLMServiceError
from chatbot.services.orchestrator import process_message

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 4000


@login_required
@require_POST
def send_message(request):
    """Receive a message from the chat widget and return the assistant reply.

    Passes the authenticated user and message to the orchestrator; nothing is
    stored in the database.
    """
    if request.content_type and "application/json" in request.content_type:
        try:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse(
                {"success": False, "error": "Invalid JSON payload."}, status=400
            )
        if not isinstance(payload, dict):
            return JsonResponse(
                {"success": False, "error": "Invalid JSON payload."}, status=400
            )
    else:
        payload = request.POST

    raw_message = payload.get("message", "")
    message = raw_message.strip() if isinstance(raw_message, str) else ""

    if not message:
        return JsonResponse(
            {"success": False, "error": "Message cannot be empty."}, status=400
        )

    if len(message) > MAX_MESSAGE_LENGTH:
        return JsonResponse(
            {
                "success": False,
                "error": f"Message cannot exceed {MAX_MESSAGE_LENGTH} characters.",
            },
            status=400,
        )

    try:
        result = process_message(request.user, message, return_metadata=True)
    except PermissionDenied as exc:
        return JsonResponse(
            {"success": False, "error": str(exc) or "Authentication required."},
            status=403,
        )
    except ValueError as exc:
        return JsonResponse({"success": False, "error": str(exc)}, status=400)
    except LLMServiceError:
        logger.exception("Chatbot LLM request failed for user_id=%s", request.user.pk)
        return JsonResponse(
            {
                "success": False,
                "error": "Sorry, the AI assistant is temporarily unavailable. Please try again shortly.",
            },
            status=502,
        )

    if isinstance(result, dict):
        reply = result.get("reply", "")
        ui_actions = result.get("ui_actions", [])
    else:
        reply = str(result or "")
        ui_actions = []

    return JsonResponse(
        {
            "success": True,
            "message": message,
            "reply": reply,
            "ui_actions": ui_actions,
        }
    )
