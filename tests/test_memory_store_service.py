import json
import os
import stat
import tempfile
import threading
import unittest
from pathlib import Path

from services.memory_store import (
    append_chat_exchange,
    load_facts,
    load_memory,
    save_facts,
    save_memory,
)


class MemoryStoreServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.memory = self.directory / "memory.json"
        self.facts = self.directory / "profile_facts.json"
        self.lock = threading.RLock()

    def tearDown(self):
        self.temp.cleanup()

    def test_load_memory_filters_invalid_records_and_caps_history(self):
        self.memory.write_text(json.dumps([
            {"role": "system", "content": "ignored"},
            {"role": "user", "content": "one"},
            {"role": "assistant", "content": "two"},
            {"role": "user", "content": 3},
            {"role": "assistant", "content": "three"},
        ]), encoding="utf-8")
        self.assertEqual(
            load_memory(self.memory, self.lock, 2),
            [
                {"role": "assistant", "content": "two"},
                {"role": "assistant", "content": "three"},
            ],
        )

    def test_missing_corrupt_and_non_list_memory_fail_closed(self):
        self.assertEqual(load_memory(self.memory, self.lock), [])
        self.memory.write_text("{broken", encoding="utf-8")
        self.assertEqual(load_memory(self.memory, self.lock), [])
        self.memory.write_text('{"not":"a list"}', encoding="utf-8")
        self.assertEqual(load_memory(self.memory, self.lock), [])

    def test_save_and_append_memory_are_bounded_and_atomic(self):
        save_memory([{"role": "user", "content": str(i)} for i in range(4)], self.memory, self.lock, 3)
        append_chat_exchange("latest", "reply", self.memory, self.lock, 3)
        self.assertEqual(load_memory(self.memory, self.lock, 3), [
            {"role": "user", "content": "3"},
            {"role": "user", "content": "latest"},
            {"role": "assistant", "content": "reply"},
        ])
        self.assertEqual(list(self.directory.glob("memory.json.*.tmp")), [])
        self.assertEqual(stat.S_IMODE(self.memory.stat().st_mode), 0o600)

    def test_failed_serialization_preserves_existing_file_and_cleans_temp(self):
        original = '[{"role": "user", "content": "safe"}]'
        self.memory.write_text(original, encoding="utf-8")
        with self.assertRaises(TypeError):
            save_memory([object()], self.memory, self.lock)
        self.assertEqual(self.memory.read_text(encoding="utf-8"), original)
        self.assertEqual(list(self.directory.glob("memory.json.*.tmp")), [])

    def test_facts_are_filtered_bounded_and_separate(self):
        self.facts.write_text(json.dumps(["a" * 1200, 4, "valid"]), encoding="utf-8")
        self.assertEqual(load_facts(self.facts, self.lock, 5), ["a" * 1000, "valid"])
        save_facts(["x", "y", "z"], self.facts, self.lock, 2)
        self.assertEqual(load_facts(self.facts, self.lock, 2), ["y", "z"])
        self.assertFalse(self.memory.exists())

    def test_symlinked_memory_and_fact_files_fail_closed(self):
        secret = self.directory / "private.json"
        secret.write_text('[{"role":"user","content":"private"}]', encoding="utf-8")
        for target in (self.memory, self.facts):
            try:
                target.symlink_to(secret)
            except (NotImplementedError, OSError) as exc:
                self.skipTest(f"Symlinks are unavailable: {exc}")
            if target == self.memory:
                self.assertEqual(load_memory(target, self.lock), [])
                with self.assertRaises(OSError):
                    save_memory([{"role": "user", "content": "replace"}], target, self.lock)
            else:
                self.assertEqual(load_facts(target, self.lock), [])
                with self.assertRaises(OSError):
                    save_facts(["replace"], target, self.lock)
            self.assertTrue(target.is_symlink())
            target.unlink()
        self.assertEqual(secret.read_text(encoding="utf-8"), '[{"role":"user","content":"private"}]')

    def test_missing_or_corrupt_facts_return_empty(self):
        self.assertEqual(load_facts(self.facts, self.lock), [])
        self.facts.write_text("null", encoding="utf-8")
        self.assertEqual(load_facts(self.facts, self.lock), [])


if __name__ == "__main__":
    unittest.main()
