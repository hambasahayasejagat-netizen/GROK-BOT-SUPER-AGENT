import ast
import hashlib
import unittest
from pathlib import Path
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "bridge_agent_v3_candidate.py"


class BridgeV3PoisonCommentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
        wanted = {
            "_is_quarantinable_ledger_admission_error",
            "_report_unledgered_needs_review",
            "_is_owner_command",
        }
        functions = [
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name in wanted
        ]
        if {node.name for node in functions} != wanted:
            raise AssertionError("Poison-comment helpers are missing")
        cls.namespace = {
            "hashlib": hashlib,
            "find_existing_report": Mock(return_value=None),
            "report": Mock(),
            "log": Mock(),
        }
        exec(
            compile(ast.Module(body=functions, type_ignores=[]), str(SOURCE), "exec"),
            cls.namespace,
        )

    def setUp(self):
        self.namespace = type(self).namespace
        self.namespace["find_existing_report"] = Mock(return_value=None)
        self.namespace["report"] = Mock()
        self.namespace["log"] = Mock()


    def test_missing_or_malformed_author_is_never_a_command(self):
        is_command = self.namespace["_is_owner_command"]
        self.assertFalse(is_command({"body": "GROK-CMD:{}", "user": None}))
        self.assertFalse(is_command({"body": "GROK-CMD:{}", "user": "deleted"}))
        self.assertFalse(is_command({"body": "GROK-CMD:{}", "user": {}}))
        self.assertFalse(is_command({"body": "ordinary comment", "user": None}))
        self.assertFalse(is_command(None))

    def test_only_trusted_owner_comment_is_a_command(self):
        is_command = self.namespace["_is_owner_command"]
        self.assertTrue(is_command({
            "body": "GROK-CMD:{}",
            "user": {"login": "hambasahayasejagat-netizen"},
        }))
        self.assertFalse(is_command({
            "body": "GROK-CMD:{}",
            "user": {"login": "another-user"},
        }))

    def test_only_expected_admission_conflicts_are_quarantined(self):
        classify = self.namespace["_is_quarantinable_ledger_admission_error"]
        expected = (
            "ID tugas sudah terikat ke komentar GitHub lain",
            "ID komentar sudah terikat ke tugas lain",
            "Ledger penuh; perlu retensi terencana",
            "Ukuran ledger melewati batas",
        )
        for message in expected:
            with self.subTest(message=message):
                self.assertTrue(classify(ValueError(message)))
        self.assertFalse(classify(ValueError("JSON ledger rusak")))
        self.assertFalse(classify(OSError("disk unavailable")))

    def test_quarantine_posts_needs_review_with_stable_marker(self):
        quarantine = self.namespace["_report_unledgered_needs_review"]
        self.assertTrue(quarantine(123, "task-123", "workspace", ValueError("Ledger penuh; perlu retensi terencana")))
        args, kwargs = self.namespace["report"].call_args
        self.assertIn("STATUS: NEEDS_REVIEW", args[0])
        self.assertIn("perintah tidak dijalankan", args[0])
        self.assertEqual(args[2:], ("123", "task-123"))
        self.assertEqual(
            args[1],
            hashlib.sha256(b"bridge-v3-quarantine:123:task-123").hexdigest(),
        )

    def test_existing_quarantine_report_is_not_duplicated(self):
        self.namespace["find_existing_report"].return_value = {"id": 999}
        result = self.namespace["_report_unledgered_needs_review"](
            123, "task-123", "workspace", ValueError("Ledger penuh; perlu retensi terencana")
        )
        self.assertTrue(result)
        self.namespace["report"].assert_not_called()

    def test_report_failure_is_not_treated_as_completed_quarantine(self):
        self.namespace["report"].side_effect = RuntimeError("network failure")
        result = self.namespace["_report_unledgered_needs_review"](
            123, "task-123", "workspace", ValueError("Ledger penuh; perlu retensi terencana")
        )
        self.assertFalse(result)
        self.namespace["log"].assert_called_once()

    def test_monitor_advances_cursor_after_expected_admission_failure(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
        monitor = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_monitor_loop"
        )
        handlers = [
            handler
            for node in ast.walk(monitor)
            if isinstance(node, ast.Try)
            for handler in node.handlers
            if isinstance(handler.type, ast.Name) and handler.type.id == "ValueError"
        ]
        self.assertTrue(handlers, "Expected per-comment ValueError handler")
        handler = next(
            (
                candidate for candidate in handlers
                if any(
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "_is_quarantinable_ledger_admission_error"
                    for node in ast.walk(candidate)
                )
            ),
            None,
        )
        self.assertIsNotNone(handler, "Ledger admission handler was not found")
        calls = [
            node.func.id for node in ast.walk(handler)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        ]
        self.assertIn("_is_quarantinable_ledger_admission_error", calls)
        self.assertIn("_report_unledgered_needs_review", calls)
        self.assertIn("_save_cursor", calls)
        self.assertTrue(any(isinstance(node, ast.Continue) for node in ast.walk(handler)))

        # A failed best-effort report must raise before the cursor write.
        guarded = [
            node for node in ast.walk(handler)
            if isinstance(node, ast.If)
            and isinstance(node.test, ast.UnaryOp)
            and isinstance(node.test.op, ast.Not)
            and isinstance(node.test.operand, ast.Call)
            and isinstance(node.test.operand.func, ast.Name)
            and node.test.operand.func.id == "_report_unledgered_needs_review"
        ]
        self.assertEqual(len(guarded), 1)
        self.assertTrue(any(isinstance(node, ast.Raise) for node in ast.walk(guarded[0])))
        handler_body = handler.body
        guard_index = handler_body.index(guarded[0])
        cursor_indices = [
            index for index, node in enumerate(handler_body)
            if isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == "last_id"
                for target in node.targets
            )
        ]
        self.assertTrue(cursor_indices)
        self.assertGreater(cursor_indices[0], guard_index)



if __name__ == "__main__":
    unittest.main()
