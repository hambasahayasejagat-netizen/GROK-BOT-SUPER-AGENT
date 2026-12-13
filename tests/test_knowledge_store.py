import json
import tempfile
import unittest
from pathlib import Path

from knowledge_store import (
    KnowledgeStoreError,
    list_insights,
    save_insight,
    search_insights,
)


class KnowledgeStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "knowledge.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_saves_insight_without_approval_and_keeps_sources(self):
        result = save_insight(
            "Python async",
            "Asyncio supports concurrent IO-bound tasks.",
            ["https://docs.python.org/3/library/asyncio.html"],
            category="programming",
            confidence=0.92,
            path=self.path,
        )
        self.assertEqual(result["status"], "saved")
        self.assertEqual(result["entry"]["sources"][0], "https://docs.python.org/3/library/asyncio.html")
        self.assertEqual(len(list_insights(path=self.path)), 1)

    def test_duplicate_insight_is_not_written_twice(self):
        args = ("HTTP caching", "ETags support conditional requests.", ["https://developer.mozilla.org/docs/Web/HTTP/Headers/ETag"])
        first = save_insight(*args, path=self.path)
        second = save_insight(*args, path=self.path)
        self.assertEqual(first["status"], "saved")
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(len(list_insights(path=self.path)), 1)

    def test_rejects_credentials_in_content(self):
        with self.assertRaises(ValueError):
            save_insight("Config", "api_key=super-secret-value", ["https://example.org"], path=self.path)
        self.assertFalse(self.path.exists())

    def test_rejects_common_provider_tokens_and_private_key_markers(self):
        secret_samples = [
            "AWS credential AKIA1234567890ABCDEF",
            "Slack token xoxb-1234567890-abcdefghijkl",
            "Google API token AIza1234567890abcdefghijklmnopqrstuvw",
            "Authorization: Bearer abcdefghijklmnopqrstuvwxyz123456",
            "JWT eyJabcdefgh.eyJabcdefgh.signaturevalue",
            "-----BEGIN PRIVATE KEY-----",
        ]
        for sample in secret_samples:
            with self.subTest(sample=sample):
                with self.assertRaises(ValueError):
                    save_insight(
                        "Credential sample", sample, ["https://example.org"],
                        path=self.path,
                    )
        self.assertFalse(self.path.exists())

    def test_requires_https_source_and_rejects_url_credentials(self):
        with self.assertRaises(ValueError):
            save_insight("Claim", "Useful fact.", ["http://example.org"], path=self.path)
        with self.assertRaises(ValueError):
            save_insight("Claim", "Useful fact.", ["https://user:pass@example.org"], path=self.path)

    def test_rejects_source_urls_with_secret_query_parameters(self):
        with self.assertRaises(ValueError):
            save_insight("Claim", "Useful fact.", ["https://example.org/page?access_token=private"], path=self.path)

    def test_validates_confidence_and_limits(self):
        with self.assertRaises(ValueError):
            save_insight("Claim", "Useful fact.", ["https://example.org"], confidence=1.2, path=self.path)
        with self.assertRaises(ValueError):
            save_insight("x" * 241, "Useful fact.", ["https://example.org"], path=self.path)

    def test_search_returns_relevant_insights(self):
        save_insight("Python asyncio", "Asyncio event loops schedule coroutines.", ["https://docs.python.org"], path=self.path)
        save_insight("Gardening", "Tomatoes need sunlight.", ["https://example.org/garden"], path=self.path)
        results = search_insights("asyncio coroutines", path=self.path)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["title"], "Python asyncio")

    def test_search_uses_exact_tokens_and_ignores_common_stop_words(self):
        save_insight(
            "Education systems", "Educational content and learning methods.",
            ["https://example.org/education"], path=self.path,
        )
        save_insight(
            "Cat behavior", "Domestic cats communicate in several ways.",
            ["https://example.org/cats"], path=self.path,
        )
        self.assertEqual(search_insights("cat", path=self.path)[0]["title"], "Cat behavior")
        self.assertEqual(search_insights("yang dan untuk", path=self.path), [])

    def test_search_weights_title_matches_above_body_only_matches(self):
        save_insight(
            "General reference", "Python supports asynchronous programming.",
            ["https://example.org/general"], path=self.path,
        )
        save_insight(
            "Python reference", "A general programming guide.",
            ["https://example.org/python"], path=self.path,
        )
        results = search_insights("Python", path=self.path)
        self.assertEqual(results[0]["title"], "Python reference")

    def test_corrupt_store_fails_closed_without_overwriting(self):
        self.path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(KnowledgeStoreError):
            save_insight("Claim", "Useful fact.", ["https://example.org"], path=self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{broken")

    def test_list_limit_is_bounded(self):
        with self.assertRaises(ValueError):
            list_insights(limit=1000, path=self.path)


if __name__ == "__main__":
    unittest.main()
