import tempfile
import unittest
from pathlib import Path

import bridge_task_ledger_stage68B_candidate as ledger


class LedgerLockHardeningTests(unittest.TestCase):
    def test_lock_path_must_be_regular_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            Path(str(path) + ".lock").mkdir()
            with self.assertRaisesRegex(ValueError, "bukan file biasa"):
                ledger.begin(path, 1, "task", "health_check")

    def test_lock_file_permissions_are_restricted(self):
        import os
        import stat
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "health_check")
            lock = Path(str(path) + ".lock")
            self.assertEqual(stat.S_IMODE(os.stat(lock).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
