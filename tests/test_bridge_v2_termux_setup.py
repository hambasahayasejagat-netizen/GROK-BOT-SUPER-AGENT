"""Tests for isolated V2 Termux environment preparation and smoke checks."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_v2_install as installer


class V2TermuxSetupTests(unittest.TestCase):
    def test_fresh_v2_source_creates_venv_and_installs_only_inside_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = root / "v2"
            app.mkdir()
            calls = []

            def fake_run(args, **kwargs):
                calls.append((args, kwargs))
                if args[1:3] == ["-m", "venv"]:
                    interpreter = Path(args[3]) / "bin" / "python"
                    interpreter.parent.mkdir(parents=True)
                    interpreter.write_text("# test interpreter", encoding="utf-8")
                return subprocess.CompletedProcess(args, 0, "", "")

            with patch.dict("os.environ", {
                "GITHUB_TOKEN": "must-not-pass",
                "GROK_V2_GROQ_API_KEY": "must-not-pass",
                "PIP_INDEX_URL": "https://user:secret@example.invalid/simple",
                "PATH": "/termux/bin",
                "HOME": str(root),
                "PREFIX": "/termux",
            }):
                with patch.object(installer.subprocess, "run", side_effect=fake_run):
                    result = installer.prepare_v2_environment(
                        root, "V2_PROVISION_STATUS: SUCCESS"
                    )

            self.assertEqual(result, "V2_ENV_SETUP: SUCCESS")
            self.assertEqual(len(calls), 2)
            self.assertEqual(calls[0][0][1:3], ["-m", "venv"])
            self.assertEqual(calls[1][0][1:4], ["-m", "pip", "install"])
            for _args, kwargs in calls:
                env = kwargs["env"]
                self.assertNotIn("GITHUB_TOKEN", env)
                self.assertNotIn("GROK_V2_GROQ_API_KEY", env)
                self.assertNotIn("PIP_INDEX_URL", env)
                self.assertEqual(env["PIP_CONFIG_FILE"], installer.os.devnull)
                self.assertTrue(kwargs["check"])
                self.assertIs(kwargs["stdin"], subprocess.DEVNULL)

    def test_existing_venv_is_not_modified(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            interpreter = root / "v2" / ".venv" / "bin" / "python"
            interpreter.parent.mkdir(parents=True)
            interpreter.write_text("existing", encoding="utf-8")
            with patch.object(installer.subprocess, "run") as run:
                result = installer.prepare_v2_environment(
                    root, "V2_PROVISION_STATUS: SUCCESS"
                )
            self.assertEqual(result, "V2_ENV_SETUP: SKIPPED_EXISTING_VENV")
            self.assertEqual(interpreter.read_text(encoding="utf-8"), "existing")
            run.assert_not_called()

    def test_existing_source_is_not_used_as_permission_to_create_venv(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "v2").mkdir()
            with patch.object(installer.subprocess, "run") as run:
                result = installer.prepare_v2_environment(
                    root, "V2_PROVISION_STATUS: SKIPPED_EXISTING"
                )
            self.assertIn("SKIPPED", result)
            self.assertFalse((root / "v2" / ".venv").exists())
            run.assert_not_called()

    def test_failed_venv_setup_is_reported_without_raising(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "v2").mkdir()
            with patch.object(
                installer.subprocess, "run",
                side_effect=subprocess.CalledProcessError(1, ["python"]),
            ):
                result = installer.prepare_v2_environment(
                    root, "V2_PROVISION_STATUS: SUCCESS"
                )
            self.assertEqual(result, "V2_ENV_SETUP: FAIL (CalledProcessError)")

    def test_runtime_check_never_executes_preexisting_v2_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "v2").mkdir()
            with patch("bridge_runtime_diagnostic.v2_runtime_preflight") as diagnostic:
                result = installer.run_v2_runtime_check(
                    root, "V2_PROVISION_STATUS: SKIPPED_EXISTING"
                )
            self.assertIn("NOT_RUN", result)
            diagnostic.assert_not_called()

    def test_runtime_check_delegates_to_fixed_diagnostic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("bridge_runtime_diagnostic.v2_runtime_preflight",
                       return_value="V2_RUNTIME_RESULT: PASS") as diagnostic:
                result = installer.run_v2_runtime_check(root, "V2_PROVISION_STATUS: SUCCESS")
            self.assertEqual(result, "V2_RUNTIME_RESULT: PASS")
            diagnostic.assert_called_once()
            self.assertEqual(diagnostic.call_args.args[1], root)


if __name__ == "__main__":
    unittest.main()
