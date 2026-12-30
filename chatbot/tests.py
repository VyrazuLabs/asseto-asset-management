import json
from unittest.mock import MagicMock, patch

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.sessions.backends.db import SessionStore
from django.core.exceptions import PermissionDenied
from django.template.loader import render_to_string
from django.test import (
    Client,
    RequestFactory,
    SimpleTestCase,
    TestCase,
    override_settings,
)
from django.urls import reverse

from chatbot.services.base import (
    BaseLLMProvider,
    LLMConfigurationError,
    LLMServiceError,
)
from chatbot.services.llm_service import LLMService
from chatbot.services.orchestrator import build_system_prompt, process_message
from chatbot.services.service_providers.gemini import GeminiProvider
from common.factories import UserFactory


class ChatbotViewTests(TestCase):
    def setUp(self):
        self.url = reverse("chatbot:send_message")
        self.user = UserFactory()

    def test_login_required(self):
        response = self.client.post(self.url, {"message": "Hello"})
        self.assertEqual(response.status_code, 302)

    def test_csrf_enforced_end_to_end(self):
        from django.conf import settings

        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)

        page = csrf_client.get(reverse("password_change"))
        self.assertEqual(page.status_code, 200)
        token = csrf_client.cookies[settings.CSRF_COOKIE_NAME].value

        denied = csrf_client.post(
            self.url,
            data=json.dumps({"message": "Hello"}),
            content_type="application/json",
        )
        self.assertEqual(denied.status_code, 403)

        with patch("chatbot.views.process_message", return_value="AI reply") as mock_pm:
            allowed = csrf_client.post(
                self.url,
                data=json.dumps({"message": "Hello"}),
                content_type="application/json",
                HTTP_X_CSRFTOKEN=token,
            )
        self.assertEqual(allowed.status_code, 200)
        self.assertTrue(allowed.json()["success"])
        self.assertEqual(allowed.json()["reply"], "AI reply")
        mock_pm.assert_called_once()

    def test_get_not_allowed(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 405)

    def test_send_json_message(self):
        self.client.force_login(self.user)
        with patch(
            "chatbot.views.process_message",
            return_value="Here is how assets work in Asseto.",
        ) as mock_pm:
            response = self.client.post(
                self.url,
                data=json.dumps({"message": "  How many assets do I have?  "}),
                content_type="application/json",
            )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["message"], "How many assets do I have?")
        self.assertEqual(data["reply"], "Here is how assets work in Asseto.")
        mock_pm.assert_called_once_with(self.user, "How many assets do I have?")

    def test_send_form_message(self):
        self.client.force_login(self.user)
        with patch("chatbot.views.process_message", return_value="Hello from AI"):
            response = self.client.post(self.url, {"message": "Hello bot"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["reply"], "Hello from AI")

    def test_llm_failure_returns_friendly_502_error(self):
        self.client.force_login(self.user)
        with patch(
            "chatbot.views.process_message",
            side_effect=LLMServiceError("provider quota exceeded"),
        ):
            response = self.client.post(self.url, {"message": "Hello bot"})
        self.assertEqual(response.status_code, 502)
        data = response.json()
        self.assertFalse(data["success"])
        self.assertIn("temporarily unavailable", data["error"])

    def test_empty_message_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(
            self.url,
            data=json.dumps({"message": "   "}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])

    def test_invalid_json_rejected(self):
        self.client.force_login(self.user)
        for body in ("{bad json", "[1, 2, 3]"):
            response = self.client.post(
                self.url, data=body, content_type="application/json"
            )
            self.assertEqual(response.status_code, 400)

    def test_message_too_long_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(
            self.url,
            data=json.dumps({"message": "a" * 4001}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["success"])


class ChatbotWidgetTemplateTests(TestCase):
    def _build_request(self, user=None):
        request = RequestFactory().get("/")
        request.user = user or AnonymousUser()
        request.session = SessionStore()
        return request

    def test_widget_renders_input_form_and_csrf(self):
        request = self._build_request()
        html = render_to_string("chatbot/widget.html", request=request)

        self.assertIn('id="aiChatPanel"', html)
        self.assertIn('id="aiChatInput"', html)
        self.assertIn('id="aiChatSendBtn"', html)
        self.assertIn('name="csrfmiddlewaretoken"', html)
        self.assertIn(reverse("chatbot:send_message"), html)

    def test_header_includes_chatbot_button_and_widget(self):
        request = self._build_request(user=UserFactory())
        html = render_to_string("commons/header.html", request=request)
        self.assertIn('id="aiChatToggle"', html)
        self.assertIn('id="aiChatPanel"', html)
        self.assertIn("js/pages/ai_chatbot.js", html)
        self.assertIn("css/pages/ai-chatbot.css", html)


class LLMServiceTests(TestCase):
    def _mock_client(self, reply_text="Mocked Gemini reply"):
        mock_client = MagicMock()
        mock_client.models.generate_content.return_value = MagicMock(text=reply_text)
        return mock_client

    def test_default_provider_is_gemini_from_service_provider_package(self):
        service = LLMService(client=self._mock_client(), api_key="test-key")
        self.assertIs(LLMService.providers["gemini"], GeminiProvider)
        self.assertIsInstance(service.provider, GeminiProvider)
        self.assertIsInstance(service.provider, BaseLLMProvider)

    def test_generate_response_with_gemini_provider(self):
        mock_client = self._mock_client("Hello from Gemini")
        service = LLMService(provider="gemini", client=mock_client, api_key="test-key")

        reply = service.generate_response(None, "Show my assets")

        self.assertEqual(reply, "Hello from Gemini")
        _, kwargs = mock_client.models.generate_content.call_args
        self.assertEqual(kwargs["model"], settings.GEMINI_MODEL)
        self.assertEqual(
            kwargs["contents"],
            [{"role": "user", "parts": [{"text": "Show my assets"}]}],
        )

    def test_string_context_used_as_system_instruction(self):
        mock_client = self._mock_client("OK")
        service = LLMService(provider="gemini", client=mock_client, api_key="test-key")

        service.generate_response("You are an asset management assistant.", "Hi")

        _, kwargs = mock_client.models.generate_content.call_args
        self.assertEqual(
            kwargs["config"].system_instruction,
            "You are an asset management assistant.",
        )
        self.assertEqual(len(kwargs["contents"]), 1)

    def test_history_context_normalized_to_gemini_roles(self):
        mock_client = self._mock_client("Done")
        provider = GeminiProvider(client=mock_client, api_key="test-key")

        history = [
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello!"},
            {"role": "system", "content": "Be concise."},
        ]
        provider.generate_response(
            history, "List laptops", temperature=0.2, max_output_tokens=50
        )

        _, kwargs = mock_client.models.generate_content.call_args
        self.assertEqual(kwargs["config"].system_instruction, "Be concise.")
        self.assertEqual(kwargs["config"].temperature, 0.2)
        self.assertEqual(kwargs["config"].max_output_tokens, 50)
        self.assertEqual(
            [c["role"] for c in kwargs["contents"]],
            ["user", "model", "user"],
        )
        self.assertEqual(kwargs["contents"][-1]["parts"][0]["text"], "List laptops")

    def test_reads_gemini_api_key_from_settings(self):
        mock_client = self._mock_client("From settings")
        with (
            override_settings(GEMINI_API_KEY="settings-secret-key"),
            patch("google.genai.Client", return_value=mock_client) as client_cls,
        ):
            provider = GeminiProvider()
            reply = provider.generate_response(None, "Ping")

        self.assertEqual(reply, "From settings")
        client_cls.assert_called_once_with(api_key="settings-secret-key")

    def test_missing_api_key_raises_configuration_error(self):
        with override_settings(GEMINI_API_KEY=None):
            provider = GeminiProvider()
            with self.assertRaises(LLMConfigurationError):
                provider.generate_response(None, "Ping")

    def test_provider_errors_wrapped_in_llm_service_error(self):
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = RuntimeError("network down")
        provider = GeminiProvider(client=mock_client, api_key="test-key")

        with self.assertRaises(LLMServiceError) as ctx:
            provider.generate_response(None, "Hello")
        self.assertIsInstance(ctx.exception.__cause__, RuntimeError)

    def test_empty_message_rejected(self):
        provider = GeminiProvider(client=self._mock_client(), api_key="test-key")
        with self.assertRaises(ValueError):
            provider.generate_response(None, "   ")

    def test_empty_response_rejected(self):
        provider = GeminiProvider(client=self._mock_client(None), api_key="test-key")
        with self.assertRaises(LLMServiceError):
            provider.generate_response(None, "Hello")

    def test_unknown_provider_rejected(self):
        with self.assertRaises(LLMConfigurationError):
            LLMService(provider="not-a-real-provider")

    def test_custom_provider_injection_and_registration(self):
        class MinimalProvider(BaseLLMProvider):
            def generate_response(self, context, message):
                return f"echo:{context}:{message}"

        self.addCleanup(LLMService.providers.pop, "minimal-test", None)

        # Direct instance injection
        direct = LLMService(provider=MinimalProvider())
        self.assertEqual(direct.generate_response("ctx", "hi"), "echo:ctx:hi")

        # Registered by name
        LLMService.register_provider("minimal-test", MinimalProvider)
        named = LLMService(provider="minimal-test")
        self.assertEqual(named.generate_response(None, "hello"), "echo:None:hello")


class OrchestratorTests(SimpleTestCase):
    def _authenticated_user(self):
        user = MagicMock(
            is_authenticated=True,
            is_superuser=False,
        )
        user.get_full_name.return_value = "Jane Doe"
        user.organization.name = "Acme Corp"
        user.role = "Manager"
        return user

    def test_process_message_coordinates_steps(self):
        user = self._authenticated_user()
        mock_service = MagicMock()
        mock_service.generate_response.return_value = "Go to Assets and click Add."

        reply = process_message(
            user, "  How do I add an asset?  ", llm_service=mock_service
        )

        self.assertEqual(reply, "Go to Assets and click Add.")
        mock_service.generate_response.assert_called_once()
        kwargs = mock_service.generate_response.call_args.kwargs
        self.assertEqual(kwargs["message"], "How do I add an asset?")
        self.assertIn("Asseto", kwargs["context"])
        self.assertIn("Jane Doe", kwargs["context"])
        self.assertIn("Acme Corp", kwargs["context"])
        self.assertIn("Manager", kwargs["context"])

    def test_system_prompt_describes_modules_and_no_live_data_rule(self):
        prompt = build_system_prompt(self._authenticated_user())
        for module in (
            "Assets",
            "Vendors",
            "Products",
            "License",
            "Support Ticket",
            "IoT",
        ):
            self.assertIn(module, prompt)
        self.assertIn("Do NOT invent or guess live database data", prompt)

    def test_rejects_unauthenticated_user(self):
        mock_service = MagicMock()
        with self.assertRaises(PermissionDenied):
            process_message(AnonymousUser(), "Hello", llm_service=mock_service)
        mock_service.generate_response.assert_not_called()

    def test_rejects_empty_message(self):
        mock_service = MagicMock()
        with self.assertRaises(ValueError):
            process_message(self._authenticated_user(), "   ", llm_service=mock_service)
        mock_service.generate_response.assert_not_called()

    def test_builds_default_llm_service_when_not_injected(self):
        user = self._authenticated_user()
        with patch("chatbot.services.orchestrator.LLMService") as service_cls:
            service_cls.return_value.generate_response.return_value = "Default reply"
            reply = process_message(user, "What is Asseto?")

        self.assertEqual(reply, "Default reply")
        service_cls.assert_called_once_with()

    def test_empty_llm_reply_raises_service_error(self):
        mock_service = MagicMock()
        mock_service.generate_response.return_value = "   "
        with self.assertRaises(LLMServiceError):
            process_message(self._authenticated_user(), "Hi", llm_service=mock_service)
