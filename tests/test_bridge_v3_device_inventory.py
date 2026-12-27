"""Mock-only tests for the read-only Bridge V3 Termux device inventory script."""
import ast
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

TOKEN = "ghp_" + ("a" * 30)
OWNER = "hambasahayasejagat-netizen"
SOURCE = ROOT / "scripts" / "report_termux_device_inventory.py"


def load_script():
    spec = importlib.util.spec_from_file_location("device_inventory_test", SOURCE)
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


class DeviceInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = load_script()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def write_properties(self, text, location=".termux/termux.properties"):
        path = self.home / location
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def fake_run(self, packages=None, gh_output="gh version 2.108.0 (2025-11-01)\n",
                 pkg_code=0, gh_code=0):
        packages = packages if packages is not None else [
            "gh", "dbus", "gnome-keyring", "termux-tools", "python",
        ]
        pkg_output = "\n".join(
            f"{name}/stable,now 1.0 aarch64 [installed]" for name in packages
        )

        def runner(args, timeout=20):
            if args == ["pkg", "list-installed"]:
                return pkg_code, pkg_output
            if args == ["gh", "--version"]:
                return gh_code, gh_output
            if args == ["dpkg", "--print-architecture"]:
                return 0, "arm64\n"
            raise AssertionError(args)

        return runner

    def run_inventory(self, responder=None, outcome=None, token_side_effect=None,
                      which=None, runner=None):
        output = io.StringIO()
        seen = []
        if outcome is None:
            def outcome(request):
                body = json.loads(request.data.decode("utf-8"))["body"]
                return FakeResponse(payload={
                    "id": 555, "body": body, "user": {"login": OWNER},
                })
        which = which or (lambda name: "/bin/" + name)
        if token_side_effect is None:
            token_patch = patch.object(
                self.inventory.bridge_v3_github_auth, "fresh_github_token",
                return_value=TOKEN,
            )
        else:
            token_patch = patch.object(
                self.inventory.bridge_v3_github_auth, "fresh_github_token",
                side_effect=token_side_effect,
            )
        with contextlib.redirect_stdout(output), \
                patch.object(self.inventory, "run", side_effect=runner or self.fake_run()), \
                patch.object(self.inventory.shutil, "which", side_effect=which), \
                patch.object(self.inventory, "home_directory", return_value=self.home), \
                patch.object(self.inventory.urllib.request, "build_opener",
                             lambda *a, **k: FakeOpener(outcome, seen)), \
                token_patch as token_provider:
            code = self.inventory.main()
        return code, output.getvalue(), seen, token_provider

    def test_pass_requires_verified_comment_and_counts_as_read_only(self):
        self.write_properties("allow-external-apps = true\n")
        code, text, seen, token_provider = self.run_inventory()
        self.assertEqual(code, 0)
        self.assertIn("MODE=READ_ONLY", text)
        self.assertIn("TOKEN_ACCESS_METHOD=GH_CLI_NO_REFRESH", text)
        self.assertIn("TOKEN_PRINTED=NO", text)
        self.assertIn("AUTH_STORE_CONTENT_EXPOSED=NO", text)
        self.assertIn("AUTH_STORE_MUTATED=NO", text)
        self.assertIn("PACKAGE_GH=INSTALLED", text)
        self.assertIn("PACKAGE_DBUS=INSTALLED", text)
        self.assertIn("PACKAGE_GNOME_KEYRING=INSTALLED", text)
        self.assertIn("PACKAGE_TERMUX_TOOLS=INSTALLED", text)
        self.assertIn("DISTRO=", text)
        self.assertIn("DPKG_ARCH=arm64", text)
        self.assertIn("GNOME_KEYRING_DAEMON=AVAILABLE", text)
        self.assertIn("GH=2.108.0", text)
        self.assertIn("GH_VERSION=2.108.0", text)
        self.assertIn("GH_VERSION_OK=YES", text)
        self.assertIn("COMMAND_AM=AVAILABLE", text)
        self.assertIn("COMMAND_GETPROP=AVAILABLE", text)
        self.assertIn("COMMAND_TERMUX_WAKE_LOCK=AVAILABLE", text)
        self.assertIn("COMMAND_TERMUX_WAKE_UNLOCK=AVAILABLE", text)
        self.assertIn("ALLOW_EXTERNAL_APPS=TRUE", text)
        self.assertIn("RESULT=PASS", text)
        self.assertIn("INVENTORY=PASS", text)
        self.assertIn("ISSUE_112_REPORT_ID=555", text)
        self.assertIn("ISSUE_112_REPORT_VERIFIED=YES", text)
        self.assertEqual(len(seen), 1)
        self.assertNotIn(TOKEN, text)
        self.assertNotIn(TOKEN, seen[0].data.decode("utf-8"))
        token_provider.assert_called_once_with(no_refresh=True)

    def test_missing_package_marks_incomplete_but_report_is_verified(self):
        self.write_properties("allow-external-apps = true\n")
        packages = ["gh", "dbus", "termux-tools"]
        code, text, seen, _ = self.run_inventory(
            runner=self.fake_run(packages=packages),
        )
        self.assertEqual(code, 1)
        self.assertIn("PACKAGE_GH=INSTALLED", text)
        self.assertIn("PACKAGE_DBUS=INSTALLED", text)
        self.assertIn("PACKAGE_GNOME_KEYRING=MISSING", text)
        self.assertIn("PACKAGE_TERMUX_TOOLS=INSTALLED", text)
        self.assertIn("RESULT=INCOMPLETE", text)
        self.assertIn("INVENTORY=INCOMPLETE", text)
        self.assertIn("ISSUE_112_REPORT_VERIFIED=YES", text)
        self.assertNotIn("RESULT=PASS", text)
        self.assertEqual(len(seen), 1)

    def test_missing_gh_binary_reports_no_version_and_incomplete(self):
        self.write_properties("allow-external-apps = true\n")
        packages = ["dbus", "gnome-keyring", "termux-tools"]
        runner = self.fake_run(packages=packages, gh_code=127, gh_output="")
        code, text, _, _ = self.run_inventory(runner=runner)
        self.assertEqual(code, 1)
        self.assertIn("PACKAGE_GH=MISSING", text)
        self.assertIn("GH_VERSION=UNAVAILABLE", text)
        self.assertIn("GH_VERSION_OK=NO", text)
        self.assertIn("RESULT=INCOMPLETE", text)
        self.assertNotIn("RESULT=PASS", text)

    def test_gh_older_than_minimum_is_incomplete(self):
        self.write_properties("allow-external-apps = true\n")
        runner = self.fake_run(gh_output="gh version 2.80.0 (2025-01-01)\n")
        code, text, _, _ = self.run_inventory(runner=runner)
        self.assertEqual(code, 1)
        self.assertIn("GH_VERSION=2.80.0", text)
        self.assertIn("GH_VERSION_OK=NO", text)
        self.assertIn("RESULT=INCOMPLETE", text)

    def test_unavailable_commands_are_reported(self):
        self.write_properties("allow-external-apps = true\n")
        missing = {"am", "getprop"}
        code, text, _, _ = self.run_inventory(
            which=lambda name: None if name in missing else "/bin/" + name,
        )
        self.assertEqual(code, 1)
        self.assertIn("COMMAND_AM=MISSING", text)
        self.assertIn("COMMAND_GETPROP=MISSING", text)
        self.assertIn("COMMAND_TERMUX_WAKE_LOCK=AVAILABLE", text)
        self.assertIn("COMMAND_TERMUX_WAKE_UNLOCK=AVAILABLE", text)
        self.assertIn("RESULT=INCOMPLETE", text)
        self.assertNotIn("RESULT=PASS", text)

    def test_missing_keyring_daemon_is_an_incomplete_inventory(self):
        self.write_properties("allow-external-apps = true\\n")
        code, text, _, _ = self.run_inventory(
            which=lambda name: None if name == "gnome-keyring-daemon" else "/bin/" + name,
        )
        self.assertEqual(code, 1)
        self.assertIn("GNOME_KEYRING_DAEMON=NOT_FOUND", text)
        self.assertIn("INVENTORY=INCOMPLETE", text)
        self.assertNotIn("INVENTORY=PASS", text)

    def test_unavailable_pkg_manager_is_reported(self):
        self.write_properties("allow-external-apps = true\n")
        runner = self.fake_run(pkg_code=127)
        code, text, _, _ = self.run_inventory(runner=runner)
        self.assertEqual(code, 1)
        self.assertIn("PKG_MANAGER=UNAVAILABLE", text)
        self.assertIn("PACKAGE_GH=UNKNOWN", text)
        self.assertIn("PACKAGE_DBUS=UNKNOWN", text)
        self.assertIn("PACKAGE_GNOME_KEYRING=UNKNOWN", text)
        self.assertIn("PACKAGE_TERMUX_TOOLS=UNKNOWN", text)
        self.assertIn("RESULT=INCOMPLETE", text)

    def test_allow_external_apps_locations_and_values(self):
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=ABSENT", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_CONFIG_DIR=ABSENT", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_SOURCE=NONE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS=NOT_FOUND", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=NOT_FOUND", fields)

        self.write_properties("# comment\nallow-external-apps = false\n")
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=FALSE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_SOURCE=TERMUX_DIR", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS=FALSE", fields)

        self.write_properties("allow-external-apps = true\n")
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS=TRUE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_SOURCE=TERMUX_DIR", fields)

        self.write_properties(
            "allow-external-apps = true\nallow-external-apps = true\n"
        )
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=DUPLICATE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS=DUPLICATE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=DUPLICATE", fields)

    def test_second_location_true_alone_is_effective_true(self):
        self.write_properties(
            "allow-external-apps = true\n",
            location=".config/termux/termux.properties",
        )
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=ABSENT", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_CONFIG_DIR=TRUE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_SOURCE=CONFIG_DIR", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS=TRUE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=TRUE", fields)

    def test_both_locations_are_reported_when_both_exist(self):
        self.write_properties("allow-external-apps = true\n")
        self.write_properties(
            "allow-external-apps = true\n",
            location=".config/termux/termux.properties",
        )
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=TRUE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_CONFIG_DIR=TRUE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=TRUE", fields)

    def test_first_location_without_setting_does_not_hide_second_location(self):
        self.write_properties("# allow-external-apps not set\n")
        self.write_properties(
            "allow-external-apps = true\n",
            location=".config/termux/termux.properties",
        )
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=NOT_FOUND", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_CONFIG_DIR=TRUE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=NOT_FOUND", fields)

    def test_first_location_true_with_second_without_setting_is_effective_true(self):
        self.write_properties("allow-external-apps = true\n")
        self.write_properties(
            "# allow-external-apps not set\n",
            location=".config/termux/termux.properties",
        )
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=TRUE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_CONFIG_DIR=NOT_FOUND", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=TRUE", fields)

    def test_conflicting_locations_are_invalid_conflict(self):
        for termux_value, config_value in (("true", "false"), ("false", "true")):
            with self.subTest(termux=termux_value, config=config_value):
                self.write_properties(
                    f"allow-external-apps = {termux_value}\n"
                )
                self.write_properties(
                    f"allow-external-apps = {config_value}\n",
                    location=".config/termux/termux.properties",
                )
                fields = self.inventory.allow_external_apps_fields(self.home)
                self.assertIn(
                    "ALLOW_EXTERNAL_APPS_TERMUX_DIR=" + termux_value.upper(), fields
                )
                self.assertIn(
                    "ALLOW_EXTERNAL_APPS_CONFIG_DIR=" + config_value.upper(), fields
                )
                self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=CONFLICT", fields)
                self.assertIn("ALLOW_EXTERNAL_APPS=CONFLICT", fields)

    def test_duplicate_value_is_not_silently_resolved(self):
        self.write_properties(
            "allow-external-apps = false\nallow-external-apps = true\n"
        )
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=DUPLICATE", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=DUPLICATE", fields)

    def test_symlink_location_is_invalid(self):
        target = self.home / "target.properties"
        target.write_text("allow-external-apps = true\n", encoding="utf-8")
        properties = self.home / ".termux" / "termux.properties"
        properties.parent.mkdir(parents=True, exist_ok=True)
        properties.symlink_to(target)
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=INVALID", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=INVALID", fields)
        self.assertNotIn("ALLOW_EXTERNAL_APPS=TRUE", fields)

    def test_invalid_value_or_encoding_is_invalid(self):
        self.write_properties("allow-external-apps = yes\n")
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=INVALID", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=INVALID", fields)

        binary = self.home / ".termux" / "termux.properties"
        binary.write_bytes(b"allow-external-apps = true\n\xff\xfe")
        fields = self.inventory.allow_external_apps_fields(self.home)
        self.assertIn("ALLOW_EXTERNAL_APPS_TERMUX_DIR=INVALID", fields)
        self.assertIn("ALLOW_EXTERNAL_APPS_EFFECTIVE=INVALID", fields)

    def test_conflict_duplicate_and_symlink_never_pass(self):
        def setup_conflict():
            self.write_properties("allow-external-apps = true\n")
            self.write_properties(
                "allow-external-apps = false\n",
                location=".config/termux/termux.properties",
            )

        cases = (
            ("conflict", setup_conflict,
             "ALLOW_EXTERNAL_APPS=CONFLICT"),
            ("duplicate", lambda: self.write_properties(
                "allow-external-apps = true\nallow-external-apps = true\n"),
             "ALLOW_EXTERNAL_APPS=DUPLICATE"),
            ("invalid", lambda: self.write_properties(
                "allow-external-apps = maybe\n"),
             "ALLOW_EXTERNAL_APPS=INVALID"),
        )
        for name, setup, expected in cases:
            with self.subTest(case=name):
                for path in (
                    self.home / ".termux" / "termux.properties",
                    self.home / ".config" / "termux" / "termux.properties",
                ):
                    if path.exists():
                        path.unlink()
                setup()
                code, text, _, _ = self.run_inventory()
                self.assertEqual(code, 1)
                self.assertIn(expected, text)
                self.assertIn("RESULT=INCOMPLETE", text)
                self.assertNotIn("RESULT=PASS", text)
                self.assertNotIn("INVENTORY=PASS", text)

    def test_false_allow_external_apps_is_incomplete(self):
        self.write_properties("allow-external-apps = false\n")
        code, text, _, _ = self.run_inventory()
        self.assertEqual(code, 1)
        self.assertIn("ALLOW_EXTERNAL_APPS=FALSE", text)
        self.assertIn("RESULT=INCOMPLETE", text)
        self.assertNotIn("RESULT=PASS", text)

    def test_token_or_keyring_unavailable_fails_without_pass_or_token(self):
        self.write_properties("allow-external-apps = true\n")
        code, text, _, _ = self.run_inventory(
            token_side_effect=RuntimeError("GITHUB_CLI_SECURE_KEYRING_REQUIRED"),
        )
        self.assertEqual(code, 1)
        self.assertIn("PACKAGE_GH=INSTALLED", text)
        self.assertIn("GH_VERSION=2.108.0", text)
        self.assertIn("INVENTORY=PASS", text)
        self.assertIn("RESULT=PASS", text)
        self.assertIn("ISSUE_112_REPORT=FAILED", text)
        self.assertIn("REPORT_DELIVERY=FAILED", text)
        self.assertIn("GITHUB_CLI_SECURE_KEYRING_REQUIRED", text)
        self.assertIn("ISSUE_112_REPORT_VERIFIED=NO", text)
        self.assertNotIn(TOKEN, text)

    def test_network_http_and_invalid_responses_fail_without_pass_or_token(self):
        self.write_properties("allow-external-apps = true\n")
        cases = (
            ("network", url_error(), "REASON=RuntimeError:GITHUB_CONNECTION_FAILED"),
            ("http500", http_error(500), "REASON=RuntimeError:GITHUB_HTTP_500"),
            ("redirect", http_error(302), "REASON=RuntimeError:GITHUB_HTTP_302"),
            ("invalid_json", FakeResponse(raw=b"<html>"),
             "REASON=RuntimeError:GITHUB_RESPONSE_INVALID"),
        )
        for name, outcome, expected in cases:
            with self.subTest(case=name):
                code, text, seen, _ = self.run_inventory(outcome=outcome)
                self.assertEqual(code, 1)
                self.assertIn("PACKAGE_GH=INSTALLED", text)
                self.assertIn("INVENTORY=PASS", text)
                self.assertIn(expected, text)
                self.assertIn("ISSUE_112_REPORT=FAILED", text)
                self.assertIn("ISSUE_112_REPORT_VERIFIED=NO", text)
                self.assertNotIn(TOKEN, text)
                self.assertEqual(len(seen), 1)
                self.assertNotIn(TOKEN, seen[0].data.decode("utf-8"))

    def test_unverified_comment_fails_without_pass(self):
        self.write_properties("allow-external-apps = true\n")
        body = "unused"
        cases = (
            ("status200", FakeResponse(
                payload={"id": 1, "body": body, "user": {"login": OWNER}}, status=200)),
            ("bad_body", FakeResponse(
                payload={"id": 1, "body": body + "\nALT", "user": {"login": OWNER}})),
            ("bad_author", FakeResponse(
                payload={"id": 1, "body": body, "user": {"login": "other"}})),
            ("bool_id", FakeResponse(
                payload={"id": True, "body": body, "user": {"login": OWNER}})),
            ("zero_id", FakeResponse(
                payload={"id": 0, "body": body, "user": {"login": OWNER}})),
        )

        for name, outcome in cases:
            with self.subTest(case=name):
                def responder(request, outcome=outcome):
                    sent = json.loads(request.data.decode("utf-8"))["body"]
                    if name == "bad_body":
                        outcome._payload["body"] = sent + "\nALT"
                    else:
                        outcome._payload["body"] = sent
                    return outcome

                code, text, _, _ = self.run_inventory(outcome=responder)
                self.assertEqual(code, 1)
                self.assertIn("REASON=RuntimeError:GITHUB_REPORT_NOT_VERIFIED", text)
                self.assertIn("INVENTORY=PASS", text)
                self.assertIn("REPORT_DELIVERY=FAILED", text)
                self.assertIn("ISSUE_112_REPORT_VERIFIED=NO", text)
                self.assertNotIn(TOKEN, text)

    def test_script_is_static_read_only_and_never_prints_tokens(self):
        source = SOURCE.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(SOURCE))
        self.assertIn('ISSUE = 112', source)
        self.assertIn('MODE=READ_ONLY', source)
        self.assertIn('TOKEN_PRINTED=NO', source)
        self.assertIn("fresh_github_token(no_refresh=True)", source)
        self.assertIn("status != 201", source)
        self.assertIn('data.get("body") != body', source)
        self.assertIn('data["user"].get("login") != OWNER', source)
        self.assertNotIn("--show-token", source)
        self.assertNotIn("print(token)", source)
        self.assertNotIn("Popen", source)
        for forbidden in (
            "write_text(", "write_bytes(", "unlink(", "rename(", "chmod(",
            '"pkg", "install"', '"apt"', ".config/gh", "hosts.yml",
        ):
            self.assertNotIn(forbidden, source)
        run_calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "run"
        ]
        self.assertEqual(len(run_calls), 1)
        self.assertIn("timeout=", ast.get_source_segment(source, run_calls[0]))


if __name__ == "__main__":
    unittest.main()
