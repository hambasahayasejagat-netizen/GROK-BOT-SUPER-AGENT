import base64
import hashlib
import os
import stat
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import bridge_update


class BridgeUpdateAtomicTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_root = bridge_update.ROOT
        bridge_update.ROOT = self.root
        self.target = self.root / "agent_core.py"
        self.old_data = b"VALUE = 1\n"
        self.new_data = b"VALUE = 2\n"
        self.target.write_bytes(self.old_data)
        self.expected = hashlib.sha256(self.old_data).hexdigest()
        self.encoded = base64.b64encode(self.new_data).decode("ascii")

    def tearDown(self):
        bridge_update.ROOT = self.old_root
        self.temp.cleanup()

    def test_bridge_update_py_is_allowlisted_and_updated_with_verified_backup(self):
        target = self.root / "bridge_update.py"
        old_data = b"UPDATER_VERSION = 1\\n"
        new_data = b"UPDATER_VERSION = 2\\n"
        target.write_bytes(old_data)
        result = bridge_update.apply_update(
            "bridge_update.py",
            base64.b64encode(new_data).decode("ascii"),
            hashlib.sha256(old_data).hexdigest(),
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(target.read_bytes(), new_data)
        self.assertEqual((self.root / result["backup"]).read_bytes(), old_data)

    def test_app_py_is_allowlisted_and_updated_with_verified_backup(self):
        target = self.root / "app.py"
        old_data = b"APP_VERSION = 1\n"
        new_data = b"APP_VERSION = 2\n"
        target.write_bytes(old_data)
        result = bridge_update.apply_update(
            "app.py",
            base64.b64encode(new_data).decode("ascii"),
            hashlib.sha256(old_data).hexdigest(),
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(target.read_bytes(), new_data)
        self.assertEqual((self.root / result["backup"]).read_bytes(), old_data)

    def test_update_is_atomic_and_keeps_private_verified_backup(self):
        result = bridge_update.apply_update("agent_core.py", self.encoded, self.expected)
        self.assertEqual(result["status"], "success")
        self.assertEqual(self.target.read_bytes(), self.new_data)
        backup = self.root / result["backup"]
        self.assertEqual(backup.read_bytes(), self.old_data)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)

    def test_failed_backup_verification_removes_incomplete_backup(self):
        original = bridge_update._read_regular_at

        def reject_backup(dir_fd, name):
            if name.startswith("agent_core.py.bak."):
                return b"corrupt", 0o600
            return original(dir_fd, name)

        with patch.object(bridge_update, "_read_regular_at", side_effect=reject_backup):
            with self.assertRaises(RuntimeError):
                bridge_update.apply_update("agent_core.py", self.encoded, self.expected)
        self.assertEqual(self.target.read_bytes(), self.old_data)
        self.assertEqual(list(self.root.glob("agent_core.py.bak.*")), [])

    def test_rollback_failure_is_reported_and_never_returns_success(self):
        real_write = bridge_update._atomic_write_at
        calls = {"count": 0}

        def fail_during_update_and_rollback(dir_fd, name, data, mode):
            calls["count"] += 1
            if calls["count"] == 1:
                real_write(dir_fd, name, data, mode)
                raise RuntimeError("simulated post-replace failure")
            raise RuntimeError("simulated rollback failure")

        with patch.object(
            bridge_update, "_atomic_write_at",
            side_effect=fail_during_update_and_rollback,
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated rollback failure"):
                bridge_update.apply_update(
                    "agent_core.py", self.encoded, self.expected
                )

        self.assertEqual(calls["count"], 2)
        self.assertEqual(self.target.read_bytes(), self.new_data)
        self.assertEqual(len(list(self.root.glob("agent_core.py.bak.*"))), 1)

    def test_symlink_target_is_rejected_without_modifying_referent(self):
        saved = self.root / "saved.py"
        self.target.rename(saved)
        self.target.symlink_to(saved)
        with self.assertRaises(ValueError):
            bridge_update.apply_update("agent_core.py", self.encoded, self.expected)
        self.assertEqual(saved.read_bytes(), self.old_data)

    def test_directory_target_is_rejected(self):
        self.target.unlink()
        self.target.mkdir()
        with self.assertRaises(ValueError):
            bridge_update.apply_update("agent_core.py", self.encoded, self.expected)

    def test_fifo_target_is_rejected_without_blocking(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("FIFO tidak didukung")
        self.target.unlink()
        os.mkfifo(self.target)
        with self.assertRaises(ValueError):
            bridge_update.apply_update("agent_core.py", self.encoded, self.expected)

    def test_oversized_existing_target_is_rejected_before_backup(self):
        self.target.write_bytes(b"x" * (bridge_update.MAX_SIZE + 1))
        with self.assertRaises(ValueError):
            bridge_update.apply_update("agent_core.py", self.encoded, self.expected)
        self.assertEqual(self.target.stat().st_size, bridge_update.MAX_SIZE + 1)
        self.assertEqual(list(self.root.glob("agent_core.py.bak.*")), [])

    def test_old_hash_mismatch_does_not_change_target_or_create_backup(self):
        with self.assertRaises(RuntimeError):
            bridge_update.apply_update("agent_core.py", self.encoded, "0" * 64)
        self.assertEqual(self.target.read_bytes(), self.old_data)
        self.assertEqual(list(self.root.glob("agent_core.py.bak.*")), [])


if __name__ == "__main__":
    unittest.main()
