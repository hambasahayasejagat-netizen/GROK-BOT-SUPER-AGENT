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
    def test_dependency_version_ranges_match_project_requirements(self):
        compatible = bridge_runtime_diagnostic._version_in_range
        self.assertTrue(compatible("3.0", (3, 0, 0), (4, 0, 0)))
        self.assertTrue(compatible("3.1.9", (3, 0, 0), (4, 0, 0)))
        self.assertFalse(compatible("2.99.9", (3, 0, 0), (4, 0, 0)))
        self.assertFalse(compatible("4.0.0", (3, 0, 0), (4, 0, 0)))
        self.assertTrue(compatible("2.31.0", (2, 31, 0), (3, 0, 0)))
        self.assertFalse(compatible("2.30.9", (2, 31, 0), (3, 0, 0)))
        self.assertFalse(compatible("12.2.0", (13, 0, 0), (14, 0, 0)))
        self.assertFalse(compatible("12.1.9", (13, 0, 0), (14, 0, 0)))
        self.assertFalse(compatible("3.0.0rc1", (3, 0, 0), (4, 0, 0)))
        self.assertFalse(compatible("missing", (3, 0, 0), (4, 0, 0)))

    @patch("bridge_runtime_diagnostic.requests.Session")
    @patch("bridge_runtime_diagnostic.version")
    @patch("bridge_runtime_diagnostic.import_module")
    def test_rejects_out_of_range_flask_and_requests_versions(
        self, import_module_mock, version_mock, session_mock
    ):
        versions = {"Flask": "2.3.3", "requests": "3.0.0", "Pillow": "13.1.0"}
        version_mock.side_effect = lambda name: versions[name]
        session_mock.return_value.__enter__.return_value.get.return_value = FakeResponse(200, {"status": "ok"})

        result = bridge_runtime_diagnostic.runtime_preflight("runtime-test")

        self.assertIn("FLASK_COMPATIBLE: FAIL", result)
        self.assertIn("REQUESTS_COMPATIBLE: FAIL", result)
        self.assertIn("PILLOW_COMPATIBLE: PASS", result)
        self.assertIn("RUNTIME_RESULT: FAIL", result)

    @patch("bridge_runtime_diagnostic.requests.Session")
    @patch("bridge_runtime_diagnostic.version")
    @patch("bridge_runtime_diagnostic.import_module")
    def test_reports_compatible_runtime_and_healthy_flask(
        self, import_module_mock, version_mock, session_mock
    ):
        versions = {"Flask": "3.1.0", "requests": "2.34.0", "Pillow": "13.0.0"}
        version_mock.side_effect = lambda name: versions[name]
        session_mock.return_value.__enter__.return_value.get.return_value = FakeResponse(200, {"status": "ok"})

        result = bridge_runtime_diagnostic.runtime_preflight("runtime-test")

        self.assertIn("DIAGNOSTIC: COMPLETE", result)
        self.assertIn("PILLOW_COMPATIBLE: PASS", result)
        self.assertIn("FLASK_HEALTH: PASS (HTTP 200, status=ok)", result)
        self.assertIn("RUNTIME_RESULT: PASS", result)
        session = session_mock.return_value.__enter__.return_value
        self.assertIs(session.trust_env, False)
        session.get.assert_called_once_with(
            "http://127.0.0.1:5000/health",
            timeout=3,
            allow_redirects=False,
        )

    @patch("bridge_runtime_diagnostic.requests.Session")
    @patch("bridge_runtime_diagnostic.version")
    @patch("bridge_runtime_diagnostic.import_module")
    def test_rejects_http_200_without_expected_health_status(
        self, import_module_mock, version_mock, session_mock
    ):
        versions = {"Flask": "3.1.0", "requests": "2.34.0", "Pillow": "13.0.0"}
        version_mock.side_effect = lambda name: versions[name]
        session_mock.return_value.__enter__.return_value.get.return_value = FakeResponse(200, {})

        result = bridge_runtime_diagnostic.runtime_preflight("runtime-test")

        self.assertIn("FLASK_HEALTH: FAIL (unexpected health payload)", result)
        self.assertIn("RUNTIME_RESULT: FAIL", result)

    @patch("bridge_runtime_diagnostic.requests.Session")
    @patch("bridge_runtime_diagnostic.version")
    @patch("bridge_runtime_diagnostic.import_module")
    def test_rejects_unsupported_pillow_and_flags_missing_health_route(
        self, import_module_mock, version_mock, session_mock
    ):
        versions = {"Flask": "3.1.0", "requests": "2.34.0", "Pillow": "12.2.0"}
        version_mock.side_effect = lambda name: versions[name]
        session_mock.return_value.__enter__.return_value.get.return_value = FakeResponse(404, {})

        result = bridge_runtime_diagnostic.runtime_preflight("runtime-test")

        self.assertIn("PILLOW_COMPATIBLE: FAIL", result)
        self.assertIn("FLASK_HEALTH: FAIL (HTTP 404)", result)
        self.assertIn("RUNTIME_RESULT: FAIL", result)


if __name__ == "__main__":
    unittest.main()
