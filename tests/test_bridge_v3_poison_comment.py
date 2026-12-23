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
        self.namespace = dict(type(self).namespace)
        self.namespace["find_existing_report"] = Mock(return_value=None)
        self.namespace["report"] = Mock()
        self.namespace["log"] = Mock()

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

    def test_report_failure_is_isolated_from_polling(self):
        self.namespace["report"].side_effect = RuntimeError("network failure")
        result = self.namespace["_report_unledgered_needs_review"](
            123, "task-123", "workspace", ValueError("Ledger penuh; perlu retensi terencana")
        )
        self.assertFalse(result)
        self.namespace["log"].assert_called_once()

    def test_monitor_advances_cursor_after_expected_admission_failure(self):
        source = SOURCE.read_text(encoding="utf-8")
        expected = (
            "except ValueError as exc:\\n"
            "                    if not _is_quarantinable_ledger_admission_error(exc):\\n"
            "                        raise\\n"
            "                    _report_unledgered_needs_review(cid, task_id, action, exc)\\n"
            "                    last_id = cid\\n"
            "                    _save_cursor(STATE, last_id)\\n"
            "                    continue"
        )
        self.assertIn(expected, source)


if __name__ == "__main__":
    unittest.main()
