import tempfile
import unittest
from pathlib import Path

import bridge_task_ledger_stage68B_candidate as ledger


class LedgerLockHardeningTests(unittest.TestCase):
    @unittest.skipUnless(hasattr(__import__("os"), "mkfifo"), "FIFO tidak didukung")
    def test_ledger_fifo_is_rejected_without_blocking(self):
        import os
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            os.mkfifo(path)
            with self.assertRaisesRegex(ValueError, "Ledger bukan file biasa"):
                ledger._load(path)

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

    def test_update_phase_cannot_skip_approval_consumed(self):
        import hashlib
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "apply_update")
            ledger.prepare_update(path, 1, "task", "app.py", "a" * 64, "b" * 64)
            with self.assertRaisesRegex(ValueError, "satu langkah"):
                ledger.set_phase(path, 1, "task", "UPDATE_APPLIED")

    def test_corrupt_final_state_is_rejected_on_load(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "health_check")
            data = ledger._load(path)
            data["records"]["1"]["status"] = "UNKNOWN"
            ledger._save(path, data)
            with self.assertRaisesRegex(ValueError, "Status tugas"):
                ledger.get(path, 1)

    def test_invalid_update_metadata_is_rejected_on_load(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "apply_update")
            data = ledger._load(path)
            data["records"]["1"]["update"] = {
                "filename": "../app.py",
                "old_sha256": "a" * 64,
                "new_sha256": "b" * 64,
            }
            ledger._save(path, data)
            with self.assertRaisesRegex(ValueError, "Metadata pembaruan"):
                ledger.get(path, 1)

    def test_boolean_schema_version_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            path.write_text('{"version":true,"records":{}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Struktur ledger"):
                ledger.get(path, 1)

    def test_unhashable_status_is_rejected_cleanly(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "health_check")
            data = ledger._load(path)
            data["records"]["1"]["status"] = []
            ledger._save(path, data)
            with self.assertRaisesRegex(ValueError, "Status tugas"):
                ledger.get(path, 1)

    def test_timestamp_order_is_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "health_check")
            data = ledger._load(path)
            data["records"]["1"]["updated_at"] = data["records"]["1"]["created_at"] - 1
            ledger._save(path, data)
            with self.assertRaisesRegex(ValueError, "Urutan timestamp"):
                ledger.get(path, 1)


    def test_ledger_rejects_noncanonical_comment_id_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            path.write_text(
                '{"version":1,"records":{"01":{"comment_id":"01","task_id":"task",'
                '"action":"health_check","status":"RUNNING","result":null,'
                '"report_status":"PENDING","created_at":1,"updated_at":1}}}',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Record ledger"):
                ledger.get(path, 1)

    def test_public_ledger_apis_reject_noncanonical_ids_and_unhashable_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            for invalid_id in ("01", "+1", "١", True, 1.0):
                with self.subTest(invalid_id=invalid_id):
                    with self.assertRaises(ValueError):
                        ledger.begin(path, invalid_id, "task", "health_check")
            ledger.begin(path, 1, "task", "health_check")
            with self.assertRaises(ValueError):
                ledger.complete(path, 1, "task", [], "result")
            with self.assertRaises(ValueError):
                ledger.set_phase(path, 1, "task", [])


    def test_unhashable_update_phase_is_rejected_cleanly(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "apply_update")
            ledger.prepare_update(path, 1, "task", "app.py", "a" * 64, "b" * 64)
            data = ledger._load(path)
            data["records"]["1"]["phase"] = []
            ledger._save(path, data)
            with self.assertRaisesRegex(ValueError, "Tahap pembaruan"):
                ledger.get(path, 1)

    def test_ledger_rejects_oversized_task_and_action_identifiers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            data = ledger._empty()
            data["records"]["1"] = {
                "comment_id": "1", "task_id": "x" * 101, "action": "health_check",
                "status": "RUNNING", "result": None, "report_status": "PENDING",
                "created_at": 1, "updated_at": 1,
            }
            ledger._save(path, data)
            with self.assertRaisesRegex(ValueError, "Record ledger"):
                ledger.get(path, 1)
            data["records"]["1"]["task_id"] = "task"
            data["records"]["1"]["action"] = "x" * 65
            ledger._save(path, data)
            with self.assertRaisesRegex(ValueError, "Record ledger"):
                ledger.get(path, 1)

    def test_begin_rejects_task_id_reuse_across_distinct_comments(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1001, "reused-task", "apply_update")
            with self.assertRaisesRegex(ValueError, "komentar GitHub lain"):
                ledger.begin(path, 1002, "reused-task", "apply_update")
            self.assertIsNone(ledger.get(path, 1002))
            self.assertEqual(ledger.get(path, 1001)["task_id"], "reused-task")

    def test_begin_rejects_oversized_task_and_action_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            with self.assertRaisesRegex(ValueError, "ID tugas"):
                ledger.begin(path, 1, "x" * 101, "health_check")
            with self.assertRaisesRegex(ValueError, "Action"):
                ledger.begin(path, 1, "task", "x" * 65)
            self.assertFalse(path.exists())


    def test_atomic_save_replace_failure_preserves_previous_ledger(self):
        import unittest.mock
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            ledger.begin(path, 1, "task", "health_check")
            before = path.read_bytes()
            data = ledger._load(path)
            data["records"]["1"]["action"] = "project_status"
            with unittest.mock.patch.object(
                ledger.os, "replace", side_effect=OSError("simulated replace failure")
            ):
                with self.assertRaisesRegex(OSError, "simulated replace failure"):
                    ledger._save(path, data)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(Path(directory).glob("ledger.json.*.tmp")), [])
            self.assertEqual(ledger.get(path, 1)["action"], "health_check")


    def test_atomic_save_does_not_chmod_replaced_path(self):
        import os
        import stat
        import unittest.mock
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            with unittest.mock.patch.object(
                ledger.os, "chmod",
                side_effect=AssertionError("path-based chmod must not run"),
            ):
                ledger._save(path, ledger._empty())
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
