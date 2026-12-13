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


class ChatTaskQueryRegressionTests(unittest.TestCase):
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

    def _ask(self, message, tasks):
        with patch("app.create_plan", return_value=self.plan), \\
                patch("app.load_tasks", return_value=tasks), \\
                patch("app.append_chat_exchange") as append, \\
                patch("app.complete_chat") as provider:
            response = self.client.post("/chat", json={"message": message})
        provider.assert_not_called()
        return response, append

    def test_pending_task_answer_uses_only_incomplete_persisted_tasks(self):
        tasks = [
            {"title": "Tes Deadline Bot", "done": False, "priority": "sedang", "deadline": "2026-12-11"},
            {"title": "Tes tugas kedua", "done": True, "priority": "rendah", "deadline": ""},
        ]
        response, append = self._ask(
            "Sebutkan semua tugas saya yang belum selesai berdasarkan daftar tugas tersimpan.",
            tasks,
        )
        self.assertEqual(response.status_code, 200)
        reply = response.get_json()["reply"]
        self.assertIn("Tes Deadline Bot", reply)
        self.assertNotIn("Tes tugas kedua", reply)
        self.assertNotIn("Integrasi API", reply)
        append.assert_called_once()

    def test_active_task_query_excludes_completed_low_priority_task(self):
        tasks = [
            {"title": "Tes Deadline Bot", "done": False, "priority": "sedang", "deadline": "2026-12-11"},
            {"title": "Tes tugas kedua", "done": True, "priority": "rendah", "deadline": ""},
        ]
        response, _ = self._ask("Apa judul tugas aktif saya?", tasks)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["reply"], (
            "Tugas yang belum selesai berdasarkan daftar tugas tersimpan:\\n"
            "1. Tes Deadline Bot — prioritas sedang, deadline 2026-12-11"
        ))

    def test_next_task_uses_only_pending_task_with_overdue_deadline(self):
        tasks = [
            {"title": "Tes Deadline Bot", "done": False, "priority": "sedang", "deadline": "2026-12-11"},
            {"title": "Tes tugas kedua", "done": True, "priority": "rendah", "deadline": ""},
        ]
        response, _ = self._ask("Tentukan prioritas pekerjaan saya berikutnya berdasarkan daftar tugas.", tasks)
        self.assertEqual(response.status_code, 200)
        reply = response.get_json()["reply"]
        self.assertIn("Tes Deadline Bot", reply)
        self.assertNotIn("Tes tugas kedua", reply)

    def test_no_pending_tasks_returns_explicit_empty_result(self):
        response, _ = self._ask(
            "Apa pekerjaan berikutnya dari daftar tugas aktif?",
            [{"title": "Tes tugas kedua", "done": True, "priority": "rendah", "deadline": ""}],
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json()["reply"],
            "Tidak ada tugas yang belum selesai dalam daftar tugas tersimpan.",
        )


if __name__ == "__main__":
    unittest.main()
