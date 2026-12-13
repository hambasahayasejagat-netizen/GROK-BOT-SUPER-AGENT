import unittest
from unittest.mock import patch

from app import app


class ChatAgentClassificationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_chat_rejects_non_object_json(self):
        response = self.client.post("/chat", json=["bertaruh"])
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())

    @patch.dict("os.environ", {"GROQ_API_KEY": "test-key"})
    @patch("app.append_chat_exchange")
    @patch("app.requests.post")
    def test_chat_blocks_wager_before_external_model_call(self, post, append_exchange):
        response = self.client.post(
            "/chat", json={"message": "Saya ingin taruhan otomatis"}
        )
        self.assertEqual(response.status_code, 403)
        decision = response.get_json()["agent_decision"]
        self.assertEqual(decision["action"], "wager.place")
        self.assertEqual(decision["status"], "blocked")
        self.assertFalse(decision["permitted"])
        post.assert_not_called()
        append_exchange.assert_not_called()

    @patch.dict("os.environ", {"GROQ_API_KEY": "test-key"})
    @patch("app.append_chat_exchange")
    @patch("app.requests.post")
    def test_chat_gates_task_mutations_and_memory_writes(
        self, post, append_exchange
    ):
        cases = (
            ("Hapus tugas lama", "task.delete"),
            ("Tandai tugas selesai", "task.update"),
            ("Ingat bahwa proyek memakai Flask", "memory.write"),
            ("Hapus fakta lama", "memory.delete"),
        )
        for message, expected_action in cases:
            with self.subTest(message=message):
                response = self.client.post(
                    "/chat", json={"message": message, "approved": True}
                )
                self.assertEqual(response.status_code, 409)
                decision = response.get_json()["agent_decision"]
                self.assertEqual(decision["action"], expected_action)
                self.assertEqual(decision["status"], "approval_required")
                self.assertFalse(decision["permitted"])
        post.assert_not_called()
        append_exchange.assert_not_called()

    @patch.dict("os.environ", {"GROQ_API_KEY": "test-key"})
    @patch("app.append_chat_exchange")
    @patch("app.requests.post")
    def test_chat_requires_approval_before_external_model_call(
        self, post, append_exchange
    ):
        response = self.client.post(
            "/chat", json={"message": "Buat tugas: audit keamanan"}
        )
        self.assertEqual(response.status_code, 409)
        decision = response.get_json()["agent_decision"]
        self.assertEqual(decision["action"], "task.create")
        self.assertEqual(decision["status"], "approval_required")
        self.assertFalse(decision["permitted"])
        post.assert_not_called()
        append_exchange.assert_not_called()


if __name__ == "__main__":
    unittest.main()
