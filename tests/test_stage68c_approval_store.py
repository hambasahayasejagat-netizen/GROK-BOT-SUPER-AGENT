import json
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import bridge_approval


class ApprovalStoreHardeningTests(unittest.TestCase):
    @unittest.skipUnless(hasattr(__import__("os"), "mkfifo"), "FIFO tidak didukung")
    def test_approval_fifo_is_rejected_without_blocking(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approvals.json"
            os.mkfifo(path)
            with self.assertRaisesRegex(RuntimeError, "bukan file biasa"):
                bridge_approval._load(path)

    def _load_raw(self, raw):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approvals.json"
            path.write_text(raw, encoding="utf-8")
            with self.assertRaises(RuntimeError):
                bridge_approval._load(path)

    def test_save_sets_private_mode_before_replace_without_path_chmod(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approvals.json"
            with mock.patch("bridge_approval.os.chmod", side_effect=AssertionError("unsafe path chmod")):
                bridge_approval._save(path, {})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_duplicate_json_keys_are_rejected(self):
        self._load_raw('{"approvals":{},"approvals":{}}')

    def test_loading_existing_store_repairs_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approvals.json"
            item = {
                "comment_id": 12345,
                "filename": "README.md",
                "old_hash": "a" * 64,
                "new_hash": "b" * 64,
                "created_at": 100,
                "expires_at": 200,
            }
            path.write_text(json.dumps({"approvals": {"task": item}}), encoding="utf-8")
            path.chmod(0o644)
            loaded = bridge_approval._load(path)
            self.assertIn("task", loaded)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_non_finite_expiry_is_rejected(self):
        raw = '{"approvals":{"task":{"comment_id":12345,"filename":"README.md","old_hash":"' + 'a' * 64 + '","new_hash":"' + 'b' * 64 + '","created_at":1,"expires_at":NaN}}}'
        self._load_raw(raw)

    def test_boolean_timestamp_is_rejected(self):
        item = {"comment_id": 12345, "filename": "README.md", "old_hash": "a" * 64, "new_hash": "b" * 64, "created_at": True, "expires_at": 200}
        self._load_raw(json.dumps({"approvals": {"task": item}}))

    def test_expiry_must_follow_creation_and_respect_ttl(self):
        for created, expires in ((200, 100), (1, 1 + bridge_approval.TTL_SECONDS + 1)):
            item = {"comment_id": 12345, "filename": "README.md", "old_hash": "a" * 64, "new_hash": "b" * 64, "created_at": created, "expires_at": expires}
            self._load_raw(json.dumps({"approvals": {"task": item}}))


if __name__ == "__main__":
    unittest.main()