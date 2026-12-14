import unittest

from grok_v2 import create_app


class TestV2Application(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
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

    def test_unknown_route_is_not_found(self):
        response = self.client.get("/not-a-route")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
