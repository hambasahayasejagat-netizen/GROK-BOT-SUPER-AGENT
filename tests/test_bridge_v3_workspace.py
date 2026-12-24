import os
import subprocess
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace

import bridge_v3_workspace as workspace


def _pipe_stream(data=b"", *, keep_writer=False):
    read_fd, write_fd = os.pipe()
    if data:
        os.write(write_fd, data)
    if not keep_writer:
        os.close(write_fd)
        write_fd = None
    return os.fdopen(read_fd, "rb", buffering=0), write_fd


class BridgeV3WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "src").mkdir()
        (self.root / "src" / "hello.py").write_text("alpha\nbeta needle\n", encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_list_and_read_are_scoped(self):
        listing = workspace.list_files(self.root)
        self.assertEqual([x["path"] for x in listing["items"]], ["src/hello.py"])
        result = workspace.read_file(self.root, "src/hello.py", offset=6, limit=4)
        self.assertEqual(result["content"], "beta")
        self.assertTrue(result["truncated"])

    def test_listing_fails_closed_when_an_entry_cannot_be_inspected(self):
        real_stat = os.stat

        def fail_src_entry(path, *args, **kwargs):
            if path == "src" and kwargs.get("dir_fd") is not None:
                raise PermissionError("simulated concurrent/inaccessible entry")
            return real_stat(path, *args, **kwargs)

        with patch("bridge_v3_workspace.os.stat", side_effect=fail_src_entry):
            with self.assertRaisesRegex(
                workspace.WorkspaceError, "tidak dapat diperiksa"
            ):
                workspace.list_files(self.root)

    def test_search_fails_closed_when_a_file_cannot_be_read(self):
        def fail_read(*args, **kwargs):
            raise workspace.WorkspaceError("simulated concurrent file replacement")

        with patch("bridge_v3_workspace._regular_bytes_beneath", side_effect=fail_read):
            with self.assertRaisesRegex(
                workspace.WorkspaceError, "tidak dapat dibaca saat pencarian"
            ):
                workspace.search_text(self.root, "needle")

    def test_search_and_hash(self):
        found = workspace.search_text(self.root, "needle")
        self.assertEqual(found["results"][0]["path"], "src/hello.py")
        digest = workspace.file_hash(self.root, "src/hello.py")
        self.assertEqual(len(digest["sha256"]), 64)

    def test_path_traversal_and_absolute_path_rejected(self):
        with self.assertRaises(workspace.WorkspaceError):
            workspace.read_file(self.root, "../outside.txt")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.read_file(self.root, str(self.root / "src" / "hello.py"))

    def test_symlink_rejected(self):
        outside = self.root.parent / (self.root.name + "-outside.txt")
        outside.write_text("secret", encoding="utf-8")
        try:
            (self.root / "escape.txt").symlink_to(outside)
            with self.assertRaises(workspace.WorkspaceError):
                workspace.read_file(self.root, "escape.txt")
        finally:
            outside.unlink(missing_ok=True)

    def test_sensitive_and_build_directories_are_not_listed_or_readable(self):
        (self.root / ".env").write_text("DO_NOT_READ=1", encoding="utf-8")
        (self.root / "signing.jks").write_bytes(b"private")
        (self.root / "build").mkdir()
        (self.root / "build" / "output.txt").write_text("ignored", encoding="utf-8")
        paths = [x["path"] for x in workspace.list_files(self.root)["items"]]
        self.assertNotIn(".env", paths)
        self.assertNotIn("signing.jks", paths)
        self.assertFalse(any(path.startswith("build/") for path in paths))
        with self.assertRaises(workspace.WorkspaceError):
            workspace.read_file(self.root, ".env")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.file_hash(self.root, "signing.jks")

    def test_sensitive_filename_matching_is_case_insensitive(self):
        for filename in (".ENV", ".NPMRC", "Credentials.JSON", "signing.PEM"):
            with self.subTest(filename=filename):
                (self.root / filename).write_text("secret", encoding="utf-8")
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.read_file(self.root, filename)
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.file_hash(self.root, filename)
        listed = [item["path"] for item in workspace.list_files(self.root)["items"]]
        self.assertFalse(any(name.casefold() in {".env", ".npmrc", "credentials.json", "signing.pem"} for name in listed))

    def test_common_credential_files_and_key_material_are_blocked(self):
        filenames = (
            ".netrc", ".git-credentials", "gradle.properties",
            "id_rsa", "id_ed25519", "service-account.json",
            "google-credentials.json", "signing.CRT", "certificate.DER",
            "backup.KDBX", "profile.mobileprovision",
        )
        for filename in filenames:
            with self.subTest(filename=filename):
                (self.root / filename).write_text("secret", encoding="utf-8")
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.read_file(self.root, filename)
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.file_hash(self.root, filename)
        listed = [item["path"] for item in workspace.list_files(self.root)["items"]]
        self.assertFalse(any(name in listed for name in filenames))

    def test_common_credential_directories_are_not_traversed(self):
        for dirname in (".SSH", ".AWS", ".DOCKER", ".GNUPG", "Credentials", "Secrets"):
            folder = self.root / dirname
            folder.mkdir()
            (folder / "token.txt").write_text("secret", encoding="utf-8")
        listing = workspace.list_files(self.root)
        self.assertFalse(any(
            any(part.casefold() in workspace.SKIP_DIRS_CASEFOLD for part in Path(item["path"]).parts)
            for item in listing["items"]
        ))
        for dirname in (".SSH", ".AWS", ".DOCKER", ".GNUPG", "Credentials", "Secrets"):
            with self.subTest(dirname=dirname):
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.read_file(self.root, f"{dirname}/token.txt")

    def test_excluded_directories_are_blocked_even_when_requested_directly(self):
        git_dir = self.root / ".git"
        git_dir.mkdir()
        (git_dir / "config").write_text(
            "[remote \"origin\"]\\nurl = https://user:token@example.invalid/repo.git\\n",
            encoding="utf-8",
        )
        gradle_dir = self.root / ".gradle"
        gradle_dir.mkdir()
        (gradle_dir / "credentials.bin").write_bytes(b"private")
        for path in (".git", ".git/config", ".gradle", ".gradle/credentials.bin"):
            with self.subTest(path=path):
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.list_files(self.root, path) if path in {".git", ".gradle"} else workspace.read_file(self.root, path)
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.file_hash(self.root, path)
                with self.assertRaises(workspace.WorkspaceError):
                    workspace.search_text(self.root, "token", path)

    def test_task_execution_is_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(workspace.WorkspaceError):
                workspace.run_task(self.root, "python_tests", timeout=30)

    def test_unknown_task_and_invalid_timeout_rejected(self):
        with self.assertRaises(workspace.WorkspaceError):
            workspace.run_task(self.root, "arbitrary_shell")
        with self.assertRaises(workspace.WorkspaceError):
            workspace.run_task(self.root, "python_tests", timeout=9999)

    @patch("bridge_v3_workspace.subprocess.Popen")
    def test_task_execution_remains_disabled_even_with_legacy_opt_in(self, popen):
        with patch.dict(os.environ, {"BRIDGE_WORKSPACE_ALLOW_TASK_EXECUTION": "1"}):
            with self.assertRaisesRegex(
                workspace.WorkspaceError, "Eksekusi task lokal dinonaktifkan"
            ):
                workspace.run_task(self.root, "python_tests", timeout=30)
        popen.assert_not_called()

    @patch("bridge_v3_workspace.subprocess.Popen")
    def test_task_output_is_not_streamed_when_execution_is_disabled(self, popen):
        with patch.object(workspace, "MAX_OUTPUT_BYTES", 16):
            with self.assertRaises(workspace.WorkspaceError):
                workspace.run_task(self.root, "python_tests", timeout=30)
        popen.assert_not_called()

    @patch("bridge_v3_workspace.subprocess.Popen")
    def test_task_execution_never_spawns_local_process(self, popen):
        with self.assertRaises(workspace.WorkspaceError):
            workspace.run_task(self.root, "python_tests", timeout=30)
        popen.assert_not_called()

    def test_listing_and_search_do_not_follow_symlink_directories(self):
        outside = self.root.parent / (self.root.name + "-walk-outside")
        outside.mkdir()
        try:
            (outside / "secret.txt").write_text("needle secret", encoding="utf-8")
            (self.root / "linked-dir").symlink_to(outside, target_is_directory=True)
            listed = workspace.list_files(self.root)
            self.assertFalse(any(item["path"].startswith("linked-dir/") for item in listed["items"]))
            searched = workspace.search_text(self.root, "needle")
            self.assertFalse(any(item["path"].startswith("linked-dir/") for item in searched["results"]))
        finally:
            (outside / "secret.txt").unlink(missing_ok=True)
            outside.rmdir()

    def test_fd_relative_reader_rejects_symlink_components(self):
        outside = self.root.parent / (self.root.name + "-fd-outside")
        outside.mkdir()
        try:
            (outside / "secret.txt").write_text("secret", encoding="utf-8")
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(workspace.WorkspaceError):
                workspace._regular_bytes_beneath(self.root, "linked/secret.txt", 100)
        finally:
            (outside / "secret.txt").unlink(missing_ok=True)
            outside.rmdir()

    def test_nested_symlink_directory_is_rejected(self):
        outside = self.root.parent / (self.root.name + "-outside-dir")
        outside.mkdir()
        try:
            (outside / "secret.txt").write_text("secret", encoding="utf-8")
            (self.root / "linked").symlink_to(outside, target_is_directory=True)
            with self.assertRaises(workspace.WorkspaceError):
                workspace.read_file(self.root, "linked/secret.txt")
        finally:
            (outside / "secret.txt").unlink(missing_ok=True)
            outside.rmdir()

    def test_listing_and_search_stream_directory_entries(self):
        with patch("bridge_v3_workspace.os.listdir", side_effect=AssertionError("unbounded listdir")):
            listed = workspace.list_files(self.root)
            searched = workspace.search_text(self.root, "needle")
        self.assertTrue(any(item["path"] == "src/hello.py" for item in listed["items"]))
        self.assertTrue(any(item["path"] == "src/hello.py" for item in searched["results"]))

    def test_listing_and_search_bound_total_directory_entries_including_symlinks(self):
        outside = self.root.parent / (self.root.name + "-entry-cap-outside")
        outside.mkdir()
        try:
            for index in range(12):
                (self.root / f"link-{index:02}.txt").symlink_to(outside / "missing.txt")
            with patch.object(workspace, "MAX_DIRECTORY_ENTRIES_VISITED", 5):
                listed = workspace.list_files(self.root)
                searched = workspace.search_text(self.root, "needle")
            self.assertTrue(listed["truncated"])
            self.assertTrue(searched["truncated"])
        finally:
            outside.rmdir()

    def test_listing_has_a_hard_item_cap(self):
        for index in range(workspace.MAX_LIST_ITEMS + 5):
            (self.root / f"item-{index:03}.txt").write_text("x", encoding="utf-8")
        result = workspace.list_files(self.root)
        self.assertEqual(len(result["items"]), workspace.MAX_LIST_ITEMS)
        self.assertTrue(result["truncated"])


    def test_uppercase_excluded_directories_are_not_traversed(self):
        for dirname in (".GIT", ".GRADLE", "BUILD"):
            folder = self.root / dirname
            folder.mkdir()
            (folder / "hidden.txt").write_text("needle", encoding="utf-8")
        with patch.object(workspace, "MAX_LIST_DIRECTORIES", 2):
            listing = workspace.list_files(self.root)
        self.assertTrue(any(item["path"] == "src/hello.py" for item in listing["items"]))
        self.assertFalse(any(dirname.casefold() in item["path"].casefold() for item in listing["items"] for dirname in (".git", ".gradle", "build")))
        with patch.object(workspace, "MAX_SEARCH_DIRECTORIES", 2):
            found = workspace.search_text(self.root, "needle")
        self.assertTrue(any(item["path"] == "src/hello.py" for item in found["results"]))

    def test_listing_enforces_directory_traversal_cap(self):
        current = self.root
        for index in range(4):
            current = current / f"nested-{index}"
            current.mkdir()
        with patch.object(workspace, "MAX_LIST_DIRECTORIES", 2):
            result = workspace.list_files(self.root)
        self.assertTrue(result["truncated"])

    def test_search_scans_beyond_listing_display_cap(self):
        for index in range(workspace.MAX_LIST_ITEMS + 5):
            text = "needle" if index == workspace.MAX_LIST_ITEMS + 4 else "ordinary"
            (self.root / f"item-{index:03}.txt").write_text(text, encoding="utf-8")
        result = workspace.search_text(self.root, "needle")
        self.assertTrue(any(item["path"] == "item-104.txt" for item in result["results"]))
        self.assertGreaterEqual(result["files_scanned"], workspace.MAX_LIST_ITEMS + 5)

    def test_search_enforces_hard_file_scan_cap(self):
        for index in range(10):
            (self.root / f"scan-{index:02}.txt").write_text("ordinary", encoding="utf-8")
        with patch.object(workspace, "MAX_SEARCH_FILES", 5):
            result = workspace.search_text(self.root, "absent")
        self.assertTrue(result["truncated"])
        self.assertLessEqual(result["files_scanned"], 6)


    def test_search_enforces_hard_directory_scan_cap(self):
        current = self.root
        for index in range(5):
            current = current / f"empty-{index}"
            current.mkdir()
        with patch.object(workspace, "MAX_SEARCH_DIRECTORIES", 2):
            result = workspace.search_text(self.root, "absent")
        self.assertTrue(result["truncated"])

    def test_git_executable_resolution_ignores_inherited_path(self):
        runtime_bin = self.root / "runtime" / "bin"
        runtime_bin.mkdir(parents=True)
        interpreter = runtime_bin / "python"
        interpreter.write_text("", encoding="utf-8")
        git = runtime_bin / "git"
        git.write_text("#!/bin/sh\\nexit 0\\n", encoding="utf-8")
        git.chmod(0o755)
        hostile = self.root / "hostile"
        hostile.mkdir()
        (hostile / "git").write_text("not an executable", encoding="utf-8")
        with patch.object(workspace.sys, "executable", str(interpreter)):
            with patch.dict(os.environ, {"PATH": str(hostile)}):
                self.assertEqual(workspace._git_executable(), str(git.resolve()))

    @patch("bridge_v3_workspace.os.killpg")
    @patch("bridge_v3_workspace.subprocess.Popen")
    def test_git_status_output_is_bounded_during_streaming(self, popen, killpg):
        payload = b"x" * 64
        stdout, _ = _pipe_stream(payload)
        stderr, _ = _pipe_stream(payload)
        fake = SimpleNamespace(
            stdout=stdout, stderr=stderr,
            pid=4321, poll=lambda: 0, wait=lambda timeout=None: 0, returncode=0,
        )
        popen.return_value = fake
        with patch.dict(os.environ, {
            "PATH": str(self.root / "hostile"),
            "GIT_DIR": str(self.root / "outside.git"),
            "GIT_WORK_TREE": str(self.root / "outside"),
            "GIT_INDEX_FILE": str(self.root / "outside.index"),
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "core.fsmonitor",
            "GIT_CONFIG_VALUE_0": "true",
        }):
            with patch.object(workspace, "MAX_OUTPUT_BYTES", 16):
                result = workspace.git_status(self.root)
        self.assertEqual(len(result["stdout"].encode()), 16)
        self.assertEqual(len(result["stderr"].encode()), 16)
        self.assertTrue(result["stdout_truncated"])
        self.assertTrue(result["stderr_truncated"])
        args, kwargs = popen.call_args
        command = args[0]
        self.assertIsInstance(command, list)
        self.assertTrue(Path(command[0]).is_absolute())
        self.assertEqual(command[0], workspace._git_executable())
        self.assertIn("core.fsmonitor=false", command)
        self.assertIn("core.hooksPath=/dev/null", command)
        self.assertEqual(command[command.index("-C") + 1], str(self.root))
        self.assertEqual(kwargs["env"]["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(kwargs["env"]["GIT_CONFIG_GLOBAL"], os.devnull)
        self.assertEqual(kwargs["env"]["PATH"], str(Path(command[0]).parent))
        self.assertNotIn("GIT_DIR", kwargs["env"])
        self.assertNotIn("GIT_WORK_TREE", kwargs["env"])
        self.assertNotIn("GIT_INDEX_FILE", kwargs["env"])
        self.assertNotIn("GIT_CONFIG_COUNT", kwargs["env"])
        self.assertEqual(kwargs["env"]["LC_ALL"], "C")
        self.assertIs(kwargs["shell"], False)
        self.assertIs(kwargs["start_new_session"], True)
        killpg.assert_not_called()

    def test_kill_and_reap_never_uses_an_unbounded_wait(self):
        fake = SimpleNamespace(
            pid=1234,
            wait=Mock(side_effect=[
                subprocess.TimeoutExpired("test", 1),
                subprocess.TimeoutExpired("test", 0),
            ]),
            kill=Mock(),
            poll=Mock(return_value=None),
        )
        with patch("bridge_v3_workspace.os.killpg") as killpg:
            result = workspace._kill_and_reap(fake)
        killpg.assert_called_once_with(1234, workspace.signal.SIGKILL)
        fake.kill.assert_called_once_with()
        self.assertEqual(
            [call.kwargs.get("timeout") for call in fake.wait.call_args_list],
            [1, 0],
        )
        self.assertIsNone(result)

    @patch("bridge_v3_workspace.subprocess.Popen")
    def test_timeout_cleanup_reports_unreaped_process_without_blocking(self, popen):
        stdout, _ = _pipe_stream()
        stderr, _ = _pipe_stream()
        poll_values = iter([None, None, None])
        fake = SimpleNamespace(
            stdout=stdout, stderr=stderr, pid=1234,
            poll=lambda: next(poll_values, None),
            wait=Mock(side_effect=[
                subprocess.TimeoutExpired("test", 1),
                subprocess.TimeoutExpired("test", 0),
            ]),
            returncode=None, kill=Mock(),
        )
        popen.return_value = fake
        with patch("bridge_v3_workspace.os.killpg"):
            result = workspace._run_bounded_process(
                ["fixed-test-command"], self.root, 0, {"PATH": os.environ.get("PATH", "")}
            )
        self.assertTrue(result["timed_out"])
        self.assertFalse(result["process_reaped"])
        self.assertIsNone(result["exit_code"])
        self.assertEqual(
            [call.kwargs.get("timeout") for call in fake.wait.call_args_list],
            [1, 0],
        )

    @patch("bridge_v3_workspace.subprocess.Popen")
    def test_process_exit_does_not_wait_forever_for_inherited_pipe(self, popen):
        stdout, writer_fd = _pipe_stream(keep_writer=True)
        stderr, _ = _pipe_stream()
        fake = SimpleNamespace(
            stdout=stdout, stderr=stderr, pid=1234,
            poll=lambda: 0, wait=lambda timeout=None: 0,
            returncode=0, kill=lambda: None,
        )
        popen.return_value = fake
        started = time.monotonic()
        try:
            result = workspace._run_bounded_process(
                ["fixed-test-command"], self.root, 5, {"PATH": os.environ.get("PATH", "")}
            )
        finally:
            os.close(writer_fd)
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(result["exit_code"], 0)
        self.assertFalse(result["timed_out"])

    @patch("bridge_v3_workspace.os.killpg")
    @patch("bridge_v3_workspace.subprocess.Popen")
    def test_process_is_not_killed_when_it_closes_pipes_before_exit(self, popen, killpg):
        stdout, _ = _pipe_stream()
        stderr, _ = _pipe_stream()
        poll_values = iter([None, None, 0, 0])
        fake = SimpleNamespace(
            stdout=stdout, stderr=stderr, pid=1234,
            poll=lambda: next(poll_values, 0),
            wait=Mock(return_value=0), returncode=0, kill=Mock(),
        )
        popen.return_value = fake
        result = workspace._run_bounded_process(
            ["fixed-test-command"], self.root, 2, {"PATH": os.environ.get("PATH", "")}
        )
        self.assertEqual(result["exit_code"], 0)
        self.assertTrue(result["process_reaped"])
        self.assertFalse(result["timed_out"])
        killpg.assert_not_called()
        fake.kill.assert_not_called()

    def test_payload_dispatch_rejects_unknown_operation(self):
        with self.assertRaises(workspace.WorkspaceError):
            workspace.handle_workspace({"operation": "shell", "command": "id"}, self.root)


if __name__ == "__main__":
    unittest.main()
