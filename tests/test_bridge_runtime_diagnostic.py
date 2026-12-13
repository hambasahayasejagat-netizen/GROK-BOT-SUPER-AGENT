"""Tests for fixed, read-only runtime diagnostics."""
import unittest
from unittest.mock import patch

import bridge_runtime_diagnostic


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = {} if body is None else body

    def json(self):
        return self._body


class RuntimePreflightTests(unittest.TestCase):
    @patch("bridge_runtime_diagnostic.requests.get")
    @patch("bridge_runtime_diagnostic.version")
    @patch("bridge_runtime_diagnostic.import_module")
    def test_reports_compatible_runtime_and_healthy_flask(
        self, import_module_mock, version_mock, get_mock
    ):
        versions = {"Flask": "3.1.0", "requests": "2.34.0", "Pillow": "13.0.0"}
        version_mock.side_effect = lambda name: versions[name]
        get_mock.return_value = FakeResponse(200, {"status": "ok"})

        result = bridge_runtime_diagnostic.runtime_preflight("runtime-test")

        self.assertIn("DIAGNOSTIC: COMPLETE", result)
        self.assertIn("PILLOW_COMPATIBLE: PASS", result)
        self.assertIn("FLASK_HEALTH: PASS (HTTP 200)", result)
        self.assertIn("RUNTIME_RESULT: PASS", result)
        get_mock.assert_called_once_with(
            "http://127.0.0.1:5000/health",
            timeout=3,
            allow_redirects=False,
        )

    @patch("bridge_runtime_diagnostic.requests.get")
    @patch("bridge_runtime_diagnostic.version")
    @patch("bridge_runtime_diagnostic.import_module")
    def test_flags_old_pillow_and_missing_health_route(
        self, import_module_mock, version_mock, get_mock
    ):
        versions = {"Flask": "3.1.0", "requests": "2.34.0", "Pillow": "12.2.0"}
        version_mock.side_effect = lambda name: versions[name]
        get_mock.return_value = FakeResponse(404, {})

        result = bridge_runtime_diagnostic.runtime_preflight("runtime-test")

        self.assertIn("PILLOW_COMPATIBLE: FAIL", result)
        self.assertIn("FLASK_HEALTH: FAIL (HTTP 404)", result)
        self.assertIn("RUNTIME_RESULT: FAIL", result)


if __name__ == "__main__":
    unittest.main()
