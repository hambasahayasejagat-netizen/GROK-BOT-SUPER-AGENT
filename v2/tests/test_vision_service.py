import io
import json
import unittest
from unittest.mock import patch

from flask import Flask

from grok_v2.vision_service import (
    MAX_RESPONSE_BYTES,
    VisionProviderError,
    analyze_screenshot,
)


class TestVisionService(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(
            CHAT_PROVIDER="groq",
            GROQ_API_KEY="test-key",
            GROQ_VISION_MODEL="test-vision-model",
            GROQ_VISION_TIMEOUT_SECONDS=1,
        )
        self.context = self.app.app_context()
        self.context.push()

    def tearDown(self):
        self.context.pop()

    def test_rejects_unknown_image_format_without_network_call(self):
        with patch("grok_v2.vision_service.urlopen") as mocked:
            with self.assertRaises(VisionProviderError):
                analyze_screenshot("/not/read.png", "gif")
        mocked.assert_not_called()

    def test_rejects_empty_and_oversized_image(self):
        with patch("grok_v2.vision_service.Path.read_bytes", return_value=b""):
            with self.assertRaises(VisionProviderError):
                analyze_screenshot("image.png", "png")
        with patch(
            "grok_v2.vision_service.Path.read_bytes",
            return_value=b"x" * (8 * 1024 * 1024 + 1),
        ):
            with self.assertRaises(VisionProviderError):
                analyze_screenshot("image.png", "png")

    def test_rejects_oversized_provider_response(self):
        response = io.BytesIO(b"x" * (MAX_RESPONSE_BYTES + 1))
        with patch("grok_v2.vision_service.Path.read_bytes", return_value=b"png-data"):
            with patch("grok_v2.vision_service.urlopen", return_value=response):
                with self.assertRaises(VisionProviderError):
                    analyze_screenshot("image.png", "png")
        self.assertEqual(response.tell(), MAX_RESPONSE_BYTES + 1)

    def test_rejects_malformed_provider_response(self):
        response = io.BytesIO(json.dumps({"choices": []}).encode("utf-8"))
        with patch("grok_v2.vision_service.Path.read_bytes", return_value=b"png-data"):
            with patch("grok_v2.vision_service.urlopen", return_value=response):
                with self.assertRaises(VisionProviderError):
                    analyze_screenshot("image.png", "png")

    def test_provider_failure_is_sanitized(self):
        with patch("grok_v2.vision_service.Path.read_bytes", return_value=b"png-data"):
            with patch(
                "grok_v2.vision_service.urlopen",
                side_effect=OSError("private provider detail"),
            ):
                with self.assertRaises(VisionProviderError) as raised:
                    analyze_screenshot("image.png", "png")
        self.assertNotIn("private provider detail", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
