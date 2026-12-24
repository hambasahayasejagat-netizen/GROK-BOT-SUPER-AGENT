import ast
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import bridge_v3_quarantine_spool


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
            "bridge_v3_quarantine_spool": bridge_v3_quarantine_spool,
            "log": Mock(),
        }
        exec(
            compile(ast.Module(body=functions, type_ignores=[]), str(SOURCE), "exec"),
            cls.namespace,
        )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.namespace = type(self).namespace
        self.namespace["ROOT"] = Path(self.temp.name)
        self.namespace["log"] = Mock()

    def tearDown(self):
        self.temp.cleanup()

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

    def test_quarantine_is_persisted_locally_with_stable_marker(self):
        quarantine = self.namespace["_report_unledgered_needs_review"]
        self.assertTrue(quarantine(
            123, "task-123", "workspace",
            ValueError("Ledger penuh; perlu retensi terencana")
        ))
        path = Path(self.temp.name) / "bridge_v3_quarantine_spool.json"
        items = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item["comment_id"], "123")
        self.assertEqual(item["task_id"], "task-123")
        self.assertEqual(item["status"], "NEEDS_REVIEW")
        self.assertEqual(item["reason"], "Ledger penuh; perlu retensi terencana")
        self.assertFalse(item["report_delivered"])
        self.assertEqual(
            item["spool_id"],
            hashlib.sha256(b"bridge-v3-quarantine:123:task-123").hexdigest(),
        )

    def test_duplicate_quarantine_is_idempotent(self):
        quarantine = self.namespace["_report_unledgered_needs_review"]
        error = ValueError("Ledger penuh; perlu retensi terencana")
        self.assertTrue(quarantine(123, "task-123", "workspace", error))
        self.assertTrue(quarantine(123, "task-123", "workspace", error))
        path = Path(self.temp.name) / "bridge_v3_quarantine_spool.json"
        self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))), 1)

    def test_external_reporting_is_not_performed_during_quarantine_persistence(self):
        quarantine = self.namespace["_report_unledgered_needs_review"]
        self.assertTrue(quarantine(
            123, "task-123", "workspace",
            ValueError("Ledger penuh; perlu retensi terencana")
        ))
        # The helper performs only durable local persistence. Reporter retries
        # are handled by the monitor's independent reconciliation loop.
        self.namespace["log"].assert_called_once()

    def test_monitor_advances_cursor_after_local_quarantine_persistence(self):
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
        handler = next(
            (candidate for candidate in handlers if any(
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "_is_quarantinable_ledger_admission_error"
                for node in ast.walk(candidate)
            )),
            None,
        )
        self.assertIsNotNone(handler, "Ledger admission handler was not found")
        calls = [
            node.func.id for node in ast.walk(handler)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        ]
        self.assertIn("_report_unledgered_needs_review", calls)
        self.assertIn("_save_cursor", calls)
        self.assertTrue(any(isinstance(node, ast.Continue) for node in ast.walk(handler)))
        self.assertFalse(any(
            isinstance(node, ast.If)
            and isinstance(node.test, ast.UnaryOp)
            and isinstance(node.test.op, ast.Not)
            and isinstance(node.test.operand, ast.Call)
            and isinstance(node.test.operand.func, ast.Name)
            and node.test.operand.func.id == "_report_unledgered_needs_review"
            for node in ast.walk(handler)
        ))


    def test_untrusted_comments_advance_poll_cursor_without_touching_task_ledger(self):
        """Ignored comments move the polling cursor, not the task ledger."""
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
        monitor = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_monitor_loop"
        )
        ignored_branch = next(
            (
                node for node in ast.walk(monitor)
                if isinstance(node, ast.If)
                and isinstance(node.test, ast.UnaryOp)
                and isinstance(node.test.op, ast.Not)
                and isinstance(node.test.operand, ast.Name)
                and node.test.operand.id == "is_command"
            ),
            None,
        )
        self.assertIsNotNone(ignored_branch, "Untrusted-comment branch was not found")
        calls = [
            node for node in ast.walk(ignored_branch)
            if isinstance(node, ast.Call)
        ]
        saved_cursor = any(
            isinstance(node.func, ast.Name) and node.func.id == "_save_cursor"
            for node in calls
        )
        ledger_begin = any(
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "begin"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "bridge_task_ledger"
            for node in calls
        )
        self.assertTrue(saved_cursor, "Ignored comments must advance the polling cursor")
        self.assertFalse(ledger_begin, "Ignored comments must not create task-ledger records")


if __name__ == "__main__":
    unittest.main()
