import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from dashboard_auth import make_password_hash


class FlaskDashboardAuthIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = "local-dashboard-test-password"
        verifier = make_password_hash(cls.password)
        cls.env = patch.dict(os.environ, {
            "DASHBOARD_AUTH_ENABLED": "1",
            "DASHBOARD_PASSWORD_HASH": verifier,
            "DASHBOARD_SESSION_SECRET": "integration-test-secret-" * 3,
        })
        cls.env.start()
        import app as dashboard
        cls.dashboard = dashboard
        cls.client = dashboard.app.test_client()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()

    def setUp(self):
        self.client = self.dashboard.app.test_client()

    def login(self):
        return self.client.post(
            "/auth/login",
            json={"password": self.password},
            headers={"Origin": "http://127.0.0.1"},
            base_url="http://127.0.0.1",
        )

    def csrf(self):
        response = self.client.get("/auth/csrf", base_url="http://127.0.0.1")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_dashboard_requires_login_and_health_remains_local(self):
        self.assertEqual(self.client.get("/", base_url="http://127.0.0.1").status_code, 302)
        self.assertEqual(self.client.get("/facts", base_url="http://127.0.0.1").status_code, 401)
        self.assertEqual(self.client.get("/history", base_url="http://127.0.0.1").status_code, 401)
        self.assertEqual(self.client.get("/health", base_url="http://127.0.0.1").status_code, 200)
        self.assertEqual(self.client.get("/", base_url="http://example.com").status_code, 403)

    def test_all_mutation_routes_require_csrf(self):
        self.assertEqual(self.login().status_code, 200)
        requests = [
            ("DELETE", "/history"), ("POST", "/tasks"), ("PATCH", "/tasks/0"),
            ("PATCH", "/tasks/0/priority"), ("DELETE", "/tasks/0"),
            ("POST", "/facts"), ("DELETE", "/facts"), ("DELETE", "/facts/0"),
            ("POST", "/chat"),
        ]
        for method, path in requests:
            response = self.client.open(path, method=method, base_url="http://127.0.0.1")
            self.assertEqual(response.status_code, 403, f"{method} {path} bypassed CSRF")

    def test_valid_csrf_reaches_route_validation(self):
        self.assertEqual(self.login().status_code, 200)
        token = self.csrf()
        response = self.client.post(
            "/tasks",
            json={},
            headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": token},
            base_url="http://127.0.0.1",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("Judul tugas", response.get_json()["error"])

    def test_logout_requires_csrf_and_expires_session(self):
        self.assertEqual(self.login().status_code, 200)
        denied = self.client.post(
            "/auth/logout",
            headers={"Origin": "http://127.0.0.1"},
            base_url="http://127.0.0.1",
        )
        self.assertEqual(denied.status_code, 403)
        token = self.csrf()
        accepted = self.client.post(
            "/auth/logout",
            headers={"Origin": "http://127.0.0.1", "X-CSRF-Token": token},
            base_url="http://127.0.0.1",
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(self.client.get("/facts", base_url="http://127.0.0.1").status_code, 401)

    def test_auth_is_opt_in_and_missing_secrets_fail_closed(self):
        env = os.environ.copy()
        for key in ("DASHBOARD_AUTH_ENABLED", "DASHBOARD_PASSWORD_HASH", "DASHBOARD_SESSION_SECRET"):
            env.pop(key, None)
        disabled = subprocess.run(
            [sys.executable, "-c", "import app; assert app.app.secret_key is None"],
            env=env, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(disabled.returncode, 0, disabled.stderr)

        env["DASHBOARD_AUTH_ENABLED"] = "1"
        enabled_without_secrets = subprocess.run(
            [sys.executable, "-c", "import app"],
            env=env, capture_output=True, text=True, timeout=20,
        )
        self.assertNotEqual(enabled_without_secrets.returncode, 0)
        self.assertIn("DASHBOARD_PASSWORD_HASH", enabled_without_secrets.stderr)

    def test_frontend_enables_csrf_bootstrap_when_auth_is_enabled(self):
        self.assertTrue(self.dashboard.app.config["DASHBOARD_AUTH_ENABLED"])
        self.assertEqual(self.login().status_code, 200)
        response = self.client.get("/", base_url="http://127.0.0.1")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("const dashboardAuthEnabled = true;", page)
        self.assertIn("X-CSRF-Token", page)
        self.assertIn("async function logoutDashboard", page)


if __name__ == "__main__":
    unittest.main()
