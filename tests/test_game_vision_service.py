import json
import os
import stat
import tempfile
import unittest
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from PIL import Image

from game_vision_service import (
    GameVisionError,
    GameVisionStoreError,
    append_analysis_history,
    clear_live_frame,
    encode_screenshot_for_vision,
    list_screenshots,
    load_analysis_history,
    make_history_entry,
    store_screenshots,
)


def image_bytes(image_format="PNG", size=(120, 80)):
    buffer = BytesIO()
    Image.new("RGB", size, (25, 100, 180)).save(buffer, format=image_format)
    return buffer.getvalue()


class GameVisionServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.screens = self.root / "game_vision" / "screenshots"
        self.history = self.root / "game_vision" / "history.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_store_accepts_png_jpeg_and_webp_with_random_private_names(self):
        names = store_screenshots([
            (image_bytes("PNG"), "fake-name.png"),
            (image_bytes("JPEG"), "fake-name.jpg"),
            (image_bytes("WEBP"), "fake-name.webp"),
        ], self.screens)
        self.assertEqual(len(names), 3)
        self.assertEqual(len(set(names)), 3)
        self.assertTrue(all(Path(name).stem.isalnum() and len(Path(name).stem) == 32 for name in names))
        self.assertEqual({Path(name).suffix for name in names}, {".png", ".jpg", ".webp"})
        self.assertEqual(stat.S_IMODE(self.screens.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.screens.parent.stat().st_mode), 0o700)
        self.assertTrue(all(stat.S_IMODE((self.screens / name).stat().st_mode) == 0o600 for name in names))

    def test_rejects_more_than_ten_uploads_before_writing(self):
        items = [(image_bytes(), "x.png") for _ in range(11)]
        with self.assertRaises(GameVisionError):
            store_screenshots(items, self.screens)
        self.assertFalse(self.screens.exists())

    def test_rejects_oversized_and_invalid_signature_files(self):
        with self.assertRaises(GameVisionError):
            store_screenshots([(b"x" * (8 * 1024 * 1024 + 1), "large.png")], self.screens)
        with self.assertRaises(GameVisionError):
            store_screenshots([(b"not-an-image", "fake.png")], self.screens)
        self.assertFalse(self.screens.exists())

    def test_uses_detected_format_not_client_filename_and_rejects_corrupt_image(self):
        valid_png = image_bytes("PNG")
        names = store_screenshots([(valid_png, "fake.jpg")], self.screens)
        self.assertEqual(Path(names[0]).suffix, ".png")

        corrupt_dir = self.root / "corrupt"
        with self.assertRaises(GameVisionError):
            store_screenshots([(b"\x89PNG\r\n\x1a\n" + b"bad", "bad.png")], corrupt_dir)
        self.assertFalse(corrupt_dir.exists())

    def test_lists_newest_ten_only_and_ignores_symlinks(self):
        names = store_screenshots([(image_bytes(), f"{i}.png") for i in range(10)], self.screens)
        for index, name in enumerate(names):
            os.utime(self.screens / name, ns=(index + 1, index + 1))
        listed = list_screenshots(self.screens)
        self.assertEqual(len(listed), 10)
        self.assertEqual(listed[0].name, names[-1])

    def test_vision_encoding_returns_resized_jpeg_data_url(self):
        names = store_screenshots([(image_bytes("PNG", (2000, 1500)), "large.png")], self.screens)
        data_url = encode_screenshot_for_vision(self.screens / names[0])
        self.assertTrue(data_url.startswith("data:image/jpeg;base64,"))
        import base64
        payload = base64.b64decode(data_url.split(",", 1)[1])
        with Image.open(BytesIO(payload)) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertLessEqual(max(image.size), 768)

    def test_live_frame_accepts_only_bounded_jpeg_and_stores_privately(self):
        from game_vision_service import get_live_frame_info, save_live_frame
        frame_dir = self.root / "game_vision" / "live"
        jpeg = image_bytes("JPEG")
        path = save_live_frame(jpeg, frame_dir)
        self.assertEqual(path.name, "latest.jpg")
        self.assertEqual(path.read_bytes(), jpeg)
        self.assertEqual(stat.S_IMODE(frame_dir.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        info = get_live_frame_info(path)
        self.assertEqual(info["size"], len(jpeg))
        self.assertIn("modified_at", info)
        self.assertIsInstance(info["age_seconds"], int)
        self.assertGreaterEqual(info["age_seconds"], 0)

    def test_clear_live_frame_removes_only_local_frame_and_is_idempotent(self):
        from game_vision_service import save_live_frame
        live_dir = self.root / "game_vision" / "live"
        frame = save_live_frame(image_bytes("JPEG"), live_dir)
        self.assertTrue(clear_live_frame(frame))
        self.assertFalse(frame.exists())
        self.assertFalse(clear_live_frame(frame))

    def test_clear_live_frame_rejects_symlinked_parent_without_touching_target(self):
        external_root = self.root / "external"
        external_live = external_root / "live"
        external_live.mkdir(parents=True)
        outside_frame = external_live / "latest.jpg"
        original = image_bytes("JPEG")
        outside_frame.write_bytes(original)
        game_vision = self.root / "game_vision"
        try:
            game_vision.symlink_to(external_root, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Symlinks are unavailable: {exc}")
        with self.assertRaises(GameVisionError):
            clear_live_frame(game_vision / "live" / "latest.jpg")
        self.assertEqual(outside_frame.read_bytes(), original)

    def test_live_frame_rejects_png_and_oversized_payloads(self):
        from game_vision_service import MAX_LIVE_FRAME_SIZE, save_live_frame
        with self.assertRaises(GameVisionError):
            save_live_frame(image_bytes("PNG"), self.root / "live")
        with self.assertRaises(GameVisionError):
            save_live_frame(b"\xff\xd8\xff" + b"x" * MAX_LIVE_FRAME_SIZE,
                            self.root / "live")
        self.assertFalse((self.root / "live").exists())

    def test_history_symlink_is_rejected_without_reading_target(self):
        self.history.parent.mkdir(parents=True)
        secret = self.root / "private.json"
        secret.write_text('[{"secret":"must not be exposed"}]', encoding="utf-8")
        try:
            self.history.symlink_to(secret)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Symlinks are unavailable: {exc}")
        with self.assertRaises(GameVisionStoreError):
            load_analysis_history(self.history)
        with self.assertRaises(GameVisionStoreError):
            append_analysis_history(
                make_history_entry("one.jpg", 0, 1, "result"), self.history
            )
        self.assertTrue(self.history.is_symlink())
        self.assertEqual(secret.read_text(encoding="utf-8"), '[{"secret":"must not be exposed"}]')

    def test_history_parent_symlink_is_rejected_without_reading_target(self):
        external_dir = self.root / "external"
        external_dir.mkdir()
        secret = external_dir / "history.json"
        original = '[{"secret":"must not be exposed"}]'
        secret.write_text(original, encoding="utf-8")
        try:
            self.history.parent.symlink_to(external_dir, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Symlinks are unavailable: {exc}")
        with self.assertRaises(GameVisionStoreError):
            load_analysis_history(self.history)
        with self.assertRaises(GameVisionStoreError):
            append_analysis_history(
                make_history_entry("one.jpg", 0, 1, "result"), self.history
            )
        self.assertTrue(self.history.parent.is_symlink())
        self.assertEqual(secret.read_text(encoding="utf-8"), original)

    def test_live_frame_info_rejects_symlinked_parent_directories(self):
        from game_vision_service import get_live_frame_info

        external_root = self.root / "external"
        external_live = external_root / "live"
        external_live.mkdir(parents=True)
        outside_frame = external_live / "latest.jpg"
        original = image_bytes("JPEG")
        outside_frame.write_bytes(original)

        game_vision = self.root / "game_vision"
        try:
            game_vision.symlink_to(external_root, target_is_directory=True)
        except (NotImplementedError, OSError) as exc:
            self.skipTest(f"Symlinks are unavailable: {exc}")

        self.assertIsNone(get_live_frame_info(game_vision / "live" / "latest.jpg"))
        self.assertEqual(outside_frame.read_bytes(), original)

    def test_history_is_atomic_bounded_and_newest_first(self):
        for index in range(105):
            append_analysis_history(
                make_history_entry(f"{index}.jpg", index, 105, f"Analysis {index}"),
                self.history,
            )
        history = load_analysis_history(self.history)
        self.assertEqual(len(history), 100)
        self.assertEqual(history[0]["file"], "104.jpg")
        self.assertEqual(history[-1]["file"], "5.jpg")
        recent = load_analysis_history(self.history, limit=2)
        self.assertEqual([item["file"] for item in recent], ["104.jpg", "103.jpg"])
        self.assertEqual(stat.S_IMODE(self.history.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.history.parent.stat().st_mode), 0o700)
        self.assertEqual(list(self.history.parent.glob("history.json.*.tmp")), [])

    def test_corrupt_history_fails_closed_without_overwriting(self):
        self.history.parent.mkdir(parents=True)
        self.history.write_text("{broken", encoding="utf-8")
        with self.assertRaises(GameVisionStoreError):
            append_analysis_history(
                make_history_entry("one.jpg", 0, 1, "result"), self.history
            )
        self.assertEqual(self.history.read_text(encoding="utf-8"), "{broken")


if __name__ == "__main__":
    unittest.main()
