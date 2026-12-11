import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "bridge_agent_v2_stage68C_candidate.py"


def load_handle():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "handle"
    )
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {"ALLOWED_FILES": {"app.py", "README.md"}, "re": __import__("re")}
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace["handle"]


class BridgeInputValidationTests(unittest.TestCase):
    def test_read_file_rejects_non_string_filenames(self):
        handle = load_handle()
        for filename in (None, [], {}, 123):
            with self.subTest(filename=filename):
                result = handle({
                    "id": "input-test",
                    "action": "read_file",
                    "filename": filename,
                })
                self.assertIn("DITOLAK: file tidak diizinkan", result)

    def test_python_syntax_rejects_non_string_filenames(self):
        handle = load_handle()
        for filename in (None, [], {}, 123):
            with self.subTest(filename=filename):
                result = handle({
                    "id": "input-test",
                    "action": "python_syntax",
                    "filename": filename,
                })
                self.assertIn("DITOLAK: file Python tidak diizinkan", result)


if __name__ == "__main__":
    unittest.main()
