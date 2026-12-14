"""Exercise the real Stage68C apply_update handler with real ledger/approval/update modules."""
import ast
import base64
import hashlib
import json
import re
import requests
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_approval
import bridge_task_ledger_stage68B_candidate as bridge_task_ledger
import bridge_update

ROOT_DIR = Path(__file__).resolve().parents[1]
AGENT_PATH = ROOT_DIR / "bridge_agent_v2_stage68C_candidate.py"


def load_handle(root):
    tree = ast.parse(AGENT_PATH.read_text(encoding="utf-8"))
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "handle"
    )
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {
        "ROOT": Path(root),
        "Path": Path,
        "hashlib": hashlib,
        "base64": base64,
        "json": json,
        "re": re,
        "bridge_update": bridge_update,
        "bridge_approval": bridge_approval,
        "bridge_task_ledger": bridge_task_ledger,
        "TRUSTED_GITHUB_USER_ID": 366860106,
        "BASE": "https://api.github.com",
        "REPO": "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT",
        "HEADERS": {"Authorization": "Bearer test"},
        "requests": requests,
    }
    exec(compile(module, str(AGENT_PATH), "exec"), namespace)
    return namespace["handle"]


class ApplyUpdateLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.old_update_root = bridge_update.ROOT
        self.old_approval_root = bridge_approval.ROOT
        bridge_update.ROOT = self.root
        bridge_approval.ROOT = self.root
        self.ledger_path = self.root / "ledger.json"
        self.target = self.root / "agent_core.py"
        self.old_data = b"VALUE = 1\n"
        self.new_data = b"VALUE = 2\n"
        self.target.write_bytes(self.old_data)
        self.old_hash = hashlib.sha256(self.old_data).hexdigest()
        self.new_hash = hashlib.sha256(self.new_data).hexdigest()
        self.task_id = "lifecycle-test"
        self.comment_id = 34567
        bridge_task_ledger.begin(
            self.ledger_path, self.comment_id, self.task_id, "apply_update"
        )
        self.handle = load_handle(self.root)
        self.payload = {
            "id": self.task_id,
            "action": "apply_update",
            "filename": "agent_core.py",
            "content_base64": base64.b64encode(self.new_data).decode("ascii"),
            "expected_sha256": self.old_hash,
        }
        self.context = {
            "ledger_path": self.ledger_path,
            "comment_id": self.comment_id,
        }

    def tearDown(self):
        bridge_update.ROOT = self.old_update_root
        bridge_approval.ROOT = self.old_approval_root
        self.temp.cleanup()

    def approve(self):
        bridge_approval.grant(
            self.task_id, self.comment_id, "agent_core.py", self.old_hash, self.new_hash
        )

    def test_real_handler_persists_phases_and_applies_exact_update(self):
        self.approve()
        phases = []
        real_set_phase = bridge_task_ledger.set_phase

        def record_phase(path, comment_id, task_id, phase):
            phases.append(phase)
            return real_set_phase(path, comment_id, task_id, phase)

        with patch.object(bridge_task_ledger, "set_phase", side_effect=record_phase):
            result = self.handle(self.payload, self.context)

        record = bridge_task_ledger.get(self.ledger_path, self.comment_id)
        self.assertIn("HASIL:", result)
        self.assertEqual(phases, ["APPROVAL_CONSUMED", "UPDATE_APPLIED"])
        self.assertEqual(record["update"], {
            "filename": "agent_core.py",
            "old_sha256": self.old_hash,
            "new_sha256": self.new_hash,
        })
        self.assertEqual(record["phase"], "UPDATE_APPLIED")
        self.assertEqual(self.target.read_bytes(), self.new_data)

    def test_missing_approval_leaves_prepared_metadata_and_does_not_modify_target(self):
        result = self.handle(self.payload, self.context)
        record = bridge_task_ledger.get(self.ledger_path, self.comment_id)
        self.assertIn("otorisasi pemilik repo tidak valid", result)
        self.assertEqual(record["phase"], "PREPARED")
        self.assertEqual(record["update"]["old_sha256"], self.old_hash)
        self.assertEqual(record["update"]["new_sha256"], self.new_hash)
        self.assertEqual(self.target.read_bytes(), self.old_data)

    def test_verified_repository_owner_uses_standing_project_authorization(self):
        context = dict(self.context, author_id=366860106)
        result = self.handle(self.payload, context)
        record = bridge_task_ledger.get(self.ledger_path, self.comment_id)
        self.assertIn("HASIL:", result)
        self.assertEqual(record["phase"], "UPDATE_APPLIED")
        self.assertEqual(self.target.read_bytes(), self.new_data)

    def test_untrusted_author_cannot_use_standing_project_authorization(self):
        context = dict(self.context, author_id=366860107)
        result = self.handle(self.payload, context)
        record = bridge_task_ledger.get(self.ledger_path, self.comment_id)
        self.assertIn("otorisasi pemilik repo tidak valid", result)
        self.assertEqual(record["phase"], "PREPARED")
        self.assertEqual(self.target.read_bytes(), self.old_data)

    def test_pinned_github_source_update_verifies_metadata_and_applies(self):
        target = self.root / "app.py"
        target.write_bytes(self.old_data)
        blob_sha = hashlib.sha1(
            b"blob " + str(len(self.new_data)).encode() + b"\0" + self.new_data
        ).hexdigest()
        payload = {
            "id": "github-source-test",
            "action": "apply_update_from_github",
            "filename": "app.py",
            "ref": "a" * 40,
            "expected_sha256": self.old_hash,
            "new_sha256": self.new_hash,
            "expected_blob_sha": blob_sha,
        }
        context = {
            "ledger_path": self.ledger_path,
            "comment_id": self.comment_id,
            "author_id": 366860106,
        }
        response = unittest.mock.Mock()
        response.status_code = 200
        response.json.return_value = {
            "type": "file",
            "path": "app.py",
            "sha": blob_sha,
            "encoding": "base64",
            "size": len(self.new_data),
            "content": base64.b64encode(self.new_data).decode("ascii"),
        }
        with patch.object(requests, "get", return_value=response) as get:
            result = self.handle(payload, context)
        get.assert_called_once()
        self.assertIn("HASIL:", result)
        self.assertEqual(target.read_bytes(), self.new_data)

    def test_pinned_github_source_rejects_wrong_blob_sha_without_write(self):
        target = self.root / "app.py"
        target.write_bytes(self.old_data)
        payload = {
            "id": "github-source-bad-blob",
            "action": "apply_update_from_github",
            "filename": "app.py",
            "ref": "a" * 40,
            "expected_sha256": self.old_hash,
            "new_sha256": self.new_hash,
            "expected_blob_sha": "0" * 40,
        }
        context = {
            "ledger_path": self.ledger_path,
            "comment_id": self.comment_id,
            "author_id": 366860106,
        }
        response = unittest.mock.Mock()
        response.status_code = 200
        response.json.return_value = {
            "type": "file",
            "path": "app.py",
            "sha": "1" * 40,
            "encoding": "base64",
            "size": len(self.new_data),
            "content": base64.b64encode(self.new_data).decode("ascii"),
        }
        with patch.object(requests, "get", return_value=response):
            result = self.handle(payload, context)
        self.assertIn("metadata sumber GitHub tidak cocok", result)
        self.assertEqual(target.read_bytes(), self.old_data)


    def test_update_failure_after_consumption_never_marks_update_applied(self):
        self.approve()
        with patch.object(
            bridge_update, "apply_update",
            side_effect=RuntimeError("simulated update failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated update failure"):
                self.handle(self.payload, self.context)
        record = bridge_task_ledger.get(self.ledger_path, self.comment_id)
        self.assertEqual(record["phase"], "APPROVAL_CONSUMED")
        self.assertEqual(self.target.read_bytes(), self.old_data)


if __name__ == "__main__":
    unittest.main()
