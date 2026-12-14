"""Tests for the pinned Termux bootstrap."""
import base64
import hashlib
import json
import unittest
from unittest.mock import MagicMock, patch

import bridge_v2_bootstrap as bootstrap


class BootstrapTests(unittest.TestCase):
    def test_fetches_installer_at_immutable_reviewed_ref_and_checks_git_blob_hash(self):
        data = b"V2_PROVISION_STATUS INSTALL_REF"
        payload = {
            "path": bootstrap.INSTALLER_PATH,
            "encoding": "base64",
            "content": base64.b64encode(data).decode("ascii"),
            "size": len(data),
            "sha": hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest(),
        }
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with patch.object(bootstrap.urllib.request, "urlopen", return_value=response) as urlopen:
            self.assertEqual(bootstrap._fetch_pinned_installer("test-token"), data)
        request = urlopen.call_args.args[0]
        self.assertIn(bootstrap.BOOTSTRAP_REF, request.full_url)
        self.assertEqual(request.get_header("Authorization"), "Bearer test-token")

    def test_rejects_installer_with_mismatched_blob_hash(self):
        data = b"V2_PROVISION_STATUS INSTALL_REF"
        payload = {
            "path": bootstrap.INSTALLER_PATH,
            "encoding": "base64",
            "content": base64.b64encode(data).decode("ascii"),
            "size": len(data),
            "sha": "0" * 40,
        }
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
        with patch.object(bootstrap.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "Hash installer"):
                bootstrap._fetch_pinned_installer("test-token")

    def test_bootstrap_ref_is_a_full_commit_sha(self):
        self.assertEqual(bootstrap.BOOTSTRAP_REF, "f40e66c6e0af89c24fb39a172170bd5f67b36d58")
        self.assertRegex(bootstrap.BOOTSTRAP_REF, r"^[0-9a-f]{40}$")


if __name__ == "__main__":
    unittest.main()
