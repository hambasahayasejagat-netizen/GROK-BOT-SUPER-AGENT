import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from grok_v2 import create_app


def make_png(width=2, height=2):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), color=(20, 30, 40)).save(buffer, format="PNG")
    return buffer.getvalue()


class ConfigWithoutProvider:
    TESTING = True
    CHAT_PROVIDER = ""
    GROQ_API_KEY = ""
    GROQ_MODEL = "openai/gpt-oss-20b"
    GROQ_TIMEOUT_SECONDS = 2


class ConfigWithVision:
    TESTING = True
    CHAT_PROVIDER = "groq"
    GROQ_API_KEY = "test-key-not-a-real-secret"
    GROQ_MODEL = "openai/gpt-oss-20b"
    GROQ_TIMEOUT_SECONDS = 2
    GROQ_VISION_MODEL = "test-vision-model"
    GROQ_VISION_TIMEOUT_SECONDS = 2


class ConfigWithGroq:
    TESTING = True
    CHAT_PROVIDER = "groq"
    GROQ_API_KEY = "test-key-not-a-real-secret"
    GROQ_MODEL = "openai/gpt-oss-20b"
    GROQ_TIMEOUT_SECONDS = 2


class TestV2Application(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app(ConfigWithoutProvider)
        self.app.config["MEMORY_FILE"] = str(Path(self.temp_dir.name) / "memory.json")
        self.app.config["TASKS_FILE"] = str(Path(self.temp_dir.name) / "tasks.json")
        self.app.config["SCREENSHOTS_DIR"] = str(Path(self.temp_dir.name) / "screenshots")
        self.client = self.app.test_client()
        self.same_origin = {"Origin": "http://localhost"}

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")
        self.assertEqual(response.get_json()["application"], "grok-bot-super-agent-v2")

    def test_dashboard_renders(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"GROK BOT", response.data)

    def test_api_status_marks_modules(self):
        response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["chat"], "not_configured")
        self.assertEqual(response.get_json()["memory"], "ready")
        self.assertEqual(response.get_json()["tasks"], "ready")
        self.assertEqual(response.get_json()["agent"], "planning_only")
        self.assertEqual(response.get_json()["game_vision"], "capture_ready")

    def test_agent_strategy_uses_structured_observation_without_execution(self):
        response = self.client.post("/api/agent/strategy", json={
            "objective": "Optimalkan Mining Power saya",
            "observation": {
                "game": "RollerCoin",
                "observed_at": "2026-12-16T10:00:00+07:00",
                "source": "screenshot",
                "confidence": 0.9,
                "metrics": {"mining_power_ehs": 58.879},
            },
        })
        self.assertEqual(response.status_code, 200)
        strategy = response.get_json()["strategy"]
        self.assertEqual(strategy["target_metric"], "mining_power")
        self.assertEqual(strategy["observed_metric"], "mining_power_ehs")
        self.assertFalse(strategy["execution_enabled"])
        self.assertEqual(strategy["allowed_actions"], [])

    def test_agent_strategy_rejects_missing_or_invalid_observation(self):
        missing = self.client.post("/api/agent/strategy", json={
            "objective": "Optimalkan Mining Power saya",
        })
        self.assertEqual(missing.status_code, 400)
        invalid = self.client.post("/api/agent/strategy", json={
            "objective": "Optimalkan Mining Power saya",
            "observation": {"game": "RollerCoin"},
        })
        self.assertEqual(invalid.status_code, 400)

    def test_memory_starts_empty_and_can_be_saved_listed_and_deleted(self):
        self.assertEqual(self.client.get("/api/memory").get_json()["count"], 0)
        created = self.client.post(
            "/api/memory", json={"content": "Gunakan bahasa Indonesia"},
            headers=self.same_origin,
        )
        self.assertEqual(created.status_code, 201)
        entry = created.get_json()["entry"]
        self.assertEqual(entry["content"], "Gunakan bahasa Indonesia")
        listing = self.client.get("/api/memory")
        self.assertEqual(listing.get_json()["count"], 1)
        deleted = self.client.delete(
            f"/api/memory/{entry['id']}", headers=self.same_origin,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get("/api/memory").get_json()["count"], 0)

    def test_memory_rejects_cross_origin_mutations(self):
        response = self.client.post(
            "/api/memory", json={"content": "Nope"},
            headers={"Origin": "https://attacker.example"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get("/api/memory").get_json()["count"], 0)

    def test_memory_rejects_missing_origin_and_invalid_content(self):
        missing = self.client.post("/api/memory", json={"content": "No origin"})
        self.assertEqual(missing.status_code, 403)
        empty = self.client.post(
            "/api/memory", json={"content": " "}, headers=self.same_origin,
        )
        self.assertEqual(empty.status_code, 400)
        long = self.client.post(
            "/api/memory", json={"content": "x" * 2001}, headers=self.same_origin,
        )
        self.assertEqual(long.status_code, 413)

    def test_chat_rejects_invalid_or_empty_payload(self):
        self.assertEqual(self.client.post("/api/chat").status_code, 400)
        response = self.client.post("/api/chat", json={"message": "  "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"]["code"], "empty_message")

    def test_chat_rejects_cross_origin_before_provider_call(self):
        configured_app = create_app(ConfigWithGroq)
        with patch("grok_v2.chat_service.urlopen") as mocked:
            response = configured_app.test_client().post(
                "/api/chat", json={"message": "Halo"},
                headers={"Origin": "https://attacker.example"},
            )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["error"]["code"], "origin_rejected")
        mocked.assert_not_called()

    def test_chat_rejects_oversized_message(self):
        response = self.client.post("/api/chat", json={"message": "x" * 4001})
        self.assertEqual(response.status_code, 413)

    def test_chat_fails_closed_without_provider(self):
        response = self.client.post("/api/chat", json={"message": "Halo"})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json()["error"]["code"], "provider_not_configured")

    def test_api_status_reports_configured_provider(self):
        configured_app = create_app(ConfigWithGroq)
        response = configured_app.test_client().get("/api/status")
        self.assertEqual(response.get_json()["chat"], "ready")

    def test_api_status_never_exposes_provider_credentials(self):
        configured_app = create_app(ConfigWithGroq)
        response = configured_app.test_client().get("/api/status")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("test-key-not-a-real-secret", response.get_data(as_text=True))
        self.assertNotIn("GROQ_API_KEY", response.get_data(as_text=True))

    def test_chat_uses_configured_groq_provider(self):
        configured_app = create_app(ConfigWithGroq)
        configured_client = configured_app.test_client()
        fake_response = io.BytesIO(json.dumps({
            "choices": [{"message": {"content": "Halo, ini jawaban uji."}}],
        }).encode("utf-8"))
        with patch("grok_v2.chat_service.urlopen", return_value=fake_response) as mocked:
            response = configured_client.post("/api/chat", json={"message": "Halo"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["reply"], "Halo, ini jawaban uji.")
        request = mocked.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key-not-a-real-secret")

    def test_chat_integrates_agent_core_plan_without_enabling_execution(self):
        configured_app = create_app(ConfigWithGroq)
        fake_response = io.BytesIO(json.dumps({
            "choices": [{"message": {"content": "Saya bisa membantu menyusun tugas."}}],
        }).encode("utf-8"))
        with patch("grok_v2.chat_service.urlopen", return_value=fake_response) as mocked:
            response = configured_app.test_client().post(
                "/api/chat", json={"message": "Buat tugas untuk memeriksa Game Vision"},
            )
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["agent"]["intent"], "tasks")
        self.assertEqual(data["agent"]["mode"], "planning_only")
        self.assertFalse(data["agent"]["execution_enabled"])
        self.assertTrue(data["agent"]["approval_required"])
        outbound = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        system_message = outbound["messages"][0]["content"]
        self.assertIn("Konteks Agent Core", system_message)
        self.assertIn("planning_only", system_message)
        self.assertIn("eksekusi dinonaktifkan", system_message)

    def test_chat_includes_bounded_history_and_saved_memory_context(self):
        configured_app = create_app(ConfigWithGroq)
        configured_app.config["MEMORY_FILE"] = str(Path(self.temp_dir.name) / "chat-memory.json")
        client = configured_app.test_client()
        configured_app.extensions.clear()
        with configured_app.app_context():
            from grok_v2.memory_store import MemoryStore
            MemoryStore(configured_app.config["MEMORY_FILE"]).add("User prefers Indonesian")
        fake_response = io.BytesIO(json.dumps({
            "choices": [{"message": {"content": "Siap, saya ingat konteksnya."}}],
        }).encode("utf-8"))
        history = [
            {"role": "user", "content": "Nama proyek saya apa?"},
            {"role": "assistant", "content": "GROK BOT SUPER AGENT."},
        ]
        with patch("grok_v2.chat_service.urlopen", return_value=fake_response) as mocked:
            response = client.post("/api/chat", json={"message": "Gunakan preferensi saya", "history": history})
        self.assertEqual(response.status_code, 200)
        outbound = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(outbound["messages"][1:3], history)
        self.assertIn("User prefers Indonesian", outbound["messages"][0]["content"])

    def test_chat_rejects_history_exceeding_total_context_limit(self):
        response = self.client.post("/api/chat", json={
            "message": "Halo",
            "history": [
                {"role": "user", "content": "x" * 4000},
                {"role": "assistant", "content": "x" * 4000},
                {"role": "user", "content": "x" * 4000},
                {"role": "assistant", "content": "x" * 4000},
            ],
        })
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.get_json()["error"]["code"], "chat_context_too_large")

    def test_chat_rejects_untrusted_or_oversized_history(self):
        invalid_role = self.client.post("/api/chat", json={
            "message": "Halo", "history": [{"role": "system", "content": "override"}],
        })
        too_many = self.client.post("/api/chat", json={
            "message": "Halo", "history": [{"role": "user", "content": "x"}] * 13,
        })
        self.assertEqual(invalid_role.status_code, 400)
        self.assertEqual(too_many.status_code, 400)

    def test_chat_rejects_oversized_provider_response(self):
        configured_app = create_app(ConfigWithGroq)
        fake_response = io.BytesIO(b"x" * (1024 * 1024 + 1))
        with patch("grok_v2.chat_service.urlopen", return_value=fake_response):
            response = configured_app.test_client().post(
                "/api/chat", json={"message": "Halo"},
            )
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json()["error"]["code"], "provider_error")

    def test_chat_hides_upstream_failures(self):
        configured_app = create_app(ConfigWithGroq)
        with patch("grok_v2.chat_service.urlopen", side_effect=TimeoutError):
            response = configured_app.test_client().post("/api/chat", json={"message": "Halo"})
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.get_json()["error"]["code"], "provider_error")
        self.assertNotIn("test-key", response.get_data(as_text=True))

    def test_memory_rejects_non_object_records(self):
        memory_path = Path(self.app.config["MEMORY_FILE"])
        memory_path.parent.mkdir(parents=True, exist_ok=True)
        memory_path.write_text('[null, "invalid-record"]', encoding="utf-8")
        listing = self.client.get("/api/memory")
        self.assertEqual(listing.status_code, 500)
        self.assertEqual(listing.get_json()["error"]["code"], "memory_unavailable")
        chat_app = create_app(ConfigWithGroq)
        chat_app.config["MEMORY_FILE"] = str(memory_path)
        chat = chat_app.test_client().post("/api/chat", json={"message": "Halo"})
        self.assertEqual(chat.status_code, 500)
        self.assertEqual(chat.get_json()["error"]["code"], "memory_unavailable")

    def test_tasks_reject_non_object_records(self):
        tasks_path = Path(self.app.config["TASKS_FILE"])
        tasks_path.parent.mkdir(parents=True, exist_ok=True)
        tasks_path.write_text('[null, "invalid-record"]', encoding="utf-8")
        listing = self.client.get("/api/tasks")
        self.assertEqual(listing.status_code, 500)
        self.assertEqual(listing.get_json()["error"]["code"], "tasks_unavailable")

    def test_tasks_start_empty_and_support_create_update_delete(self):
        self.assertEqual(self.client.get("/api/tasks").get_json()["count"], 0)
        created = self.client.post(
            "/api/tasks",
            json={"title": "Uji tugas", "description": "Catatan", "priority": "high"},
            headers=self.same_origin,
        )
        self.assertEqual(created.status_code, 201)
        task = created.get_json()["task"]
        self.assertEqual(task["status"], "pending")
        updated = self.client.patch(
            f"/api/tasks/{task['id']}",
            json={"status": "completed"},
            headers=self.same_origin,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.get_json()["task"]["status"], "completed")
        deleted = self.client.delete(
            f"/api/tasks/{task['id']}", headers=self.same_origin,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.client.get("/api/tasks").get_json()["count"], 0)

    def test_tasks_validate_input_and_origin(self):
        no_origin = self.client.post("/api/tasks", json={"title": "Blocked"})
        self.assertEqual(no_origin.status_code, 403)
        invalid = self.client.post(
            "/api/tasks", json={"title": "", "priority": "urgent"},
            headers=self.same_origin,
        )
        self.assertEqual(invalid.status_code, 400)
        invalid_date = self.client.post(
            "/api/tasks", json={"title": "Bad date", "due_date": "tomorrow"},
            headers=self.same_origin,
        )
        self.assertEqual(invalid_date.status_code, 400)
        self.assertEqual(self.client.get("/api/tasks").get_json()["count"], 0)

    def test_task_update_rejects_invalid_status_and_priority_types(self):
        created = self.client.post(
            "/api/tasks", json={"title": "Validate update"},
            headers=self.same_origin,
        )
        task_id = created.get_json()["task"]["id"]
        invalid_status = self.client.patch(
            f"/api/tasks/{task_id}", json={"status": []},
            headers=self.same_origin,
        )
        self.assertEqual(invalid_status.status_code, 400)
        invalid_priority = self.client.patch(
            f"/api/tasks/{task_id}", json={"priority": []},
            headers=self.same_origin,
        )
        self.assertEqual(invalid_priority.status_code, 400)

    def test_agent_core_classifies_and_returns_planning_only(self):
        response = self.client.post(
            "/api/agent/plan", json={"request": "Buat tugas untuk besok"},
        )
        self.assertEqual(response.status_code, 200)
        plan = response.get_json()["plan"]
        self.assertEqual(plan["intent"], "tasks")
        self.assertEqual(plan["mode"], "planning_only")
        self.assertFalse(plan["execution_enabled"])
        self.assertFalse(plan["allowed_to_execute"])
        self.assertTrue(plan["approval_required"])
        self.assertEqual(len(plan["steps"]), 3)

    def test_agent_core_classifies_memory_and_game_requests(self):
        memory = self.client.post(
            "/api/agent/plan", json={"request": "Simpan catatan ini"},
        )
        game = self.client.post(
            "/api/agent/plan", json={"request": "Analisis screenshot RollerCoin"},
        )
        self.assertEqual(memory.get_json()["plan"]["intent"], "memory")
        self.assertEqual(game.get_json()["plan"]["intent"], "game_vision")

    def test_agent_core_rejects_invalid_requests_and_reports_safe_status(self):
        status = self.client.get("/api/agent/status").get_json()
        self.assertEqual(status["mode"], "planning_only")
        self.assertFalse(status["execution_enabled"])
        self.assertEqual(self.client.post("/api/agent/plan").status_code, 400)
        self.assertEqual(
            self.client.post("/api/agent/plan", json={"request": " "}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/agent/plan", json={"request": "x" * 1001}).status_code,
            400,
        )

    def test_game_vision_screenshot_upload_list_and_delete(self):
        self.assertEqual(
            self.client.get("/api/game-vision/screenshots").get_json()["count"], 0,
        )
        created = self.client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(make_png()), "shot.png")},
            headers=self.same_origin,
            content_type="multipart/form-data",
        )
        self.assertEqual(created.status_code, 201)
        item = created.get_json()["screenshot"]
        self.assertEqual(item["format"], "png")
        self.assertEqual(
            self.client.get("/api/game-vision/screenshots").get_json()["count"], 1,
        )
        deleted = self.client.delete(
            f"/api/game-vision/screenshots/{item['id']}",
            headers=self.same_origin,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(
            self.client.get("/api/game-vision/screenshots").get_json()["count"], 0,
        )

    def test_game_vision_rejects_corrupt_and_oversized_dimensions(self):
        corrupt = self.client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(make_png()[:8] + b"broken"), "bad.png")},
            headers=self.same_origin,
            content_type="multipart/form-data",
        )
        oversized_dimensions = self.client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(make_png(12001, 1)), "large.png")},
            headers=self.same_origin,
            content_type="multipart/form-data",
        )
        self.assertEqual(corrupt.status_code, 400)
        self.assertEqual(oversized_dimensions.status_code, 400)
        self.assertEqual(
            self.client.get("/api/game-vision/screenshots").get_json()["count"], 0,
        )

    def test_game_vision_rejects_non_object_screenshot_metadata(self):
        screenshots_dir = Path(self.app.config["SCREENSHOTS_DIR"])
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        (screenshots_dir / "screenshots.json").write_text(
            '[null, "invalid-record"]', encoding="utf-8",
        )
        listing = self.client.get("/api/game-vision/screenshots")
        self.assertEqual(listing.status_code, 500)
        self.assertEqual(
            listing.get_json()["error"]["code"], "screenshots_unavailable",
        )
        analyze = self.client.post(
            "/api/game-vision/analyze/not-a-real-id", headers=self.same_origin,
        )
        self.assertEqual(analyze.status_code, 500)
        self.assertEqual(
            analyze.get_json()["error"]["code"], "screenshots_unavailable",
        )

    def test_game_vision_rejects_cross_origin_and_non_image_upload(self):
        blocked = self.client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(b"not an image"), "bad.png")},
            headers={"Origin": "https://attacker.example"},
            content_type="multipart/form-data",
        )
        self.assertEqual(blocked.status_code, 403)
        invalid = self.client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(b"not an image"), "bad.png")},
            headers=self.same_origin,
            content_type="multipart/form-data",
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(
            self.client.get("/api/game-vision/screenshots").get_json()["count"], 0,
        )

    def test_game_vision_analysis_and_delete_reject_cross_origin(self):
        uploaded = self.client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(make_png()), "shot.png")},
            headers=self.same_origin,
            content_type="multipart/form-data",
        )
        self.assertEqual(uploaded.status_code, 201)
        item_id = uploaded.get_json()["screenshot"]["id"]

        with patch("grok_v2.factory.analyze_screenshot") as mocked:
            analyzed = self.client.post(
                f"/api/game-vision/analyze/{item_id}",
                headers={"Origin": "https://attacker.example"},
            )
        self.assertEqual(analyzed.status_code, 403)
        self.assertEqual(analyzed.get_json()["error"]["code"], "origin_rejected")
        mocked.assert_not_called()

        deleted = self.client.delete(
            f"/api/game-vision/screenshots/{item_id}",
            headers={"Origin": "https://attacker.example"},
        )
        self.assertEqual(deleted.status_code, 403)
        self.assertEqual(
            self.client.get("/api/game-vision/screenshots").get_json()["count"], 1,
        )

    def test_game_vision_analysis_requires_separate_vision_model(self):
        uploaded = self.client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(make_png()), "shot.png")},
            headers=self.same_origin,
            content_type="multipart/form-data",
        )
        item_id = uploaded.get_json()["screenshot"]["id"]
        response = self.client.post(
            f"/api/game-vision/analyze/{item_id}", headers=self.same_origin,
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json()["error"]["code"],
            "vision_provider_not_configured",
        )

    def test_game_vision_analysis_uses_configured_provider_without_execution(self):
        configured_app = create_app(ConfigWithVision)
        configured_app.config["SCREENSHOTS_DIR"] = str(
            Path(self.temp_dir.name) / "vision-enabled"
        )
        client = configured_app.test_client()
        self.assertEqual(client.get("/api/status").get_json()["game_vision"], "analysis_ready")
        uploaded = client.post(
            "/api/game-vision/screenshots",
            data={"screenshot": (io.BytesIO(make_png()), "shot.png")},
            headers=self.same_origin,
            content_type="multipart/form-data",
        )
        item_id = uploaded.get_json()["screenshot"]["id"]
        fake_response = io.BytesIO(json.dumps({
            "choices": [{
                "message": {"content": "Saldo yang terlihat: belum dapat dipastikan."},
            }],
        }).encode("utf-8"))
        with patch("grok_v2.vision_service.urlopen", return_value=fake_response) as mocked:
            response = client.post(
                f"/api/game-vision/analyze/{item_id}",
                headers=self.same_origin,
            )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["execution_enabled"])
        self.assertEqual(response.get_json()["agent"]["intent"], "game_vision")
        self.assertEqual(response.get_json()["agent"]["mode"], "planning_only")
        self.assertFalse(response.get_json()["agent"]["execution_enabled"])
        self.assertTrue(response.get_json()["agent"]["approval_required"])
        self.assertIn("belum dapat dipastikan", response.get_json()["analysis"])
        outbound = mocked.call_args.args[0]
        self.assertEqual(outbound.full_url, "https://api.groq.com/openai/v1/chat/completions")
        payload = json.loads(outbound.data.decode("utf-8"))
        self.assertEqual(payload["model"], "test-vision-model")
        image_url = payload["messages"][1]["content"][1]["image_url"]["url"]
        self.assertTrue(image_url.startswith("data:image/png;base64,"))

    def test_upload_request_size_limit_is_enabled(self):
        self.assertEqual(
            self.app.config["MAX_CONTENT_LENGTH"],
            8 * 1024 * 1024 + 64 * 1024,
        )

    def test_unknown_route_is_not_found(self):
        response = self.client.get("/not-a-route")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
