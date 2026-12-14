import ast
import hashlib
import importlib.util
import json
import os
import stat
import tempfile
import threading
import unittest
from unittest.mock import patch
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
AGENT_PATH = ROOT_DIR / "bridge_agent_v2_stage68C_candidate.py"
LEDGER_PATH = ROOT_DIR / "bridge_task_ledger_stage68B_candidate.py"
SOURCE = AGENT_PATH.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def load_ledger():
    spec = importlib.util.spec_from_file_location("stage68c_real_ledger", LEDGER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_approval():
    approval_path = ROOT_DIR / "bridge_approval.py"
    spec = importlib.util.spec_from_file_location("stage68c_real_approval", approval_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_functions(namespace):
    names = {
        "classify_result", "find_existing_report", "_reject_duplicate_json_keys", "_reject_json_constant",
        "reconcile_pending_reports", "report", "monitor", "_monitor_loop", "_monitor_instance_lock",
        "bootstrap_cursor", "_read_cursor", "_save_cursor",
    }
    nodes = [
        node for node in TREE.body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    module = ast.Module(body=nodes, type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, str(AGENT_PATH), "exec"), namespace)


class FakeResponse:
    def __init__(self, body=None, error=None):
        self.body = body
        self.error = error
        self.status_code = 201
        self.links = {}

    def raise_for_status(self):
        if self.error:
            raise self.error

    def json(self):
        return self.body


class FakeRequests:
    class RequestException(Exception):
        pass

    class ConnectionError(RequestException):
        pass

    class Timeout(RequestException):
        pass

    def __init__(self):
        self.comments = []
        self.post_calls = 0
        self.post_behavior = None
        self.get_error_once = None

    def get(self, *args, **kwargs):
        if self.get_error_once is not None:
            error, self.get_error_once = self.get_error_once, None
            raise error
        return FakeResponse([item.copy() for item in self.comments])

    def post(self, *args, **kwargs):
        self.post_calls += 1
        body = kwargs["json"]["body"]
        if self.post_behavior:
            return self.post_behavior(body)
        self.comments.append({
            "id": 90000 + self.post_calls,
            "body": body,
            "user": {"login": "hambasahayasejagat-netizen", "id": 366860106},
        })
        return FakeResponse({})


class StopAfterCycles:
    def __init__(self, cycles, state_path=None, observe=None):
        self.cycles = cycles
        self.count = 0
        self.state_path = state_path
        self.observe = observe

    def sleep(self, seconds):
        self.count += 1
        if self.observe:
            self.observe(self.count)
        if self.count >= self.cycles:
            raise KeyboardInterrupt


class Stage68CMonitorIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root / "bridge_last_comment.txt"
        self.ledger_path = self.root / "bridge_task_ledger.json"
        self.state.write_text("0", encoding="utf-8")
        self.ledger = load_ledger()
        self.http = FakeRequests()
        self.sleep = StopAfterCycles(1)
        self.comments = [{
            "id": 12345,
            "body": "GROK-CMD: " + json.dumps({
                "id": "integration-task",
                "action": "health_check",
            }),
            "user": {"login": "hambasahayasejagat-netizen", "id": 366860106},
        }]
        self.handle_calls = []
        self.handle_contexts = []

        self.ns = {
            "ROOT": self.root,
            "contextlib": __import__("contextlib"),
            "fcntl": __import__("fcntl"),
            "STATE": self.state,
            "INTERVAL": 0,
            "ISSUE": 1,
            "BASE": "https://api.github.com",
            "REPO": "owner/repo",
            "TRUSTED_GITHUB_LOGIN": "hambasahayasejagat-netizen",
            "TRUSTED_GITHUB_USER_ID": 366860106,
            "HEADERS": {},
            "bridge_task_ledger": self.ledger,
            "requests": self.http,
            "time": type("Time", (), {"sleep": self.sleep.sleep}),
            "hashlib": hashlib,
            "json": json,
            "os": os,
            "stat": stat,
            "tempfile": tempfile,
            "Path": Path,
            "re": __import__("re"),
            "log": lambda message: None,
            "get_comments": lambda after_id=None: [item.copy() for item in self.comments + self.http.comments if after_id is None or item["id"] > after_id],
            "handle": self.handle,
        }
        load_functions(self.ns)

    def tearDown(self):
        self.temp.cleanup()

    def handle(self, payload, ledger_context=None):
        self.handle_calls.append(payload)
        self.handle_contexts.append(ledger_context)
        if payload.get("action") == "apply_update":
            return f"ID: {payload['id']}\nHASIL: {{\"status\": \"success\"}}"
        return f"ID: {payload['id']}\nSTATUS: Bridge V2 aktif"

    def run_monitor(self):
        try:
            self.ns["monitor"]()
        except KeyboardInterrupt:
            pass

    def test_real_ledger_and_monitor_report_once(self):
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "SUCCEEDED")
        self.assertEqual(record["report_status"], "SENT")
        self.assertEqual(len(self.handle_calls), 1)
        self.assertEqual(self.http.post_calls, 1)
        self.assertGreaterEqual(int(self.state.read_text()), 12345)

    def test_interrupted_running_record_is_not_executed_again(self):
        self.ledger.begin(self.ledger_path, 12345, "integration-task", "health_check")
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "NEEDS_REVIEW")
        self.assertEqual(record["report_status"], "SENT")
        self.assertEqual(self.handle_calls, [])
        self.assertEqual(self.http.post_calls, 1)

    def test_interrupted_update_before_approval_consumption_is_manual_review_only(self):
        self.ledger.begin(
            self.ledger_path, 12345, "integration-update-prepared", "apply_update"
        )
        old_hash = "c" * 64
        new_hash = "d" * 64
        self.ledger.prepare_update(
            self.ledger_path, 12345, "integration-update-prepared",
            "agent_core.py", old_hash, new_hash,
        )
        self.comments[0]["body"] = "GROK-CMD: " + json.dumps({
            "id": "integration-update-prepared", "action": "apply_update",
        })
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "NEEDS_REVIEW")
        self.assertIn("PREPARED", record["result"])
        self.assertIn(old_hash, record["result"])
        self.assertIn(new_hash, record["result"])
        self.assertEqual(self.handle_calls, [])

    def test_crash_after_approval_consumed_before_ledger_phase_is_manual_review_only(self):
        task_id = "integration-update-crash-window"
        old_hash = "9" * 64
        new_hash = "8" * 64
        self.ledger.begin(
            self.ledger_path, 12345, task_id, "apply_update"
        )
        self.ledger.prepare_update(
            self.ledger_path, 12345, task_id,
            "agent_core.py", old_hash, new_hash,
        )

        # Reproduce the crash window: the one-use approval is consumed,
        # but the ledger phase is still PREPARED.
        approval = load_approval()
        approval.ROOT = self.root
        approval.grant(task_id, 12345, "agent_core.py", old_hash, new_hash)
        self.assertTrue(
            approval.consume(task_id, 12345, "agent_core.py", old_hash, new_hash)
        )
        self.assertFalse(
            approval.consume(task_id, 12345, "agent_core.py", old_hash, new_hash)
        )

        self.comments[0]["body"] = "GROK-CMD: " + json.dumps({
            "id": task_id, "action": "apply_update",
        })
        self.run_monitor()

        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "NEEDS_REVIEW")
        self.assertIn("PREPARED", record["result"])
        self.assertIn(old_hash, record["result"])
        self.assertIn(new_hash, record["result"])
        self.assertEqual(self.handle_calls, [])
        self.assertEqual(self.http.post_calls, 1)

    def test_interrupted_update_after_approval_consumed_is_manual_review_only(self):
        self.ledger.begin(
            self.ledger_path, 12345, "integration-update-consumed", "apply_update"
        )
        old_hash = "e" * 64
        new_hash = "f" * 64
        self.ledger.prepare_update(
            self.ledger_path, 12345, "integration-update-consumed",
            "agent_core.py", old_hash, new_hash,
        )
        self.ledger.set_phase(
            self.ledger_path, 12345, "integration-update-consumed",
            "APPROVAL_CONSUMED",
        )
        self.comments[0]["body"] = "GROK-CMD: " + json.dumps({
            "id": "integration-update-consumed", "action": "apply_update",
        })
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "NEEDS_REVIEW")
        self.assertIn("APPROVAL_CONSUMED", record["result"])
        self.assertIn(old_hash, record["result"])
        self.assertIn(new_hash, record["result"])
        self.assertEqual(self.handle_calls, [])

    def test_interrupted_update_after_replace_is_manual_review_only(self):
        self.ledger.begin(
            self.ledger_path, 12345, "integration-update", "apply_update"
        )
        old_hash = "a" * 64
        new_hash = "b" * 64
        self.ledger.prepare_update(
            self.ledger_path, 12345, "integration-update",
            "agent_core.py", old_hash, new_hash,
        )
        self.ledger.set_phase(
            self.ledger_path, 12345, "integration-update", "APPROVAL_CONSUMED"
        )
        self.ledger.set_phase(
            self.ledger_path, 12345, "integration-update", "UPDATE_APPLIED"
        )
        self.comments[0]["body"] = "GROK-CMD: " + json.dumps({
            "id": "integration-update", "action": "apply_update",
        })
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "NEEDS_REVIEW")
        self.assertIn("agent_core.py", record["result"])
        self.assertIn(old_hash, record["result"])
        self.assertIn(new_hash, record["result"])
        self.assertIn("UPDATE_APPLIED", record["result"])
        self.assertEqual(self.handle_calls, [])
    def test_report_failure_then_retry_does_not_reexecute_task(self):
        first_state = []

        def behavior(body):
            if self.http.post_calls == 1:
                first_state.append(self.state.read_text())
                raise self.http.ConnectionError("temporary network loss")
            self.http.comments.append({
                "id": 90002, "body": body, "user": {"login": "hambasahayasejagat-netizen", "id": 366860106}
            })
            return FakeResponse({})

        self.http.post_behavior = behavior
        self.sleep = StopAfterCycles(2)
        self.ns["time"] = type("Time", (), {"sleep": self.sleep.sleep})
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(first_state, ["0"])
        self.assertEqual(record["report_status"], "SENT")
        self.assertEqual(len(self.handle_calls), 1)
        self.assertEqual(self.http.post_calls, 2)
        self.assertGreaterEqual(int(self.state.read_text()), 12345)

    def test_post_accepted_response_lost_is_reconciled_without_duplicate(self):
        first_state = []

        def behavior(body):
            if self.http.post_calls == 1:
                self.http.comments.append({
                    "id": 90001, "body": body, "user": {"login": "hambasahayasejagat-netizen", "id": 366860106}
                })
                first_state.append(self.state.read_text())
                raise self.http.ConnectionError("response lost after acceptance")
            self.fail("exact delivery marker should prevent second POST")

        self.http.post_behavior = behavior
        self.sleep = StopAfterCycles(2)
        self.ns["time"] = type("Time", (), {"sleep": self.sleep.sleep})
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(first_state, ["0"])
        self.assertEqual(record["report_status"], "SENT")
        self.assertEqual(len(self.handle_calls), 1)
        self.assertEqual(self.http.post_calls, 1)
        self.assertGreaterEqual(int(self.state.read_text()), 12345)

    def test_bootstrap_retries_transient_github_error(self):
        self.state.unlink()
        self.http.get_error_once = (
            self.http.ConnectionError("bootstrap network unavailable")
        )
        calls = []
        def flaky_get_comments(after_id=None):
            calls.append(1)
            if len(calls) == 1:
                raise self.http.ConnectionError("bootstrap network unavailable")
            return [
                item.copy() for item in self.comments + self.http.comments
                if after_id is None or item["id"] > after_id
            ]

        self.ns["get_comments"] = flaky_get_comments
        self.sleep = StopAfterCycles(2)
        self.ns["time"] = type("Time", (), {"sleep": self.sleep.sleep})
        self.run_monitor()
        # One failed bootstrap + one successful bootstrap + two polling cycles.
        self.assertEqual(len(calls), 4)
        self.assertTrue(self.state.exists())
        self.assertGreaterEqual(int(self.state.read_text()), 12345)
        self.assertEqual(len(self.handle_calls), 1)
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "SUCCEEDED")
        self.assertEqual(record["report_status"], "SENT")
        self.assertEqual(self.http.post_calls, 1)

    def test_malformed_comment_does_not_advance_cursor(self):
        self.comments = [{
            "id": 12345, "body": None,
            "user": {"login": "hambasahayasejagat-netizen", "id": 366860106},
        }]
        self.run_monitor()
        self.assertEqual(self.state.read_text(), "0")
        self.assertEqual(self.handle_calls, [])
        self.assertFalse(self.ledger_path.exists())

    def test_apply_update_receives_ledger_context(self):
        self.comments[0]["body"] = "GROK-CMD: " + json.dumps({
            "id": "integration-update", "action": "apply_update",
        })
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "SUCCEEDED")
        self.assertEqual(self.handle_contexts, [{
            "ledger_path": self.ledger_path,
            "comment_id": 12345,
            "author_id": 366860106,
        }])

    def test_missing_cursor_recovers_running_ledger_record(self):
        self.ledger.begin(
            self.ledger_path, 12345, "integration-task", "health_check"
        )
        self.state.unlink()
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "NEEDS_REVIEW")
        self.assertEqual(record["report_status"], "SENT")
        self.assertIn("tidak dijalankan ulang otomatis", record["result"])
        self.assertEqual(self.handle_calls, [])
        self.assertEqual(self.http.post_calls, 1)
        self.assertGreaterEqual(int(self.state.read_text()), 12345)

    def test_monitor_instance_lock_rejects_second_process(self):
        lock_path = self.root / ".bridge-monitor.lock"
        with self.ns["_monitor_instance_lock"](lock_path):
            with self.assertRaisesRegex(RuntimeError, "Monitor lain"):
                with self.ns["_monitor_instance_lock"](lock_path):
                    pass

    def test_real_ledger_serializes_concurrent_duplicate_begin(self):
        results = []
        barrier = threading.Barrier(3)

        def begin():
            barrier.wait()
            results.append(self.ledger.begin(
                self.ledger_path, 777, "parallel-task", "health_check"
            )["created"])

        threads = [threading.Thread(target=begin) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self.ledger.get(self.ledger_path, 777)["status"], "RUNNING")



    def test_cursor_round_trip_is_private_and_canonical(self):
        self.ns["_save_cursor"](self.state, 12345)
        self.assertEqual(self.ns["_read_cursor"](self.state), 12345)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o600)
        self.state.chmod(0o644)
        self.assertEqual(self.ns["_read_cursor"](self.state), 12345)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o600)

    def test_cursor_rejects_oversized_ids(self):
        with self.assertRaises(ValueError):
            self.ns["_save_cursor"](self.state, 10 ** 20)

    def test_cursor_rejects_malformed_values_without_resetting(self):
        for raw in (b"", b"01", b"-1", b"1\\n", b"x" * 33):
            self.state.write_bytes(raw)
            with self.subTest(raw=raw):
                with self.assertRaises(RuntimeError):
                    self.ns["_read_cursor"](self.state)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO tidak didukung")
    def test_cursor_fifo_is_rejected_without_blocking(self):
        fifo = self.root / "cursor-fifo"
        os.mkfifo(fifo)
        with self.assertRaisesRegex(RuntimeError, "bukan file biasa"):
            self.ns["_read_cursor"](fifo)

    def test_cursor_rejects_symlink(self):
        outside = self.root / "outside-cursor"
        outside.write_text("12345", encoding="ascii")
        self.state.unlink()
        self.state.symlink_to(outside)
        with self.assertRaises(OSError):
            self.ns["_read_cursor"](self.state)

    def test_cursor_replace_failure_preserves_previous_value(self):
        self.state.write_text("7", encoding="ascii")
        with patch("os.replace", side_effect=OSError("simulated replace failure")):
            with self.assertRaisesRegex(OSError, "simulated replace failure"):
                self.ns["_save_cursor"](self.state, 8)
        self.assertEqual(self.state.read_text(encoding="ascii"), "7")
        self.assertEqual(list(self.root.glob(".bridge-cursor-*")), [])

    def test_oversized_untrusted_action_is_rejected_without_stalling_cursor(self):
        self.comments[0]["body"] = "GROK-CMD: " + json.dumps({
            "id": "integration-task", "action": "x" * 1000,
        })
        self.run_monitor()
        record = self.ledger.get(self.ledger_path, 12345)
        self.assertEqual(record["status"], "REJECTED")
        self.assertEqual(record["action"], "invalid")
        self.assertIn("JSON perintah tidak valid", record["result"])
        self.assertEqual(record["report_status"], "SENT")
        self.assertEqual(self.handle_calls, [])
        self.assertGreaterEqual(int(self.state.read_text()), 12345)

    def test_comment_from_non_owner_is_ignored_and_cursor_advances(self):
        self.comments[0]["user"] = {"login": "other-user", "id": 999999}
        self.run_monitor()
        self.assertIsNone(self.ledger.get(self.ledger_path, 12345))
        self.assertEqual(self.handle_calls, [])
        self.assertEqual(self.http.post_calls, 0)
        self.assertGreaterEqual(int(self.state.read_text()), 12345)

if __name__ == "__main__":
    unittest.main()
