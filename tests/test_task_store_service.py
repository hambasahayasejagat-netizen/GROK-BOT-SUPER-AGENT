import json
import stat
import tempfile
import threading
import unittest
from pathlib import Path

from services.task_store import load_tasks, save_tasks


class TaskStoreServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "tasks.json"
        self.lock = threading.RLock()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_save_and_load_normalizes_records(self):
        save_tasks([
            {"title": "A" * 250, "done": 1, "priority": "invalid", "deadline": "D" * 50},
            {"title": "Task B", "priority": "tinggi"},
            {"bad": "record"},
        ], self.path, self.lock)
        result = load_tasks(self.path, self.lock)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["title"], "A" * 240)
        self.assertTrue(result[0]["done"])
        self.assertEqual(result[0]["priority"], "sedang")
        self.assertEqual(result[0]["deadline"], "D" * 40)
        self.assertEqual(result[1]["priority"], "tinggi")

    def test_load_ignores_invalid_records_and_caps_count(self):
        self.path.write_text(json.dumps(
            [{"title": f"Task {i}"} for i in range(205)] + [{"title": 3}]
        ), encoding="utf-8")
        result = load_tasks(self.path, self.lock)
        self.assertEqual(len(result), 200)
        self.assertEqual(result[0]["title"], "Task 0")

    def test_load_corrupt_or_missing_file_returns_empty(self):
        self.assertEqual(load_tasks(self.path, self.lock), [])
        self.path.write_text("{invalid", encoding="utf-8")
        self.assertEqual(load_tasks(self.path, self.lock), [])

    def test_non_list_payload_returns_empty(self):
        self.path.write_text(json.dumps({"task": "not-a-list"}), encoding="utf-8")
        self.assertEqual(load_tasks(self.path, self.lock), [])

    def test_save_uses_atomic_replace(self):
        save_tasks([{"title": "Atomic"}], self.path, self.lock)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))[0]["title"], "Atomic")
        self.assertEqual(list(self.path.parent.glob("tasks.json.*.tmp")), [])
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_symlinked_task_store_is_not_read_or_overwritten(self):
        secret = Path(self.temp_dir.name) / "private.json"
        secret.write_text('[{"title":"private"}]', encoding="utf-8")
        try:
            self.path.symlink_to(secret)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Symlinks are unavailable: {exc}")
        self.assertEqual(load_tasks(self.path, self.lock), [])
        with self.assertRaises(OSError):
            save_tasks([{"title": "overwrite"}], self.path, self.lock)
        self.assertTrue(self.path.is_symlink())
        self.assertEqual(secret.read_text(encoding="utf-8"), '[{"title":"private"}]')


if __name__ == "__main__":
    unittest.main()
