import unittest
from unittest.mock import Mock, patch

from providers.brave_search import (
    BRAVE_CONTEXT_URL,
    BraveSearchError,
    search_context,
)


class BraveSearchProviderTests(unittest.TestCase):
    @patch("providers.brave_search.requests.get")
    def test_normalizes_context_and_preserves_source_attribution(self, get):
        response = Mock(status_code=200)
        response.json.return_value = {
            "grounding": {
                "generic": [{
                    "url": "https://docs.example.org/guide",
                    "title": "Guide",
                    "snippets": ["Useful extracted text."],
                }]
            },
            "sources": {
                "https://docs.example.org/guide": {
                    "hostname": "docs.example.org",
                    "age": ["Today"],
                }
            },
        }
        get.return_value = response

        result = search_context("riset AI", "secret-test-key")

        self.assertEqual(result["query"], "riset AI")
        self.assertEqual(result["sources"][0]["url"], "https://docs.example.org/guide")
        self.assertEqual(result["sources"][0]["snippets"], ["Useful extracted text."])
        args, kwargs = get.call_args
        self.assertEqual(args[0], BRAVE_CONTEXT_URL)
        self.assertEqual(kwargs["headers"]["X-Subscription-Token"], "secret-test-key")
        self.assertEqual(kwargs["timeout"], 30)
        self.assertFalse(kwargs["allow_redirects"])

    def test_rejects_empty_or_oversized_query_before_network(self):
        with patch("providers.brave_search.requests.get") as get:
            with self.assertRaises(ValueError):
                search_context("  ", "key")
            with self.assertRaises(ValueError):
                search_context("x" * 601, "key")
            get.assert_not_called()

    def test_requires_api_key_before_network(self):
        with patch("providers.brave_search.requests.get") as get:
            with self.assertRaises(ValueError):
                search_context("query", "")
            get.assert_not_called()

    @patch("providers.brave_search.requests.get")
    def test_reports_http_status_without_leaking_credentials(self, get):
        get.return_value = Mock(status_code=429)
        with self.assertRaises(BraveSearchError) as caught:
            search_context("query", "never-print-this")
        self.assertEqual(caught.exception.status_code, 429)
        self.assertNotIn("never-print-this", str(caught.exception))

    @patch("providers.brave_search.requests.get")
    def test_discards_non_https_sources_and_malformed_entries(self, get):
        response = Mock(status_code=200)
        response.json.return_value = {
            "grounding": {
                "generic": [
                    {"url": "http://insecure.example", "snippets": ["ignore"]},
                    {"url": "https://valid.example", "snippets": ["keep"]},
                    "not-an-object",
                ]
            },
            "sources": {},
        }
        get.return_value = response
        result = search_context("query", "key")
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(result["sources"][0]["hostname"], "valid.example")

    @patch("providers.brave_search.requests.get")
    def test_discards_credential_bearing_urls_and_strips_fragments(self, get):
        response = Mock(status_code=200)
        response.json.return_value = {
            "grounding": {
                "generic": [
                    {"url": "https://user:pass@example.org/a", "snippets": ["drop"]},
                    {"url": "https://safe.example/b?access_token=private", "snippets": ["drop"]},
                    {"url": "https://safe.example/c#private-state", "snippets": ["keep"]},
                ]
            },
            "sources": {},
        }
        get.return_value = response
        result = search_context("query", "key")
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(result["sources"][0]["url"], "https://safe.example/c")

    @patch("providers.brave_search.requests.get")
    def test_rejects_malformed_json(self, get):
        response = Mock(status_code=200)
        response.json.side_effect = ValueError("bad json")
        get.return_value = response
        with self.assertRaises(BraveSearchError):
            search_context("query", "key")


if __name__ == "__main__":
    unittest.main()
