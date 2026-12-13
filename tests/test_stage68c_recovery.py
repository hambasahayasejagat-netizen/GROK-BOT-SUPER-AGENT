import ast
import hashlib
import json
import unittest
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1] / "bridge_agent_v2_stage68C_candidate.py"
TREE = ast.parse(AGENT.read_text(encoding="utf-8"))
NL = chr(10)


def load_function(name, namespace):
    node = next(
        item for item in TREE.body
        if isinstance(item, ast.FunctionDef) and item.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, str(AGENT), "exec"), namespace)
    return namespace[name]


class FakeLedger:
    def __init__(self, records):
        self.records = [record.copy() for record in records]

    def list_pending(self, path):
        return [
            record.copy() for record in self.records
            if record.get("report_status") == "PENDING"
        ]

    def mark_reported(self, path, comment_id, task_id):
        for record in self.records:
            if record["comment_id"] == str(comment_id) and record["task_id"] == task_id:
                record["report_status"] = "SENT"
                return record.copy()
        raise RuntimeError("record missing")

    def get(self, path, comment_id):
        for record in self.records:
            if record["comment_id"] == str(comment_id):
                return record.copy()
        return None


def make_record():
    return {
        "comment_id": "12345",
        "task_id": "task-abc",
        "action": "health_check",
        "status": "SUCCEEDED",
        "result": "ID: task-abc" + NL + "STATUS: OK",
        "report_status": "PENDING",
    }


def harness(records, comments, report_impl=None):
    namespace = {
        "get_comments": lambda after_id=None: [item for item in comments if after_id is None or item.get("id", 0) > after_id],
        "hashlib": hashlib,
        "RuntimeError": RuntimeError, "json": json,
    }
    namespace["find_existing_report"] = load_function("find_existing_report", namespace)
    ledger = FakeLedger(records)
    namespace["bridge_task_ledger"] = ledger
    calls = []

    def fake_report(message, marker, source_id, task_id):
        calls.append((message, marker, source_id, task_id))
        if report_impl:
            report_impl(message, marker, source_id, task_id)

    namespace["report"] = fake_report
    reconcile = load_function("reconcile_pending_reports", namespace)
    return reconcile, ledger, calls


class FakeCommentResponse:
    def __init__(self, body, next_url=None, status_code=200, raw=None):
        self.body = body
        self.status_code = status_code
        self.links = {"next": {"url": next_url}} if next_url else {}
        self.raw = raw if raw is not None else json.dumps(body).encode("utf-8")
        self.closed = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("HTTP failure")

    def iter_content(self, chunk_size=65536):
        for start in range(0, len(self.raw), chunk_size):
            yield self.raw[start:start + chunk_size]

    def close(self):
        self.closed = True


class FakeCommentRequests:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        if not self.responses:
            raise AssertionError("Unexpected extra page request")
        return self.responses.pop(0)


