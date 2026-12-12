import tempfile
import threading
import unittest
from pathlib import Path

from approval_security import (
    ApprovalNotFound, ApprovalRejected, ApprovalStore,
)


class ApprovalStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ApprovalStore(Path(self.temp.name) / "approvals.sqlite3", ttl_seconds=30)
        self.session = "s" * 48
        self.payload = {"title": "Review task", "deadline": "2026-12-31"}

    def tearDown(self):
        self.temp.cleanup()

    def test_exact_session_action_and_payload_can_consume_once(self):
        pending = self.store.create(self.session, "task.create", self.payload, now=100)
        result = self.store.consume(
            pending["operation_id"], self.session, "task.create", self.payload, now=110
        )
        self.assertEqual(result, self.payload)
        with self.assertRaises(ApprovalRejected):
            self.store.consume(
                pending["operation_id"], self.session, "task.create", self.payload, now=111
            )

    def test_other_session_is_rejected_without_consuming(self):
        pending = self.store.create(self.session, "task.create", self.payload, now=100)
        with self.assertRaises(ApprovalRejected):
            self.store.consume(
                pending["operation_id"], "x" * 48, "task.create", self.payload, now=110
            )
        self.assertEqual(
            self.store.consume(
                pending["operation_id"], self.session, "task.create", self.payload, now=110
            ),
            self.payload,
        )

    def test_action_or_payload_tampering_is_rejected(self):
        pending = self.store.create(self.session, "task.create", self.payload, now=100)
        with self.assertRaises(ApprovalRejected):
            self.store.consume(
                pending["operation_id"], self.session, "task.delete", self.payload, now=110
            )
        with self.assertRaises(ApprovalRejected):
            self.store.consume(
                pending["operation_id"], self.session, "task.create",
                {"title": "Changed"}, now=110
            )

    def test_expired_operation_is_rejected(self):
        pending = self.store.create(self.session, "task.create", self.payload, now=100)
        with self.assertRaises(ApprovalRejected):
            self.store.consume(
                pending["operation_id"], self.session, "task.create", self.payload, now=130
            )

    def test_unknown_operation_is_rejected(self):
        with self.assertRaises(ApprovalNotFound):
            self.store.consume("missing", self.session, "task.create", self.payload, now=110)

    def test_unknown_action_and_weak_session_are_rejected(self):
        with self.assertRaises(ApprovalRejected):
            self.store.create(self.session, "shell.execute", {}, now=100)
        with self.assertRaises(ApprovalRejected):
            self.store.create("short", "task.create", {}, now=100)

    def test_only_one_concurrent_consumer_succeeds(self):
        pending = self.store.create(self.session, "task.create", self.payload, now=100)
        barrier = threading.Barrier(2)
        outcomes = []

        def consume():
            barrier.wait()
            try:
                self.store.consume(
                    pending["operation_id"], self.session, "task.create",
                    self.payload, now=110
                )
                outcomes.append("success")
            except ApprovalRejected:
                outcomes.append("rejected")

        workers = [threading.Thread(target=consume) for _ in range(2)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertCountEqual(outcomes, ["success", "rejected"])


if __name__ == "__main__":
    unittest.main()
