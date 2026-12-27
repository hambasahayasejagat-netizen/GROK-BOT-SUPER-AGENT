import ast
import base64
import inspect
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "bridge_v3_supervisor.py"
LAUNCHER = ROOT / "scripts" / "start_bridge_v3_managed.sh"

# Keep this module importable on main before V3 source is integrated.
if SOURCE.is_file():
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import bridge_v3_supervisor as supervisor
    import start_bridge_v3_managed as managed_start
    import stop_bridge_v3_managed as managed_stop
else:
    supervisor = None
    managed_start = None
    managed_stop = None


@unittest.skipUnless(SOURCE.is_file(), "Bridge V3 supervisor is not present on this branch")


class BridgeV3SupervisorTests(unittest.TestCase):
    def test_child_environment_strips_all_token_overrides(self):
        env = supervisor.monitor_environment({
            "PATH": "/bin",
            "HOME": "/home/test",
            "GH_CONFIG_DIR": "/private/gh",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/dbus",
            "GH_TOKEN": "must-not-copy",
            "GITHUB_TOKEN": "must-not-copy",
            "GH_ENTERPRISE_TOKEN": "must-not-copy",
            "GH_HOST": "must-not-copy",
        })
        self.assertEqual(env["BRIDGE_GITHUB_AUTH_MODE"], "gh_cli_refresh")
        self.assertEqual(env["PATH"], "/bin")
        self.assertEqual(env["GH_CONFIG_DIR"], "/private/gh")
        self.assertEqual(env["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/tmp/dbus")
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GH_HOST"):
            self.assertNotIn(key, env)

    def test_supervisor_is_foreground_owner_not_a_detached_daemon(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        calls = [
            node for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "popen_factory"
        ]
        self.assertEqual(len(calls), 1)
        keywords = {item.arg for item in calls[0].keywords}
        self.assertIn("close_fds", keywords)
        self.assertNotIn("start_new_session", keywords)
        self.assertNotIn("preexec_fn", keywords)

    def test_managed_launcher_targets_only_v3_supervisor(self):
        source = LAUNCHER.read_text(encoding="utf-8")
        request_source = (ROOT / "scripts" / "start_bridge_v3_managed.py").read_text(encoding="utf-8")
        self.assertIn('"--es", "com.termux.RUN_COMMAND_RUNNER", "app-shell"', request_source)
        self.assertIn('"--ez", "com.termux.RUN_COMMAND_BACKGROUND", "true"', request_source)
        self.assertIn("bridge_v3_supervisor.py", request_source)
        self.assertNotIn("start-grok-bridge", source + request_source)
        self.assertNotIn("bridge_agent_v2", source + request_source)
        self.assertIn("V2_LAUNCHER=UNTOUCHED", request_source)
        self.assertIn("_post_report", request_source)
        self.assertIn("fresh_github_token()", request_source)

    def test_run_command_requires_explicit_termux_property(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = home / ".termux"
            config.mkdir()
            (config / "termux.properties").write_text(
                "allow-external-apps = true\n", encoding="utf-8"
            )
            with patch.object(Path, "home", return_value=home):
                self.assertTrue(managed_start._run_command_enabled())
            (config / "termux.properties").write_text(
                "allow-external-apps = false\n", encoding="utf-8"
            )
            with patch.object(Path, "home", return_value=home):
                self.assertFalse(managed_start._run_command_enabled())

    def test_stop_marker_is_consumed_and_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "stop"
            marker.write_bytes(b"STOP\n")
            with patch.object(supervisor, "STOP_REQUEST", marker), patch.object(supervisor, "STOP_LOCK", Path(directory) / "stop.lock"):
                self.assertTrue(supervisor._consume_stop_request())
                self.assertFalse(marker.exists())
                target = Path(directory) / "target"
                target.write_bytes(b"STOP\n")
                marker.symlink_to(target)
                with self.assertRaises(RuntimeError):
                    supervisor._consume_stop_request()


    def test_supervisor_clears_only_valid_stale_stop_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "stop"
            with patch.object(supervisor, "STOP_REQUEST", marker), patch.object(supervisor, "STOP_LOCK", Path(directory) / "stop.lock"):
                self.assertFalse(supervisor._clear_stale_stop_request())
                marker.write_bytes(b"STOP\n")
                self.assertTrue(supervisor._clear_stale_stop_request())
                self.assertFalse(marker.exists())
                marker.write_bytes(b"INVALID\\n")
                with self.assertRaisesRegex(RuntimeError, "V3_STOP_REQUEST_INVALID"):
                    supervisor._clear_stale_stop_request()
                self.assertTrue(marker.exists())


    def test_startup_cleanup_preserves_stop_marker_created_after_lock_acquisition(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "stop"
            lock = Path(directory) / "stop.lock"
            with patch.object(supervisor, "STOP_REQUEST", marker), patch.object(supervisor, "STOP_LOCK", lock):
                marker.write_bytes(b"STOP\n")
                self.assertFalse(supervisor._clear_stale_stop_request(started_ns=0))
                self.assertTrue(marker.exists())
                self.assertTrue(supervisor._consume_stop_request())
                self.assertFalse(marker.exists())

    def test_stop_request_rechecks_supervisor_under_shared_marker_guard(self):
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / "stop"
            lock = Path(directory) / "stop.lock"
            with (
                patch.object(managed_stop, "STOP_REQUEST", marker),
                patch.object(supervisor, "STOP_REQUEST", marker),
                patch.object(supervisor, "STOP_LOCK", lock),
                patch.object(managed_stop, "_supervisor_is_running", return_value=False),
            ):
                self.assertEqual(managed_stop._request_stop(), "NOT_RUNNING")
                self.assertFalse(marker.exists())

            with (
                patch.object(managed_stop, "STOP_REQUEST", marker),
                patch.object(supervisor, "STOP_REQUEST", marker),
                patch.object(supervisor, "STOP_LOCK", lock),
                patch.object(managed_stop, "_supervisor_is_running", return_value=True),
            ):
                self.assertEqual(managed_stop._request_stop(), "REQUESTED")
                self.assertEqual(marker.read_bytes(), b"STOP\n")
                self.assertTrue(supervisor._clear_stale_stop_request())
                self.assertFalse(marker.exists())

    def test_supervisor_rejects_nonfinite_and_future_heartbeats(self):
        with tempfile.TemporaryDirectory() as directory:
            health = Path(directory) / "health.json"
            with patch.object(supervisor, "HEALTH", health):
                health.write_text('{"updated_epoch": NaN}', encoding="utf-8")
                self.assertIsNone(supervisor._heartbeat_epoch())
                health.write_text(
                    '{"updated_epoch": ' + str(time.time() + 3600) + '}',
                    encoding="utf-8",
                )
                self.assertIsNone(supervisor._heartbeat_epoch())

    def test_supervisor_stops_child_if_heartbeat_is_lost_after_being_seen(self):
        class FakeChild:
            returncode = None
            terminated = False

            def poll(self):
                return self.returncode

            def terminate(self):
                self.terminated = True
                self.returncode = -15

            def wait(self, timeout=None):
                return self.returncode

            def kill(self):
                self.returncode = -9

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / "candidate.py"
            candidate.write_text("# test\\n", encoding="utf-8")
            child = FakeChild()
            with (
                patch.object(supervisor, "CANDIDATE", candidate),
                patch.object(supervisor, "LOG", root / "monitor.log"),
                patch.object(supervisor, "_consume_stop_request", return_value=False),
                patch.object(supervisor, "_heartbeat_epoch", side_effect=[1000.0, None]),
                patch.object(supervisor.time, "time", return_value=1000.0),
            ):
                result = supervisor._run_once(
                    popen_factory=lambda *args, **kwargs: child,
                    clock=lambda: 10.0,
                    sleep=lambda _: None,
                )
            self.assertEqual(result[1], "HEARTBEAT_INVALID")
            self.assertTrue(child.terminated)

    def test_supervisor_reaps_child_if_heartbeat_validation_raises(self):
        class FakeChild:
            returncode = None
            terminated = False

            def poll(self):
                return self.returncode

            def terminate(self):
                self.terminated = True
                self.returncode = -15

            def wait(self, timeout=None):
                return self.returncode

            def kill(self):
                self.returncode = -9

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            candidate = root / "candidate.py"
            candidate.write_text("# test\\n", encoding="utf-8")
            log = root / "monitor.log"
            child = FakeChild()
            with (
                patch.object(supervisor, "CANDIDATE", candidate),
                patch.object(supervisor, "LOG", log),
                patch.object(supervisor, "_heartbeat_epoch", side_effect=RuntimeError("bad health")),
            ):
                with self.assertRaises(RuntimeError):
                    supervisor._run_once(
                        popen_factory=lambda *args, **kwargs: child,
                        clock=lambda: 100.0,
                        sleep=lambda _: None,
                    )
            self.assertTrue(child.terminated)
    def test_managed_start_reports_early_environment_blocks(self):
        with (
            patch.dict(managed_start.os.environ, {}, clear=True),
            patch.object(managed_start, "_post_report", return_value=123) as report,
            patch("builtins.print"),
        ):
            self.assertEqual(managed_start.main(), 2)
            report.assert_called_once_with("REQUEST_BLOCKED", "ANDROID_ENVIRONMENT_NOT_DETECTED")

        with (
            patch.dict(managed_start.os.environ, {
                "ANDROID_ROOT": "/system", "PREFIX": "/data/data/not-termux"
            }, clear=True),
            patch.object(managed_start, "_post_report", return_value=124) as report,
            patch("builtins.print"),
        ):
            self.assertEqual(managed_start.main(), 2)
            report.assert_called_once_with("REQUEST_BLOCKED", "TERMUX_PREFIX_NOT_DETECTED")

    def test_managed_start_blocks_when_wake_lock_helper_is_missing(self):
        with (
            patch.dict(managed_start.os.environ, {
                "ANDROID_ROOT": "/system",
                "PREFIX": "/data/data/com.termux/files/usr",
            }),
            patch.object(managed_start, "_run_command_enabled", return_value=True),
            patch.object(
                managed_start.shutil, "which",
                side_effect=lambda name: "/system/bin/am" if name == "am" else None,
            ),
            patch.object(managed_start, "_post_report", return_value=125) as report,
            patch.object(managed_start.Path, "is_file", return_value=True),
            patch("builtins.print"),
        ):
            self.assertEqual(managed_start.main(), 2)
            report.assert_called_once_with(
                "REQUEST_BLOCKED", "TERMUX_WAKE_LOCK_HELPER_UNAVAILABLE"
            )

    def test_managed_start_passes_restricted_environment_to_am(self):
        captured = {}

        def fake_run(command, **kwargs):
            captured["command"] = command
            captured["env"] = kwargs.get("env")
            return type("Result", (), {"returncode": 0})()

        environment = {
            "ANDROID_ROOT": "/system",
            "ANDROID_DATA": "/data",
            "PREFIX": "/data/data/com.termux/files/usr",
            "PATH": "/bin",
            "HOME": "/home/test",
            "GH_TOKEN": "must-not-copy",
            "GITHUB_TOKEN": "must-not-copy",
            "GITHUB_ENTERPRISE_TOKEN": "must-not-copy",
            "GROQ_API_KEY": "must-not-copy",
        }
        with (
            patch.dict(managed_start.os.environ, environment, clear=True),
            patch.object(managed_start, "_run_command_enabled", return_value=True),
            patch.object(managed_start.shutil, "which", return_value="/system/bin/am"),
            patch.object(managed_start.Path, "is_file", return_value=True),
            patch.object(managed_start.subprocess, "run", side_effect=fake_run),
            patch.object(managed_start.bridge_v3_github_auth, "fresh_github_token", return_value="token"),
            patch.object(managed_start, "_post_report", return_value=126),
            patch("builtins.print"),
        ):
            self.assertEqual(managed_start.main(), 0)
        self.assertIn(
            ["--ez", "com.termux.RUN_COMMAND_BACKGROUND", "true"],
            [captured["command"][i:i + 3] for i in range(len(captured["command"]) - 2)],
        )
        for key in ("PATH", "HOME", "PREFIX", "ANDROID_ROOT", "ANDROID_DATA"):
            self.assertEqual(captured["env"][key], environment[key])
        for key in (
            "GH_TOKEN", "GITHUB_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GROQ_API_KEY"
        ):
            self.assertNotIn(key, captured["env"])

    def test_managed_start_requires_both_wake_lock_helpers(self):
        with (
            patch.dict(managed_start.os.environ, {
                "ANDROID_ROOT": "/system",
                "PREFIX": "/data/data/com.termux/files/usr",
            }),
            patch.object(managed_start, "_run_command_enabled", return_value=True),
            patch.object(
                managed_start.shutil, "which",
                side_effect=lambda name: (
                    "/system/bin/am" if name == "am"
                    else "/usr/bin/termux-wake-lock" if name == "termux-wake-lock"
                    else None
                ),
            ),
            patch.object(managed_start, "_post_report", return_value=125) as report,
            patch.object(managed_start.Path, "is_file", return_value=True),
            patch("builtins.print"),
        ):
            self.assertEqual(managed_start.main(), 2)
            report.assert_called_once_with(
                "REQUEST_BLOCKED", "TERMUX_WAKE_LOCK_HELPER_UNAVAILABLE"
            )

    def test_managed_start_blocks_before_submit_when_keyring_is_unavailable(self):
        with (
            patch.dict(managed_start.os.environ, {
                "ANDROID_ROOT": "/system",
                "PREFIX": "/data/data/com.termux/files/usr",
            }),
            patch.object(managed_start, "_run_command_enabled", return_value=True),
            patch.object(managed_start.shutil, "which", return_value="/usr/bin/helper"),
            patch.object(managed_start.Path, "is_file", return_value=True),
            patch.object(
                managed_start.bridge_v3_github_auth, "fresh_github_token",
                side_effect=RuntimeError("GITHUB_CLI_SECURE_KEYRING_REQUIRED"),
            ),
            patch.object(managed_start.subprocess, "run") as run,
            patch.object(managed_start, "_post_report", return_value=127) as report,
            patch("builtins.print"),
        ):
            self.assertEqual(managed_start.main(), 2)
            run.assert_not_called()
            report.assert_called_once_with(
                "REQUEST_BLOCKED", "GITHUB_CLI_KEYRING_UNAVAILABLE"
            )

    def test_managed_start_forwards_only_allowlisted_runtime_environment(self):
        captured = {}

        def fake_run(command, **kwargs):
            captured["command"] = command
            return type("Result", (), {"returncode": 0})()

        environment = {
            "ANDROID_ROOT": "/system",
            "ANDROID_DATA": "/data",
            "PREFIX": "/data/data/com.termux/files/usr",
            "PATH": "/bin",
            "HOME": "/home/test",
            "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/dbus,guid=abc",
            "GNOME_KEYRING_CONTROL": "/tmp/keyring-ctl",
            "BRIDGE_WORKSPACE_ROOT": "/home/test/workspace",
            "GH_TOKEN": "must-not-copy",
            "GROQ_API_KEY": "must-not-copy",
        }
        with (
            patch.dict(managed_start.os.environ, environment, clear=True),
            patch.object(managed_start, "_run_command_enabled", return_value=True),
            patch.object(managed_start.shutil, "which", return_value="/usr/bin/helper"),
            patch.object(managed_start.Path, "is_file", return_value=True),
            patch.object(managed_start.bridge_v3_github_auth, "fresh_github_token", return_value="token"),
            patch.object(managed_start.subprocess, "run", side_effect=fake_run),
            patch.object(managed_start, "_post_report", return_value=128),
            patch("builtins.print"),
        ):
            self.assertEqual(managed_start.main(), 0)
        arguments = captured["command"][captured["command"].index(
            "com.termux.RUN_COMMAND_ARGUMENTS"
        ) + 1]
        tokens = arguments.split(",")
        self.assertEqual(tokens[:2], ["-B", str(ROOT / "bridge_v3_supervisor.py")])
        self.assertNotIn("GH_TOKEN", arguments)
        self.assertNotIn("GROQ_API_KEY", arguments)
        forwarded = {
            tokens[i + 1].split("=", 1)[0]: base64.urlsafe_b64decode(
                tokens[i + 1].split("=", 1)[1].encode("ascii")
                + b"=" * (-len(tokens[i + 1].split("=", 1)[1]) % 4)
            ).decode("utf-8")
            for i in range(2, len(tokens), 2)
            if tokens[i] == "--runtime-env"
        }
        self.assertEqual(
            forwarded,
            {
                "DBUS_SESSION_BUS_ADDRESS": "unix:path=/tmp/dbus,guid=abc",
                "GNOME_KEYRING_CONTROL": "/tmp/keyring-ctl",
                "BRIDGE_WORKSPACE_ROOT": "/home/test/workspace",
            },
        )

    def test_supervisor_applies_only_allowlisted_runtime_arguments(self):
        encoded = base64.urlsafe_b64encode(b"unix:path=/tmp/dbus").decode("ascii")
        with patch.dict(supervisor.os.environ, {}, clear=True):
            supervisor._apply_runtime_arguments(
                ["--runtime-env", "DBUS_SESSION_BUS_ADDRESS=" + encoded]
            )
            self.assertEqual(
                supervisor.os.environ["DBUS_SESSION_BUS_ADDRESS"],
                "unix:path=/tmp/dbus",
            )
            with self.assertRaisesRegex(RuntimeError, "V3_RUNTIME_ENV_KEY_NOT_ALLOWED"):
                supervisor._apply_runtime_arguments(
                    ["--runtime-env", "GH_TOKEN=" + encoded]
                )
            with self.assertRaisesRegex(RuntimeError, "V3_RUNTIME_ENV_VALUE_INVALID"):
                supervisor._apply_runtime_arguments(
                    ["--runtime-env", "DBUS_SESSION_BUS_ADDRESS=not-base64!"]
                )

    def test_managed_helpers_fail_when_issue_report_fails(self):
        with (
            patch.dict(managed_start.os.environ, {
                "ANDROID_ROOT": "/system", "PREFIX": "/data/data/com.termux/files/usr"
            }),
            patch.object(managed_start, "_run_command_enabled", return_value=True),
            patch.object(managed_start, "shutil") as shutil_mock,
            patch.object(managed_start.subprocess, "run", return_value=type(
                "Result", (), {"returncode": 0}
            )()),
            patch.object(managed_start.bridge_v3_github_auth, "fresh_github_token", return_value="token"),
            patch.object(managed_start, "_post_report", side_effect=RuntimeError("offline")),
            patch("builtins.print"),
        ):
            shutil_mock.which.return_value = "/system/bin/am"
            with patch.object(managed_start.Path, "is_file", return_value=True):
                self.assertEqual(managed_start.main(), 1)

        with (
            patch.object(managed_stop, "_supervisor_is_running", return_value=True),
            patch.object(managed_stop, "_request_stop", return_value="REQUESTED"),
            patch.object(managed_stop, "_report", side_effect=RuntimeError("offline")),
            patch("builtins.print"),
        ):
            self.assertEqual(managed_stop.main(), 1)

    def test_stop_helper_never_stops_termux_globally(self):
        source = (ROOT / "scripts" / "stop_bridge_v3_managed.py").read_text(encoding="utf-8")
        self.assertIn("V3_SUPERVISOR_ONLY", source)
        self.assertIn("_request_stop()", source)
        self.assertNotIn("service_stop", source)
        self.assertNotIn("force-stop", source)
        self.assertNotIn("killAllTermuxExecutionCommands", source)

    def test_supervisor_uses_monotonic_clock_for_elapsed_time(self):
        default_clock = inspect.signature(supervisor.supervise).parameters["clock"].default
        self.assertIs(default_clock, time.monotonic)

    def test_wake_lock_helper_requires_supported_termux_command(self):
        with patch.object(supervisor.shutil, "which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "TERMUX_WAKE_LOCK_COMMAND_UNAVAILABLE"):
                supervisor._run_wake_lock("termux-wake-lock")

    def test_wake_lock_helper_checks_command_result(self):
        with (
            patch.object(supervisor.shutil, "which", return_value="/usr/bin/termux-wake-lock"),
            patch.object(supervisor.subprocess, "run", return_value=type(
                "Result", (), {"returncode": 0}
            )()) as run,
        ):
            supervisor._run_wake_lock("termux-wake-lock")
            self.assertEqual(run.call_args.args[0], ["/usr/bin/termux-wake-lock"])
            self.assertTrue(run.call_args.kwargs["check"] is False)
            self.assertEqual(run.call_args.kwargs["timeout"], 10)

    def test_main_holds_and_releases_wake_lock_around_supervisor(self):
        calls = []
        with (
            patch.dict(supervisor.os.environ, {
                "ANDROID_ROOT": "/system",
                "PREFIX": "/data/data/com.termux/files/usr",
            }, clear=True),
            patch.object(supervisor, "_run_wake_lock", side_effect=lambda name: calls.append(name)),
            patch.object(supervisor, "supervise", return_value=0),
            patch.object(supervisor.signal, "signal"),
            patch("builtins.print"),
        ):
            self.assertEqual(supervisor.main(), 0)
        self.assertEqual(calls, ["termux-wake-lock", "termux-wake-unlock"])

    def test_main_fails_closed_when_wake_lock_is_unavailable(self):
        with (
            patch.dict(supervisor.os.environ, {
                "ANDROID_ROOT": "/system",
                "PREFIX": "/data/data/com.termux/files/usr",
            }, clear=True),
            patch.object(supervisor, "_run_wake_lock", side_effect=RuntimeError(
                "TERMUX_WAKE_LOCK_COMMAND_UNAVAILABLE"
            )),
            patch.object(supervisor, "supervise") as run_supervisor,
            patch.object(supervisor.signal, "signal"),
            patch("builtins.print"),
        ):
            self.assertEqual(supervisor.main(), 1)
        run_supervisor.assert_not_called()

    def test_restart_budget_is_bounded(self):
        self.assertEqual(supervisor.MAX_RESTARTS, 3)
        self.assertLessEqual(supervisor.HEARTBEAT_STALE_SECONDS, 180)

    def test_supervisor_stops_after_restart_budget(self):
        supervisor._STOP.clear()
        with (
            patch.object(supervisor, "_acquire_lock", return_value=object()),
            patch.object(supervisor.os, "close"),
            patch.object(
                supervisor, "_run_once",
                side_effect=[(1, "CHILD_EXITED")] * (supervisor.MAX_RESTARTS + 1),
            ),
            patch.object(supervisor.time, "sleep"),
        ):
            result = supervisor.supervise()
        self.assertEqual(result, 1)
        supervisor._STOP.clear()

    def test_stop_request_prevents_monitor_restart(self):
        supervisor._STOP.set()
        with (
            patch.object(supervisor, "_acquire_lock", return_value=object()),
            patch.object(supervisor.os, "close"),
            patch.object(supervisor, "_run_once") as run_once,
        ):
            result = supervisor.supervise()
        self.assertEqual(result, 0)
        run_once.assert_not_called()
        supervisor._STOP.clear()


if __name__ == "__main__":
    unittest.main()
