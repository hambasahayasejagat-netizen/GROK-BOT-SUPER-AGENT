"""Bounded and fail-closed report lookup tests; no imports or network calls."""
import ast
import re
import unittest
from pathlib import Path
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"


def load_lookup(comments):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"), filename=str(SOURCE))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "find_existing_report"
    )
    namespace = {"get_comments": Mock(return_value=comments), "re": re}
    exec(
        compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"),
        namespace,
    )
    return namespace["find_existing_report"], namespace["get_comments"]


def report_comment(comment_id=501, author="hambasahayasejagat-netizen",
                   marker=None, source="100", task="task-100"):
    marker = marker or ("a" * 64)
    return {
        "id": comment_id,
        "user": {"login": author},
        "body": (
            "GROK-REPORT: BRIDGE-V3\n"
            f"GROK-DELIVERY-ID: {marker}\n"
            f"SOURCE_COMMENT_ID: {source}\n"
            f"TASK_ID: {task}\n"
        ),
    }


class BoundedReportLookupTests(unittest.TestCase):
    def test_exact_existing_report_is_returned(self):
        expected = report_comment()
        lookup, get_comments = load_lookup([expected])
        self.assertEqual(lookup("a" * 64, "100", "task-100"), expected)
        get_comments.assert_called_once_with(after_id=100)

    def test_integer_source_id_is_normalized_for_runtime_callers(self):
        expected = report_comment()
        lookup, get_comments = load_lookup([expected])
        self.assertEqual(lookup("a" * 64, 100, "task-100"), expected)
        get_comments.assert_called_once_with(after_id=100)

    def test_boolean_and_noncanonical_integer_source_ids_are_rejected(self):
        lookup, get_comments = load_lookup([])
        for source in (True, False, 0, -1, 1.5, "0", "0100", "١٠٠"):
            with self.subTest(source=source):
                with self.assertRaises(RuntimeError):
                    lookup("a" * 64, source, "task-100")
        get_comments.assert_not_called()

    def test_no_matching_report_returns_none(self):
        lookup, _ = load_lookup([{"id": 501, "body": "ordinary comment", "user": {"login": "other"}}])
        self.assertIsNone(lookup("a" * 64, "100", "task-100"))

    def test_more_than_1000_comments_fails_closed(self):
        lookup, _ = load_lookup([{"id": i + 101, "body": "", "user": {}} for i in range(1001)])
        with self.assertRaisesRegex(RuntimeError, "melewati batas"):
            lookup("a" * 64, "100", "task-100")

    def test_duplicate_comment_ids_fail_closed(self):
        comment = {"id": 501, "body": "ordinary", "user": {"login": "other"}}
        lookup, _ = load_lookup([comment, dict(comment)])
        with self.assertRaisesRegex(RuntimeError, "duplikat"):
            lookup("a" * 64, "100", "task-100")

    def test_duplicate_marker_lines_fail_closed(self):
        comment = report_comment()
        comment["body"] += "GROK-DELIVERY-ID: " + ("a" * 64) + "\n"
        lookup, _ = load_lookup([comment])
        with self.assertRaisesRegex(RuntimeError, "marker ganda"):
            lookup("a" * 64, "100", "task-100")

    def test_untrusted_marker_author_fails_closed(self):
        lookup, _ = load_lookup([report_comment(author="untrusted-user")])
        with self.assertRaisesRegex(RuntimeError, "tidak tepercaya"):
            lookup("a" * 64, "100", "task-100")

    def test_multiple_matching_reports_fail_closed(self):
        lookup, _ = load_lookup([report_comment(501), report_comment(502)])
        with self.assertRaisesRegex(RuntimeError, "lebih dari sekali"):
            lookup("a" * 64, "100", "task-100")

    def test_invalid_marker_and_source_id_rejected_before_lookup(self):
        lookup, get_comments = load_lookup([])
        for marker, source in [("not-a-hash", "100"), ("a" * 64, "0100"), ("a" * 64, "١٠٠")]:
            with self.subTest(marker=marker, source=source):
                with self.assertRaises(RuntimeError):
                    lookup(marker, source, "task-100")
        get_comments.assert_not_called()


if __name__ == "__main__":
    unittest.main()
