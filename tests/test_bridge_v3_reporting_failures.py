"""Mock-only failure tests for Bridge V3 Issue #112 reporting scripts."""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOKEN = "ghp_" + ("a" * 30)
OWNER = "hambasahayasejagat-netizen"


def load_script(name):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"reporting_test_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, payload=None, status=201, raw=None):
        self.status = status
        self._payload = payload
        self._raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        if self._raw is not None:
            return self._raw
        return json.dumps(self._payload).encode("utf-8")


class FakeOpener:
    def __init__(self, outcome, seen):
        self.outcome = outcome
        self.seen = seen

    def open(self, request, timeout=None):
        self.seen.append(request)
        if callable(self.outcome):
            return self.outcome(request)
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


def http_error(code=500):
    return urllib.error.HTTPError(
        "https://api.github.com/repos/owner/repo/issues/112/comments",
        code, "error", {}, None,
    )


def url_error():
    return urllib.error.URLError("network unavailable")


class ReportingScriptStaticsMixin:
    def assert_no_token(self, text):
        self.assertNotIn(TOKEN, str(text))


class VerifyReporterFailureTests(ReportingScriptStaticsMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reporter = load_script("verify_bridge_v3_termux_and_report")
        cls.body = "TASK=reporter-verification\nRESULT=PASS"

    def valid_payload(self, status=201, **overrides):
        payload = {
            "id": 123456,
            "body": self.body,
            "user": {"login": OWNER},
        }
        payload.update(overrides)
        return FakeResponse(payload=payload, status=status)

    def test_network_http_redirect_and_invalid_response_fail_closed(self):
        cases = (
            ("network", patch.object(self.reporter, "_open", side_effect=url_error()), "GITHUB_CONNECTION_FAILED"),
            ("http500", patch.object(self.reporter, "_open", side_effect=http_error(500)), "GITHUB_HTTP_500"),
            ("redirect", patch.object(self.reporter, "_open", side_effect=http_error(302)), "GITHUB_HTTP_302"),
            ("invalid_json", patch.object(self.reporter, "_open", return_value=FakeResponse(raw=b"not-json")), "GITHUB_RESPONSE_INVALID"),
            ("status200", patch.object(self.reporter, "_open", return_value=self.valid_payload(status=200)), "GITHUB_RESPONSE_INVALID"),
            ("bad_body", patch.object(self.reporter, "_open", return_value=self.valid_payload(body=self.body + "\nALTERED")), "GITHUB_COMMENT_RESPONSE_NOT_VERIFIED"),
            ("bad_user", patch.object(self.reporter, "_open", return_value=self.valid_payload(user={"login": "untrusted"})), "GITHUB_COMMENT_RESPONSE_NOT_VERIFIED"),
            ("bool_id", patch.object(self.reporter, "_open", return_value=self.valid_payload(id=True)), "GITHUB_COMMENT_RESPONSE_NOT_VERIFIED"),
        )
        for name, patcher, expected in cases:
            with self.subTest(case=name):
                with patcher:
                    with self.assertRaisesRegex(RuntimeError, expected) as caught:
                        self.reporter.send_comment(TOKEN, self.body)
                self.assert_no_token(str(caught.exception))

    def test_main_keyring_unavailable_returns_3_without_pass_or_token(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), \
                patch.object(self.reporter, "getprop", return_value="device"), \
                patch.object(self.reporter, "git_value", return_value="abc123"), \
                patch.object(self.reporter, "run_tests", return_value=(0, 0.5, "Ran 1 test in 0.100s\n\nOK\n")), \
                patch.object(self.reporter, "get_token", side_effect=RuntimeError("GITHUB_CLI_SECURE_KEYRING_REQUIRED")):
            code = self.reporter.main()
        text = output.getvalue()
        self.assertEqual(code, 3)
        self.assertIn("REPORT_DELIVERY=FAILED", text)
        self.assertIn("REPORT_ERROR=RuntimeError:GITHUB_CLI_SECURE_KEYRING_REQUIRED", text)
        self.assertNotIn("RESULT=PASS", text)
        self.assert_no_token(text)

    def test_main_redirect_returns_3_and_does_not_claim_delivery(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), \
                patch.object(self.reporter, "getprop", return_value="device"), \
                patch.object(self.reporter, "git_value", return_value="abc123"), \
                patch.object(self.reporter, "run_tests", return_value=(0, 0.5, "Ran 1 test in 0.100s\n\nOK\n")), \
                patch.object(self.reporter, "get_token", return_value=TOKEN), \
                patch.object(self.reporter, "_open", side_effect=http_error(302)):
            code = self.reporter.main()
        text = output.getvalue()
        self.assertEqual(code, 3)
        self.assertIn("REPORT_DELIVERY=FAILED", text)
        self.assertIn("REPORT_ERROR=RuntimeError:GITHUB_HTTP_302", text)
        self.assertNotIn("POSTED_TO_ISSUE_112", text)
        self.assertNotIn("RESULT=PASS", text)
        self.assert_no_token(text)

    def test_main_success_reports_pass_only_after_verified_comment(self):
        output = io.StringIO()
        response = FakeResponse(payload={
            "id": 777, "body": "unused", "user": {"login": OWNER},
        })
        captured = {}

        def responder(request, timeout=0):
            body = json.loads(request.data.decode("utf-8"))["body"]
            captured["body"] = body
            response._payload["body"] = body
            return response

        with contextlib.redirect_stdout(output), \
                patch.object(self.reporter, "getprop", return_value="device"), \
                patch.object(self.reporter, "git_value", return_value="abc123"), \
                patch.object(self.reporter, "run_tests", return_value=(0, 0.5, "Ran 1 test in 0.100s\n\nOK\n")), \
                patch.object(self.reporter, "get_token", return_value=TOKEN), \
                patch.object(self.reporter, "_open", side_effect=responder):
            code = self.reporter.main()
        text = output.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("REPORT_DELIVERY=POSTED_TO_ISSUE_112", text)
        self.assertIn("RESULT=PASS", text)
        self.assertIn("GITHUB_COMMENT_ID=777", text)
        self.assert_no_token(text)
        self.assert_no_token(captured["body"])


class ManagedStartStopReportingTests(ReportingScriptStaticsMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.start = load_script("start_bridge_v3_managed")
        cls.stop = load_script("stop_bridge_v3_managed")

    def test_start_report_failures_raise_fixed_codes_without_token(self):
        cases = (
            ("network", patch.object(self.start, "_open", side_effect=url_error()), "ISSUE_112_REPORT_FAILED"),
            ("http500", patch.object(self.start, "_open", side_effect=http_error(500)), "ISSUE_112_REPORT_FAILED"),
            ("redirect", patch.object(self.start, "_open", side_effect=http_error(302)), "ISSUE_112_REPORT_FAILED"),
            ("invalid_json", patch.object(self.start, "_open", return_value=FakeResponse(raw=b"<html>")), "ISSUE_112_REPORT_FAILED"),
        )
        for name, patcher, expected in cases:
            with self.subTest(case=name):
                with patch.object(self.start.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), patcher:
                    with self.assertRaisesRegex(RuntimeError, expected) as caught:
                        self.start._post_report("REQUEST_SUBMITTED", "OK")
                self.assert_no_token(str(caught.exception))

        def bad_response(status=201, payload=None):
            payload = payload or {
                "id": 123, "body": "wrong", "user": {"login": OWNER},
            }
            return FakeResponse(payload=payload, status=status)

        for name, response in (
            ("status200", bad_response(status=200)),
            ("status200_matching", FakeResponse(payload={
                "id": 123, "body": "wrong", "user": {"login": OWNER},
            }, status=200)),
            ("bad_user", bad_response(payload={"id": 123, "body": "wrong", "user": {"login": "x"}})),
            ("bool_id", bad_response(payload={"id": True, "body": "wrong", "user": {"login": OWNER}})),
        ):
            with self.subTest(case=name):
                with patch.object(self.start.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                        patch.object(self.start, "_open", return_value=response):
                    with self.assertRaisesRegex(RuntimeError, "ISSUE_112_REPORT_NOT_VERIFIED"):
                        self.start._post_report("REQUEST_SUBMITTED", "OK")

    def test_start_blocked_report_failure_returns_nonzero_without_pass(self):
        output = io.StringIO()
        with patch.object(self.start, "_post_report", side_effect=RuntimeError("ISSUE_112_REPORT_FAILED")), \
                contextlib.redirect_stdout(output):
            code = self.start._blocked("GITHUB_CLI_KEYRING_UNAVAILABLE")
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("ISSUE_112_REPORT=FAILED", text)
        self.assertIn("RESULT=BLOCKED", text)
        self.assertNotIn("ISSUE_112_REPORT=PASS", text)
        self.assert_no_token(text)

    def test_start_main_report_failure_returns_1_without_pass(self):
        output = io.StringIO()
        completed = SimpleNamespace(returncode=0)
        with patch.dict("os.environ", {
            "ANDROID_ROOT": "/system", "PREFIX": "/data/data/com.termux/files/usr",
        }, clear=False), \
                contextlib.redirect_stdout(output), \
                patch.object(self.start, "_run_command_enabled", return_value=True), \
                patch.object(self.start.shutil, "which", side_effect=lambda name: "/bin/" + name), \
                patch.object(self.start.bridge_v3_supervisor, "runtime_environment_arguments", return_value=[]), \
                patch.object(self.start.subprocess, "run", return_value=completed), \
                patch.object(self.start.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                patch.object(self.start, "_post_report", side_effect=RuntimeError("ISSUE_112_REPORT_FAILED")):
            code = self.start.main()
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("RESULT=REQUEST_SUBMITTED", text)
        self.assertIn("ISSUE_112_REPORT=FAILED", text)
        self.assertIn("RUNTIME_VERIFICATION=NOT_PERFORMED", text)
        self.assertNotIn("ISSUE_112_REPORT=PASS", text)
        self.assert_no_token(text)

    def test_stop_report_failures_raise_fixed_codes(self):
        for name, patcher, expected in (
            ("network", patch.object(self.stop, "_open", side_effect=url_error()), "ISSUE_112_REPORT_FAILED"),
            ("http403", patch.object(self.stop, "_open", side_effect=http_error(403)), "ISSUE_112_REPORT_FAILED"),
            ("redirect", patch.object(self.stop, "_open", side_effect=http_error(302)), "ISSUE_112_REPORT_FAILED"),
            ("invalid_json", patch.object(self.stop, "_open", return_value=FakeResponse(raw=b"{")), "ISSUE_112_REPORT_FAILED"),
        ):
            with self.subTest(case=name):
                with patch.object(self.stop.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), patcher:
                    with self.assertRaisesRegex(RuntimeError, expected) as caught:
                        self.stop._report("NOT_RUNNING")
                self.assert_no_token(str(caught.exception))

        bad = FakeResponse(payload={"id": 1, "body": "x", "user": {"login": OWNER}}, status=200)
        with patch.object(self.stop.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                patch.object(self.stop, "_open", return_value=bad):
            with self.assertRaisesRegex(RuntimeError, "ISSUE_112_REPORT_NOT_VERIFIED"):
                self.stop._report("NOT_RUNNING")

    def test_stop_main_report_failure_returns_1_without_pass(self):
        output = io.StringIO()
        with patch.object(self.stop, "_supervisor_is_running", return_value=False), \
                patch.object(self.stop, "_report", side_effect=RuntimeError("ISSUE_112_REPORT_FAILED")), \
                contextlib.redirect_stdout(output):
            code = self.stop.main()
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("RESULT=NOT_RUNNING", text)
        self.assertIn("ISSUE_112_REPORT=FAILED", text)
        self.assertNotIn("ISSUE_112_REPORT=PASS", text)
        self.assert_no_token(text)


class DiagnosticsUpdaterBootstrapReportingTests(ReportingScriptStaticsMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.diagnostic = load_script("report_termux_checkout_diagnostics")
        cls.updater = load_script("safe_update_bridge_v3_checkout")
        cls.bootstrap = load_script("bootstrap_bridge_v3_sidecar")

    def test_diagnostic_remote_validator_accepts_only_canonical_repo_urls(self):
        accepted = (
            "https://github.com/" + self.diagnostic.REPO,
            "https://github.com/" + self.diagnostic.REPO + ".git",
            "ssh://git@github.com/" + self.diagnostic.REPO,
            "ssh://git@github.com/" + self.diagnostic.REPO + ".git",
            "git@github.com:" + self.diagnostic.REPO,
            "git@github.com:" + self.diagnostic.REPO + ".git",
        )
        for remote in accepted:
            with self.subTest(remote=remote):
                self.assertTrue(self.diagnostic.is_expected_remote(remote))
        rejected = (
            "https://attacker.invalid/" + self.diagnostic.REPO + ".git.evil",
            "https://github.com/" + self.diagnostic.REPO + ".attacker",
            "git@github.com:attacker/" + self.diagnostic.REPO,
            "https://github.com/" + self.diagnostic.REPO + ".git/extra",
        )
        for remote in rejected:
            with self.subTest(remote=remote):
                self.assertFalse(self.diagnostic.is_expected_remote(remote))

    def fake_diagnostic_git(self, root, *args):
        if args == ("remote", "get-url", "origin"):
            return "https://github.com/" + self.diagnostic.REPO + ".git"
        if args == ("branch", "--show-current"):
            return "main"
        if args[0] == "rev-parse":
            return "a" * 40
        if args[0] in ("status", "diff"):
            return ""
        raise AssertionError(args)

    def run_diagnostic(self, outcome, token_side_effect=None):
        output = io.StringIO()
        seen = []
        token_patch = (
            patch.object(self.diagnostic.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN)
            if token_side_effect is None else
            patch.object(self.diagnostic.bridge_v3_github_auth, "fresh_github_token", side_effect=token_side_effect)
        )
        with contextlib.redirect_stdout(output), \
                patch.object(self.diagnostic, "git", side_effect=self.fake_diagnostic_git), \
                patch.object(self.diagnostic.urllib.request, "build_opener",
                             lambda *a, **k: FakeOpener(outcome, seen)), \
                token_patch:
            code = self.diagnostic.main()
        return code, output.getvalue(), seen

    def test_diagnostic_failures_return_nonzero_without_pass_or_token(self):
        _, keyring_out, _ = self.run_diagnostic(None, RuntimeError("GITHUB_CLI_SECURE_KEYRING_REQUIRED"))
        self.assertIn("DIAGNOSTIC=FAILED", keyring_out)
        self.assertIn("REASON=GITHUB_CLI_SECURE_KEYRING_REQUIRED", keyring_out)
        self.assertIn("ISSUE_112_REPORT_VERIFIED=NO", keyring_out)
        self.assertNotIn("DIAGNOSTIC=PASS", keyring_out)
        self.assert_no_token(keyring_out)

        for name, outcome, expected in (
            ("network", url_error(), "REASON=GITHUB_CONNECTION_FAILED"),
            ("http500", http_error(500), "REASON=GITHUB_HTTP_500"),
            ("redirect", http_error(302), "REASON=GITHUB_HTTP_302"),
            ("invalid_json", FakeResponse(raw=b"not-json"), "REASON=GITHUB_RESPONSE_INVALID"),
            ("status200", FakeResponse(payload={"id": 1, "body": "x", "user": {"login": OWNER}}, status=200),
             "REASON=GITHUB_REPORT_NOT_VERIFIED"),
            ("bad_author", FakeResponse(payload={"id": 1, "body": "x", "user": {"login": "other"}}),
             "REASON=GITHUB_REPORT_NOT_VERIFIED"),
            ("bool_id", FakeResponse(payload={"id": True, "body": "x", "user": {"login": OWNER}}),
             "REASON=GITHUB_REPORT_NOT_VERIFIED"),
        ):
            with self.subTest(case=name):
                code, text, _ = self.run_diagnostic(outcome)
                self.assertEqual(code, 1)
                self.assertIn("DIAGNOSTIC=FAILED", text)
                self.assertIn(expected, text)
                self.assertIn("ISSUE_112_REPORT_VERIFIED=NO", text)
                self.assertNotIn("DIAGNOSTIC=PASS", text)
                self.assert_no_token(text)

    def test_diagnostic_uses_read_only_keyring_token(self):
        output = io.StringIO()
        seen = []

        def responder(request):
            body = json.loads(request.data.decode("utf-8"))["body"]
            return FakeResponse(payload={"id": 555, "body": body, "user": {"login": OWNER}})

        with contextlib.redirect_stdout(output), \
                patch.object(self.diagnostic, "git", side_effect=self.fake_diagnostic_git), \
                patch.object(self.diagnostic.urllib.request, "build_opener",
                             lambda *a, **k: FakeOpener(responder, seen)), \
                patch.object(self.diagnostic.bridge_v3_github_auth, "fresh_github_token",
                             return_value=TOKEN) as token_provider:
            code = self.diagnostic.main()
        self.assertEqual(code, 0)
        token_provider.assert_called_once_with(no_refresh=True)

    def test_diagnostic_success_requires_verified_comment(self):
        def responder(request):
            body = json.loads(request.data.decode("utf-8"))["body"]
            return FakeResponse(payload={"id": 555, "body": body, "user": {"login": OWNER}})

        code, text, seen = self.run_diagnostic(responder)
        self.assertEqual(code, 0)
        self.assertIn("DIAGNOSTIC=PASS", text)
        self.assertIn("ISSUE_112_REPORT_ID=555", text)
        self.assertIn("ISSUE_112_REPORT_VERIFIED=YES", text)
        self.assertEqual(len(seen), 1)
        self.assert_no_token(text)
        self.assert_no_token(seen[0].data.decode("utf-8"))

        body = json.loads(seen[0].data.decode("utf-8"))["body"]
        bad_body = FakeResponse(payload={"id": 555, "body": body + "\nALT", "user": {"login": OWNER}})
        code, text, _ = self.run_diagnostic(bad_body)
        self.assertEqual(code, 1)
        self.assertIn("DIAGNOSTIC=FAILED", text)
        self.assertNotIn("DIAGNOSTIC=PASS", text)

    def test_updater_comment_failures_raise_fixed_codes(self):
        body = "RESULT=PASS"
        for name, outcome, expected in (
            ("network", url_error(), "GITHUB_CONNECTION_FAILED"),
            ("http500", http_error(500), "GITHUB_HTTP_500"),
            ("redirect", http_error(302), "GITHUB_HTTP_302"),
            ("invalid_json", FakeResponse(raw=b"<html>"), "GITHUB_RESPONSE_INVALID"),
            ("status200", FakeResponse(payload={"id": 1, "body": body, "user": {"login": OWNER}}, status=200),
             "GITHUB_REPORT_NOT_VERIFIED"),
            ("bad_body", FakeResponse(payload={"id": 1, "body": "x", "user": {"login": OWNER}}),
             "GITHUB_REPORT_NOT_VERIFIED"),
            ("bool_id", FakeResponse(payload={"id": True, "body": body, "user": {"login": OWNER}}),
             "GITHUB_REPORT_NOT_VERIFIED"),
        ):
            with self.subTest(case=name):
                seen = []
                with patch.object(self.updater.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                        patch.object(self.updater.urllib.request, "build_opener",
                                     lambda *a, **k: FakeOpener(outcome, seen)):
                    with self.assertRaisesRegex(RuntimeError, expected) as caught:
                        self.updater.github_comment(body)
                self.assert_no_token(str(caught.exception))
                for request in seen:
                    self.assert_no_token(request.data.decode("utf-8"))

    def test_updater_report_failure_returns_1_without_checkout_pass(self):
        sha = "b" * 40

        def fake_git(root, *args, check=True):
            cmd = args[0]
            if cmd == "remote":
                return SimpleNamespace(stdout="https://github.com/" + self.updater.REPO + ".git\n", returncode=0)
            if cmd == "branch":
                return SimpleNamespace(stdout="main\n", returncode=0)
            if cmd == "rev-parse":
                return SimpleNamespace(stdout=sha + "\n", returncode=0)
            if cmd == "status":
                return SimpleNamespace(stdout="", returncode=0)
            if cmd in ("fetch", "merge"):
                return SimpleNamespace(stdout="", returncode=0)
            raise AssertionError(args)

        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / ".git").mkdir()
            output = io.StringIO()
            with patch.object(sys, "argv", ["safe_update_bridge_v3_checkout.py", "--repo", directory]), \
                    patch.object(self.updater, "git", side_effect=fake_git), \
                    patch.object(self.updater, "github_comment", side_effect=RuntimeError("GITHUB_HTTP_500")), \
                    contextlib.redirect_stdout(output):
                code = self.updater.main()
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("ISSUE_112_REPORT=FAILED", text)
        self.assertIn("CHECKOUT_SYNC=REPORT_FAILED", text)
        self.assertNotIn("CHECKOUT_SYNC=PASS", text)
        self.assertIn("ISSUE_112_REPORT_VERIFIED=NO", text)
        self.assert_no_token(text)

    def test_bootstrap_post_report_failures_raise_fixed_codes(self):
        body = "RESULT=PASS"
        for name, outcome, expected in (
            ("network", url_error(), "ISSUE_112_CONNECTION_FAILED"),
            ("http500", http_error(500), "ISSUE_112_HTTP_500"),
            ("redirect", http_error(302), "ISSUE_112_HTTP_302"),
            ("invalid_json", FakeResponse(raw=b"<html>"), "ISSUE_112_REPORT_INVALID"),
            ("status200", FakeResponse(payload={"id": 1, "body": body, "user": {"login": OWNER}}, status=200),
             "ISSUE_112_REPORT_NOT_VERIFIED"),
            ("bad_body", FakeResponse(payload={"id": 1, "body": "x", "user": {"login": OWNER}}),
             "ISSUE_112_REPORT_NOT_VERIFIED"),
            ("bool_id", FakeResponse(payload={"id": True, "body": body, "user": {"login": OWNER}}),
             "ISSUE_112_REPORT_NOT_VERIFIED"),
        ):
            with self.subTest(case=name):
                seen = []
                with patch.object(self.bootstrap.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                        patch.object(self.bootstrap.urllib.request, "build_opener",
                                     lambda *a, **k: FakeOpener(outcome, seen)):
                    with self.assertRaisesRegex(self.bootstrap.BootstrapError, expected) as caught:
                        self.bootstrap.post_report(body)
                self.assert_no_token(str(caught.exception))
                for request in seen:
                    self.assert_no_token(request.data.decode("utf-8"))

    def test_bootstrap_preflight_blocked_is_reported_as_blocked_not_pass(self):
        output = io.StringIO()
        blocked = SimpleNamespace(
            returncode=2,
            stdout="BRIDGE_V3_ACTIVATION=BLOCKED\nREASON=V3_MANAGED_SUPERVISOR_REQUIRED\n",
            stderr="",
        )
        with patch.object(self.bootstrap, "validate_source_root", return_value=ROOT), \
                patch.object(self.bootstrap, "clone_sidecar", return_value="a" * 40), \
                patch.object(self.bootstrap, "run", return_value=blocked), \
                patch.object(self.bootstrap, "post_report", return_value=999) as post, \
                patch.object(sys, "argv", ["bootstrap_bridge_v3_sidecar.py"]), \
                contextlib.redirect_stdout(output):
            code = self.bootstrap.main()
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("RESULT=BLOCKED", text)
        self.assertIn("SIDECAR_PREFLIGHT_PASSED_ACTIVATION_BLOCKED", text)
        self.assertIn("ISSUE_112_REPORT=VERIFIED", text)
        self.assertNotIn("RESULT=PASS", text)
        self.assertEqual(post.call_count, 1)
        self.assert_no_token(text)

    def test_bootstrap_activation_failure_is_reported_as_failed(self):
        output = io.StringIO()
        failed = SimpleNamespace(returncode=1, stdout="", stderr="")
        with patch.object(self.bootstrap, "validate_source_root", return_value=ROOT), \
                patch.object(self.bootstrap, "clone_sidecar", return_value="a" * 40), \
                patch.object(self.bootstrap, "run", return_value=failed), \
                patch.object(self.bootstrap, "post_report", return_value=998), \
                patch.object(sys, "argv", ["bootstrap_bridge_v3_sidecar.py"]), \
                contextlib.redirect_stdout(output):
            code = self.bootstrap.main()
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("SIDECAR_ACTIVATION_FAILED", text)
        self.assertNotIn("RESULT=PASS", text)
        self.assert_no_token(text)

    def test_bootstrap_report_failure_does_not_print_task_pass(self):
        output = io.StringIO()
        with patch.object(self.bootstrap, "validate_source_root", return_value=ROOT), \
                patch.object(self.bootstrap, "clone_sidecar", return_value="a" * 40), \
                patch.object(self.bootstrap, "run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")), \
                patch.object(self.bootstrap, "post_report", side_effect=self.bootstrap.BootstrapError("ISSUE_112_HTTP_500")), \
                patch.object(sys, "argv", ["bootstrap_bridge_v3_sidecar.py"]), \
                contextlib.redirect_stdout(output):
            code = self.bootstrap.main()
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("RESULT=REPORT_FAILED", text)
        self.assertIn("ISSUE_112_REPORT=FAILED_OR_TOKEN_UNAVAILABLE", text)
        self.assertNotIn("RESULT=PASS", text)
        self.assert_no_token(text)


class ActivationReportingTests(ReportingScriptStaticsMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.activate = load_script("activate_bridge_v3_sidecar")

    def test_api_failures_map_to_fixed_codes(self):
        for name, outcome, expected in (
            ("network", url_error(), "GITHUB_CONNECTION_FAILED"),
            ("http500", http_error(500), "GITHUB_HTTP_500"),
            ("redirect", http_error(302), "GITHUB_HTTP_302"),
            ("invalid_json", FakeResponse(raw=b"<html>"), "GITHUB_RESPONSE_INVALID"),
        ):
            with self.subTest(case=name):
                seen = []
                with patch.object(self.activate.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                        patch.object(self.activate.urllib.request, "build_opener",
                                     lambda *a, **k: FakeOpener(outcome, seen)):
                    with self.assertRaisesRegex(RuntimeError, expected) as caught:
                        self.activate.api("GET", "/repos/owner/repo/issues/112")
                self.assert_no_token(str(caught.exception))

    def test_post_verified_requires_201_payload_and_author(self):
        body = "RESULT=PASS"
        good = {"id": 10, "body": body, "user": {"login": OWNER}}
        cases = (
            ("status200", FakeResponse(payload=good, status=200)),
            ("bad_body", FakeResponse(payload={**good, "body": "x"})),
            ("bad_user", FakeResponse(payload={**good, "user": {"login": "other"}})),
            ("bool_id", FakeResponse(payload={**good, "id": True})),
            ("zero_id", FakeResponse(payload={**good, "id": 0})),
        )
        for name, response in cases:
            with self.subTest(case=name):
                with patch.object(self.activate.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                        patch.object(self.activate.urllib.request, "build_opener",
                                     lambda *a, **k: FakeOpener(response, [])):
                    with self.assertRaisesRegex(RuntimeError, "GITHUB_COMMENT_NOT_VERIFIED"):
                        self.activate.post_verified(body)

        seen = []
        with patch.object(self.activate.bridge_v3_github_auth, "fresh_github_token", return_value=TOKEN), \
                patch.object(self.activate.urllib.request, "build_opener",
                             lambda *a, **k: FakeOpener(FakeResponse(payload=good), seen)):
            self.assertEqual(self.activate.post_verified(body), 10)
        self.assert_no_token(seen[0].data.decode("utf-8"))

    def test_main_keyring_unavailable_returns_1_without_pass_or_token(self):
        output = io.StringIO()
        with patch.object(self.activate, "launcher_hash", return_value="ABSENT"), \
                patch.object(self.activate.bridge_v3_github_auth, "fresh_github_token",
                             side_effect=RuntimeError("GITHUB_CLI_SECURE_KEYRING_REQUIRED")) as token_provider, \
                contextlib.redirect_stdout(output):
            code = self.activate.main()
        text = output.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("ISSUE_112_REPORT=FAILED", text)
        self.assertIn("BRIDGE_V3_ACTIVATION=BLOCKED_OR_FAILED", text)
        self.assertNotIn("RESULT=PASS", text)
        self.assert_no_token(text)
        token_provider.assert_called_with(no_refresh=True)

    def test_preflight_keyring_check_never_refreshes_stored_token(self):
        output = io.StringIO()
        with patch.object(self.activate, "launcher_hash", return_value="ABSENT"), \
                patch.object(self.activate, "check_environment", return_value="a" * 40), \
                patch.object(self.activate, "post_verified", return_value=321), \
                patch.object(self.activate.bridge_v3_github_auth, "fresh_github_token",
                             return_value=TOKEN) as token_provider, \
                contextlib.redirect_stdout(output):
            code = self.activate.main()
        self.assertEqual(code, 2)
        token_provider.assert_called_once_with(no_refresh=True)


def make_fake_requests():
    class RequestException(Exception):
        pass

    class ConnectionError(RequestException):
        pass

    class Timeout(RequestException):
        pass

    class HTTPError(RequestException):
        pass

    return SimpleNamespace(
        RequestException=RequestException,
        ConnectionError=ConnectionError,
        Timeout=Timeout,
        HTTPError=HTTPError,
        exceptions=SimpleNamespace(JSONDecodeError=ValueError),
        post=None,
        get=None,
    )


def load_candidate_with_fake_requests():
    fake_requests = make_fake_requests()
    fake_dotenv = SimpleNamespace(dotenv_values=lambda *args, **kwargs: {})
    with patch.dict(sys.modules, {"requests": fake_requests, "dotenv": fake_dotenv}):
        spec = importlib.util.spec_from_file_location(
            "bridge_agent_v3_candidate_reporting_test",
            ROOT / "bridge_agent_v3_candidate.py",
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        finally:
            sys.modules.pop(spec.name, None)
    return module, fake_requests


class FakePostResponse:
    def __init__(self, status_code=201, payload=None, json_error=None, http_error=None):
        self.status_code = status_code
        self._payload = payload
        self._json_error = json_error
        self._http_error = http_error

    def raise_for_status(self):
        if self._http_error is not None:
            raise self._http_error

    def json(self):
        if self._json_error is not None:
            raise self._json_error
        return self._payload


class CandidateReportAndMonitorTests(ReportingScriptStaticsMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate, cls.fake_requests = load_candidate_with_fake_requests()
        cls.marker = "f" * 64
        cls.message = "GROK-REPORT: BRIDGE-V3\nID: task-1"
        cls.source_id = "12345"
        cls.task_id = "task-1"
        cls.expected_body = cls.candidate._bounded_report_body(
            cls.message, cls.marker, cls.source_id, cls.task_id
        )

    def run_report(self, response=None, post_side_effect=None, headers_error=None):
        logs = []
        post = patch.object(
            self.candidate.requests, "post",
            side_effect=post_side_effect if post_side_effect else None,
            return_value=None if post_side_effect else response,
        )
        headers = (
            patch.object(self.candidate, "_github_headers", side_effect=headers_error)
            if headers_error is not None else
            patch.object(self.candidate, "_github_headers",
                         return_value={"Authorization": "Bearer " + TOKEN})
        )
        with patch.object(self.candidate, "log", side_effect=logs.append), headers, post:
            try:
                self.candidate.report(
                    self.message, self.marker, self.source_id, self.task_id
                )
                error = None
            except Exception as exc:
                error = exc
        return error, logs

    def test_candidate_report_requires_verified_201_comment_and_never_logs_token(self):
        good = FakePostResponse(payload={
            "id": 90001, "body": self.expected_body, "user": {"login": OWNER},
        })
        error, logs = self.run_report(response=good)
        self.assertIsNone(error)
        self.assertTrue(any("comment_id=90001" in line for line in logs))
        self.assert_no_token(" ".join(logs))

        failure_cases = (
            ("network", {"post_side_effect": self.fake_requests.ConnectionError("down")}, "down"),
            ("http500", {"response": FakePostResponse(
                status_code=500, http_error=self.fake_requests.HTTPError("500"))}, "500"),
            ("redirect", {"response": FakePostResponse(status_code=302)}, "Pengalihan"),
            ("status200", {"response": FakePostResponse(status_code=200, payload={
                "id": 1, "body": self.expected_body, "user": {"login": OWNER}})}, "HTTP 201"),
            ("invalid_json", {"response": FakePostResponse(
                payload=None, json_error=ValueError("bad response body"))}, "bukan JSON valid"),
            ("bad_body", {"response": FakePostResponse(payload={
                "id": 1, "body": self.expected_body + "\nALT", "user": {"login": OWNER}})},
             "tidak cocok"),
            ("bad_user", {"response": FakePostResponse(payload={
                "id": 1, "body": self.expected_body, "user": {"login": "other"}})},
             "tidak cocok"),
            ("bool_id", {"response": FakePostResponse(payload={
                "id": True, "body": self.expected_body, "user": {"login": OWNER}})},
             "tidak cocok"),
            ("keyring", {"headers_error": RuntimeError("GITHUB_CLI_SECURE_KEYRING_REQUIRED")},
             "GITHUB_CLI_SECURE_KEYRING_REQUIRED"),
        )
        for name, kwargs, expected in failure_cases:
            with self.subTest(case=name):
                error, logs = self.run_report(**kwargs)
                self.assertIsNotNone(error)
                self.assertIn(expected, str(error))
                self.assert_no_token(str(error))
                self.assert_no_token(" ".join(logs))

    def fake_monitor_requests(self, post_behavior):
        fake = make_fake_requests()
        calls = {"post": 0}

        def post(*args, **kwargs):
            calls["post"] += 1
            return post_behavior(calls["post"], kwargs["json"]["body"], fake)

        fake.post = post
        return fake, calls

    def run_monitor_cycle(self, post_behavior, headers_error=None, cycles=1):
        import bridge_task_ledger_stage68B_candidate as ledger_module
        import bridge_v3_health as health_module
        import bridge_v3_quarantine_spool as spool_module

        class StopAfterCycles:
            def __init__(self, limit):
                self.limit = limit
                self.count = 0

            def sleep(self, seconds):
                self.count += 1
                if self.count >= self.limit:
                    raise KeyboardInterrupt

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        state = root / "bridge_v3_last_comment.txt"
        health = root / "bridge_v3_health.json"
        state.write_text("0", encoding="utf-8")
        comment = {
            "id": 12345,
            "body": "GROK-CMD: " + json.dumps({
                "id": "task-1", "action": "health_check",
            }),
            "user": {"login": OWNER},
        }
        comments = [comment]
        fake_requests, calls = self.fake_monitor_requests(post_behavior)
        handle_calls = []
        logs = []

        def fake_get_comments(after_id=None):
            return [
                dict(item) for item in comments
                if after_id is None or item["id"] > after_id
            ]

        def fake_handle(payload, ledger_context=None):
            handle_calls.append(payload)
            return f"ID: {payload['id']}\nHEALTH: HEALTHY"

        headers = (
            patch.object(self.candidate, "_github_headers", side_effect=headers_error)
            if headers_error is not None else
            patch.object(self.candidate, "_github_headers",
                         return_value={"Authorization": "Bearer " + TOKEN})
        )
        with patch.object(self.candidate, "ROOT", root), \
                patch.object(self.candidate, "STATE", state), \
                patch.object(self.candidate, "HEALTH_STATE", health), \
                patch.object(self.candidate, "INTERVAL", 0), \
                patch.object(self.candidate, "requests", fake_requests), \
                patch.object(self.candidate, "bridge_task_ledger", ledger_module), \
                patch.object(self.candidate, "bridge_v3_health", health_module), \
                patch.object(self.candidate, "bridge_v3_quarantine_spool", spool_module), \
                patch.object(self.candidate, "get_comments", side_effect=fake_get_comments), \
                patch.object(self.candidate, "handle", side_effect=fake_handle), \
                patch.object(self.candidate, "log", side_effect=logs.append), \
                patch.object(self.candidate, "time", SimpleNamespace(sleep=StopAfterCycles(cycles).sleep)), \
                headers:
            try:
                self.candidate._monitor_loop()
            except KeyboardInterrupt:
                pass
        record = ledger_module.get(root / "bridge_v3_task_ledger.json", 12345)
        snapshot = health_module.read_snapshot(health)
        return record, snapshot, state.read_text(encoding="utf-8"), calls, handle_calls, logs

    def test_report_failure_keeps_task_report_pending_and_health_degraded(self):
        def failing_post(call_number, body, fake):
            raise fake.ConnectionError("network down")

        record, snapshot, cursor, calls, handle_calls, logs = self.run_monitor_cycle(failing_post)
        self.assertEqual(record["status"], "SUCCEEDED")
        self.assertEqual(record["report_status"], "PENDING")
        self.assertEqual(cursor, "0")
        self.assertEqual(calls["post"], 1)
        self.assertEqual(len(handle_calls), 1)
        self.assertEqual(snapshot["state"], "DEGRADED")
        self.assertFalse(snapshot["poll_ok"])
        self.assertEqual(snapshot["last_error"], "NETWORK_ERROR")
        self.assert_no_token(" ".join(logs))

    def test_keyring_failure_keeps_task_report_pending_and_health_degraded(self):
        def unexpected_post(call_number, body, fake):
            self.fail("POST must not be attempted without a token")

        record, snapshot, cursor, calls, handle_calls, logs = self.run_monitor_cycle(
            unexpected_post,
            headers_error=RuntimeError("GITHUB_CLI_SECURE_KEYRING_REQUIRED"),
        )
        self.assertEqual(record["status"], "SUCCEEDED")
        self.assertEqual(record["report_status"], "PENDING")
        self.assertEqual(cursor, "0")
        self.assertEqual(calls["post"], 0)
        self.assertEqual(len(handle_calls), 1)
        self.assertEqual(snapshot["state"], "DEGRADED")
        self.assertFalse(snapshot["poll_ok"])
        self.assertEqual(snapshot["last_error"], "MONITOR_ERROR")
        self.assert_no_token(" ".join(logs))

    def test_retry_reports_pending_task_once_without_reexecution(self):
        def retry_post(call_number, body, fake):
            if call_number == 1:
                raise fake.ConnectionError("temporary outage")
            return FakePostResponse(payload={
                "id": 90002, "body": body, "user": {"login": OWNER},
            })

        record, snapshot, cursor, calls, handle_calls, logs = self.run_monitor_cycle(
            retry_post, cycles=2
        )
        self.assertEqual(calls["post"], 2)
        self.assertEqual(len(handle_calls), 1)
        self.assertEqual(record["status"], "SUCCEEDED")
        self.assertEqual(record["report_status"], "SENT")
        self.assertEqual(cursor, "12345")
        self.assertEqual(snapshot["state"], "HEALTHY")
        self.assertTrue(snapshot["poll_ok"])
        self.assert_no_token(" ".join(logs))


if __name__ == "__main__":
    unittest.main()
