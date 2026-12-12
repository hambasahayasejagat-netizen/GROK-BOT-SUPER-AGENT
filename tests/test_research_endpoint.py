import os
import unittest
from unittest.mock import patch

from app import app


class ResearchEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.sources = {
            "query": "contoh riset",
            "sources": [{
                "title": "Dokumentasi resmi",
                "url": "https://example.org/docs",
                "hostname": "example.org",
                "age": [],
                "snippets": ["Fakta yang relevan dari dokumentasi."],
            }],
        }

    @patch.dict(os.environ, {"BRAVE_SEARCH_API_KEY": "brave-test", "GROQ_API_KEY": "groq-test"})
    @patch("app.save_insight", return_value={"status": "saved", "count": 1})
    @patch("app.complete_chat", return_value="Ringkasan berdasarkan sumber [1].")
    @patch("app.search_context")
    def test_research_returns_sources_and_saves_grounded_learning(
        self, search, complete, save
    ):
        search.return_value = self.sources
        response = self.client.post("/research", json={"query": "contoh riset"})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertIn("[1]", data["answer"])
        self.assertEqual(data["sources"][0]["url"], "https://example.org/docs")
        self.assertEqual(data["learning"]["status"], "saved")
        save.assert_called_once()
        self.assertEqual(save.call_args.kwargs["sources"], ["https://example.org/docs"])
        complete.assert_called_once()

    @patch.dict(os.environ, {"GROQ_API_KEY": "groq-test"}, clear=True)
    @patch("app.search_context")
    def test_research_requires_brave_key(self, search):
        response = self.client.post("/research", json={"query": "contoh riset"})
        self.assertEqual(response.status_code, 503)
        search.assert_not_called()

    def test_research_rejects_empty_or_non_object_payload(self):
        self.assertEqual(self.client.post("/research", json=[]).status_code, 400)
        self.assertEqual(self.client.post("/research", json={"query": " "}).status_code, 400)

    @patch.dict(os.environ, {"BRAVE_SEARCH_API_KEY": "brave-test", "GROQ_API_KEY": "groq-test"})
    @patch("app.search_context")
    def test_research_does_not_call_provider_for_blocked_wager(self, search):
        response = self.client.post("/research", json={"query": "lakukan taruhan otomatis"})
        self.assertEqual(response.status_code, 403)
        search.assert_not_called()

    @patch.dict(os.environ, {"BRAVE_SEARCH_API_KEY": "brave-test", "GROQ_API_KEY": "groq-test"})
    @patch("app.save_insight", side_effect=ValueError("unsafe source metadata"))
    @patch("app.complete_chat", return_value="Jawaban bersumber [1].")
    @patch("app.search_context")
    def test_research_answer_survives_local_learning_storage_rejection(
        self, search, complete, save
    ):
        search.return_value = self.sources
        response = self.client.post("/research", json={"query": "contoh riset"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["answer"], "Jawaban bersumber [1].")
        self.assertEqual(response.get_json()["learning"]["status"], "not_saved")
        save.assert_called_once()


if __name__ == "__main__":
    unittest.main()
