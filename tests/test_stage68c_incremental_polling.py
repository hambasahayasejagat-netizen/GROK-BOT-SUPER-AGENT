"""Regression tests for bounded, cursor-based GitHub Issue polling."""
import ast
import json
import unittest
from urllib.parse import urlsplit


SOURCE_PATH = "bridge_agent_v2_stage68C_candidate.py"
BASE = "https://api.github.com"
REPO = "owner/repo"
ISSUE = 1


class FakeResponse:
    def __init__(self, body, next_url=None, links=None):
        self.status_code = 200
        self.links = links if links is not None else (
            {"next": {"url": next_url}} if next_url else {}
        )
        self.raw = json.dumps(body).encode("utf-8")

    def raise_for_status(self):
        return None

    def iter_content(self, chunk_size=65536):
        for offset in range(0, len(self.raw), chunk_size):
            yield self.raw[offset:offset + chunk_size]

    def close(self):
        return None


class FakeRequests:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if not self.responses:
            raise AssertionError("Unexpected additional GitHub request")
        return self.responses.pop(0)


def load_get_comments(http):
    with open(SOURCE_PATH, encoding="utf-8") as stream:
        tree = ast.parse(stream.read(), filename=SOURCE_PATH)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "get_comments"
    )
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)

    def trusted_pagination_url(value):
        try:
            parsed = urlsplit(value)
            return (
                parsed.scheme == "https"
                and parsed.hostname == "api.github.com"
                and parsed.port in (None, 443)
                and parsed.username is None
                and parsed.password is None
                and not parsed.fragment
            )
        except ValueError:
            return False

    namespace = {
        "BASE": BASE,
        "REPO": REPO,
        "ISSUE": ISSUE,
        "HEADERS": {},
        "requests": http,
        "json": json,
        "RuntimeError": RuntimeError,
        "ValueError": ValueError,
        "_is_trusted_pagination_url": trusted_pagination_url,
    }
    exec(compile(module, SOURCE_PATH, "exec"), namespace)
    return namespace["get_comments"]


def comments_descending(first_id, count):
    return [{"id": value, "body": f"comment-{value}"} for value in range(first_id, first_id - count, -1)]


