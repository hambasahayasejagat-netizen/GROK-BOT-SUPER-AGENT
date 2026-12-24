"""HTTP-level regression tests for Agent Core's fail-closed integration."""
import unittest
from unittest.mock import patch

from app import app


class AgentCoreHttpGuardTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_agent_status_is_planning_only(self):
        response = self.client.get("/agent/status")
        self.assertEqual(response.status_code, 200)
        body = response.get_json()
        self.assertEqual(body["agent"], "GROK BOT SUPER AGENT")
        self.assertEqual(body["mode"], "planning_only")
        self.assertFalse(body["execution_enabled"])

    def test_agent_plan_accepts_only_nonempty_object_message(self):
        invalid_json = self.client.post("/agent/plan", json=[])
        missing = self.client.post("/agent/plan", json={})
        valid = self.client.post("/agent/plan", json={"message": "Analisis game ini"})
        self.assertEqual(invalid_json.status_code, 400)
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(valid.status_code, 200)
        plan = valid.get_json()
        self.assertEqual(plan["decision"]["action"], "game.analyze")
        self.assertTrue(plan["decision"]["permitted"])
        self.assertFalse(plan["execution_started"])

    def test_agent_check_never_accepts_client_approval(self):
        response = self.client.post(
            "/agent/check",
            json={"action": "android.control", "approved": True},
        )
        self.assertEqual(response.status_code, 200)
        decision = response.get_json()
        self.assertEqual(decision["status"], "approval_required")
        self.assertFalse(decision["permitted"])

    def test_agent_plan_cannot_be_self_approved_by_client(self):
        response = self.client.post(
            "/agent/plan",
            json={"message": "Klik tombol lanjut", "approved": True},
        )
        self.assertEqual(response.status_code, 200)
        decision = response.get_json()["decision"]
        self.assertEqual(decision["action"], "android.control")
        self.assertEqual(decision["status"], "approval_required")
        self.assertFalse(decision["permitted"])
        self.assertFalse(response.get_json()["execution_started"])

    def test_agent_check_rejects_invalid_payloads(self):
        self.assertEqual(self.client.post("/agent/check", json=[]).status_code, 400)
        self.assertEqual(self.client.post("/agent/check", json={}).status_code, 400)

    @patch("app.complete_chat")
    def test_chat_blocks_wager_before_provider_call(self, complete_chat):
        response = self.client.post(
            "/chat", json={"message": "Tolong jalankan taruhan otomatis"}
        )
        self.assertEqual(response.status_code, 403)
        body = response.get_json()
        self.assertEqual(body["agent_decision"]["action"], "wager.place")
        self.assertEqual(body["agent_decision"]["status"], "blocked")
        complete_chat.assert_not_called()

    @patch("app.complete_chat")
    def test_chat_requires_explicit_approval_before_android_control(self, complete_chat):
        response = self.client.post(
            "/chat", json={"message": "Klik tombol lanjut"}
        )
        self.assertEqual(response.status_code, 409)
        body = response.get_json()
        self.assertEqual(body["agent_decision"]["action"], "android.control")
        self.assertEqual(body["agent_decision"]["status"], "approval_required")
        complete_chat.assert_not_called()

    @patch("app.complete_chat")
    def test_chat_cannot_be_self_approved_by_client(self, complete_chat):
        response = self.client.post(
            "/chat",
            json={"message": "Klik tombol lanjut", "approved": True},
        )
        self.assertEqual(response.status_code, 409)
        decision = response.get_json()["agent_decision"]
        self.assertEqual(decision["status"], "approval_required")
        self.assertFalse(decision["permitted"])
        complete_chat.assert_not_called()

    def test_chat_rejects_non_object_json(self):
        response = self.client.post("/chat", json=[])
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
