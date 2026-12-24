"""Focused static-AST tests for per-record pending-report recovery."""
import ast
import hashlib
import unittest
from pathlib import Path
from unittest.mock import Mock


SOURCE = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"


class PendingReportReconciliationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "reconcile_pending_reports"
        )
        namespace = {}
        exec(
            compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"),
            namespace,
        )
        cls.reconcile = staticmethod(namespace["reconcile_pending_reports"])

    def make_namespace(self, pending, find_side_effect=None):
        namespace = {
            "bridge_task_ledger": Mock(),
            "hashlib": hashlib,
            "find_existing_report": Mock(return_value=None),
            "report": Mock(),
            "log": Mock(),
        }
        namespace["bridge_task_ledger"].LockTimeoutError = type(
            "LockTimeoutError", (TimeoutError,), {}
        )
        namespace["bridge_task_ledger"].list_pending.return_value = pending
        namespace["bridge_task_ledger"].get.return_value = {
            "report_status": "SENT"
        }
        if find_side_effect is not None:
            namespace["find_existing_report"].side_effect = find_side_effect
        return namespace

    def run_with_namespace(self, namespace):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "reconcile_pending_reports"
        )
        exec(
            compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"),
            namespace,
        )
        namespace["reconcile_pending_reports"]("ledger.json")

    def test_bad_or_temporarily_failing_record_does_not_block_later_reports(self):
        pending = [
            {
                "comment_id": "101", "task_id": "task-101",
                "result": "first", "status": "SUCCEEDED",
                "report_status": "PENDING",
            },
            {
                "comment_id": "102", "task_id": "task-102",
                "result": "second", "status": "FAILED",
                "report_status": "PENDING",
            },
            {
                "comment_id": "103", "task_id": "task-103",
                "result": None, "status": "FAILED",
                "report_status": "PENDING",
            },
            {
                "comment_id": "104", "task_id": "task-104",
                "result": "fourth", "status": "NEEDS_REVIEW",
                "report_status": "PENDING",
            },
        ]
        namespace = self.make_namespace(
            pending,
            [None, RuntimeError("temporary lookup failure"), None],
        )

        self.run_with_namespace(namespace)

        self.assertEqual(
            [call.args[1] for call in namespace["bridge_task_ledger"].mark_reported.call_args_list],
            [101, 104],
        )
        self.assertEqual(namespace["report"].call_count, 2)
        self.assertEqual(namespace["log"].call_count, 2)

    def test_unavailable_pending_list_still_fails_closed(self):
        namespace = self.make_namespace([])
        namespace["bridge_task_ledger"].list_pending.side_effect = OSError("ledger unavailable")
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
        function = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "reconcile_pending_reports"
        )
        exec(
            compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"),
            namespace,
        )
        with self.assertRaises(OSError):
            namespace["reconcile_pending_reports"]("ledger.json")


if __name__ == "__main__":
    unittest.main()
