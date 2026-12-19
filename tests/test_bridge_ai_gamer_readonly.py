import importlib.util
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

CANDIDATE = Path(__file__).resolve().parents[1] / "bridge_agent_v2_stage68D_candidate.py"

class BridgeReadOnlyCandidateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.grok = self.home / "GROK-BOT-SUPER-AGENT"
        self.ai = self.home / "AI-GAMER-SUPER-AGENT-READONLY"
        self.grok.mkdir()
        (self.ai / ".git").mkdir(parents=True)
        self.source = self.ai / "app/src/main/java/com/example/aigamebuddy/ScreenCaptureService.kt"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("PASSIVE_ONLY = true\n", encoding="utf-8")
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)

        stub = types.ModuleType("bridge_agent_v2")
        stub.ROOT = self.grok
        stub.handle = lambda payload, context=None: "ORIGINAL_HANDLER"
        stub.classify_result = lambda action, result: "ORIGINAL_CLASSIFIER"
        stub.monitor = lambda: None
        sys.modules["bridge_agent_v2"] = stub

        spec = importlib.util.spec_from_file_location("bridge_stage68d_test_module", CANDIDATE)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def tearDown(self):
        sys.modules.pop("bridge_agent_v2", None)
        if self.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.old_home
        self.temp.cleanup()

    def _git_mock(self, calls=None):
        outputs = [
            "work/media-projection-session-generation-guard\n",
            "cbffe081aacd5d0a2c1bbb2695946e57a50be33e\n",
            "",
        ]
        def run(args, **kwargs):
            if calls is not None:
                calls.append((args, kwargs))
            index = len(calls) - 1 if calls is not None else run.counter
            if calls is None:
                run.counter += 1
            return subprocess.CompletedProcess(args, 0, outputs[index], "")
        run.counter = 0
        return run

    def test_preflight_is_read_only_and_pinned(self):
        with patch.object(self.module.subprocess, "run", self._git_mock()):
            result = self.module._handle_extended({"id":"test-1","action":"ai_gamer_preflight"})
        self.assertIn("AI_GAMER_PREFLIGHT: PASS", result)
        self.assertIn("ACCESS: READ_ONLY", result)
        self.assertIn("SHELL: NOT_EXPOSED", result)

    def test_allowed_file_read_returns_hash_and_content(self):
        with patch.object(self.module.subprocess, "run", self._git_mock()):
            result = self.module._handle_extended({
                "id":"test-2", "action":"ai_gamer_read_file",
                "filename":"app/src/main/java/com/example/aigamebuddy/ScreenCaptureService.kt",
            })
        self.assertIn("FILE: app/src/main/java/com/example/aigamebuddy/ScreenCaptureService.kt", result)
        self.assertIn("SHA256: ", result)
        self.assertIn("PASSIVE_ONLY = true", result)

    def test_unlisted_file_is_rejected(self):
        with patch.object(self.module.subprocess, "run", self._git_mock()):
            result = self.module._handle_extended({
                "id":"test-3", "action":"ai_gamer_read_file", "filename":".env",
            })
        self.assertIn("AI_GAMER_PREFLIGHT: BLOCKED", result)

    def test_existing_bridge_actions_delegate_without_recursion(self):
        self.assertEqual(
            self.module._handle_extended({"id":"test-4","action":"health_check"}),
            "ORIGINAL_HANDLER",
        )
        self.assertEqual(
            self.module._classify_extended("health_check", "x"),
            "ORIGINAL_CLASSIFIER",
        )

    def test_wrong_commit_fails_closed(self):
        outputs = [
            "work/media-projection-session-generation-guard\n",
            "deadbeef\n",
        ]
        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 0, outputs.pop(0), "")
        with patch.object(self.module.subprocess, "run", run):
            result = self.module._handle_extended({"id":"test-5","action":"ai_gamer_status"})
        self.assertIn("AI_GAMER_PREFLIGHT: BLOCKED", result)

if __name__ == "__main__":
    unittest.main()
