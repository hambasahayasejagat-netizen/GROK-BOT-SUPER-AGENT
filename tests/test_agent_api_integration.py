import unittest

from app import app


class AgentApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_task_approval_fails_closed_when_dashboard_auth_is_disabled(self):
        self.assertFalse(app.config.get("DASHBOARD_AUTH_ENABLED"))
        response = self.client.post(
            "/approvals/tasks", json={"title": "Harus ditolak", "deadline": ""}
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["status"] if "status" in response.get_json() else None, None)
        fact_create = self.client.post(
            "/approvals/facts/create", json={"fact": "Tidak boleh dibuat"}
        )
        self.assertEqual(fact_create.status_code, 503)
        fact_delete = self.client.post(
            "/approvals/facts/delete", json={"index": 0}
        )
        self.assertEqual(fact_delete.status_code, 503)
        history_clear = self.client.post("/approvals/history/clear", json={})
        self.assertEqual(history_clear.status_code, 503)
        for action, payload in (
            ("status", {"index": 0, "done": True}),
            ("priority", {"index": 0, "priority": "tinggi"}),
            ("delete", {"index": 0}),
        ):
            response = self.client.post(
                f"/approvals/tasks/{action}", json=payload
            )
            self.assertEqual(response.status_code, 503)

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

    def test_check_never_accepts_client_approval_for_mutations(self):
        for action in (
            "task.create", "task.update", "task.delete",
            "memory.write", "memory.delete",
        ):
            with self.subTest(action=action):
                response = self.client.post(
                    "/agent/check",
                    json={"action": action, "approved": True},
                )
                self.assertEqual(response.status_code, 200)
                decision = response.get_json()
                self.assertEqual(decision["status"], "approval_required")
                self.assertFalse(decision["permitted"])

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
