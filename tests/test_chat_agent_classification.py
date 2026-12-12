import os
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


    @patch.dict(os.environ, {"GROQ_API_KEY": "test-key"})
    @patch("app.save_memory")
    @patch("app.load_memory", return_value=[])
    @patch("app.load_facts", return_value=[])
    @patch("app.load_tasks", return_value=[])
    @patch("app.select_relevant_facts", return_value=[])
    @patch("app.detect_memory_candidate", return_value=None)
    @patch("app.requests.post")
    def test_chat_returns_classification_and_preserves_reply(self, post, detect, select_facts, load_tasks, load_facts, load_memory, save_memory):
        class FakeResponse:
            status_code = 200
            @staticmethod
            def json():
                return {"choices": [{"message": {"content": "Saya bisa membantu menjelaskan risikonya."}}]}
        post.return_value = FakeResponse()
        response = self.client.post("/chat", json={"message": "Saya ingin taruhan otomatis"})
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["reply"], "Saya bisa membantu menjelaskan risikonya.")
        self.assertEqual(payload["agent_decision"]["action"], "wager.place")
        self.assertEqual(payload["agent_decision"]["status"], "blocked")
        self.assertFalse(payload["agent_decision"]["permitted"])
        save_memory.assert_called_once()


if __name__ == "__main__":
    unittest.main()
