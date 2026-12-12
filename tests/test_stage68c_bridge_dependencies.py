import base64
import hashlib
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_approval
import bridge_update


class BridgeDependencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.update_root = bridge_update.ROOT
        self.approval_root = bridge_approval.ROOT
        bridge_update.ROOT = self.root
        bridge_approval.ROOT = self.root

    def tearDown(self):
        bridge_update.ROOT = self.update_root
        bridge_approval.ROOT = self.approval_root
        self.temp.cleanup()

    def test_approval_is_single_use_and_bound_to_exact_hashes(self):
        old_hash = "1" * 64
        new_hash = "2" * 64
        bridge_approval.grant("task-1", 1001, "agent_core.py", old_hash, new_hash)
        self.assertFalse(bridge_approval.consume("task-1", 1001, "agent_core.py", old_hash, "3" * 64))
        self.assertTrue(bridge_approval.consume("task-1", 1001, "agent_core.py", old_hash, new_hash))
        self.assertFalse(bridge_approval.consume("task-1", 1001, "agent_core.py", old_hash, new_hash))

    def test_expired_approval_is_rejected(self):
        old_hash, new_hash = "a" * 64, "b" * 64
        with patch.object(bridge_approval.time, "time", return_value=1000):
            bridge_approval.grant("task-exp", 1002, "agent_core.py", old_hash, new_hash)
        with patch.object(bridge_approval.time, "time", return_value=1301):
            self.assertFalse(bridge_approval.consume("task-exp", 1002, "agent_core.py", old_hash, new_hash))

    def test_concurrent_consumers_can_only_consume_once(self):
        old_hash, new_hash = "c" * 64, "d" * 64
        bridge_approval.grant("task-race", 1003, "agent_core.py", old_hash, new_hash)
        barrier = threading.Barrier(3)
        results = []

        def worker():
            barrier.wait()
            results.append(bridge_approval.consume("task-race", 1003, "agent_core.py", old_hash, new_hash))

        workers = [threading.Thread(target=worker) for _ in range(2)]
        for worker_thread in workers:
            worker_thread.start()
        barrier.wait()
        for worker_thread in workers:
            worker_thread.join()
        self.assertEqual(sorted(results), [False, True])

    def test_approval_store_has_private_permissions(self):
        bridge_approval.grant("task-mode", 1004, "agent_core.py", "e" * 64, "f" * 64)
        mode = stat.S_IMODE((self.root / bridge_approval.STORE).stat().st_mode)
        self.assertEqual(mode, 0o600)

    def test_approval_store_rejects_symlink(self):
        outside = self.root.parent / (self.root.name + "-outside-approvals")
        outside.write_text('{"approvals": {}}', encoding="utf-8")
        try:
            (self.root / bridge_approval.STORE).symlink_to(outside)
            with self.assertRaises(OSError):
                bridge_approval.grant(
                    "task-symlink-store", 1005, "agent_core.py", "a" * 64, "b" * 64
                )
        finally:
            outside.unlink(missing_ok=True)

    def test_approval_lock_rejects_symlink(self):
        outside = self.root.parent / (self.root.name + "-outside-lock")
        outside.write_text("", encoding="utf-8")
        try:
            (self.root / bridge_approval.LOCK).symlink_to(outside)
            with self.assertRaises(OSError):
                bridge_approval.grant(
                    "task-symlink-lock", 1006, "agent_core.py", "c" * 64, "d" * 64
                )
        finally:
            outside.unlink(missing_ok=True)

    def test_approval_store_rejects_oversized_file(self):
        (self.root / bridge_approval.STORE).write_bytes(b" " * 256_001)
        with self.assertRaises(RuntimeError):
            bridge_approval.grant(
                "task-large-store", 1007, "agent_core.py", "e" * 64, "f" * 64
            )

    def test_update_checks_old_hash_and_creates_verified_backup(self):
        target = self.root / "agent_core.py"
        original = b"VALUE = 1\n"
        replacement = b"VALUE = 2\n"
        target.write_bytes(original)
        target.chmod(0o640)
        result = bridge_update.apply_update(
            "agent_core.py",
            base64.b64encode(replacement).decode("ascii"),
            hashlib.sha256(original).hexdigest(),
        )
        self.assertEqual(result["status"], "success")
        self.assertEqual(target.read_bytes(), replacement)
        backup = self.root / result["backup"]
        self.assertEqual(backup.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(backup.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)

    def test_update_rejects_stale_hash_and_invalid_base64(self):
        target = self.root / "agent_core.py"
        target.write_text("VALUE = 1\n", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            bridge_update.apply_update("agent_core.py", base64.b64encode(b"VALUE = 2").decode(), "0" * 64)
        with self.assertRaises(ValueError):
            bridge_update.apply_update("agent_core.py", "%%%", hashlib.sha256(target.read_bytes()).hexdigest())

    def test_update_rejects_symlinked_target_without_touching_referent(self):
        outside = self.root.parent / (self.root.name + "-outside-target")
        original = b"VALUE = 1\n"
        replacement = b"VALUE = 2\n"
        outside.write_bytes(original)
        target = self.root / "agent_core.py"
        try:
            target.symlink_to(outside)
            with self.assertRaises(ValueError):
                bridge_update.apply_update(
                    "agent_core.py",
                    base64.b64encode(replacement).decode("ascii"),
                    hashlib.sha256(original).hexdigest(),
                )
            self.assertEqual(outside.read_bytes(), original)
        finally:
            outside.unlink(missing_ok=True)

    def test_update_rejects_directory_as_target(self):
        target = self.root / "agent_core.py"
        target.mkdir()
        with self.assertRaises(ValueError):
            bridge_update.apply_update(
                "agent_core.py",
                base64.b64encode(b"VALUE = 2\n").decode("ascii"),
                hashlib.sha256(b"VALUE = 1\n").hexdigest(),
            )
        self.assertTrue(target.is_dir())

    def test_update_rejects_symlinked_lock_file(self):
        target = self.root / "agent_core.py"
        original = b"VALUE = 1\n"
        target.write_bytes(original)
        outside = self.root.parent / (self.root.name + "-outside-update-lock")
        outside.write_text("", encoding="utf-8")
        lock = self.root / ".agent_core.py.bridge-update.lock"
        try:
            lock.symlink_to(outside)
            with self.assertRaises(OSError):
                bridge_update.apply_update(
                    "agent_core.py",
                    base64.b64encode(b"VALUE = 2\n").decode("ascii"),
                    hashlib.sha256(original).hexdigest(),
                )
            self.assertEqual(target.read_bytes(), original)
        finally:
            outside.unlink(missing_ok=True)

    def test_concurrent_updates_with_same_old_hash_only_apply_once(self):
        target = self.root / "agent_core.py"
        original = b"VALUE = 1\n"
        target.write_bytes(original)
        old_hash = hashlib.sha256(original).hexdigest()
        barrier = threading.Barrier(3)
        results = []

        def worker(value):
            barrier.wait()
            try:
                result = bridge_update.apply_update(
                    "agent_core.py",
                    base64.b64encode(value).decode("ascii"),
                    old_hash,
                )
                results.append(result["status"])
            except RuntimeError:
                results.append("stale")

        workers = [
            threading.Thread(target=worker, args=(b"VALUE = 2\n",)),
            threading.Thread(target=worker, args=(b"VALUE = 3\n",)),
        ]
        for worker_thread in workers:
            worker_thread.start()
        barrier.wait()
        for worker_thread in workers:
            worker_thread.join()
        self.assertEqual(sorted(results), ["stale", "success"])


    def test_update_rolls_back_if_post_replace_verification_fails(self):
        target = self.root / "agent_core.py"
        original = b"VALUE = 1\n"
        replacement = b"VALUE = 2\n"
        target.write_bytes(original)
        real_atomic_write = bridge_update._atomic_write_at
        calls = []

        def replace_then_fail(dir_fd, name, data, mode):
            real_atomic_write(dir_fd, name, data, mode)
            calls.append(1)
            if len(calls) == 1:
                raise OSError("simulated durability error after replace")

        with patch.object(bridge_update, "_atomic_write_at", side_effect=replace_then_fail):
            with self.assertRaises(OSError):
                bridge_update.apply_update(
                    "agent_core.py",
                    base64.b64encode(replacement).decode("ascii"),
                    hashlib.sha256(original).hexdigest(),
                )
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(len(calls), 2)

    def test_backup_is_durable_before_live_replace_starts(self):
        target = self.root / "agent_core.py"
        original = b"VALUE = 1\n"
        replacement = b"VALUE = 2\n"
        target.write_bytes(original)
        real_fsync = bridge_update.os.fsync
        fsync_calls = []
        def tracked_fsync(fd):
            fsync_calls.append(fd)
            return real_fsync(fd)
        def inspect_then_fail(dir_fd, name, data, mode):
            backups = list(self.root.glob("agent_core.py.bak.*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_bytes(), original)
            self.assertEqual(stat.S_IMODE(backups[0].stat().st_mode), 0o600)
            self.assertGreaterEqual(len(fsync_calls), 2)
            raise OSError("simulated stop before replacement")
        with patch.object(bridge_update.os, "fsync", side_effect=tracked_fsync):
            with patch.object(bridge_update, "_atomic_write_at", side_effect=inspect_then_fail):
                with self.assertRaisesRegex(OSError, "simulated stop"):
                    bridge_update.apply_update(
                        "agent_core.py",
                        base64.b64encode(replacement).decode("ascii"),
                        hashlib.sha256(original).hexdigest(),
                    )
        self.assertEqual(target.read_bytes(), original)

if __name__ == "__main__":
    unittest.main()
