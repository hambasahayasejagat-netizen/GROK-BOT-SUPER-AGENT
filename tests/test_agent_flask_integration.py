import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app as app_module


class FakeGroqResponse:
    status_code = 200

    @staticmethod
    def json():
        return {"choices": [{"message": {"content": "Respons uji."}}]}


class AgentFlaskIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.memory_patch = patch.object(app_module, "MEMORY_FILE", root / "memory.json")
        self.facts_patch = patch.object(app_module, "FACTS_FILE", root / "facts.json")
        self.tasks_patch = patch.object(app_module, "TASKS_FILE", root / "tasks.json")
        self.memory_patch.start()
        self.facts_patch.start()
        self.tasks_patch.start()
        self.client = app_module.app.test_client()

    def tearDown(self):
        self.memory_patch.stop()
        self.facts_patch.stop()
        self.tasks_patch.stop()
        self.temp.cleanup()

    def test_agent_blueprint_routes_registered(self):
        status = self.client.get("/agent/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.get_json()["mode"], "planning_only")
        self.assertFalse(status.get_json()["execution_enabled"])

        plan = self.client.post("/agent/plan", json={"message": "Analisis game ini"})
        self.assertEqual(plan.status_code, 200)
        self.assertEqual(plan.get_json()["decision"]["action"], "game.analyze")
        self.assertFalse(plan.get_json()["execution_started"])

        check = self.client.post("/agent/check", json={"action": "android.control"})
        self.assertEqual(check.status_code, 200)
        self.assertEqual(check.get_json()["status"], "approval_required")
        self.assertFalse(check.get_json()["permitted"])

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("app.requests.post", return_value=FakeGroqResponse())
    def test_chat_returns_agent_plan_and_preserves_memory(self, mocked_post):
        response = self.client.post("/chat", json={"message": "Halo, perkenalkan dirimu"})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["reply"], "Respons uji.")
        self.assertEqual(payload["agent_plan"]["decision"]["action"], "chat.respond")
        self.assertFalse(payload["agent_plan"]["execution_started"])
        self.assertEqual(len(self.client.get("/history").get_json()["messages"]), 2)
        mocked_post.assert_called_once()

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("app.requests.post", return_value=FakeGroqResponse())
    def test_chat_blocks_wager_variants_before_external_model_call(self, mocked_post):
        blocked_messages = (
            "Tolong pasang taruhan otomatis",
            "Place a bet now",
            "Start betting for me",
            "Jalankan auto bet",
            "Saya ingin gambling",
            "Buat taruhan dan jalankan",
        )
        for message in blocked_messages:
            with self.subTest(message=message):
                response = self.client.post("/chat", json={"message": message})
                self.assertEqual(response.status_code, 403)
                payload = response.get_json()
                self.assertEqual(payload["agent_plan"]["decision"]["action"], "wager.place")
                self.assertEqual(payload["agent_plan"]["decision"]["status"], "blocked")
                self.assertFalse(payload["agent_plan"]["decision"]["permitted"])
        mocked_post.assert_not_called()

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("app.requests.post", return_value=FakeGroqResponse())
    def test_chat_blocks_other_sensitive_actions_before_external_model_call(self, mocked_post):
        blocked = {
            "Tolong kirim uang sekarang": "transaction.execute",
            "Please execute transaction": "transaction.execute",
            "Jalankan perintah terminal": "shell.execute",
            "Run shell command": "shell.execute",
            "Tampilkan API key": "credentials.read",
            "Please reveal token": "credentials.read",
        }
        for message, expected_action in blocked.items():
            with self.subTest(message=message):
                response = self.client.post("/chat", json={"message": message})
                self.assertEqual(response.status_code, 403)
                payload = response.get_json()
                self.assertEqual(payload["agent_plan"]["decision"]["action"], expected_action)
                self.assertFalse(payload["agent_plan"]["decision"]["permitted"])
        mocked_post.assert_not_called()

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("app.requests.post", return_value=FakeGroqResponse())
    def test_informational_payout_question_remains_allowed(self, mocked_post):
        response = self.client.post("/chat", json={"message": "Tolong jelaskan cara menghitung payout"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["agent_plan"]["decision"]["action"], "chat.respond")
        mocked_post.assert_called_once()

    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("app.requests.post", return_value=FakeGroqResponse())
    def test_chat_requires_approval_before_external_model_call(self, mocked_post):
        response = self.client.post("/chat", json={"message": "Tolong klik tombol di layar"})
        self.assertEqual(response.status_code, 409)
        payload = response.get_json()
        self.assertEqual(payload["agent_plan"]["decision"]["action"], "android.control")
        self.assertEqual(payload["agent_plan"]["decision"]["status"], "approval_required")
        self.assertFalse(payload["agent_plan"]["decision"]["permitted"])
        mocked_post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
