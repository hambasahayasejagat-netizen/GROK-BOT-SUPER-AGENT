"""Static safety checks for the Termux Bridge V3 sidecar activator."""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts" / "activate_bridge_v3_sidecar.py"


class BridgeV3ActivationScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source, filename=str(SOURCE))

    def test_uses_only_issue_112_and_expected_integration_sha(self):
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

    def test_activation_is_read_only_and_never_dispatches_runner_tasks(self):
        self.assertIn('"action":"health_check"', self.source)
        self.assertNotIn("isolated_task", self.source)
        self.assertNotIn("python_syntax", self.source)
        self.assertNotIn("GROK-REPORT: BRIDGE-V3-ISOLATED-RUNNER", self.source)
        self.assertNotIn("workflow_dispatch", self.source)
        self.assertNotIn("RUNNER: DISPATCHED", self.source)

    def test_stale_state_guard_runs_before_first_start(self):
        self.assertIn("def ensure_no_stale_state()", self.source)
        self.assertIn("STATE, LEDGER, SPOOL", self.source)
        self.assertIn("EXISTING_V3_STATE_REQUIRES_RECONCILIATION", self.source)
        main = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [
            node for node in ast.walk(main)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "ensure_no_stale_state"
        ]
        self.assertEqual(len(calls), 1)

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

    def test_activator_and_monitor_share_cli_managed_credential_source(self):
        self.assertIn("ghu_[A-Za-z0-9_]{20,}", self.source)
        self.assertIn("import bridge_v3_github_auth", self.source)
        helper = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "load_token"
        )
        helper_source = ast.get_source_segment(self.source, helper)
        self.assertIn("bridge_v3_github_auth.fresh_github_token()", helper_source)
        self.assertNotIn("os.environ.get(\"GITHUB_TOKEN\"", helper_source)
        self.assertNotIn("dotenv_values", helper_source)

    def test_cli_expiring_access_tokens_are_supported_without_accepting_refresh_tokens(self):
        self.assertIn("ghu_[A-Za-z0-9_]{20,}", self.source)
        self.assertIn("gh[po]_[A-Za-z0-9_]{20,}", self.source)
        self.assertNotIn("GITHUB_CLI_EXPIRING_TOKEN_UNSUPPORTED", self.source)
        token_pattern = re.compile(
            r"^(?:gh[po]_[A-Za-z0-9_]{20,}|ghu_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})$"
        )
        for prefix in ("ghp_", "gho_", "ghu_", "github_pat_"):
            with self.subTest(prefix=prefix):
                self.assertTrue(token_pattern.fullmatch(prefix + "a" * 24))
        for prefix in ("ghs_", "ghr_"):
            with self.subTest(prefix=prefix):
                self.assertFalse(token_pattern.fullmatch(prefix + "a" * 24))

    def test_monitor_receives_cli_auth_mode_and_never_receives_a_bearer_token(self):
        helper = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "monitor_environment"
        )
        source = ast.get_source_segment(self.source, helper)
        self.assertIn('env["BRIDGE_GITHUB_AUTH_MODE"] = "gh_cli_refresh"', source)
        self.assertNotIn('env["GITHUB_TOKEN"]', source)
        self.assertIn('"GH_CONFIG_DIR"', source)
        self.assertIn('"XDG_CONFIG_HOME"', source)

    def test_reports_are_verified_and_credentials_are_not_printed(self):
        self.assertIn("def post_verified", self.source)
        self.assertIn("class _NoRedirect", self.source)
        self.assertIn("def monitor_environment()", self.source)
        self.assertNotIn("os.environ.copy()", self.source)
        self.assertIn("opener.open(request, timeout=20)", self.source)
        self.assertIn('result.get("body") != body', self.source)
        self.assertIn('result["user"].get("login")', self.source)
        self.assertIn("GITHUB_CLI_TOKEN_REFRESH_FAILED", (ROOT / "bridge_v3_github_auth.py").read_text(encoding="utf-8"))
        self.assertIn("--untracked-files=all", self.source)
        self.assertNotIn("print(token)", self.source)
        self.assertNotIn('print(os.environ["GITHUB_TOKEN"])', self.source)


if __name__ == "__main__":
    unittest.main()
