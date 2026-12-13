import os
import unittest
from unittest.mock import patch

from app import app
from game_vision_service import GameVisionStoreError


class ChatGameVisionIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self.plan = {
            "mode": "planning_only",
            "decision": {
                "action": "chat.respond",
                "status": "allowed",
                "permitted": True,
            },
        }

    def _post_chat(self, history_result=None, history_error=None):
        if history_error is not None:
            history_patch = patch("app.load_analysis_history", side_effect=history_error)
        else:
            history_patch = patch(
                "app.load_analysis_history",
                return_value=history_result or [],
            )
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}):
            with patch("app.create_plan", return_value=self.plan), \
                    patch("app.load_memory", return_value=[]), \
                    patch("app.load_facts", return_value=[]), \
                    patch("app.load_tasks", return_value=[]), \
                    patch("app.search_insights", return_value=[]), \
                    history_patch, \
                    patch("app.complete_chat", return_value="Balasan uji.") as complete, \
                    patch("app.append_chat_exchange"):
                response = self.client.post(
                    "/chat", json={"message": "Bagaimana kondisi RollerCoin?"}
                )
                messages = complete.call_args.kwargs["messages"]
        return response, messages

    def test_chat_includes_timestamped_recent_game_vision_history(self):
        response, messages = self._post_chat(history_result=[{
            "timestamp": "2026-12-13T08:00:00+07:00",
            "analysis": "Power terlihat 58 Eh/s.",
        }])
        self.assertEqual(response.status_code, 200)
        self.assertIn("Power terlihat 58 Eh/s.", messages[0]["content"])
        self.assertIn("2026-12-13T08:00:00+07:00", messages[0]["content"])
        self.assertIn("bukan kondisi terkini", messages[0]["content"])

    def test_chat_includes_frame_capture_time_and_age_metadata(self):
        response, messages = self._post_chat(history_result=[{
            "timestamp": "2026-12-13T08:05:00+07:00",
            "frame_modified_at": "2026-12-13T08:00:00+07:00",
            "frame_age_seconds": 300,
            "analysis": "Power terlihat 58 Eh/s.",
        }])
        content = messages[0]["content"]
        self.assertEqual(response.status_code, 200)
        self.assertIn("2026-12-13T08:05:00+07:00", content)
        self.assertIn("2026-12-13T08:00:00+07:00", content)
        self.assertIn("300", content)
        self.assertIn("waktu observasi atau analisis AI", content)
        self.assertIn("usia frame", content)

    def test_legacy_history_without_frame_metadata_is_supported(self):
        response, messages = self._post_chat(history_result=[{
            "timestamp": "2026-12-12T08:05:00+07:00",
            "analysis": "Power lama.",
        }])
        self.assertEqual(response.status_code, 200)
        self.assertIn("Power lama.", messages[0]["content"])
        self.assertIn("waktu pengambilan tidak diketahui", messages[0]["content"])

    def test_corrupt_game_vision_history_does_not_break_chat(self):
        response, messages = self._post_chat(
            history_error=GameVisionStoreError("corrupt history")
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Belum ada observasi Game Vision sebelumnya.", messages[0]["content"])


if __name__ == "__main__":
    unittest.main()
