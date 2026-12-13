import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from flask import Flask, jsonify, request

from dashboard_auth import DashboardAuthError, _reserve_login_attempt, install_dashboard_security, make_password_hash, verify_password


class DashboardAuthTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.password = "correct-horse-battery-staple"
        self.verifier = make_password_hash(self.password)
        self.env = patch.dict(os.environ, {
            "DASHBOARD_PASSWORD_HASH": self.verifier,
            "DASHBOARD_SESSION_SECRET": "S" * 48,
            "DASHBOARD_AUTH_DB": os.path.join(self.temp_dir.name, "auth.sqlite3"),
        })
        self.env.start()
        self.app = Flask(__name__)
        self.app.testing = True
        self.app.add_url_rule("/", "home", lambda: "dashboard")
        self.app.add_url_rule("/health", "health", lambda: jsonify({"status": "ok"}))
        self.app.add_url_rule("/mutate", "mutate", lambda: jsonify({"changed": True}), methods=["POST"])
        def companion_frame():
            if request.headers.get("X-Game-Vision-Token") != "pairing-secret":
                return jsonify({"error": "invalid pairing token"}), 403
            return jsonify({"status": "frame_received"}), 202
        self.app.add_url_rule(
            "/game-vision/live-frame", "game_vision_live_frame",
            companion_frame, methods=["POST"],
        )
        install_dashboard_security(self.app)
        self.client = self.app.test_client()

    def tearDown(self):
        self.env.stop()
        self.temp_dir.cleanup()

    def login(self):
        return self.client.post(
            "/auth/login", json={"password": self.password},
            headers={"Origin": "http://localhost"}, base_url="http://localhost",
        )

    def csrf(self):
        return self.client.get("/auth/csrf", base_url="http://localhost").get_json()["csrf_token"]

    def test_password_verifier_is_salted_and_checks_password(self):
        self.assertNotEqual(self.verifier, make_password_hash(self.password))
        self.assertTrue(verify_password(self.password, self.verifier))
        self.assertFalse(verify_password("wrong-password", self.verifier))
        self.assertFalse(verify_password(self.password, "invalid"))

    def test_weak_password_and_missing_configuration_are_rejected(self):
        with self.assertRaises(DashboardAuthError):
            make_password_hash("short")
        with patch.dict(os.environ, {"DASHBOARD_PASSWORD_HASH": "", "DASHBOARD_SESSION_SECRET": "x"}):
            with self.assertRaises(DashboardAuthError):
                install_dashboard_security(Flask(__name__))

    def test_private_routes_require_login_and_health_is_public(self):
        self.assertEqual(self.client.get("/", base_url="http://localhost").status_code, 302)
        self.assertEqual(self.client.get("/health", base_url="http://localhost").status_code, 200)
        self.assertEqual(self.client.post("/mutate", base_url="http://localhost").status_code, 401)

    def test_login_requires_same_origin_and_valid_password(self):
        denied = self.client.post(
            "/auth/login", json={"password": self.password},
            headers={"Origin": "http://evil.example"}, base_url="http://localhost",
        )
        self.assertEqual(denied.status_code, 403)
        wrong = self.client.post(
            "/auth/login", json={"password": "wrong-password"},
            headers={"Origin": "http://localhost"}, base_url="http://localhost",
        )
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(self.login().status_code, 200)

    def test_login_rate_limit_after_five_failed_attempts(self):
        for _ in range(5):
            response = self.client.post(
                "/auth/login", json={"password": "wrong-password"},
                headers={"Origin": "http://localhost"}, base_url="http://localhost",
            )
            self.assertEqual(response.status_code, 401)
        limited = self.client.post(
            "/auth/login", json={"password": self.password},
            headers={"Origin": "http://localhost"}, base_url="http://localhost",
        )
        self.assertEqual(limited.status_code, 429)
        self.assertEqual(limited.headers.get("Retry-After"), "900")

    def test_concurrent_attempt_reservation_never_exceeds_limit(self):
        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(lambda _: _reserve_login_attempt("127.0.0.1"), range(12)))
        self.assertEqual(sum(results), 5)

    def test_login_rate_limit_persists_across_app_reinitialization(self):
        for _ in range(5):
            response = self.client.post(
                "/auth/login", json={"password": "wrong-password"},
                headers={"Origin": "http://localhost"}, base_url="http://localhost",
            )
            self.assertEqual(response.status_code, 401)
        replacement = Flask("replacement-app")
        install_dashboard_security(replacement)
        replacement_client = replacement.test_client()
        blocked = replacement_client.post(
            "/auth/login", json={"password": self.password},
            headers={"Origin": "http://localhost"}, base_url="http://localhost",
        )
        self.assertEqual(blocked.status_code, 429)

    def test_mutation_requires_origin_and_csrf_token(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertEqual(self.client.post("/mutate", base_url="http://localhost").status_code, 403)
        self.assertEqual(self.client.post(
            "/mutate", headers={"Origin": "http://localhost"}, base_url="http://localhost",
        ).status_code, 403)
        accepted = self.client.post(
            "/mutate", headers={"Origin": "http://localhost", "X-CSRF-Token": self.csrf()},
            base_url="http://localhost",
        )
        self.assertEqual(accepted.status_code, 200)

    def test_logout_requires_csrf_and_clears_session(self):
        self.login()
        token = self.csrf()
        denied = self.client.post(
            "/auth/logout", headers={"Origin": "http://localhost"}, base_url="http://localhost",
        )
        self.assertEqual(denied.status_code, 403)
        accepted = self.client.post(
            "/auth/logout", headers={"Origin": "http://localhost", "X-CSRF-Token": token},
            base_url="http://localhost",
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(self.client.get("/auth/csrf", base_url="http://localhost").status_code, 401)

    def test_companion_frame_endpoint_uses_pairing_token_without_browser_csrf(self):
        denied = self.client.post(
            "/game-vision/live-frame", base_url="http://localhost",
        )
        self.assertEqual(denied.status_code, 403)
        accepted = self.client.post(
            "/game-vision/live-frame",
            headers={"X-Game-Vision-Token": "pairing-secret"},
            base_url="http://localhost",
        )
        self.assertEqual(accepted.status_code, 202)

    def test_non_loopback_host_is_rejected(self):
        self.assertEqual(self.client.get("/", base_url="http://example.com").status_code, 403)

    def test_spoofed_loopback_host_from_non_loopback_peer_is_rejected(self):
        response = self.client.get(
            "/",
            base_url="http://127.0.0.1",
            environ_base={"REMOTE_ADDR": "192.0.2.10"},
        )
        self.assertEqual(response.status_code, 403)

    def test_ipv4_mapped_ipv6_loopback_peer_is_accepted(self):
        response = self.client.get(
            "/",
            base_url="http://localhost",
            environ_base={"REMOTE_ADDR": "::ffff:127.0.0.1"},
        )
        self.assertEqual(response.status_code, 302)


if __name__ == "__main__":
    unittest.main()
