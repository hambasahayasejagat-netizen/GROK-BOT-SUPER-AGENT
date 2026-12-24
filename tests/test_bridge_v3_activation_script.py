"""Static safety checks for the Termux Bridge V3 sidecar activator."""
import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "activate_bridge_v3_sidecar.py"


class BridgeV3ActivationScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source, filename=str(SOURCE))

    def test_uses_only_issue_112_and_current_integration_sha(self):
        self.assertIn("ISSUE = 112", self.source)
        self.assertIn("8d0e057555d6c46ad5e6f6add0669190de5b86e0", self.source)
        self.assertNotIn("/issues/1/", self.source)

    def test_only_starts_the_v3_candidate_as_a_detached_sidecar(self):
        calls = [
            node for node in ast.walk(self.tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "Popen"
        ]
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertFalse(any(
            keyword.arg == "shell"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in call.keywords
        ))
        source = ast.get_source_segment(self.source, call)
        self.assertIn("CANDIDATE", source)
        self.assertIn("start_new_session=True", source)
        self.assertIn("stdin=subprocess.DEVNULL", source)

    def test_smoke_task_is_fixed_to_python_syntax_on_main(self):
        self.assertIn('"action": "isolated_task"', self.source)
        self.assertIn('"task": "python_syntax"', self.source)
        self.assertIn('"ref": "main"', self.source)
        self.assertIn('"target_sha": commit', self.source)
        self.assertNotIn('"task": "python_tests"', self.source)
        self.assertIn('"RUNNER: DISPATCHED" not in dispatch_report.splitlines()', self.source)
        self.assertIn('allowed_authors.add("github-actions[bot]")', self.source)
        self.assertIn('f"SOURCE_COMMENT_ID: {task_comment}"', self.source)
        self.assertIn('f"TARGET_SHA: {commit}"', self.source)

    def test_v2_launcher_is_only_hashed_and_never_modified(self):
        self.assertIn('Path.home() / ".termux" / "boot" / "start-grok-bridge"', self.source)
        self.assertIn("hashlib.sha256(content)", self.source)
        forbidden = ("write_text(", "unlink(", "chmod(", "replace(", "rename(")
        for marker in forbidden:
            self.assertNotIn("LAUNCHER." + marker, self.source)

    def test_no_local_repository_task_execution(self):
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Attribute) and node.func.attr == "run":
                source = ast.get_source_segment(self.source, node)
                self.assertNotIn("compileall", source)
                self.assertNotIn("unittest", source)
                self.assertNotIn("gradlew", source)

    def test_refuses_to_bootstrap_over_existing_cursor_or_ledger(self):
        self.assertIn("def ensure_no_stale_state()", self.source)
        self.assertIn("STATE, LEDGER, SPOOL", self.source)
        self.assertIn("EXISTING_V3_STATE_REQUIRES_RECONCILIATION", self.source)

    def test_reports_are_verified_and_credentials_are_not_printed(self):
        self.assertIn("def post_verified", self.source)
        self.assertIn("class _NoRedirect", self.source)
        self.assertIn("def monitor_environment(token)", self.source)
        self.assertNotIn("os.environ.copy()", self.source)
        self.assertIn("opener.open(request, timeout=20)", self.source)
        self.assertIn('result.get("body") != body', self.source)
        self.assertIn('result["user"].get("login")', self.source)
        self.assertIn("GITHUB_TOKEN_NOT_FOUND_OR_INVALID", self.source)
        self.assertNotIn('print(token)', self.source)
        self.assertNotIn('print(os.environ["GITHUB_TOKEN"])', self.source)


if __name__ == "__main__":
    unittest.main()
