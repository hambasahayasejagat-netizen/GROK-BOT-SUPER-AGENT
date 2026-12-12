import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import app


def png_bytes():
    buffer = BytesIO()
    Image.new("RGB", (30, 20), (20, 80, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


class GameVisionRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.screens = self.root / "screenshots"
        self.history = self.root / "history.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_dashboard_exposes_manual_local_game_vision_controls(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('id="uploadGameScreenshot"', page)
        self.assertIn('id="gameVisionStatus"', page)
        self.assertIn("uploadGameScreenshots()", page)
        self.assertIn("analyzeGameScreenshots()", page)
        self.assertIn("hanya dikirim ke Groq saat kamu menekan tombol analisis", page)

    def test_upload_stores_locally_without_calling_groq(self):
        with patch("app.GAME_VISION_SCREENSHOT_DIR", self.screens), patch(
            "app.complete_chat"
        ) as complete:
            response = self.client.post(
                "/game-vision/upload",
                data={"screenshots": [
                    (BytesIO(png_bytes()), "screen.png"),
                    (BytesIO(png_bytes()), "second.png"),
                ]},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 201)
        data = response.get_json()
        self.assertEqual(data["count"], 2)
        self.assertEqual(len(list(self.screens.iterdir())), 2)
        complete.assert_not_called()

    def test_upload_rejects_more_than_ten_files(self):
        with patch("app.GAME_VISION_SCREENSHOT_DIR", self.screens):
            response = self.client.post(
                "/game-vision/upload",
                data={"screenshots": [(BytesIO(png_bytes()), f"{i}.png") for i in range(11)]},
                content_type="multipart/form-data",
            )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.screens.exists())

    @patch.dict(os.environ, {"GROQ_API_KEY": "vision-test-key"})
    def test_analyze_sends_one_selected_image_manually_and_saves_history(self):
        from game_vision_service import list_screenshots, store_screenshots
        names = store_screenshots([(png_bytes(), "one.png"), (png_bytes(), "two.png")], self.screens)
        expected = list_screenshots(self.screens)[1].name
        with patch("app.GAME_VISION_SCREENSHOT_DIR", self.screens), patch(
            "app.GAME_VISION_HISTORY_FILE", self.history
        ), patch("app.complete_chat", return_value="Saldo R 0.67; power 58.8 Eh/s.") as complete:
            response = self.client.post("/game-vision/analyze", json={"offset": 1})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["status"], "analyzed")
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["offset"], 1)
        self.assertEqual(data["results"][0]["files"], [expected])
        self.assertIn(expected, names)
        self.assertEqual(data["results"][0]["analysis"], "Saldo R 0.67; power 58.8 Eh/s.")
        kwargs = complete.call_args.kwargs
        self.assertEqual(kwargs["model"], "qwen/qwen3.8-27b")
        self.assertEqual(kwargs["max_completion_tokens"], 1200)
        content = kwargs["messages"][1]["content"]
        self.assertEqual(content[1]["type"], "image_url")
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertTrue(self.history.exists())

    def test_analyze_rejects_invalid_offset_and_missing_key(self):
        from game_vision_service import store_screenshots
        store_screenshots([(png_bytes(), "one.png")], self.screens)
        with patch("app.GAME_VISION_SCREENSHOT_DIR", self.screens):
            invalid = self.client.post("/game-vision/analyze", json={"offset": True})
            self.assertEqual(invalid.status_code, 400)
            with patch.dict(os.environ, {}, clear=True):
                missing = self.client.post("/game-vision/analyze", json={"offset": 0})
        self.assertEqual(missing.status_code, 503)

    def test_status_and_history_endpoints_return_local_metadata(self):
        from game_vision_service import append_analysis_history, make_history_entry, store_screenshots
        names = store_screenshots([(png_bytes(), "one.png")], self.screens)
        append_analysis_history(make_history_entry(names[0], 0, 1, "Analisis"), self.history)
        with patch("app.GAME_VISION_SCREENSHOT_DIR", self.screens), patch(
            "app.GAME_VISION_HISTORY_FILE", self.history
        ):
            status = self.client.get("/game-vision/status")
            history = self.client.get("/game-vision/history")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.get_json()["total"], 1)
        self.assertEqual(history.status_code, 200)
        self.assertEqual(history.get_json()["history"][0]["analysis"], "Analisis")


if __name__ == "__main__":
    unittest.main()
