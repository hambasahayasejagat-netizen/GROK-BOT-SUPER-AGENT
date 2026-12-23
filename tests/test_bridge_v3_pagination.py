"""Behavioral tests for the isolated Bridge V3 comment pagination function.

The function is compiled from its AST so this suite does not import or start the
candidate monitor, read credentials, or perform network access.
"""
import ast
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from unittest.mock import Mock

SOURCE = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"


class FakeResponse:
    status_code = 200

    def __init__(self, comments, links=None):
        self.payload = json.dumps(comments).encode("utf-8")
        self.links = links or {}

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size):
        yield self.payload

    def close(self):
        return None


def load_get_comments():
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "get_comments"
    )
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {
        "BASE": "https://api.github.com",
        "REPO": "owner/repo",
        "ISSUE": 112,
        "requests": SimpleNamespace(get=Mock()),
        "_github_headers": lambda: {"Accept": "application/vnd.github+json"},
        "_is_trusted_pagination_url": lambda value: (
            isinstance(value, str)
            and urlsplit(value).scheme == "https"
            and urlsplit(value).hostname == "api.github.com"
            and urlsplit(value).port in (None, 443)
            and urlsplit(value).username is None
            and urlsplit(value).password is None
            and not urlsplit(value).fragment
        ),
        "urlsplit": urlsplit,
        "json": json,
    }
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace["get_comments"], namespace["requests"].get


def comments(ids):
    return [{"id": value, "body": "comment"} for value in ids]


class BridgeV3PaginationTests(unittest.TestCase):
    def test_ascending_api_pages_walk_back_from_last_page_to_cursor(self):
        get_comments, request = load_get_comments()
        first_url = "https://api.github.com/repos/owner/repo/issues/112/comments?page=1"
        last_url = "https://api.github.com/repos/owner/repo/issues/112/comments?page=2"
        request.side_effect = [
            FakeResponse(comments(range(1, 101)), {
                "last": {"url": last_url},
                "next": {"url": last_url},
            }),
            FakeResponse(comments(range(101, 201)), {
                "prev": {"url": first_url},
            }),
            FakeResponse(comments(range(1, 101))),
        ]

        result = get_comments(after_id=50)

        self.assertEqual([item["id"] for item in result], list(range(51, 201)))
        self.assertEqual(request.call_count, 3)
        self.assertEqual(request.call_args_list[1].kwargs["params"], None)
        self.assertEqual(request.call_args_list[2].args[0], first_url)

    def test_descending_page_stops_at_cursor_and_returns_only_newer_ids(self):
        get_comments, request = load_get_comments()
        request.return_value = FakeResponse(
            comments(range(200, 100, -1)),
            {"next": {"url": "https://api.github.com/repos/owner/repo/issues/112/comments?page=2"}},
        )

        result = get_comments(after_id=150)

        self.assertEqual([item["id"] for item in result], list(range(151, 201)))
        self.assertEqual(request.call_count, 1)

    def test_untrusted_pagination_url_is_rejected_before_following_it(self):
        get_comments, request = load_get_comments()
        request.return_value = FakeResponse(
            comments(range(1, 101)),
            {"next": {"url": "https://evil.example/steal"}},
        )

        with self.assertRaisesRegex(RuntimeError, "tidak tepercaya"):
            get_comments(after_id=150)

        self.assertEqual(request.call_count, 1)


if __name__ == "__main__":
    unittest.main()
