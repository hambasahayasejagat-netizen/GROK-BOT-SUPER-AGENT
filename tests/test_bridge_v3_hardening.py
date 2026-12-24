"""Regression tests for bounded ledger locking, durable quarantine and Termux task denial."""
import ast
import json
import multiprocessing
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_task_ledger_stage68B_candidate as ledger
import bridge_v3_quarantine_spool as spool
import bridge_v3_workspace as workspace


def _hold_flock(path, ready, release):
    import fcntl
    fd = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    os.ftruncate(fd, 0)
    os.write(fd, json.dumps({"pid": os.getpid(), "acquired_at": time.time() - 2}).encode())
    ready.set()
    release.wait(5)
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)


class BoundedLedgerLockTests(unittest.TestCase):
    def test_lock_wait_times_out_with_holder_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            ledger_path = Path(directory) / "ledger.json"
            lock_path = Path(str(ledger_path) + ".lock")
            ready = multiprocessing.Event()
            release = multiprocessing.Event()
            holder = multiprocessing.Process(target=_hold_flock, args=(str(lock_path), ready, release))
            holder.start()
            try:
                self.assertTrue(ready.wait(2))
                started = time.monotonic()
                with self.assertRaises(ledger.LockTimeoutError) as caught:
                    with ledger._locked(ledger_path, timeout_sec=0.5):
                        self.fail("lock unexpectedly acquired")
                elapsed = time.monotonic() - started
                self.assertGreaterEqual(elapsed, 0.45)
                self.assertLess(elapsed, 1.2)
                message = str(caught.exception)
                self.assertIn("holder_pid=", message)
                self.assertIn("age_sec=", message)
                self.assertIn("wait_ms=", message)
            finally:
                release.set()
                holder.join(3)
                if holder.is_alive():
                    holder.terminate()
                    holder.join(1)

    def test_ledger_lock_timeout_rejects_oversized_integer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            for invalid in (True, 0, -1, float("nan"), float("inf"), 31, 10 ** 10000):
                with self.subTest(value=type(invalid).__name__):
                    with self.assertRaises(ValueError):
                        with ledger._locked(path, timeout_sec=invalid):
                            pass

    def test_stale_threshold_rejects_nonfinite_and_boolean_values(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            for invalid in (True, False, float("nan"), float("inf"), -1, 0, 10 ** 1000):
                with self.subTest(value=repr(invalid)):
                    with self.assertRaises(ValueError):
                        with ledger._locked(path, stale_sec=invalid):
                            pass

    def test_oversized_integer_ledger_timestamps_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            record = {
                "comment_id": "1",
                "task_id": "task-ledger-huge-time",
                "action": "inspect",
                "status": "SUCCEEDED",
                "result": "ok",
                "report_status": "PENDING",
                "created_at": 10 ** 1000,
                "updated_at": 10 ** 1000,
            }
            path.write_text(json.dumps({"version": 1, "records": {"1": record}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                ledger._load(path)

    def test_lock_is_released_after_context_exception(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.json"
            with self.assertRaisesRegex(RuntimeError, "expected"):
                with ledger._locked(path):
                    raise RuntimeError("expected")
            with ledger._locked(path, timeout_sec=0.2):
                pass


class QuarantineSpoolTests(unittest.TestCase):
    def test_duplicate_json_keys_and_nonfinite_values_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            path.write_text('[{"comment_id":"1","comment_id":"2"}]', encoding="utf-8")
            with self.assertRaises(spool.SpoolError):
                spool.list_due(path)
            path.write_text('[NaN]', encoding="utf-8")
            with self.assertRaises(spool.SpoolError):
                spool.list_due(path)

    def test_quarantine_rejects_unknown_record_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            item = spool.enqueue(path, 123, "task-schema", "inspect", "invalid")
            item["unexpected"] = "must-not-be-ignored"
            path.write_text(json.dumps([item]), encoding="utf-8")
            with self.assertRaises(spool.SpoolError):
                spool.list_due(path)

    def test_quarantine_is_durable_idempotent_and_retryable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            first = spool.enqueue(path, 123, "task-a", "invalid", "ValueError")
            second = spool.enqueue(path, 123, "task-a", "invalid", "ValueError")
            self.assertEqual(first["spool_id"], second["spool_id"])
            self.assertEqual(len(json.loads(path.read_text())), 1)
            due = spool.list_due(path, now=time.time() + 1)
            self.assertEqual(len(due), 1)
            failed = spool.mark_failed(path, first["spool_id"])
            self.assertEqual(failed["attempts"], 1)
            self.assertEqual(spool.list_due(path, now=time.time()), [])
            delivered = spool.mark_delivered(path, first["spool_id"])
            self.assertTrue(delivered["report_delivered"])
            self.assertEqual(spool.list_due(path, now=time.time() + 10000), [])

    def test_report_retries_stop_at_a_bounded_attempt_count(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            item = spool.enqueue(path, 125, "task-c", "invalid", "ValueError")
            for _ in range(spool.MAX_ATTEMPTS):
                item = spool.mark_failed(path, item["spool_id"])
            self.assertTrue(item["retry_exhausted"])
            self.assertEqual(item["attempts"], spool.MAX_ATTEMPTS)
            self.assertEqual(spool.list_due(path, now=time.time() + 100000), [])

    def test_due_query_rejects_invalid_time_and_limit_arguments(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            spool.enqueue(path, 127, "task-query-bounds", "invalid", "ValueError")
            for invalid_now in (True, float("nan"), float("inf"), -1, 10 ** 1000):
                with self.subTest(now=type(invalid_now).__name__):
                    with self.assertRaises(ValueError):
                        spool.list_due(path, now=invalid_now)
            for invalid_limit in (True, False, 0, -1, 1.5, "1", spool.MAX_ITEMS + 1):
                with self.subTest(limit=repr(invalid_limit)):
                    with self.assertRaises(ValueError):
                        spool.list_due(path, limit=invalid_limit)

    def test_spool_lock_timeout_is_bounded_and_validated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            for invalid_timeout in (True, 0, -1, float("nan"), float("inf"), 31, 10**10000):
                with self.subTest(timeout=type(invalid_timeout).__name__):
                    with self.assertRaises(ValueError):
                        with spool._lock(path, timeout_sec=invalid_timeout):
                            pass

    def test_failed_atomic_replace_preserves_previous_valid_spool(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            spool.enqueue(path, 123, "task-a", "invalid", "ValueError")
            before = path.read_bytes()
            with patch("bridge_v3_quarantine_spool.os.replace", side_effect=OSError("simulated crash")):
                with self.assertRaises(OSError):
                    spool.enqueue(path, 124, "task-b", "invalid", "ValueError")
            self.assertEqual(path.read_bytes(), before)
            json.loads(path.read_text())


    def test_spool_rejects_inconsistent_retry_and_delivery_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            original = spool.enqueue(path, 128, "task-state-check", "invalid", "ValueError")
            for mutate in (
                lambda item: item.update(attempts=spool.MAX_ATTEMPTS + 1),
                lambda item: item.update(attempts=spool.MAX_ATTEMPTS),
                lambda item: item.update(retry_exhausted=True),
                lambda item: item.update(report_delivered=True),
                lambda item: item.update(delivered_at=time.time()),
            ):
                item = original.copy()
                mutate(item)
                path.write_text(json.dumps([item]), encoding="utf-8")
                with self.subTest(item=item):
                    with self.assertRaises(spool.SpoolError):
                        spool.list_due(path)
            path.write_text(json.dumps([original]), encoding="utf-8")
            delivered = spool.mark_delivered(path, original["spool_id"])
            self.assertTrue(delivered["report_delivered"])
            self.assertIn("delivered_at", delivered)
            self.assertEqual(spool.list_due(path, now=time.time() + 1), [])

    def test_quarantine_delivery_transitions_are_one_way_and_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            item = spool.enqueue(path, 129, "task-transition-check", "invalid", "ValueError")
            delivered = spool.mark_delivered(path, item["spool_id"])
            repeated = spool.mark_delivered(path, item["spool_id"])
            self.assertEqual(repeated["delivered_at"], delivered["delivered_at"])
            with self.assertRaises(spool.SpoolError):
                spool.mark_failed(path, item["spool_id"])
            exhausted = spool.enqueue(path, 130, "task-exhausted-delivery", "invalid", "ValueError")
            for _ in range(spool.MAX_ATTEMPTS):
                exhausted = spool.mark_failed(path, exhausted["spool_id"])
            with self.assertRaises(spool.SpoolError):
                spool.mark_delivered(path, exhausted["spool_id"])

    def test_oversized_integer_timestamps_are_rejected_as_spool_errors(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quarantine.json"
            item = spool.enqueue(path, 126, "task-large-time", "invalid", "ValueError")
            item["created_at"] = 10 ** 1000
            path.write_text(json.dumps([item]), encoding="utf-8")
            with self.assertRaises(spool.SpoolError):
                spool.list_due(path)


class LocalTaskExecutionBoundaryTests(unittest.TestCase):
    def test_legacy_optin_cannot_enable_local_task_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {
                "TERMUX_VERSION": "",
                "PREFIX": "/usr/local",
                "BRIDGE_WORKSPACE_ALLOW_TASK_EXECUTION": "1",
            }, clear=False):
                with self.assertRaisesRegex(workspace.WorkspaceError, "runner CI/container/VM"):
                    workspace.run_task(directory, "python_tests", timeout=5)


class LedgerTimeoutPropagationTests(unittest.TestCase):
    def test_task_completion_lock_timeout_is_not_downgraded(self):
        source = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        monitor = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_monitor_loop"
        )
        target = next(
            node for node in ast.walk(monitor)
            if isinstance(node, ast.Try)
            and len(node.handlers) >= 2
            and isinstance(node.handlers[1].type, ast.Name)
            and node.handlers[1].type.id == "Exception"
            and any(
                isinstance(statement, ast.Expr)
                and isinstance(statement.value, ast.Call)
                and isinstance(statement.value.func, ast.Attribute)
                and statement.value.func.attr == "complete"
                and isinstance(statement.value.func.value, ast.Name)
                and statement.value.func.value.id == "bridge_task_ledger"
                for statement in node.body
            )
        )
        self.assertGreaterEqual(len(target.handlers), 2)
        first = target.handlers[0].type
        self.assertIsInstance(first, ast.Attribute)
        self.assertEqual(first.attr, "LockTimeoutError")
        self.assertIsInstance(first.value, ast.Name)
        self.assertEqual(first.value.id, "bridge_task_ledger")
        # The completion try handles only the ledger timeout and then
        # the generic failure path. SpoolLockTimeout belongs to separate
        # monitor/reconciliation scopes, not this completion handler.
        self.assertIsInstance(target.handlers[1].type, ast.Name)
        self.assertEqual(target.handlers[1].type.id, "Exception")


class QuarantineMonitorWiringTests(unittest.TestCase):
    def test_quarantine_retry_runs_during_bootstrap_and_each_poll(self):
        source = Path(__file__).resolve().parents[1] / "bridge_agent_v3_candidate.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        monitor = next(
            node for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name == "_monitor_loop"
        )
        calls = [
            node for node in ast.walk(monitor)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "reconcile_quarantine_spool"
        ]
        self.assertGreaterEqual(
            len(calls), 2,
            "Quarantine reports must be retried during bootstrap and polling",
        )


class TermuxTaskBoundaryTests(unittest.TestCase):
    def test_termux_task_execution_is_denied_even_with_legacy_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {
                "PREFIX": "/data/data/com.termux/files/usr",
                "BRIDGE_WORKSPACE_ALLOW_TASK_EXECUTION": "1",
            }, clear=False):
                with self.assertRaisesRegex(workspace.WorkspaceError, "Termux"):
                    workspace.run_task(directory, "python_tests", timeout=5)



class TermuxReporterVerificationTests(unittest.TestCase):
    @staticmethod
    def _response(payload):
        class Response:
            status = 201

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def read(self, limit):
                return json.dumps(payload).encode("utf-8")

        return Response()

    def test_reporter_verifies_created_comment_body_author_and_id(self):
        import importlib.util

        script = Path(__file__).resolve().parents[1] / "scripts" / "verify_bridge_v3_termux_and_report.py"
        spec = importlib.util.spec_from_file_location("bridge_v3_termux_reporter_test", script)
        reporter = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(reporter)

        body = "TASK=reporter-verification\\nRESULT=PASS"
        token = "ghp_" + ("a" * 30)
        valid = {
            "id": 123456,
            "body": body,
            "user": {"login": "hambasahayasejagat-netizen"},
        }
        with patch.object(reporter.urllib.request, "urlopen", return_value=self._response(valid)):
            self.assertEqual(reporter.send_comment(token, body), 123456)

        invalid_responses = (
            {**valid, "body": body + "\\nALTERED"},
            {**valid, "user": {"login": "untrusted-user"}},
            {**valid, "id": 0},
        )
        for payload in invalid_responses:
            with self.subTest(payload=payload):
                with patch.object(reporter.urllib.request, "urlopen", return_value=self._response(payload)):
                    with self.assertRaisesRegex(RuntimeError, "GITHUB_COMMENT_RESPONSE_NOT_VERIFIED"):
                        reporter.send_comment(token, body)

if __name__ == "__main__":
    unittest.main()
