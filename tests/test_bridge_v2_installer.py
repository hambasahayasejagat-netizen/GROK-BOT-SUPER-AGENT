"""Regression tests for safe Bridge V2 installer filesystem operations."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_v2_install as installer


class InstallerFilesystemTests(unittest.TestCase):
    def test_startup_check_ignores_stale_log_markers(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "bridge_v2.log"
            log.write_text("Polling GitHub setiap 30 detik\\n", encoding="utf-8")
            offset = log.stat().st_size
            with log.open("a", encoding="utf-8") as stream:
                stream.write("new process initializing\\n")

            recent = installer._read_log_since(log, offset)

            self.assertNotIn("Polling GitHub setiap", recent)
            self.assertIn("new process initializing", recent)

    def test_startup_check_reads_marker_written_by_new_process(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "bridge_v2.log"
            log.write_text("old log content\\n", encoding="utf-8")
            offset = log.stat().st_size
            with log.open("a", encoding="utf-8") as stream:
                stream.write("Polling GitHub setiap 30 detik\\n")

            recent = installer._read_log_since(log, offset)

            self.assertIn("Polling GitHub setiap", recent)

    def test_installer_payload_ref_is_the_reviewed_runtime_source_commit(self):
        # Keep fetched Bridge payloads pinned to the exact source tree reviewed by CI.
        self.assertEqual(
            installer.INSTALL_REF,
            "5626ca3285a2daa0dadb280a53954a1344306d40",
        )

    def test_exclusive_writer_never_follows_existing_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            victim = root / "victim.txt"
            victim.write_text("untouched", encoding="utf-8")
            link = root / "target.install-tmp"
            link.symlink_to(victim)

            with self.assertRaises(FileExistsError):
                installer._write_new_file(link, b"attacker")

            self.assertEqual(victim.read_text(encoding="utf-8"), "untouched")
            self.assertTrue(link.is_symlink())

    def test_atomic_replace_rejects_preexisting_temp_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target.py"
            target.write_text("old", encoding="utf-8")
            victim = root / "victim.txt"
            victim.write_text("safe", encoding="utf-8")
            (root / "target.py.install-tmp").symlink_to(victim)

            with self.assertRaises(FileExistsError):
                installer._atomic_replace(target, b"new", 0o600)

            self.assertEqual(target.read_text(encoding="utf-8"), "old")
            self.assertEqual(victim.read_text(encoding="utf-8"), "safe")

    def test_atomic_replace_writes_regular_file_and_preserves_requested_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target.py"
            installer._atomic_replace(target, b"new-content", 0o640)

            self.assertEqual(target.read_bytes(), b"new-content")
            self.assertEqual(target.stat().st_mode & 0o777, 0o640)
            self.assertFalse((target.parent / "target.py.install-tmp").exists())

    def test_backup_rejects_symlink_source_without_reading_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backup = root / "backup"
            backup.mkdir()
            victim = root / "secret"
            victim.write_text("secret", encoding="utf-8")
            (root / "bridge_agent_v2.py").symlink_to(victim)

            with self.assertRaises(OSError):
                installer._backup_existing(root, backup, "bridge_agent_v2.py")

            self.assertFalse((backup / "bridge_agent_v2.py").exists())
            self.assertEqual(victim.read_text(encoding="utf-8"), "secret")

    def test_backup_copies_regular_file_into_private_exclusive_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backup = root / "backup"
            backup.mkdir()
            source = root / "bridge_agent_v2.py"
            source.write_bytes(b"preserve-me")
            source.chmod(0o640)

            self.assertTrue(installer._backup_existing(root, backup, source.name))
            saved = backup / source.name
            self.assertEqual(saved.read_bytes(), b"preserve-me")
            self.assertEqual(saved.stat().st_mode & 0o777, 0o640)

    def test_backup_directory_rejects_symlink_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            elsewhere = root / "elsewhere"
            elsewhere.mkdir()
            (root / "bridge_v2_install_backups").symlink_to(elsewhere, target_is_directory=True)

            with self.assertRaises(RuntimeError):
                installer._make_backup_dir(root)

            self.assertEqual(list(elsewhere.iterdir()), [])

    def test_restore_replaces_files_and_removes_only_new_regular_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backup = root / "backup"
            backup.mkdir()
            (backup / "bridge_agent_v2.py").write_bytes(b"old bridge")
            (backup / "bridge_agent_v2.py").chmod(0o640)
            (root / "bridge_agent_v2.py").write_bytes(b"new bridge")
            (root / "bridge_agent_v2.py").chmod(0o600)
            (root / "bridge_update.py").write_bytes(b"new only")

            with patch.object(installer, "SOURCES", {
                "candidate.py": "bridge_agent_v2.py",
                "update.py": "bridge_update.py",
            }):
                installer.restore(backup, root)

            self.assertEqual((root / "bridge_agent_v2.py").read_bytes(), b"old bridge")
            self.assertEqual((root / "bridge_agent_v2.py").stat().st_mode & 0o777, 0o640)
            self.assertFalse((root / "bridge_update.py").exists())



    @patch.object(installer.urllib.request, "urlopen")
    @patch.object(installer, "dotenv_values", return_value={"GITHUB_TOKEN": "test-token"})
    def test_fetches_reviewed_files_through_authenticated_github_api(self, dotenv_mock, urlopen_mock):
        import base64
        import json
        from unittest.mock import MagicMock

        def response_for(request, timeout):
            source = request.full_url.split("/contents/", 1)[1].split("?", 1)[0]
            decoded = __import__("urllib.parse", fromlist=["unquote"]).unquote(source)
            content = b"runtime_preflight" if decoded == "bridge_agent_v2_stage68C_candidate.py" else b"# reviewed"
            payload = {
                "encoding": "base64",
                "content": base64.b64encode(content).decode("ascii"),
            }
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
            return response

        urlopen_mock.side_effect = response_for
        payloads = installer.fetch_install_payloads(Path("/repo"))

        self.assertIn(b"runtime_preflight", payloads["bridge_agent_v2.py"])
        self.assertEqual(len(payloads), len(installer.SOURCES))
        self.assertEqual(urlopen_mock.call_count, len(installer.SOURCES))
        first_request = urlopen_mock.call_args_list[0].args[0]
        self.assertEqual(first_request.get_header("Authorization"), "Bearer test-token")
        from urllib.parse import parse_qs, urlsplit
        self.assertEqual(
            parse_qs(urlsplit(first_request.full_url).query)["ref"],
            [installer.INSTALL_REF],
        )
        self.assertRegex(installer.INSTALL_REF, r"^[0-9a-f]{40}$")
        dotenv_mock.assert_called_once()

    @patch.object(installer.urllib.request, "urlopen")
    @patch.object(installer, "dotenv_values", return_value={"GITHUB_TOKEN": "test-token"})
    def test_rejects_source_without_runtime_action(self, dotenv_mock, urlopen_mock):
        import base64
        import json
        from unittest.mock import MagicMock

        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            "encoding": "base64",
            "content": base64.b64encode(b"# stale source").decode("ascii"),
        }).encode()
        urlopen_mock.return_value = response

        with self.assertRaisesRegex(RuntimeError, "runtime_preflight"):
            installer.fetch_install_payloads(Path("/repo"))

    @patch.object(installer, "dotenv_values", return_value={})
    def test_requires_local_github_token(self, dotenv_mock):
        with self.assertRaisesRegex(RuntimeError, "GITHUB_TOKEN"):
            installer.fetch_install_payloads(Path("/repo"))


    @patch.object(installer.subprocess, "run")
    def test_bridge_preflight_does_not_require_app_pillow_or_flask_health(self, run_mock):
        from subprocess import CompletedProcess
        run_mock.return_value = CompletedProcess(
            args=[], returncode=0,
            stdout="BRIDGE_RUNTIME_RESULT: PASS\\n",
            stderr="",
        )
        result = installer.validate_bridge_runtime(Path("/repo"))
        self.assertIn("BRIDGE_RUNTIME_RESULT: PASS", result)
        command = run_mock.call_args.args[0][-1]
        self.assertIn("import requests, dotenv", command)
        self.assertNotIn("runtime_preflight(", command)
        self.assertNotIn("Pillow", command)
        self.assertNotIn("127.0.0.1:5000", command)
        self.assertEqual(run_mock.call_count, 1)
        self.assertTrue(run_mock.call_args.kwargs["check"])

    @patch.object(installer.subprocess, "run")
    def test_bridge_preflight_rejects_missing_bridge_dependencies(self, run_mock):
        from subprocess import CalledProcessError
        run_mock.side_effect = CalledProcessError(1, ["python", "-c"])
        with self.assertRaises(CalledProcessError):
            installer.validate_bridge_runtime(Path("/repo"))

    def test_duplicate_bridge_instances_remain_visible_to_preflight(self):
        root = Path("/repo")
        command = (
            b"python" + bytes((0,))
            + b"/repo/bridge_agent_v2.py" + bytes((0,))
        )
        scripts = installer._bridge_scripts_from_processes(
            [(command, root), (command, root)],
            root,
        )
        self.assertEqual(
            scripts,
            ["bridge_agent_v2.py", "bridge_agent_v2.py"],
        )

    def test_process_identity_accepts_absolute_bridge_script_path(self):
        root = Path("/data/data/com.termux/files/home/GROK-BOT-SUPER-AGENT")
        name = installer._bridge_script_name(
            b"python" + bytes((0,)) + str(root / "bridge_agent_v2.py").encode() + bytes((0,)),
            root,
            root,
        )
        self.assertEqual(name, "bridge_agent_v2.py")

    def test_process_identity_accepts_absolute_bridge_path_from_other_working_directory(self):
        root = Path("/repo")
        self.assertEqual(
            installer._bridge_script_name(
                b"python" + bytes((0,)) + b"/repo/bridge_agent_v2.py" + bytes((0,)),
                Path("/other"),
                root,
            ),
            "bridge_agent_v2.py",
        )

    def test_process_identity_rejects_relative_script_from_other_working_directory(self):
        root = Path("/repo")
        self.assertIsNone(installer._bridge_script_name(
            b"python" + bytes((0,)) + b"bridge_agent_v2.py" + bytes((0,)),
            Path("/other"),
            root,
        ))
        self.assertIsNone(installer._bridge_script_name(
            b"python" + bytes((0,)) + b"/repo/worker.py" + bytes((0,)), root, root
        ))

if __name__ == "__main__":
    unittest.main()
