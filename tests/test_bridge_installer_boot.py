import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bridge_v2_install as installer


class BridgeBootInstallerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        self.home.mkdir()
        self.root = self.home / "GROK-BOT-SUPER-AGENT"
        self.root.mkdir()
        self.env_patch = patch.dict(os.environ, {"HOME": str(self.home)})
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)

    def _boot_path(self):
        return self.home / ".termux" / "boot" / "start-grok-bridge"

    def test_existing_boot_script_is_backed_up_and_restored(self):
        boot = self._boot_path()
        boot.parent.mkdir(parents=True)
        original = b"#!/bin/bash\n# user custom boot\npython bridge_agent.py\n"
        boot.write_bytes(original)
        boot.chmod(0o700)
        backup = self.root / "backup"
        backup.mkdir(mode=0o700)

        installer._backup_boot_script(backup)
        installer._install_v2_boot_script(self.root)
        installed = boot.read_text()

        self.assertIn("bridge_agent_v2.py", installed)
        self.assertIn("nohup", installed)
        self.assertIn("exclusive instance lock", installed)
        self.assertNotIn("pgrep", installed)
        self.assertNotIn("python bridge_agent.py", installed)
        self.assertEqual(stat.S_IMODE(boot.stat().st_mode), 0o700)

        installer._restore_boot_script(backup)
        self.assertEqual(boot.read_bytes(), original)
        self.assertEqual(stat.S_IMODE(boot.stat().st_mode), 0o700)

    def test_absent_boot_script_is_removed_during_rollback(self):
        backup = self.root / "backup"
        backup.mkdir(mode=0o700)

        installer._backup_boot_script(backup)
        installer._install_v2_boot_script(self.root)
        self.assertTrue(self._boot_path().is_file())

        installer._restore_boot_script(backup)
        self.assertFalse(self._boot_path().exists())

    def test_symlink_boot_script_is_rejected_without_following(self):
        boot = self._boot_path()
        boot.parent.mkdir(parents=True)
        target = self.home / "outside"
        target.write_text("leave untouched")
        boot.symlink_to(target)
        backup = self.root / "backup"
        backup.mkdir(mode=0o700)

        with self.assertRaises(OSError):
            installer._backup_boot_script(backup)
        self.assertEqual(target.read_text(), "leave untouched")


if __name__ == "__main__":
    unittest.main()