class Stage68CRecoveryTests(unittest.TestCase):
    def test_comment_fetch_does_not_follow_http_redirects(self):
        response = FakeCommentResponse([], status_code=302)
        http = FakeCommentRequests([response])
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json,
        })
        with self.assertRaisesRegex(RuntimeError, "Pengalihan HTTP"):
            get_comments()
        self.assertEqual(http.calls, 1)
        self.assertTrue(response.closed)

    def test_comment_fetch_closes_response_on_http_error(self):
        response = FakeCommentResponse([], status_code=503)
        http = FakeCommentRequests([response])
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json,
        })
        with self.assertRaisesRegex(RuntimeError, "HTTP failure"):
            get_comments()
        self.assertTrue(response.closed)

    def test_comment_fetch_rejects_oversized_http_page_before_json_parse(self):
        response = FakeCommentResponse(
            [], raw=b"x" * 8_000_001,
        )
        http = FakeCommentRequests([response])
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json, "json": json,
        })
        with self.assertRaisesRegex(RuntimeError, "(?i)respons halaman"):
            get_comments()
        self.assertTrue(response.closed)

    def test_comment_fetch_caps_aggregate_raw_page_bytes(self):
        padding = b" " * 5_500_000
        http = FakeCommentRequests([
            FakeCommentResponse([], "https://api.github.com/repos/owner/repo/issues/1/comments?page=2",
                                raw=b"[]" + padding),
            FakeCommentResponse([], raw=b"[]" + padding),
        ])
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json,
            "_is_trusted_pagination_url": load_function(
                "_is_trusted_pagination_url", {"urlsplit": __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit}
            ),
        })
        with self.assertRaisesRegex(RuntimeError, "Total data komentar"):
            get_comments(after_id=0)
        self.assertEqual(http.calls, 2)

    def test_comment_fetch_rejects_non_list_api_response(self):
        import requests
        http = FakeCommentRequests([FakeCommentResponse({"unexpected": "object"})])
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json,
        })
        with self.assertRaisesRegex(RuntimeError, "bukan daftar"):
            get_comments()

    def test_comment_fetch_rejects_oversized_comment_body(self):
        http = FakeCommentRequests([FakeCommentResponse([{
            "id": 1, "body": "x" * 65_537,
        }])])
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json,
        })
        with self.assertRaisesRegex(RuntimeError, "melebihi batas ukuran"):
            get_comments()

    def test_comment_fetch_rejects_untrusted_pagination_hosts(self):
        for next_url in (
            "https://attacker.example/steal",
            "http://api.github.com/repos/owner/repo/issues/1/comments?page=2",
            "https://user:pass@api.github.com/repos/owner/repo/issues/1/comments?page=2",
            "//attacker.example/steal",
            "https://api.github.com.evil.example/path",
        ):
            with self.subTest(next_url=next_url):
                http = FakeCommentRequests([
                    FakeCommentResponse([], next_url),
                ])
                get_comments = load_function("get_comments", {
                    "BASE": "https://api.github.com", "REPO": "owner/repo",
                    "ISSUE": 1, "HEADERS": {}, "requests": http,
                    "RuntimeError": RuntimeError, "json": json,
                    "_is_trusted_pagination_url": load_function(
                        "_is_trusted_pagination_url", {"urlsplit": __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit}
                    ),
                })
                with self.assertRaisesRegex(RuntimeError, "URL pagination"):
                    get_comments()
                self.assertEqual(http.calls, 1)

    def test_comment_fetch_accepts_trusted_github_pagination_url(self):
        http = FakeCommentRequests([
            FakeCommentResponse([], "https://api.github.com/repos/owner/repo/issues/1/comments?page=2"),
            FakeCommentResponse([{"id": 2, "body": "ok"}]),
        ])
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json,
            "_is_trusted_pagination_url": load_function(
                "_is_trusted_pagination_url", {"urlsplit": __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit}
            ),
        })
        self.assertEqual(get_comments(after_id=0), [{"id": 2, "body": "ok"}])
        self.assertEqual(http.calls, 2)

    def test_comment_fetch_caps_page_count(self):
        pages = [
            FakeCommentResponse([], f"https://api.github.com/page/{index + 1}")
            for index in range(10)
        ]
        http = FakeCommentRequests(pages)
        get_comments = load_function("get_comments", {
            "BASE": "https://api.github.com", "REPO": "owner/repo",
            "ISSUE": 1, "HEADERS": {}, "requests": http,
            "RuntimeError": RuntimeError, "json": json,
            "_is_trusted_pagination_url": load_function(
                "_is_trusted_pagination_url", {"urlsplit": __import__("urllib.parse", fromlist=["urlsplit"]).urlsplit}
            ),
        })
        with self.assertRaisesRegex(RuntimeError, "Jumlah halaman"):
            get_comments(after_id=0)
        self.assertEqual(http.calls, 10)

    def test_duplicate_json_properties_are_rejected(self):
        reject = load_function("_reject_duplicate_json_keys", {})
        with self.assertRaisesRegex(ValueError, "duplikat"):
            reject([("id", "first"), ("id", "second")])

    def test_nested_duplicate_json_properties_are_rejected(self):
        import json
        reject = load_function("_reject_duplicate_json_keys", {})
        with self.assertRaisesRegex(ValueError, "duplikat"):
            json.loads(
                '{"outer":{"action":"health_check","action":"read_file"}}',
                object_pairs_hook=reject,
            )

    def test_nonfinite_json_constants_are_rejected(self):
        import json
        reject = load_function("_reject_json_constant", {})
        for value in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "tidak valid"):
                    json.loads(value, parse_constant=reject)

    def test_unique_json_properties_are_preserved(self):
        reject = load_function("_reject_duplicate_json_keys", {})
        self.assertEqual(
            reject([("id", "task-1"), ("action", "health_check")]),
            {"id": "task-1", "action": "health_check"},
        )

    def test_result_classifier_ignores_control_markers_inside_file_content(self):
        classify = load_function("classify_result", {})
        result = (
            "ID: task-abc\nFILE: README.md\nTOTAL: 29\n"
            "BERIKUTNYA: 29\nISI:\nDITOLAK: not a command\nID: injected"
        )
        self.assertEqual(classify("read_file", result), "SUCCEEDED")

    def test_result_classifier_ignores_rejection_marker_inside_git_output(self):
        classify = load_function("classify_result", {})
        result = "ID: task-abc\nEXIT: 0\nDITOLAK: filename from git status"
        self.assertEqual(classify("project_status", result), "SUCCEEDED")

    def test_result_classifier_recognizes_protocol_rejection_header(self):
        classify = load_function("classify_result", {})
        self.assertEqual(
            classify("read_file", "ID: task-abc\nDITOLAK: file tidak diizinkan"),
            "REJECTED",
        )

    def test_pending_record_is_reported_and_marked_sent(self):
        record = make_record()
        reconcile, ledger, calls = harness([record], [])
        reconcile("ledger.json")
        expected_marker = hashlib.sha256(
            b"bridge-v2:12345:task-abc"
        ).hexdigest()
        self.assertEqual(len(calls), 1)
        self.assertEqual(
            calls[0][0],
            "GROK-REPORT: BRIDGE-V2" + NL + record["result"]
        )
        self.assertEqual(calls[0][1], expected_marker)
        self.assertEqual(ledger.records[0]["report_status"], "SENT")

    def test_existing_exact_marker_is_not_posted_again(self):
        record = make_record()
        marker = hashlib.sha256(b"bridge-v2:12345:task-abc").hexdigest()
        comments = [{
            "body": NL.join([
                f"GROK-DELIVERY-ID: {marker}",
                "SOURCE_COMMENT_ID: 12345",
                "TASK_ID: task-abc",
            ]),
            "user": {"login": "hambasahayasejagat-netizen"},
        }]
        reconcile, ledger, calls = harness([record], comments)
        reconcile("ledger.json")
        self.assertEqual(calls, [])
        self.assertEqual(ledger.records[0]["report_status"], "SENT")

    def test_marker_from_untrusted_author_fails_closed(self):
        record = make_record()
        marker = hashlib.sha256(b"bridge-v2:12345:task-abc").hexdigest()
        comments = [{
            "body": NL.join([
                f"GROK-DELIVERY-ID: {marker}",
                "SOURCE_COMMENT_ID: 12345",
                "TASK_ID: task-abc",
            ]),
            "user": {"login": "untrusted-commenter"},
        }]
        reconcile, ledger, calls = harness([record], comments)
        with self.assertRaisesRegex(RuntimeError, "akun yang tidak tepercaya"):
            reconcile("ledger.json")
        self.assertEqual(calls, [])
        self.assertEqual(ledger.records[0]["report_status"], "PENDING")

    def test_marker_collision_with_wrong_source_fails_closed(self):
        record = make_record()
        marker = hashlib.sha256(b"bridge-v2:12345:task-abc").hexdigest()
        comments = [{
            "body": NL.join([
                f"GROK-DELIVERY-ID: {marker}",
                "SOURCE_COMMENT_ID: 99999",
                "TASK_ID: task-abc",
            ])
        }]
        reconcile, ledger, calls = harness([record], comments)
        with self.assertRaises(RuntimeError):
            reconcile("ledger.json")
        self.assertEqual(calls, [])
        self.assertEqual(ledger.records[0]["report_status"], "PENDING")

    def test_duplicate_exact_markers_fail_closed(self):
        record = make_record()
        marker = hashlib.sha256(b"bridge-v2:12345:task-abc").hexdigest()
        item = {
            "body": NL.join([
                f"GROK-DELIVERY-ID: {marker}",
                "SOURCE_COMMENT_ID: 12345",
                "TASK_ID: task-abc",
            ])
        }
        reconcile, ledger, calls = harness([record], [item, item.copy()])
        with self.assertRaises(RuntimeError):
            reconcile("ledger.json")
        self.assertEqual(calls, [])
        self.assertEqual(ledger.records[0]["report_status"], "PENDING")

    def test_post_failure_does_not_mark_record_sent(self):
        record = make_record()

        def fail_post(*args):
            raise RuntimeError("simulated POST failure")

        reconcile, ledger, calls = harness([record], [], fail_post)
        with self.assertRaises(RuntimeError):
            reconcile("ledger.json")
        self.assertEqual(len(calls), 1)
        self.assertEqual(ledger.records[0]["report_status"], "PENDING")

    def test_malformed_comment_data_fails_closed(self):
        record = make_record()
        reconcile, ledger, calls = harness([record], [None])
        with self.assertRaises(RuntimeError):
            reconcile("ledger.json")
        self.assertEqual(calls, [])
        self.assertEqual(ledger.records[0]["report_status"], "PENDING")


if __name__ == "__main__":
    unittest.main()
