import json
import tempfile
import unittest
from pathlib import Path

import bridge_approval


class ApprovalStoreHardeningTests(unittest.TestCase):
    def _load_raw(self, raw):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "approvals.json"
            path.write_text(raw, encoding="utf-8")
            with self.assertRaises(RuntimeError):
                bridge_approval._load(path)

    def test_duplicate_json_keys_are_rejected(self):
        self._load_raw('{"approvals":{},"approvals":{}}')

    def test_non_finite_expiry_is_rejected(self):
        raw = '{"approvals":{"task":{"filename":"README.md","old_hash":"' + 'a' * 64 + '","new_hash":"' + 'b' * 64 + '","created_at":1,"expires_at":NaN}}}'
        self._load_raw(raw)

    def test_boolean_timestamp_is_rejected(self):
        item = {"filename": "README.md", "old_hash": "a" * 64, "new_hash": "b" * 64, "created_at": True, "expires_at": 200}
        self._load_raw(json.dumps({"approvals": {"task": item}}))

    def test_expiry_must_follow_creation_and_respect_ttl(self):
        for created, expires in ((200, 100), (1, 1 + bridge_approval.TTL_SECONDS + 1)):
            item = {"filename": "README.md", "old_hash": "a" * 64, "new_hash": "b" * 64, "created_at": created, "expires_at": expires}
            self._load_raw(json.dumps({"approvals": {"task": item}}))


if __name__ == "__main__":
    unittest.main()