import unittest

from app import app


class AgentApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_status_endpoint_is_registered(self):
        response = self.client.get("/agent/status")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["mode"], "planning_only")
        self.assertFalse(payload["execution_enabled"])

    def test_plan_endpoint_classifies_without_execution(self):
        response = self.client.post("/agent/plan", json={"message": "Analisis game ini"})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["mode"], "planning_only")
        self.assertFalse(payload["execution_started"])
        self.assertEqual(payload["decision"]["action"], "game.analyze")

    def test_check_endpoint_never_accepts_client_approval(self):
        response = self.client.post(
            "/agent/check",
            json={"action": "task.create", "approved": True},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "approval_required")
        self.assertFalse(payload["permitted"])

    def test_plan_rejects_non_object_json(self):
        response = self.client.post("/agent/plan", json=["Analisis game ini"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    def test_check_rejects_non_object_json(self):
        response = self.client.post("/agent/check", json=["task.create"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    def test_blocked_actions_remain_blocked(self):
        response = self.client.post(
            "/agent/check",
            json={"action": "wager.place", "approved": True},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["status"], "blocked")
        self.assertFalse(payload["permitted"])


if __name__ == "__main__":
    unittest.main()