class IncrementalCommentPollingTests(unittest.TestCase):
    def test_bootstrap_reads_only_latest_page_on_large_issue_history(self):
        next_url = BASE + "/repos/owner/repo/issues/1/comments?page=2"
        http = FakeRequests([FakeResponse(comments_descending(1001, 100), next_url)])
        get_comments = load_get_comments(http)

        comments = get_comments()

        self.assertEqual(len(comments), 100)
        self.assertEqual(comments[0]["id"], 902)
        self.assertEqual(comments[-1]["id"], 1001)
        self.assertEqual(len(http.calls), 1)
        self.assertEqual(http.calls[0][1]["params"]["direction"], "desc")
        self.assertEqual(http.calls[0][1]["params"]["sort"], "created")

    def test_bootstrap_cursor_keeps_latest_page_commands_pending(self):
        with open(SOURCE_PATH, encoding="utf-8") as stream:
            tree = ast.parse(stream.read(), filename=SOURCE_PATH)
        node = next(
            item for item in tree.body
            if isinstance(item, ast.FunctionDef) and item.name == "bootstrap_cursor"
        )
        module = ast.Module(body=[node], type_ignores=[])
        ast.fix_missing_locations(module)
        namespace = {}
        exec(compile(module, SOURCE_PATH, "exec"), namespace)
        bootstrap_cursor = namespace["bootstrap_cursor"]

        page = comments_descending(1001, 100)
        self.assertEqual(bootstrap_cursor(page), 901)
        self.assertGreater(page[0]["id"], bootstrap_cursor(page))
        self.assertEqual(bootstrap_cursor([]), 0)
        with self.assertRaisesRegex(ValueError, "ID komentar bootstrap"):
            bootstrap_cursor([{"id": True}])

    def test_incremental_poll_stops_at_cursor_and_returns_ascending_ids(self):
        page_two = BASE + "/repos/owner/repo/issues/1/comments?page=2"
        page_three = BASE + "/repos/owner/repo/issues/1/comments?page=3"
        page_four = BASE + "/repos/owner/repo/issues/1/comments?page=4"
        http = FakeRequests([
            FakeResponse(comments_descending(1200, 100), page_two),
            FakeResponse(comments_descending(1100, 100), page_three),
            FakeResponse(comments_descending(1000, 100), page_four),
        ])
        get_comments = load_get_comments(http)

        comments = get_comments(after_id=1000)

        self.assertEqual(len(comments), 200)
        self.assertEqual(comments[0]["id"], 1001)
        self.assertEqual(comments[-1]["id"], 1200)
        self.assertEqual(len(http.calls), 3)
        self.assertIsNone(http.calls[1][1]["params"])
        self.assertIsNone(http.calls[2][1]["params"])


    def test_incremental_poll_accepts_ascending_pages_and_reads_all_newer_pages(self):
        page_two = BASE + "/repos/owner/repo/issues/1/comments?page=2"
        http = FakeRequests([
            FakeResponse(
                [{"id": value, "body": f"comment-{value}"} for value in (1, 2, 3)],
                page_two,
            ),
            FakeResponse(
                [{"id": value, "body": f"comment-{value}"} for value in (4, 5, 6)]
            ),
        ])
        get_comments = load_get_comments(http)

        comments = get_comments(after_id=2)

        self.assertEqual([item["id"] for item in comments], [3, 4, 5, 6])
        self.assertEqual(len(http.calls), 2)
        self.assertIsNone(http.calls[1][1]["params"])


    def test_ascending_api_pages_jump_to_last_and_walk_back_to_cursor(self):
        page_last = BASE + "/repos/owner/repo/issues/1/comments?page=11"
        page_ten = BASE + "/repos/owner/repo/issues/1/comments?page=10"
        page_nine = BASE + "/repos/owner/repo/issues/1/comments?page=9"
        http = FakeRequests([
            FakeResponse(
                [{"id": value, "body": f"comment-{value}"} for value in range(1, 101)],
                links={"last": {"url": page_last}},
            ),
            FakeResponse(
                [{"id": value, "body": f"comment-{value}"} for value in range(1001, 1027)],
                links={"prev": {"url": page_ten}},
            ),
            FakeResponse(
                [{"id": value, "body": f"comment-{value}"} for value in range(901, 1001)],
                links={"prev": {"url": page_nine}},
            ),
        ])
        get_comments = load_get_comments(http)

        comments = get_comments(after_id=950)

        self.assertEqual([item["id"] for item in comments], list(range(951, 1027)))
        self.assertEqual(len(http.calls), 3)
        self.assertEqual(http.calls[1][0], page_last)
        self.assertEqual(http.calls[2][0], page_ten)
        self.assertIsNone(http.calls[1][1]["params"])
        self.assertIsNone(http.calls[2][1]["params"])

    def test_mixed_order_within_page_is_rejected(self):
        http = FakeRequests([
            FakeResponse([
                {"id": 3, "body": "comment-3"},
                {"id": 1, "body": "comment-1"},
                {"id": 2, "body": "comment-2"},
            ])
        ])
        get_comments = load_get_comments(http)

        with self.assertRaisesRegex(RuntimeError, "Urutan komentar GitHub"):
            get_comments(after_id=0)

    def test_invalid_cursor_is_rejected_before_network_access(self):
        http = FakeRequests([])
        get_comments = load_get_comments(http)

        with self.assertRaisesRegex(ValueError, "Cursor komentar"):
            get_comments(after_id=True)

        self.assertEqual(http.calls, [])

    def test_backlog_over_one_thousand_new_comments_fails_closed(self):
        responses = []
        for page in range(10):
            first_id = 2000 - page * 100
            next_url = BASE + f"/repos/owner/repo/issues/1/comments?page={page + 2}"
            responses.append(FakeResponse(comments_descending(first_id, 100), next_url))
        http = FakeRequests(responses)
        get_comments = load_get_comments(http)

        with self.assertRaisesRegex(RuntimeError, "Jumlah halaman komentar baru"):
            get_comments(after_id=0)

        self.assertEqual(len(http.calls), 10)


if __name__ == "__main__":
    unittest.main()
