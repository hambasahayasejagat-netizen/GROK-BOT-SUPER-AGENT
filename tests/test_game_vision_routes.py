import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import app as app_module
from app import app


def png_bytes():
    buffer = BytesIO()
    Image.new("RGB", (30, 20), (20, 80, 160)).save(buffer, format="PNG")
    return buffer.getvalue()


def jpeg_bytes():
    buffer = BytesIO()
    Image.new("RGB", (30, 20), (20, 80, 160)).save(buffer, format="JPEG")
    return buffer.getvalue()


class GameVisionRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.screens = self.root / "screenshots"
        self.history = self.root / "history.json"
        self.live_dir = self.root / "live"
        with app_module.GAME_VISION_PAIRING_LOCK:
            app_module.GAME_VISION_PAIRING_STATE.update({
                "token": None, "expires_at": 0.0, "last_frame_at": 0.0,
            })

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
        self.assertIn("startGameVisionPairing()", page)
        self.assertIn("analyzeLatestLiveFrame()", page)
        self.assertIn("clearLatestLiveFrame()", page)
        self.assertIn("startGameVisionPairing()", page)
        self.assertIn("stopGameVisionPairing()", page)
        self.assertIn("hanya dikirim ke Groq saat kamu menekan tombol analisis", page)

    def test_pairing_start_and_stop_require_exact_same_origin(self):
        missing = self.client.post("/game-vision/pairing/start", json={})
        cross_origin = self.client.post(
            "/game-vision/pairing/start", json={},
            headers={"Origin": "https://attacker.example"},
        )
        malformed = self.client.post(
            "/game-vision/pairing/start", json={},
            headers={"Origin": "null"},
        )
        self.assertEqual(missing.status_code, 403)
        self.assertEqual(cross_origin.status_code, 403)
        self.assertEqual(malformed.status_code, 403)
        self.assertIsNone(app_module.GAME_VISION_PAIRING_STATE["token"])

        started = self.client.post(
            "/game-vision/pairing/start", json={},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(started.status_code, 200)
        token = started.get_json()["token"]
        rejected_stop = self.client.post(
            "/game-vision/pairing/stop", json={},
            headers={"Origin": "http://attacker.example"},
        )
        self.assertEqual(rejected_stop.status_code, 403)
        self.assertEqual(app_module.GAME_VISION_PAIRING_STATE["token"], token)
        accepted_stop = self.client.post(
            "/game-vision/pairing/stop", json={},
            headers={"Origin": "http://localhost"},
        )
        self.assertEqual(accepted_stop.status_code, 200)
        self.assertIsNone(app_module.GAME_VISION_PAIRING_STATE["token"])

    def test_pairing_accepts_loopback_frame_and_stop_invalidates_token(self):
        with patch("app.GAME_VISION_LIVE_DIR", self.live_dir), patch(
            "app.GAME_VISION_LIVE_FRAME_FILE", self.live_dir / "latest.jpg"
        ):
            started = self.client.post("/game-vision/pairing/start", json={}, headers={"Origin": "http://localhost"})
            self.assertEqual(started.status_code, 200)
            token = started.get_json()["token"]
            self.assertEqual(len(token), 43)

            frame = self.client.post(
                "/game-vision/live-frame",
                data=jpeg_bytes(),
                content_type="image/jpeg",
                headers={"X-Game-Vision-Token": token},
            )
            self.assertEqual(frame.status_code, 202)
            self.assertTrue((self.live_dir / "latest.jpg").exists())

            status = self.client.get("/game-vision/live/status")
            self.assertTrue(status.get_json()["active"])
            self.assertIsNotNone(status.get_json()["frame"])

            stopped = self.client.post("/game-vision/pairing/stop", json={}, headers={"Origin": "http://localhost"})
            self.assertEqual(stopped.status_code, 200)
            self.assertFalse(self.client.get("/game-vision/live/status").get_json()["active"])
            rejected = self.client.post(
                "/game-vision/live-frame", data=jpeg_bytes(),
                content_type="image/jpeg",
                headers={"X-Game-Vision-Token": token},
            )
            self.assertEqual(rejected.status_code, 403)

    def test_clear_live_frame_requires_same_origin_and_inactive_pairing(self):
        from game_vision_service import save_live_frame
        frame_path = save_live_frame(jpeg_bytes(), self.live_dir)
        with patch("app.GAME_VISION_LIVE_FRAME_FILE", frame_path):
            no_origin = self.client.post("/game-vision/live/clear", json={})
            self.assertEqual(no_origin.status_code, 403)
            self.assertTrue(frame_path.exists())

            started = self.client.post(
                "/game-vision/pairing/start", json={},
                headers={"Origin": "http://localhost"},
            )
            self.assertEqual(started.status_code, 200)
            active = self.client.post(
                "/game-vision/live/clear", json={},
                headers={"Origin": "http://localhost"},
            )
            self.assertEqual(active.status_code, 409)
            self.assertTrue(frame_path.exists())

            stopped = self.client.post(
                "/game-vision/pairing/stop", json={},
                headers={"Origin": "http://localhost"},
            )
            self.assertEqual(stopped.status_code, 200)
            cleared = self.client.post(
                "/game-vision/live/clear", json={},
                headers={"Origin": "http://localhost"},
            )
            self.assertEqual(cleared.status_code, 200)
            self.assertTrue(cleared.get_json()["removed"])
            self.assertFalse(frame_path.exists())
            self.assertEqual(cleared.get_json()["status"], "cleared")

    def test_clear_live_frame_returns_success_when_frame_is_already_missing(self):
        with patch("app.GAME_VISION_LIVE_FRAME_FILE", self.live_dir / "latest.jpg"):
            response = self.client.post(
                "/game-vision/live/clear", json={},
                headers={"Origin": "http://localhost"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["removed"])

    def test_pairing_token_expires_after_five_minutes(self):
        with patch("app.time.monotonic", return_value=1000.0):
            started = self.client.post("/game-vision/pairing/start", json={}, headers={"Origin": "http://localhost"})
        token = started.get_json()["token"]
        with patch("app.time.monotonic", return_value=1301.0):
            expired = self.client.post(
                "/game-vision/live-frame", data=jpeg_bytes(),
                content_type="image/jpeg",
                headers={"X-Game-Vision-Token": token},
            )
            status = self.client.get("/game-vision/live/status")
        self.assertEqual(expired.status_code, 403)
        self.assertFalse(status.get_json()["active"])

    def test_live_frame_enforces_one_frame_per_second(self):
        with patch("app.GAME_VISION_LIVE_DIR", self.live_dir), patch(
            "app.time.monotonic", side_effect=[1000.0, 1001.0, 1001.5]
        ):
            token = self.client.post("/game-vision/pairing/start", json={}, headers={"Origin": "http://localhost"}).get_json()["token"]
            first = self.client.post(
                "/game-vision/live-frame", data=jpeg_bytes(),
                content_type="image/jpeg", headers={"X-Game-Vision-Token": token},
            )
            second = self.client.post(
                "/game-vision/live-frame", data=jpeg_bytes(),
                content_type="image/jpeg", headers={"X-Game-Vision-Token": token},
            )
        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.status_code, 429)

    def test_live_frame_rejects_payload_over_two_megabytes(self):
        from game_vision_service import MAX_LIVE_FRAME_SIZE
        token = self.client.post("/game-vision/pairing/start", json={}, headers={"Origin": "http://localhost"}).get_json()["token"]
        oversized = b"\\xff\\xd8\\xff" + b"x" * MAX_LIVE_FRAME_SIZE
        response = self.client.post(
            "/game-vision/live-frame", data=oversized,
            content_type="image/jpeg", headers={"X-Game-Vision-Token": token},
        )
        self.assertEqual(response.status_code, 413)
        self.assertFalse((self.live_dir / "latest.jpg").exists())

    def test_live_frame_rejects_wrong_token_non_jpeg_and_non_loopback_peer(self):
        with patch("app.GAME_VISION_LIVE_DIR", self.live_dir):
            token = self.client.post("/game-vision/pairing/start", json={}, headers={"Origin": "http://localhost"}).get_json()["token"]
            wrong = self.client.post(
                "/game-vision/live-frame", data=jpeg_bytes(),
                content_type="image/jpeg", headers={"X-Game-Vision-Token": "wrong"},
            )
            self.assertEqual(wrong.status_code, 403)
            wrong_type = self.client.post(
                "/game-vision/live-frame", data=png_bytes(),
                content_type="image/png", headers={"X-Game-Vision-Token": token},
            )
            self.assertEqual(wrong_type.status_code, 415)
            remote = self.client.post(
                "/game-vision/live-frame", data=jpeg_bytes(),
                content_type="image/jpeg", headers={"X-Game-Vision-Token": token},
                environ_overrides={"REMOTE_ADDR": "192.0.2.5"},
            )
            self.assertEqual(remote.status_code, 403)

    @patch.dict(os.environ, {"GROQ_API_KEY": "vision-test-key"})
    def test_analyze_live_frame_is_manual_and_persists_history(self):
        from game_vision_service import save_live_frame
        save_live_frame(jpeg_bytes(), self.live_dir)
        with patch("app.GAME_VISION_LIVE_FRAME_FILE", self.live_dir / "latest.jpg"), patch(
            "app.GAME_VISION_HISTORY_FILE", self.history
        ), patch("app.complete_chat", return_value="Saldo R terlihat.") as complete:
            response = self.client.post("/game-vision/analyze-live", json={}, headers={"Origin": "http://localhost"})
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["analysis"], "Saldo R terlihat.")
        self.assertIn("frame_modified_at", data)
        self.assertIsInstance(data["frame_age_seconds"], int)
        self.assertGreaterEqual(data["frame_age_seconds"], 0)
        history = json.loads(self.history.read_text(encoding="utf-8"))
        self.assertEqual(history[0]["frame_modified_at"], data["frame_modified_at"])
        self.assertEqual(history[0]["frame_age_seconds"], data["frame_age_seconds"])
        self.assertEqual(complete.call_args.kwargs["model"], "qwen/qwen3.8-27b")
        self.assertEqual(complete.call_args.kwargs["max_completion_tokens"], 1200)
        self.assertTrue(self.history.exists())

    @patch.dict(os.environ, {"GROQ_API_KEY": "vision-test-key"})
    def test_analyze_live_frame_allows_old_frame_and_reports_its_age(self):
        from game_vision_service import save_live_frame
        frame_path = save_live_frame(jpeg_bytes(), self.live_dir)
        old_time = 1_700_000_000
        os.utime(frame_path, (old_time, old_time))
        fixed_now = datetime.fromisoformat("2023-11-14T22:14:02+00:00")
        with patch("app.GAME_VISION_LIVE_FRAME_FILE", frame_path), patch(
            "app.GAME_VISION_HISTORY_FILE", self.history
        ), patch("app.datetime") as datetime_mock, patch(
            "app.complete_chat", return_value="Frame lama dianalisis."
        ) as complete:
            datetime_mock.fromisoformat.side_effect = datetime.fromisoformat
            datetime_mock.now.return_value = fixed_now
            response = self.client.post(
                "/game-vision/analyze-live", json={},
                headers={"Origin": "http://localhost"},
            )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["analysis"], "Frame lama dianalisis.")
        self.assertEqual(data["frame_modified_at"], "2023-11-14T22:13:20+00:00")
        self.assertEqual(data["frame_age_seconds"], 42)
        history = json.loads(self.history.read_text(encoding="utf-8"))
        self.assertEqual(history[0]["frame_age_seconds"], data["frame_age_seconds"])
        complete.assert_called_once()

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
                headers={"Origin": "http://localhost"},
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
                headers={"Origin": "http://localhost"},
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
            response = self.client.post("/game-vision/analyze", json={"offset": 1}, headers={"Origin": "http://localhost"})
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
            invalid = self.client.post("/game-vision/analyze", json={"offset": True}, headers={"Origin": "http://localhost"})
            self.assertEqual(invalid.status_code, 400)
            with patch.dict(os.environ, {}, clear=True):
                missing = self.client.post("/game-vision/analyze", json={"offset": 0}, headers={"Origin": "http://localhost"})
        self.assertEqual(missing.status_code, 503)


    def test_screenshot_mutations_reject_missing_and_cross_origin_requests(self):
        def post_kwargs(path):
            if path == "/game-vision/upload":
                return {
                    "data": {"screenshots": (BytesIO(png_bytes()), "screen.png")},
                    "content_type": "multipart/form-data",
                }
            return {"json": {"offset": 0}} if path.endswith("/analyze") else {"json": {}}

        for path in (
            "/game-vision/upload",
            "/game-vision/analyze",
            "/game-vision/analyze-live",
        ):
            with self.subTest(path=path):
                missing = self.client.post(path, **post_kwargs(path))
                cross_origin = self.client.post(
                    path,
                    headers={"Origin": "https://attacker.example"},
                    **post_kwargs(path),
                )
                self.assertEqual(missing.status_code, 403)
                self.assertEqual(cross_origin.status_code, 403)
        self.assertFalse(self.screens.exists())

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


    @patch.dict(os.environ, {"GROQ_API_KEY": "vision-test-key"})
    def test_receiving_live_frame_never_triggers_groq_or_analysis_history(self):
        with patch("app.GAME_VISION_LIVE_DIR", self.live_dir), patch(
            "app.GAME_VISION_LIVE_FRAME_FILE", self.live_dir / "latest.jpg"
        ), patch("app.GAME_VISION_HISTORY_FILE", self.history), patch(
            "app.complete_chat"
        ) as complete:
            started = self.client.post(
                "/game-vision/pairing/start", json={},
                headers={"Origin": "http://localhost"},
            )
            self.assertEqual(started.status_code, 200)
            token = started.get_json()["token"]

            received = self.client.post(
                "/game-vision/live-frame",
                data=jpeg_bytes(),
                content_type="image/jpeg",
                headers={"X-Game-Vision-Token": token},
            )

            self.assertEqual(received.status_code, 202)
            self.assertEqual(received.get_json()["status"], "frame_received")
            self.assertTrue((self.live_dir / "latest.jpg").is_file())
            self.assertFalse(self.history.exists())
            complete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
