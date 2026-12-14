"""Tests for the fixed V2 loopback diagnostic action."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from bridge_runtime_diagnostic import v2_runtime_preflight


def make_v2_tree(root):
    app = Path(root) / "v2"
    package = app / "grok_v2"
    package.mkdir(parents=True)
    for name in ("__init__.py", "__main__.py", "factory.py"):
        (package / name).write_text("# test fixture\\n", encoding="utf-8")
    (app / "pyproject.toml").write_text("[project]\\nname='fixture'\\n", encoding="utf-8")
    interpreter = app / ".venv" / "bin" / "python"
    interpreter.parent.mkdir(parents=True)
    interpreter.write_text("# test interpreter\\n", encoding="utf-8")
    return app


class V2RuntimeDiagnosticTests(unittest.TestCase):
    def test_missing_v2_source_does_not_start_a_process(self):
        with tempfile.TemporaryDirectory() as root:
            with patch("subprocess.Popen") as popen:
                result = v2_runtime_preflight("missing-v2", root)
        self.assertIn("V2_SOURCE: MISSING", result)
        self.assertIn("V2_RUNTIME_RESULT: NOT_RUN", result)
        popen.assert_not_called()

    @patch("socket.create_connection")
    @patch("subprocess.Popen")
    def test_existing_port_is_preserved(self, popen, connect):
        with tempfile.TemporaryDirectory() as root:
            make_v2_tree(root)
            connect.return_value.__enter__.return_value = MagicMock()
            result = v2_runtime_preflight("port-busy", root)
        self.assertIn("V2_PORT: 5001 ALREADY_IN_USE", result)
        self.assertIn("existing service preserved", result)
        popen.assert_not_called()

    def test_missing_venv_does_not_fall_back_to_system_python(self):
        with tempfile.TemporaryDirectory() as root:
            app = make_v2_tree(root)
            (app / ".venv" / "bin" / "python").unlink()
            with patch("socket.create_connection", side_effect=OSError("closed")):
                with patch("subprocess.Popen") as popen:
                    result = v2_runtime_preflight("missing-venv", root)
        self.assertIn("V2_VENV: MISSING", result)
        self.assertIn("V2_RUNTIME_RESULT: NOT_RUN", result)
        popen.assert_not_called()

    @patch("requests.Session")
    @patch("socket.create_connection")
    @patch("subprocess.Popen")
    def test_existing_healthy_v2_is_verified_without_stopping_it(
        self, popen, connect, session_factory
    ):
        with tempfile.TemporaryDirectory() as root:
            make_v2_tree(root)
            connect.return_value.__enter__.return_value = MagicMock()
            session = session_factory.return_value.__enter__.return_value
            session.get.return_value.status_code = 200
            session.get.return_value.json.return_value = {
                "status": "ok",
                "application": "grok-bot-super-agent-v2",
            }
            result = v2_runtime_preflight("already-running", root)
        self.assertIn("V2_HEALTH: PASS", result)
        self.assertIn("V2_RUNTIME_RESULT: PASS", result)
        self.assertIn("existing service preserved", result)
        popen.assert_not_called()

    @patch("time.sleep")
    @patch("time.monotonic", side_effect=[0.0, 0.1])
    @patch("requests.Session")
    @patch("subprocess.Popen")
    @patch("socket.create_connection", side_effect=OSError("closed"))
    def test_starts_only_v2_child_and_verifies_health(
        self, connect, popen, session_factory, monotonic, sleep
    ):
        with tempfile.TemporaryDirectory() as root:
            app = make_v2_tree(root)
            child = MagicMock()
            child.poll.return_value = None
            popen.return_value = child
            session = session_factory.return_value.__enter__.return_value
            session.get.return_value.status_code = 200
            session.get.return_value.json.return_value = {
                "status": "ok",
                "application": "grok-bot-super-agent-v2",
            }
            with patch.dict("os.environ", {"GROK_V2_GROQ_API_KEY": "must-not-leak"}):
                result = v2_runtime_preflight("healthy-v2", root)

        self.assertIn("V2_HEALTH: PASS", result)
        self.assertIn("V2_PROCESS_CLEANUP: PASS", result)
        self.assertIn("V2_RUNTIME_RESULT: PASS", result)
        args, kwargs = popen.call_args
        self.assertEqual(args[0][1:], ["-m", "grok_v2"])
        self.assertEqual(Path(kwargs["cwd"]), app)
        self.assertNotIn("GROK_V2_GROQ_API_KEY", kwargs["env"])
        self.assertEqual(kwargs["env"]["GROK_V2_PORT"], "5001")
        child.terminate.assert_called_once()
        child.wait.assert_called_once_with(timeout=3)

    @patch("subprocess.Popen")
    @patch("socket.create_connection", side_effect=OSError("closed"))
    def test_reports_early_process_exit(self, connect, popen):
        with tempfile.TemporaryDirectory() as root:
            make_v2_tree(root)
            child = MagicMock()
            child.poll.return_value = 7
            child.returncode = 7
            popen.return_value = child
            result = v2_runtime_preflight("bad-start", root)
        self.assertIn("process exited 7", result)
        self.assertIn("V2_RUNTIME_RESULT: FAIL", result)


if __name__ == "__main__":
    unittest.main()
