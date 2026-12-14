"""Tests for the non-destructive, pinned V2 source provisioner."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_v2_provision as provisioner


class V2ProvisionerTests(unittest.TestCase):
    def test_existing_v2_tree_is_skipped_without_reading_credentials_or_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            existing = root / "v2"
            existing.mkdir()
            sentinel = existing / "user-data.json"
            sentinel.write_text("keep", encoding="utf-8")
            with patch.object(provisioner, "_token") as token:
                result = provisioner.provision_v2(root)
            self.assertIn("SKIPPED_EXISTING", result)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
            token.assert_not_called()

    def test_installs_exact_allowlisted_files_when_v2_is_absent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(provisioner, "_token", return_value="test-token"):
                with patch.object(provisioner, "_fetch_file", side_effect=lambda path, _token: path.encode()):
                    result = provisioner.provision_v2(root)
            self.assertIn("V2_PROVISION_STATUS: SUCCESS", result)
            self.assertIn(f"V2_FILES_INSTALLED: {len(provisioner.V2_PATHS)}", result)
            for relative in provisioner.V2_PATHS:
                self.assertEqual((root / relative).read_bytes(), relative.encode())
            self.assertEqual((root / "v2").stat().st_mode & 0o777, 0o700)

    def test_existing_workflow_file_aborts_and_rolls_back_only_created_v2_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            workflow_dir = root / ".github" / "workflows"
            workflow_dir.mkdir(parents=True)
            existing = workflow_dir / "v2-foundation.yml"
            existing.write_text("user-owned", encoding="utf-8")
            with patch.object(provisioner, "_token", return_value="test-token"):
                with patch.object(provisioner, "_fetch_file", side_effect=lambda path, _token: path.encode()):
                    with self.assertRaises(FileExistsError):
                        provisioner.provision_v2(root)
            self.assertEqual(existing.read_text(encoding="utf-8"), "user-owned")
            self.assertFalse((root / "v2").exists())

    def test_rejects_symlinked_parent_directory_and_preserves_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root / "outside"
            outside.mkdir()
            victim = outside / "v2-foundation.yml"
            victim.write_text("untouched", encoding="utf-8")
            (root / ".github").symlink_to(outside, target_is_directory=True)
            with patch.object(provisioner, "_token", return_value="test-token"):
                with patch.object(provisioner, "_fetch_file", side_effect=lambda path, _token: path.encode()):
                    with self.assertRaisesRegex(RuntimeError, "tidak aman"):
                        provisioner.provision_v2(root)
            self.assertEqual(victim.read_text(encoding="utf-8"), "untouched")
            self.assertFalse((root / "v2").exists())

    def test_source_commit_is_pinned_to_reviewed_pr_91_head(self):
        self.assertEqual(
            provisioner.V2_INSTALL_REF,
            "d1026a6b40979b1104540954273d3d02e00affbf",
        )
        self.assertEqual(len(provisioner.V2_PATHS), 19)
        self.assertTrue(all(path.startswith("v2/") or path == ".github/workflows/v2-foundation.yml"
                            for path in provisioner.V2_PATHS))


if __name__ == "__main__":
    unittest.main()
