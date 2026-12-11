import ast
import os
import re
import stat
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "bridge_agent_v2_stage68C_candidate.py"
MAX_BYTES = 200000


def load_handle(root):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    nodes = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name in {"_read_bounded_regular_file", "handle"}]
    module = ast.Module(body=nodes, type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {"ALLOWED_FILES": {"app.py", "README.md"}, "re": re, "os": os, "stat": stat, "ROOT": Path(root)}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace["handle"], namespace["_read_bounded_regular_file"]


class BridgeInputValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.handle, self.read_bounded = load_handle(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_read_file_rejects_non_string_filenames(self):
        for filename in (None, [], {}, 123):
            with self.subTest(filename=filename):
                result = self.handle({"id": "input-test", "action": "read_file", "filename": filename})
                self.assertIn("DITOLAK: file tidak diizinkan", result)

    def test_python_syntax_rejects_non_string_filenames(self):
        for filename in (None, [], {}, 123):
            with self.subTest(filename=filename):
                result = self.handle({"id": "input-test", "action": "python_syntax", "filename": filename})
                self.assertIn("DITOLAK: file Python tidak diizinkan", result)

    def test_read_file_uses_bounded_descriptor(self):
        (self.root / "app.py").write_text("print('safe')", encoding="utf-8")
        result = self.handle({"id": "t1", "action": "read_file", "filename": "app.py"})
        self.assertIn("ISI:\\nprint('safe')", result)

    def test_python_syntax_uses_bounded_descriptor(self):
        (self.root / "app.py").write_text("value = 42", encoding="utf-8")
        result = self.handle({"id": "t2", "action": "python_syntax", "filename": "app.py"})
        self.assertIn("PYTHON_SYNTAX: PASS", result)

    def test_reader_rejects_symlink(self):
        target = self.root / "target.txt"
        target.write_text("data", encoding="utf-8")
        link = self.root / "app.py"
        link.symlink_to(target)
        with self.assertRaises(OSError):
            self.read_bounded(link)

    def test_reader_rejects_fifo_without_blocking(self):
        fifo = self.root / "app.py"
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            self.read_bounded(fifo)

    def test_reader_rejects_oversized_file(self):
        oversized = self.root / "app.py"
        oversized.write_bytes(b"x" * (MAX_BYTES + 1))
        with self.assertRaises(ValueError):
            self.read_bounded(oversized)

    def test_reader_rejects_directory(self):
        directory = self.root / "app.py"
        directory.mkdir()
        with self.assertRaises(ValueError):
            self.read_bounded(directory)


if __name__ == "__main__":
    unittest.main()
