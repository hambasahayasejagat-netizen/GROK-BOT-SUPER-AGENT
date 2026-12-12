import unittest
from unittest.mock import Mock, patch

import requests

from providers.groq_client import GroqHTTPError, complete_chat


class GroqProviderTests(unittest.TestCase):
    @patch("providers.groq_client.requests.post")
    def test_sends_authenticated_chat_request_and_returns_text(self, post):
        response = Mock(status_code=200)
        response.json.return_value = {
            "choices": [{"message": {"content": "  Halo.  "}}]
        }
        post.return_value = response
        result = complete_chat(
            messages=[{"role": "user", "content": "Halo"}],
            api_key="test-key",
            model="test-model",
            endpoint="https://api.example.org/chat",
        )
        self.assertEqual(result, "Halo.")
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.example.org/chat")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(kwargs["timeout"], 60)
        self.assertFalse(kwargs["allow_redirects"])

    @patch("providers.groq_client.requests.post")
    def test_vision_can_use_max_completion_tokens_without_changing_chat_default(self, post):
        response = Mock(status_code=200)
        response.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
        post.return_value = response
        complete_chat([], "key", "vision-model", "https://api.example.org/chat",
                      max_completion_tokens=512)
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["max_completion_tokens"], 512)
        self.assertNotIn("max_tokens", payload)

        complete_chat([], "key", "chat-model", "https://api.example.org/chat")
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["max_tokens"], 1200)
        self.assertNotIn("max_completion_tokens", payload)

    @patch("providers.groq_client.requests.post")
    def test_non_success_status_including_redirect_raises_http_error(self, post):
        post.return_value = Mock(status_code=302)
        with self.assertRaises(GroqHTTPError) as caught:
            complete_chat([], "key", "model", "https://api.example.org/chat")
        self.assertEqual(caught.exception.status_code, 302)

    @patch("providers.groq_client.requests.post")
    def test_malformed_json_and_response_shapes_raise_value_error(self, post):
        response = Mock(status_code=200)
        response.json.side_effect = ValueError("invalid json")
        post.return_value = response
        with self.assertRaises(ValueError):
            complete_chat([], "key", "model", "https://api.example.org/chat")

        response.json.side_effect = None
        response.json.return_value = {"choices": []}
        with self.assertRaises(ValueError):
            complete_chat([], "key", "model", "https://api.example.org/chat")

    @patch("providers.groq_client.requests.post")
    def test_non_string_or_empty_content_is_rejected(self, post):
        response = Mock(status_code=200)
        post.return_value = response
        for content in (None, 12, "   "):
            response.json.return_value = {
                "choices": [{"message": {"content": content}}]
            }
            with self.subTest(content=content):
                with self.assertRaises(ValueError):
                    complete_chat([], "key", "model", "https://api.example.org/chat")

    @patch("providers.groq_client.requests.post", side_effect=requests.Timeout)
    def test_timeout_is_propagated_for_route_mapping(self, post):
        with self.assertRaises(requests.Timeout):
            complete_chat([], "key", "model", "https://api.example.org/chat")


if __name__ == "__main__":
    unittest.main()
