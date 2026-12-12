import os
import unittest
from unittest.mock import patch

from app import app


class JsonObjectValidationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_task_and_fact_routes_reject_array_payloads(self):
        requests = [
            ("POST", "/tasks"),
            ("PATCH", "/tasks/0"),
            ("PATCH", "/tasks/0/priority"),
            ("POST", "/facts"),
        ]
        for method, path in requests:
            with self.subTest(method=method, path=path):
                response = self.client.open(path, method=method, json=["not", "an", "object"])
                self.assertEqual(response.status_code, 400)
                self.assertIn("Format JSON", response.get_json()["error"])

    def test_dashboard_skips_csrf_bootstrap_when_auth_is_disabled(self):
        self.assertFalse(app.config["DASHBOARD_AUTH_ENABLED"])
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("const dashboardAuthEnabled = false;", response.get_data(as_text=True))

    def test_chat_rejects_array_payload_before_api_call(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-only-key"}):
            with patch("app.requests.post") as outbound:
                response = self.client.post("/chat", json=["not", "an", "object"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("Format JSON", response.get_json()["error"])
        outbound.assert_not_called()


if __name__ == "__main__":
    unittest.main()
