"""Regression tests for safe Bridge V2 installer filesystem operations."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_v2_install as installer


class InstallerFilesystemTests(unittest.TestCase):
    def test_exclusive_writer_never_follows_existing_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            victim = root / "victim.txt"
            victim.write_text("untouched", encoding="utf-8")
            link = root / "target.install-tmp"
            link.symlink_to(victim)

            with self.assertRaises(FileExistsError):
                installer._write_new_file(link, b"attacker")

            self.assertEqual(victim.read_text(encoding="utf-8"), "untouched")
            self.assertTrue(link.is_symlink())

    def test_atomic_replace_rejects_preexisting_temp_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "target.py"
            target.write_text("old", encoding="utf-8")
            victim = root / "victim.txt"
            victim.write_text("safe", encoding="utf-8")
            (root / "target.py.install-tmp").symlink_to(victim)

            with self.assertRaises(FileExistsError):
                installer._atomic_replace(target, b"new", 0o600)

            self.assertEqual(target.read_text(encoding="utf-8"), "old")
            self.assertEqual(victim.read_text(encoding="utf-8"), "safe")

    def test_atomic_replace_writes_regular_file_and_preserves_requested_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target.py"
            installer._atomic_replace(target, b"new-content", 0o640)

            self.assertEqual(target.read_bytes(), b"new-content")
            self.assertEqual(target.stat().st_mode & 0o777, 0o640)
            self.assertFalse((target.parent / "target.py.install-tmp").exists())

    def test_backup_rejects_symlink_source_without_reading_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backup = root / "backup"
            backup.mkdir()
            victim = root / "secret"
            victim.write_text("secret", encoding="utf-8")
            (root / "bridge_agent_v2.py").symlink_to(victim)

            with self.assertRaises(OSError):
                installer._backup_existing(root, backup, "bridge_agent_v2.py")

            self.assertFalse((backup / "bridge_agent_v2.py").exists())
            self.assertEqual(victim.read_text(encoding="utf-8"), "secret")

    def test_backup_copies_regular_file_into_private_exclusive_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backup = root / "backup"
            backup.mkdir()
            source = root / "bridge_agent_v2.py"
            source.write_bytes(b"preserve-me")
            source.chmod(0o644)

            self.assertTrue(installer._backup_existing(root, backup, source.name))
            saved = backup / source.name
            self.assertEqual(saved.read_bytes(), b"preserve-me")
            self.assertEqual(saved.stat().st_mode & 0o777, 0o600)

    def test_backup_directory_rejects_symlink_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            elsewhere = root / "elsewhere"
            elsewhere.mkdir()
            (root / "bridge_v2_install_backups").symlink_to(elsewhere, target_is_directory=True)

            with self.assertRaises(RuntimeError):
                installer._make_backup_dir(root)

            self.assertEqual(list(elsewhere.iterdir()), [])

    def test_restore_replaces_files_and_removes_only_new_regular_targets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            backup = root / "backup"
            backup.mkdir()
            (backup / "bridge_agent_v2.py").write_bytes(b"old bridge")
            (root / "bridge_agent_v2.py").write_bytes(b"new bridge")
            (root / "bridge_update.py").write_bytes(b"new only")

            with patch.object(installer, "SOURCES", {
                "candidate.py": "bridge_agent_v2.py",
                "update.py": "bridge_update.py",
            }):
                installer.restore(backup, root)

            self.assertEqual((root / "bridge_agent_v2.py").read_bytes(), b"old bridge")
            self.assertFalse((root / "bridge_update.py").exists())


if __name__ == "__main__":
    unittest.main()
