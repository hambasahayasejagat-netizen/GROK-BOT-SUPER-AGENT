"""Behavioral tests for the isolated Bridge V3 comment pagination function.

The functions are compiled from their AST so this suite does not import or start
the candidate monitor, read credentials, or perform network access.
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


class FakeRawResponse(FakeResponse):
    def __init__(self, payload, links=None):
        self.payload = payload
        self.links = links or {}


def source_function(name, namespace):
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    exec(compile(module, str(SOURCE), "exec"), namespace)
    return namespace[name]


def reject_duplicate_json_keys(pairs):
    parsed = {}
    for key, value in pairs:
        if key in parsed:
            raise ValueError("duplicate JSON key")
        parsed[key] = value
    return parsed


def load_get_comments():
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
        "_reject_duplicate_json_keys": reject_duplicate_json_keys,
        "_reject_json_constant": lambda value: (_ for _ in ()).throw(ValueError(value)),
    }
    function = source_function("get_comments", namespace)
    return function, namespace["requests"].get


def comments(ids):
    return [{"id": value, "body": "comment"} for value in ids]


class BridgeV3PaginationTests(unittest.TestCase):
    def test_bootstrap_cursor_skips_all_existing_comments(self):
        bootstrap = source_function("bootstrap_cursor", {})
        # GitHub normally returns the newest comments first; startup must skip
        # every existing command rather than replaying the oldest page.
        self.assertEqual(
            bootstrap([{"id": 900, "body": "new"}, {"id": 850, "body": "old"}]),
            900,
        )

    def test_bootstrap_cursor_accepts_empty_history(self):
        bootstrap = source_function("bootstrap_cursor", {})
        self.assertEqual(bootstrap([]), 0)

    def test_bootstrap_cursor_rejects_invalid_comment_ids(self):
        bootstrap = source_function("bootstrap_cursor", {})
        with self.assertRaisesRegex(ValueError, "ID komentar bootstrap"):
            bootstrap([{"id": True, "body": "invalid"}])

    def test_bootstrap_ascending_pagination_without_last_link_fails_closed(self):
        get_comments, request = load_get_comments()
        next_url = "https://api.github.com/repos/owner/repo/issues/112/comments?page=2"
        request.return_value = FakeResponse(
            comments(range(1, 101)),
            {"next": {"url": next_url}},
        )

        with self.assertRaisesRegex(
            RuntimeError, "bootstrap GitHub tidak menyediakan halaman terbaru"
        ):
            get_comments()

        self.assertEqual(request.call_count, 1)

    def test_bootstrap_single_comment_with_next_link_fails_closed_without_last(self):
        get_comments, request = load_get_comments()
        next_url = "https://api.github.com/repos/owner/repo/issues/112/comments?page=2"
        request.return_value = FakeResponse(
            [{"id": 7, "body": "possibly not newest"}],
            {"next": {"url": next_url}},
        )

        with self.assertRaisesRegex(
            RuntimeError, "bootstrap GitHub tidak menyediakan halaman terbaru"
        ):
            get_comments()

        self.assertEqual(request.call_count, 1)

    def test_bootstrap_ascending_pagination_last_link_must_advance(self):
        get_comments, request = load_get_comments()
        # The initial request uses the collection URL plus default params;
        # rel=last pointing to that same URL cannot advance the bootstrap.
        current_url = "https://api.github.com/repos/owner/repo/issues/112/comments"
        request.return_value = FakeResponse(
            comments(range(1, 101)),
            {
                "last": {"url": current_url},
                "next": {"url": "https://api.github.com/repos/owner/repo/issues/112/comments?page=2"},
            },
        )

        with self.assertRaisesRegex(
            RuntimeError, "bootstrap GitHub tidak menyediakan halaman terbaru"
        ):
            get_comments()

        self.assertEqual(request.call_count, 1)

    def test_bootstrap_ascending_single_page_needs_no_last_link(self):
        get_comments, request = load_get_comments()
        request.return_value = FakeResponse(comments(range(1, 51)))

        result = get_comments()

        self.assertEqual([item["id"] for item in result], list(range(1, 51)))
        self.assertEqual(request.call_count, 1)

    def test_bootstrap_descending_pages_keep_the_newest_first_page(self):
        get_comments, request = load_get_comments()
        older_url = "https://api.github.com/repos/owner/repo/issues/112/comments?page=2"
        oldest_url = "https://api.github.com/repos/owner/repo/issues/112/comments?page=3"
        request.return_value = FakeResponse(
            comments(range(200, 100, -1)),
            {
                "next": {"url": older_url},
                "last": {"url": oldest_url},
            },
        )

        result = get_comments()

        self.assertEqual([item["id"] for item in result], list(range(101, 201)))
        self.assertEqual(request.call_count, 1)

    def test_bootstrap_ascending_api_pages_selects_newest_page(self):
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
        ]

        result = get_comments()

        self.assertEqual([item["id"] for item in result], list(range(101, 201)))
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[1].kwargs["params"], None)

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

    def test_duplicate_json_object_keys_are_rejected(self):
        get_comments, request = load_get_comments()
        request.return_value = FakeRawResponse(
            b'[{"id":101,"id":102,"body":"ambiguous"}]'
        )
        with self.assertRaisesRegex(RuntimeError, "JSON respons komentar"):
            get_comments(after_id=100)

    def test_nonfinite_json_constants_are_rejected(self):
        get_comments, request = load_get_comments()
        request.return_value = FakeRawResponse(
            b'[{"id":101,"body":"comment","extra":NaN}]'
        )
        with self.assertRaisesRegex(RuntimeError, "JSON respons komentar"):
            get_comments(after_id=100)

    def test_untrusted_pagination_url_is_rejected_before_following_it(self):
        get_comments, request = load_get_comments()
        request.return_value = FakeResponse(
            comments(range(1, 101)),
            {"next": {"url": "https://evil.example/steal"}},
        )

        with self.assertRaisesRegex(RuntimeError, "tidak tepercaya"):
            get_comments(after_id=150)

        self.assertEqual(request.call_count, 1)

    def test_real_pagination_url_validator_rejects_unsafe_authorities(self):
        validator = source_function(
            "_is_trusted_pagination_url",
            {"urlsplit": urlsplit, "REPO": "owner/repo", "ISSUE": 112},
        )
        trusted = [
            "https://api.github.com/repos/owner/repo/issues/112/comments?page=2",
            "https://api.github.com:443/repos/owner/repo/issues/112/comments?page=2",
        ]
        rejected = [
            "http://api.github.com/repos/owner/repo",
            "https://api.github.com/users/octocat",
            "https://api.github.com/repos/owner/repo/issues/113/comments?page=2",
            "https://api.github.com.evil.example/repos/owner/repo",
            "https://evil.example@api.github.com.evil.example/",
            "https://user:password@api.github.com/repos/owner/repo",
            "https://api.github.com:444/repos/owner/repo",
            "https://api.github.com/repos/owner/repo#fragment",
            "https://api.github.com/" + "a" * 2049,
            "not-a-url",
        ]
        for value in trusted:
            with self.subTest(value=value):
                self.assertTrue(validator(value))
        for value in rejected:
            with self.subTest(value=value):
                self.assertFalse(validator(value))

    def test_validator_rejects_non_string_and_malformed_port(self):
        validator = source_function(
            "_is_trusted_pagination_url",
            {"urlsplit": urlsplit, "REPO": "owner/repo", "ISSUE": 112},
        )
        self.assertFalse(validator(None))
        self.assertFalse(validator(123))
        self.assertFalse(validator("https://api.github.com:invalid/path"))


if __name__ == "__main__":
    unittest.main()
