import tempfile
import unittest
from pathlib import Path

import bridge_task_ledger_stage68B_candidate as ledger


class LedgerLockHardeningTests(unittest.TestCase):
    def test_lock_path_must_be_regular_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            Path(str(path) + ".lock").mkdir()
            with self.assertRaises(OSError):
                ledger.begin(path, 1, "task", "health_check")

    def test_lock_file_permissions_are_restricted(self):
        import os
        import stat
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "health_check")
            lock = Path(str(path) + ".lock")
            self.assertEqual(stat.S_IMODE(os.stat(lock).st_mode), 0o600)

    def test_duplicate_json_keys_are_rejected(self):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "ledger.json"
        path.write_text('{"version":1,"version":1,"records":{}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplikat"):
            ledger.begin(path, 1, "task", "health_check")

    def test_non_finite_json_numbers_are_rejected(self):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "ledger.json"
        path.write_text('{"version":1,"records":{},"extra":NaN}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "non-finite"):
            ledger.begin(path, 1, "task", "health_check")

    def test_malformed_utf8_is_reported_as_invalid_ledger(self):
        import tempfile
        path = Path(tempfile.mkdtemp()) / "ledger.json"
        path.write_bytes(bytes([255]))
        with self.assertRaisesRegex(ValueError, "rusak"):
            ledger.begin(path, 1, "task", "health_check")

if __name__ == "__main__":
    unittest.main()
