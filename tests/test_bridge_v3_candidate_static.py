import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "bridge_agent_v3_candidate.py"


class BridgeV3CandidateStaticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source, filename=str(SOURCE))

    def test_report_uses_lazy_github_headers(self):
        report = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "report"
        )
        calls = [
            node for node in ast.walk(report)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "post"
        ]
        self.assertEqual(len(calls), 1)
        headers = next(
            keyword.value for keyword in calls[0].keywords
            if keyword.arg == "headers"
        )
        self.assertIsInstance(headers, ast.Call)
        self.assertIsInstance(headers.func, ast.Name)
        self.assertEqual(headers.func.id, "_github_headers")
        self.assertFalse(any(
            isinstance(node, ast.Name) and node.id == "HEADERS"
            for node in ast.walk(self.tree)
        ))

    def test_api_headers_use_fresh_cli_token_and_never_static_environment_token(self):
        helper = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_github_headers"
        )
        source = ast.get_source_segment(self.source, helper)
        self.assertIn("BRIDGE_GITHUB_AUTH_MODE", source)
        self.assertIn("bridge_v3_github_auth.fresh_github_token()", source)
        self.assertNotIn('os.getenv("GITHUB_TOKEN")', source)
        self.assertNotIn('dotenv_values(ROOT / ".env")', source)

    def test_report_body_preserves_markers_and_explicitly_bounds_utf8(self):
        helper = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_bounded_report_body"
        )
        source = ast.get_source_segment(self.source, helper)
        self.assertIn("len(body.encode(\"utf-8\")) <= 60000", source)
        self.assertIn("REPORT TRUNCATED", source)
        self.assertIn("errors=\"ignore\"", source)
        self.assertIn("GROK-DELIVERY-ID:", source)
        self.assertIn("SOURCE_COMMENT_ID:", source)
        self.assertIn("TASK_ID:", source)

    def test_report_posts_exact_bounded_body_without_silent_slice(self):
        report = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "report"
        )
        source = ast.get_source_segment(self.source, report)
        self.assertIn("_bounded_report_body(message", source)
        self.assertIn('json={"body": body}', source)
        self.assertIn("expected_body = body", source)
        self.assertNotIn("body[:60000]", source)

    def test_report_validates_created_comment_before_returning(self):
        report = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "report"
        )
        source = ast.get_source_segment(self.source, report)
        self.assertIn("created = r.json()", source)
        self.assertIn('created.get("id")', source)
        self.assertIn('created.get("body") != expected_body', source)
        self.assertIn('created["user"].get("login")', source)
        self.assertIn("GROK-DELIVERY-ID:", source)
        self.assertIn("SOURCE_COMMENT_ID:", source)
        self.assertIn("TASK_ID:", source)
        self.assertIn("Laporan terverifikasi di GitHub", source)

    def test_apply_update_is_explicitly_rejected_without_write_call(self):
        handler = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "handle"
        )
        apply_checks = [
            node for node in ast.walk(handler)
            if isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Name)
            and node.left.id == "action"
            and any(
                isinstance(value, ast.Constant) and value.value == "apply_update"
                for value in node.comparators
            )
        ]
        self.assertEqual(len(apply_checks), 1)
        self.assertFalse(any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "apply_update"
            for node in ast.walk(handler)
        ))

    def test_initial_protocol_allows_health_workspace_and_controlled_isolated_runner(self):
        self.assertIn('INITIAL_ALLOWED_ACTIONS = frozenset({"health_check", "workspace", "isolated_task"})', self.source)
        self.assertIn('INITIAL_ALLOWED_WORKSPACE_OPERATIONS = frozenset({"list", "read", "hash", "search"})', self.source)
        handler = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "handle"
        )
        source = ast.get_source_segment(self.source, handler)
        self.assertLess(source.index("INITIAL_ALLOWED_ACTIONS"), source.index('action == "isolated_task"'))
        self.assertLess(source.index("INITIAL_ALLOWED_WORKSPACE_OPERATIONS"), source.index('action == "isolated_task"'))

    def test_v3_uses_dedicated_issue_and_state_names(self):
        self.assertIn("ISSUE = 112", self.source)
        self.assertIn('bridge_v3_last_comment.txt', self.source)
        self.assertIn('bridge_v3_task_ledger.json', self.source)
        self.assertIn('.bridge-v3-monitor.lock', self.source)
        self.assertIn('GROK-REPORT: BRIDGE-V3', self.source)
        self.assertNotIn('ISSUE = 1\\n', self.source)

    def test_candidate_has_no_legacy_runtime_preflight_dependency(self):
        self.assertNotIn("bridge_runtime_diagnostic", self.source)
        self.assertNotIn("runtime_preflight", self.source)

    def test_v2_report_markers_are_not_used(self):
        self.assertNotIn("GROK-REPORT: BRIDGE-V2", self.source)
        self.assertNotIn("bridge-v2:", self.source)


    def test_main_poll_report_ids_are_normalized_to_strings(self):
        monitor = next(
            node for node in self.tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_monitor_loop"
        )
        calls = [
            node for node in ast.walk(monitor)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        ]
        lookup_calls = [
            node for node in calls if node.func.id == "find_existing_report"
        ]
        self.assertEqual(len(lookup_calls), 1)
        self.assertEqual(
            ast.dump(lookup_calls[0].args[1]),
            ast.dump(ast.Call(
                func=ast.Name(id="str", ctx=ast.Load()),
                args=[ast.Name(id="cid", ctx=ast.Load())],
                keywords=[],
            )),
        )

        report_calls = [
            node for node in calls
            if node.func.id == "report"
            and len(node.args) >= 3
            and isinstance(node.args[1], ast.Name)
            and node.args[1].id == "delivery_marker"
        ]
        self.assertEqual(len(report_calls), 1)
        self.assertEqual(
            ast.dump(report_calls[0].args[2]),
            ast.dump(ast.Call(
                func=ast.Name(id="str", ctx=ast.Load()),
                args=[ast.Name(id="cid", ctx=ast.Load())],
                keywords=[],
            )),
        )


if __name__ == "__main__":
    unittest.main()
