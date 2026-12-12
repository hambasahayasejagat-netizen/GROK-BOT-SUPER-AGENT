import importlib.util
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT = ROOT / "bridge_agent_v2_stage68C_candidate.py"


class Stage68CRuntimeImportTests(unittest.TestCase):
    def test_candidate_imports_with_declared_requirements_and_local_modules(self):
        sys.path.insert(0, str(ROOT))
        previous = os.environ.get("GITHUB_TOKEN")
        os.environ["GITHUB_TOKEN"] = "test-token-not-used"
        try:
            spec = importlib.util.spec_from_file_location("stage68c_runtime_smoke", AGENT)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            self.assertTrue(callable(module.monitor))
            self.assertTrue(callable(module.handle))
        finally:
            if previous is None:
                os.environ.pop("GITHUB_TOKEN", None)
            else:
                os.environ["GITHUB_TOKEN"] = previous
            if str(ROOT) in sys.path:
                sys.path.remove(str(ROOT))


if __name__ == "__main__":
    unittest.main()
