import unittest
from unittest.mock import patch

import requests

from app import app


class ChatProviderFailureTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    @patch.dict("os.environ", {"GROQ_API_KEY": "test-only-key"})
    @patch("app.append_chat_exchange")
    @patch("providers.groq_client.requests.post")
    def test_provider_http_error_maps_to_502_without_saving_chat(
        self, post, append_exchange
    ):
        post.return_value.status_code = 429

        response = self.client.post("/chat", json={"message": "Halo"})

        self.assertEqual(response.status_code, 502)
        self.assertIn("HTTP 429", response.get_json()["error"])
        append_exchange.assert_not_called()

    @patch.dict("os.environ", {"GROQ_API_KEY": "test-only-key"})
    @patch("app.append_chat_exchange")
    @patch("providers.groq_client.requests.post", side_effect=requests.Timeout)
    def test_provider_timeout_maps_to_504_without_saving_chat(
        self, post, append_exchange
    ):
        response = self.client.post("/chat", json={"message": "Halo"})

        self.assertEqual(response.status_code, 504)
        self.assertIn("Waktu tunggu habis", response.get_json()["error"])
        append_exchange.assert_not_called()

    @patch.dict("os.environ", {"GROQ_API_KEY": "test-only-key"})
    @patch("app.append_chat_exchange")
    @patch("providers.groq_client.requests.post", side_effect=requests.ConnectionError)
    def test_provider_connection_error_maps_to_502_without_saving_chat(
        self, post, append_exchange
    ):
        response = self.client.post("/chat", json={"message": "Halo"})

        self.assertEqual(response.status_code, 502)
        self.assertIn("Tidak dapat memproses", response.get_json()["error"])
        append_exchange.assert_not_called()

    @patch.dict("os.environ", {"GROQ_API_KEY": "test-only-key"})
    @patch("app.append_chat_exchange")
    @patch("providers.groq_client.requests.post")
    def test_malformed_provider_payload_maps_to_502_without_saving_chat(
        self, post, append_exchange
    ):
        class MalformedResponse:
            status_code = 200

            @staticmethod
            def json():
                return {"choices": []}

        post.return_value = MalformedResponse()

        response = self.client.post("/chat", json={"message": "Halo"})

        self.assertEqual(response.status_code, 502)
        self.assertIn("Tidak dapat memproses", response.get_json()["error"])
        append_exchange.assert_not_called()


if __name__ == "__main__":
    unittest.main()
