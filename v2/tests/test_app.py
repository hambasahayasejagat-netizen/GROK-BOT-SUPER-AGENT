import io
import json
import unittest
from unittest.mock import patch

from grok_v2 import create_app


class ConfigWithoutProvider:
    TESTING = True
    CHAT_PROVIDER = ""
    GROQ_API_KEY = ""
    GROQ_MODEL = "openai/gpt-oss-20b"
    GROQ_TIMEOUT_SECONDS = 2


class ConfigWithGroq:
    TESTING = True
    CHAT_PROVIDER = "groq"
    GROQ_API_KEY = "test-key-not-a-real-secret"
    GROQ_MODEL = "openai/gpt-oss-20b"
    GROQ_TIMEOUT_SECONDS = 2


class TestV2Application(unittest.TestCase):
    def setUp(self):
        self.app = create_app(ConfigWithoutProvider)
        self.client = self.app.test_client()

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")
        self.assertEqual(
            response.get_json()["application"],
            "grok-bot-super-agent-v2",
        )

    def test_dashboard_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"GROK BOT", response.data)

    def test_api_status_marks_unbuilt_modules(self):
        response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["chat"], "not_configured")
        self.assertEqual(response.get_json()["memory"], "not_implemented")

    def test_chat_rejects_invalid_or_empty_payload(self):
        self.assertEqual(self.client.post("/api/chat").status_code, 400)
        response = self.client.post("/api/chat", json={"message": "  "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "empty_message")

    def test_chat_rejects_oversized_message(self):
        response = self.client.post("/api/chat", json={"message": "x" * 4001})
        self.assertEqual(response.status_code, 413)

    def test_chat_fails_closed_without_provider(self):
        response = self.client.post("/api/chat", json={"message": "Halo"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "provider_not_configured",
        )

    def test_api_status_reports_configured_provider(self):
        configured_app = create_app(ConfigWithGroq)
        response = configured_app.test_client().get("/api/status")
        self.assertEqual(response.get_json()["chat"], "ready")

    def test_chat_uses_configured_groq_provider(self):
        configured_app = create_app(ConfigWithGroq)
        configured_client = configured_app.test_client()
        fake_response = io.BytesIO(json.dumps({
            "choices": [{"message": {"content": "Halo, ini jawaban uji."}}],
        }).encode("utf-8"))
        with patch("grok_v2.chat_service.urlopen", return_value=fake_response) as mocked:
            response = configured_client.post("/api/chat", json={"message": "Halo"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["reply"], "Halo, ini jawaban uji.")
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key-not-a-real-secret")

    def test_chat_hides_upstream_failures(self):
        configured_app = create_app(ConfigWithGroq)
        with patch("grok_v2.chat_service.urlopen", side_effect=TimeoutError):
            response = configured_app.test_client().post(
                "/api/chat",
                json={"message": "Halo"},
            )
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json()["error"]["code"], "provider_error")
        self.assertNotIn("test-key", response.get_data(as_text=True))

    def test_unknown_route_is_not_found(self):
        response = self.client.get("/not-a-route")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
