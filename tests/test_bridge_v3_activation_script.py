"""Static safety checks for the preflight-only Bridge V3 activator."""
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

    def test_candidate_workflow_covers_all_bridge_v3_modules_and_scripts(self):
        workflow = (ROOT / ".github" / "workflows" / "bridge-v3-check.yml").read_text(
            encoding="utf-8"
        )
        for path in (
            "bridge_agent_v3_candidate.py",
            "bridge_task_ledger_stage68B_candidate.py",
            "bridge_v3_github_auth.py",
            "bridge_v3_health.py",
            "bridge_v3_quarantine_spool.py",
            "bridge_v3_runner.py",
            "bridge_v3_supervisor.py",
            "bridge_v3_workspace.py",
            "scripts/activate_bridge_v3_sidecar.py",
            "scripts/bootstrap_bridge_v3_sidecar.py",
            "scripts/report_termux_device_inventory.py",
            "scripts/start_bridge_v3_managed.sh",
            "scripts/start_bridge_v3_managed.py",
            "scripts/stop_bridge_v3_managed.py",
            ".github/workflows/bridge-v3-scheduled-comment-task-runner.yml",
        ):
            with self.subTest(path=path):
                self.assertIn('"' + path + '"', workflow)
        self.assertIn("scripts/bootstrap_bridge_v3_sidecar.py", workflow.split("py_compile", 1)[1])

    def test_uses_only_issue_112_and_expected_integration_sha(self):
        self.assertIn("ISSUE = 112", self.source)
        self.assertIn("8d0e057555d6c46ad5e6f6add0669190de5b86e0", self.source)
        self.assertNotIn("/issues/1/", self.source)

    def test_activator_is_preflight_only_and_never_spawns_monitor(self):
        calls = [
            node for node in ast.walk(self.tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "Popen"
        ]
        self.assertEqual(calls, [])
        main = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        source = ast.get_source_segment(self.source, main)
        self.assertIn("V3_MANAGED_SUPERVISOR_REQUIRED", source)
        self.assertIn("ACTIVATION=BLOCKED", source)
        self.assertIn("scripts/start_bridge_v3_managed.sh", source)

    def test_preflight_does_not_dispatch_tasks_or_run_repository_code(self):
        self.assertNotIn("isolated_task", self.source)
        self.assertNotIn("python_syntax", self.source)
        self.assertNotIn("GROK-REPORT: BRIDGE-V3-ISOLATED-RUNNER", self.source)
        self.assertNotIn("workflow_dispatch", self.source)
        self.assertNotIn("RUNNER: DISPATCHED", self.source)
        self.assertIn("LOCAL_TASK_EXECUTION=DISABLED", self.source)

    def test_stale_state_guard_is_not_misrepresented_as_a_startup_gate(self):
        self.assertIn("def ensure_no_stale_state()", self.source)
        self.assertIn("EXISTING_V3_STATE_REQUIRES_RECONCILIATION", self.source)
        main = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [
            node for node in ast.walk(main)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "ensure_no_stale_state"
        ]
        self.assertEqual(calls, [])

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

    def test_preflight_uses_fresh_cli_credentials(self):
        self.assertIn("import bridge_v3_github_auth", self.source)
        self.assertIn("def ensure_cli_auth()", self.source)
        self.assertIn("bridge_v3_github_auth.fresh_github_token(no_refresh=True)", self.source)
        self.assertNotIn("def load_token()", self.source)
        self.assertNotIn("TOKEN_RE", self.source)
        api = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "api"
        )
        api_source = ast.get_source_segment(self.source, api)
        self.assertIn("bridge_v3_github_auth.fresh_github_token(no_refresh=True)", api_source)
        self.assertNotIn("api(token,", self.source)
        self.assertNotIn("post_verified(token,", self.source)

    def test_reports_are_verified_and_credentials_are_not_printed(self):
        self.assertIn("def post_verified", self.source)
        self.assertIn("class _NoRedirect", self.source)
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
