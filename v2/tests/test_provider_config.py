import os
import stat
import tempfile
import unittest
from pathlib import Path

from grok_v2.provider_config import (
    DEFAULT_CHAT_MODEL,
    load_provider_settings,
    save_provider_settings,
)


class TestProviderConfig(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path = Path(self.temp_dir.name) / "private" / "provider.json"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_save_and_load_private_provider_settings(self):
        saved_path = save_provider_settings(
            "test-key-never-real",
            vision_model="test-vision-model",
            path=self.path,
        )
        self.assertEqual(saved_path, self.path)
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.path.parent.stat().st_mode), 0o700)
        self.assertEqual(
            load_provider_settings(self.path),
            {
                "chat_provider": "groq",
                "groq_api_key": "test-key-never-real",
                "groq_model": DEFAULT_CHAT_MODEL,
                "groq_vision_model": "test-vision-model",
            },
        )

    def test_insecure_file_permissions_fail_closed(self):
        save_provider_settings("test-key", path=self.path)
        os.chmod(self.path, 0o644)
        self.assertEqual(load_provider_settings(self.path), {})

    def test_insecure_directory_permissions_fail_closed(self):
        save_provider_settings("test-key", path=self.path)
        os.chmod(self.path.parent, 0o755)
        self.assertEqual(load_provider_settings(self.path), {})

    def test_symlinked_config_file_is_rejected(self):
        self.path.parent.mkdir(parents=True)
        target = Path(self.temp_dir.name) / "target.json"
        target.write_text('{"chat_provider":"groq","groq_api_key":"test-key"}')
        os.chmod(target, 0o600)
        self.path.symlink_to(target)
        self.assertEqual(load_provider_settings(self.path), {})
        with self.assertRaises(ValueError):
            save_provider_settings("replacement-key", path=self.path)

    def test_invalid_or_incomplete_config_fails_closed(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"chat_provider":"other","groq_api_key":"x"}')
        os.chmod(self.path, 0o600)
        self.assertEqual(load_provider_settings(self.path), {})
        self.path.write_text("{invalid")
        self.assertEqual(load_provider_settings(self.path), {})

    def test_empty_api_key_is_rejected(self):
        with self.assertRaises(ValueError):
            save_provider_settings("  ", path=self.path)


if __name__ == "__main__":
    unittest.main()
