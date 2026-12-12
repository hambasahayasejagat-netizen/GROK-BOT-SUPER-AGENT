import os
import tempfile
import unittest
from pathlib import Path

from dashboard_auth import DashboardAuthError, verify_password
from dashboard_auth_setup import write_local_config


class DashboardAuthSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / ".dashboard-auth.env"

    def tearDown(self):
        self.temp_dir.cleanup()

    def values(self):
        return dict(
            line.split("=", 1)
            for line in self.path.read_text(encoding="utf-8").splitlines()
        )

    def test_first_setup_generates_private_credentials_but_keeps_auth_disabled(self):
        enabled = write_local_config(self.path, "correct horse battery staple", "correct horse battery staple")
        values = self.values()
        self.assertEqual(enabled, "0")
        self.assertEqual(values["DASHBOARD_AUTH_ENABLED"], "0")
        self.assertTrue(verify_password("correct horse battery staple", values["DASHBOARD_PASSWORD_HASH"]))
        self.assertGreaterEqual(len(values["DASHBOARD_SESSION_SECRET"].encode()), 32)
        if os.name == "posix":
            self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)

    def test_existing_config_requires_explicit_rotation(self):
        write_local_config(self.path, "correct horse battery staple", "correct horse battery staple")
        with self.assertRaises(DashboardAuthError):
            write_local_config(self.path, "another secure password", "another secure password")

    def test_rotation_preserves_explicit_auth_enabled_state(self):
        write_local_config(self.path, "correct horse battery staple", "correct horse battery staple")
        original = self.values()
        self.path.write_text(
            "DASHBOARD_AUTH_ENABLED=1\n"
            + "\n".join(f"{key}={value}" for key, value in original.items() if key != "DASHBOARD_AUTH_ENABLED")
            + "\n",
            encoding="utf-8",
        )
        write_local_config(self.path, "new secure password 123", "new secure password 123", rotate=True)
        rotated = self.values()
        self.assertEqual(rotated["DASHBOARD_AUTH_ENABLED"], "1")
        self.assertTrue(verify_password("new secure password 123", rotated["DASHBOARD_PASSWORD_HASH"]))
        self.assertFalse(verify_password("correct horse battery staple", rotated["DASHBOARD_PASSWORD_HASH"]))
        self.assertNotEqual(original["DASHBOARD_SESSION_SECRET"], rotated["DASHBOARD_SESSION_SECRET"])

    def test_mismatch_and_short_password_are_rejected_without_file(self):
        with self.assertRaises(DashboardAuthError):
            write_local_config(self.path, "correct horse battery staple", "different password")
        with self.assertRaises(DashboardAuthError):
            write_local_config(self.path, "short", "short")
        self.assertFalse(self.path.exists())

    def test_symlink_is_rejected(self):
        target = Path(self.temp_dir.name) / "target"
        target.write_text("keep", encoding="utf-8")
        self.path.symlink_to(target)
        with self.assertRaises(DashboardAuthError):
            write_local_config(self.path, "correct horse battery staple", "correct horse battery staple", rotate=True)
        self.assertEqual(target.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
