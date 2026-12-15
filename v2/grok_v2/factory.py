"""Flask application factory for the isolated V2 application."""

from pathlib import Path

from flask import Flask, jsonify, render_template, request

from .chat_service import (
    ChatProviderError,
    ChatProviderNotConfigured,
    generate_reply,
    is_chat_configured,
)
from .config import Config
from .agent_core import AgentCore
from .game_state import GameObservation
from .strategy_engine import StrategyEngine
from .game_vision_store import ScreenshotStore
from .vision_service import (
    VisionProviderError,
    VisionProviderNotConfigured,
    analyze_screenshot,
    is_vision_configured,
    parse_structured_observation,
)
from .memory_store import MemoryStore
from .task_store import TaskStore


MAX_CHAT_CONTEXT_CHARS = 16_000


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)
    if app.config.get("MAX_CONTENT_LENGTH") is None:
        app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024 + 64 * 1024
    agent_core = AgentCore()
    strategy_engine = StrategyEngine()
    data_dir = Path.home() / ".grok-bot-super-agent-v2"
    app.config.setdefault("MEMORY_FILE", str(data_dir / "memory.json"))
    app.config.setdefault("TASKS_FILE", str(data_dir / "tasks.json"))
    app.config.setdefault("SCREENSHOTS_DIR", str(data_dir / "screenshots"))

    def memory_store():
        store = app.extensions.get("v2_memory_store")
        configured_path = str(app.config["MEMORY_FILE"])
        if store is None or str(store.path) != configured_path:
            store = MemoryStore(configured_path)
            app.extensions["v2_memory_store"] = store
        return store

    def task_store():
        store = app.extensions.get("v2_task_store")
        configured_path = str(app.config["TASKS_FILE"])
        if store is None or str(store.path) != configured_path:
            store = TaskStore(configured_path)
            app.extensions["v2_task_store"] = store
        return store

    def screenshot_store():
        store = app.extensions.get("v2_screenshot_store")
        configured_path = str(app.config["SCREENSHOTS_DIR"])
        if store is None or str(store.directory) != configured_path:
            store = ScreenshotStore(configured_path)
            app.extensions["v2_screenshot_store"] = store
        return store

    def same_origin_request():
        origin = request.headers.get("Origin", "").rstrip("/")
        return bool(origin) and origin == request.host_url.rstrip("/")

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify({"error": {
            "code": "request_too_large",
            "message": "Ukuran permintaan melebihi batas yang diizinkan.",
        }}), 413

    @app.get("/")
    def dashboard():
        return render_template("index.html")

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "application": "grok-bot-super-agent-v2"})

    @app.get("/api/status")
    def api_status():
        with app.app_context():
            chat_state = "ready" if is_chat_configured() else "not_configured"
        return jsonify({
            "application": "grok-bot-super-agent-v2",
            "chat": chat_state,
            "memory": "ready",
            "tasks": "ready",
            "agent": "planning_only",
            "game_vision": "analysis_ready" if is_vision_configured() else "capture_ready",
        })

    @app.route("/api/memory", methods=["GET", "POST"])
    def memory_collection():
        if request.method == "GET":
            try:
                entries = memory_store().list_entries()
            except (OSError, ValueError):
                app.logger.exception("V2 memory store could not be read")
                return jsonify({"error": {
                    "code": "memory_unavailable",
                    "message": "Penyimpanan memori belum dapat dibaca.",
                }}), 500
            return jsonify({"entries": entries, "count": len(entries)})

        if not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": {
                "code": "invalid_request",
                "message": "Kirim konten memori dalam format JSON.",
            }}), 400
        content = payload.get("content")
        if not isinstance(content, str) or not content.strip():
            return jsonify({"error": {
                "code": "empty_memory",
                "message": "Konten memori tidak boleh kosong.",
            }}), 400
        if len(content.strip()) > MemoryStore.MAX_CONTENT_LENGTH:
            return jsonify({"error": {
                "code": "memory_too_long",
                "message": "Konten memori maksimal 2000 karakter.",
            }}), 413
        try:
            entry = memory_store().add(content)
        except OverflowError:
            return jsonify({"error": {
                "code": "memory_capacity_reached",
                "message": "Kapasitas memori V2 sudah penuh.",
            }}), 409
        except (OSError, ValueError):
            app.logger.exception("V2 memory store could not be written")
            return jsonify({"error": {
                "code": "memory_unavailable",
                "message": "Memori tidak dapat disimpan saat ini.",
            }}), 500
        return jsonify({"entry": entry}), 201

    @app.delete("/api/memory/<entry_id>")
    def delete_memory(entry_id):
        if not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403
        try:
            deleted = memory_store().delete(entry_id)
        except (OSError, ValueError):
            app.logger.exception("V2 memory store could not be updated")
            return jsonify({"error": {
                "code": "memory_unavailable",
                "message": "Memori tidak dapat diperbarui saat ini.",
            }}), 500
        if not deleted:
            return jsonify({"error": {
                "code": "memory_not_found",
                "message": "Entri memori tidak ditemukan.",
            }}), 404
        return jsonify({"deleted": True, "id": entry_id})

    @app.route("/api/tasks", methods=["GET", "POST"])
    def task_collection():
        if request.method == "GET":
            try:
                tasks = task_store().list_tasks()
            except (OSError, ValueError):
                app.logger.exception("V2 task store could not be read")
                return jsonify({"error": {
                    "code": "tasks_unavailable",
                    "message": "Daftar tugas belum dapat dibaca.",
                }}), 500
            return jsonify({"tasks": tasks, "count": len(tasks)})

        if not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": {
                "code": "invalid_request",
                "message": "Kirim tugas dalam format JSON.",
            }}), 400
        title = payload.get("title")
        description = payload.get("description", "")
        priority = payload.get("priority", "medium")
        due_date = payload.get("due_date")
        if not isinstance(title, str) or not isinstance(description, str):
            return jsonify({"error": {
                "code": "invalid_task",
                "message": "Judul dan deskripsi tugas harus berupa teks.",
            }}), 400
        if not isinstance(priority, str) or (due_date is not None and not isinstance(due_date, str)):
            return jsonify({"error": {
                "code": "invalid_task",
                "message": "Prioritas atau tanggal tenggat tidak valid.",
            }}), 400
        try:
            task = task_store().add(title, description, priority, due_date)
        except OverflowError:
            return jsonify({"error": {
                "code": "task_capacity_reached",
                "message": "Kapasitas tugas V2 sudah penuh.",
            }}), 409
        except ValueError:
            return jsonify({"error": {
                "code": "invalid_task",
                "message": "Periksa judul, deskripsi, prioritas, dan tanggal tenggat.",
            }}), 400
        except OSError:
            app.logger.exception("V2 task store could not be written")
            return jsonify({"error": {
                "code": "tasks_unavailable",
                "message": "Tugas tidak dapat disimpan saat ini.",
            }}), 500
        return jsonify({"task": task}), 201

    @app.route("/api/tasks/<task_id>", methods=["PATCH", "DELETE"])
    def task_item(task_id):
        if not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403
        try:
            if request.method == "DELETE":
                deleted = task_store().delete(task_id)
                if not deleted:
                    return jsonify({"error": {
                        "code": "task_not_found",
                        "message": "Tugas tidak ditemukan.",
                    }}), 404
                return jsonify({"deleted": True, "id": task_id})
            payload = request.get_json(silent=True)
            if not isinstance(payload, dict):
                return jsonify({"error": {
                    "code": "invalid_request",
                    "message": "Kirim perubahan tugas dalam format JSON.",
                }}), 400
            task = task_store().update(task_id, payload)
        except ValueError:
            return jsonify({"error": {
                "code": "invalid_task",
                "message": "Perubahan tugas tidak valid.",
            }}), 400
        except OSError:
            app.logger.exception("V2 task store could not be updated")
            return jsonify({"error": {
                "code": "tasks_unavailable",
                "message": "Tugas tidak dapat diperbarui saat ini.",
            }}), 500
        if task is None:
            return jsonify({"error": {
                "code": "task_not_found",
                "message": "Tugas tidak ditemukan.",
            }}), 404
        return jsonify({"task": task})

    @app.get("/api/agent/status")
    def agent_status():
        return jsonify({
            "mode": "planning_only",
            "execution_enabled": False,
            "approval_required": True,
            "capabilities": ["tasks", "memory", "game_vision", "chat"],
        })

    @app.post("/api/agent/plan")
    def agent_plan():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": {
                "code": "invalid_request",
                "message": "Kirim permintaan dalam format JSON.",
            }}), 400
        request_text = payload.get("request")
        if not isinstance(request_text, str):
            return jsonify({"error": {
                "code": "invalid_request",
                "message": "Permintaan harus berupa teks.",
            }}), 400
        try:
            plan = agent_core.create_plan(request_text)
        except ValueError:
            return jsonify({"error": {
                "code": "invalid_request",
                "message": "Permintaan harus berisi 1–1000 karakter.",
            }}), 400
        return jsonify({"plan": plan})

    @app.post("/api/agent/strategy")
    def agent_strategy():
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": {
                "code": "invalid_request",
                "message": "Kirim objective dan observation dalam format JSON.",
            }}), 400
        objective = payload.get("objective")
        observation_payload = payload.get("observation")
        try:
            observation = GameObservation.from_dict(observation_payload)
            strategy = strategy_engine.create_strategy(observation, objective)
        except ValueError:
            return jsonify({"error": {
                "code": "invalid_strategy_input",
                "message": "Tujuan atau data observasi game tidak valid.",
            }}), 400
        return jsonify({"strategy": strategy})

    @app.route("/api/game-vision/screenshots", methods=["GET", "POST"])
    def game_vision_screenshots():
        if request.method == "GET":
            try:
                items = screenshot_store().list_items()
            except (OSError, ValueError):
                app.logger.exception("V2 screenshot metadata could not be read")
                return jsonify({"error": {
                    "code": "screenshots_unavailable",
                    "message": "Daftar screenshot belum dapat dibaca.",
                }}), 500
            return jsonify({"screenshots": items, "count": len(items)})

        if not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403
        upload = request.files.get("screenshot")
        if upload is None:
            return jsonify({"error": {
                "code": "missing_screenshot",
                "message": "Pilih file screenshot terlebih dahulu.",
            }}), 400
        try:
            item = screenshot_store().add(upload.stream)
        except OverflowError as exc:
            code = "screenshot_too_large" if "large" in str(exc) else "screenshot_capacity_reached"
            message = "Ukuran screenshot maksimal 8 MB." if code == "screenshot_too_large" else "Maksimal 10 screenshot tersimpan."
            return jsonify({"error": {"code": code, "message": message}}), 413 if code == "screenshot_too_large" else 409
        except ValueError:
            return jsonify({"error": {
                "code": "invalid_screenshot",
                "message": "File harus berupa gambar PNG, JPEG, atau WebP yang valid.",
            }}), 400
        except OSError:
            app.logger.exception("V2 screenshot could not be stored")
            return jsonify({"error": {
                "code": "screenshots_unavailable",
                "message": "Screenshot tidak dapat disimpan saat ini.",
            }}), 500
        return jsonify({"screenshot": item}), 201

    @app.post("/api/game-vision/analyze/<item_id>")
    def analyze_game_vision_screenshot(item_id):
        if not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403
        try:
            selected = screenshot_store().get_path(item_id)
        except (OSError, ValueError):
            app.logger.exception("V2 screenshot could not be located")
            return jsonify({"error": {
                "code": "screenshots_unavailable",
                "message": "Screenshot tidak dapat dibaca.",
            }}), 500
        if selected is None:
            return jsonify({"error": {
                "code": "screenshot_not_found",
                "message": "Screenshot tidak ditemukan.",
            }}), 404
        try:
            analysis = analyze_screenshot(*selected)
        except VisionProviderNotConfigured:
            return jsonify({"error": {
                "code": "vision_provider_not_configured",
                "message": "Model Vision V2 belum dikonfigurasi.",
            }}), 503
        except VisionProviderError:
            app.logger.warning("V2 screenshot analysis failed")
            return jsonify({"error": {
                "code": "vision_provider_error",
                "message": "Analisis gambar gagal. Coba lagi nanti.",
            }}), 502
        structured = parse_structured_observation(analysis, frame_id=item_id)
        if structured is not None:
            analysis_text = structured["analysis"]
            observation = structured["observation"]
            strategy = strategy_engine.create_strategy(
                GameObservation.from_dict(observation), "tingkatkan mining power"
            )
        else:
            analysis_text = analysis
            observation = None
            strategy = None
        agent_plan = agent_core.create_plan("Analisis screenshot game")
        response_payload = {
            "analysis": analysis_text,
            "agent": {
                "intent": agent_plan["intent"],
                "mode": agent_plan["mode"],
                "execution_enabled": False,
                "approval_required": True,
            },
            "execution_enabled": False,
        }
        if observation is not None:
            response_payload["observation"] = observation
            response_payload["strategy"] = strategy
        return jsonify(response_payload)

    @app.delete("/api/game-vision/screenshots/<item_id>")
    def delete_game_vision_screenshot(item_id):
        if not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403
        try:
            deleted = screenshot_store().delete(item_id)
        except (OSError, ValueError):
            app.logger.exception("V2 screenshot could not be deleted")
            return jsonify({"error": {
                "code": "screenshots_unavailable",
                "message": "Screenshot tidak dapat dihapus saat ini.",
            }}), 500
        if not deleted:
            return jsonify({"error": {
                "code": "screenshot_not_found",
                "message": "Screenshot tidak ditemukan.",
            }}), 404
        return jsonify({"deleted": True, "id": item_id})

    @app.post("/api/chat")
    def chat():
        # Browser-originated chat requests may incur external provider costs.
        # Keep command-line clients working when they omit the Origin header.
        origin = request.headers.get("Origin")
        if origin and not same_origin_request():
            return jsonify({"error": {
                "code": "origin_rejected",
                "message": "Permintaan ditolak karena asal permintaan tidak valid.",
            }}), 403

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"error": {
                "code": "invalid_request",
                "message": "Kirim pesan dalam format JSON.",
            }}), 400

        message = payload.get("message")
        if not isinstance(message, str) or not message.strip():
            return jsonify({"error": {
                "code": "empty_message",
                "message": "Pesan tidak boleh kosong.",
            }}), 400
        if len(message) > 4000:
            return jsonify({"error": {
                "code": "message_too_long",
                "message": "Pesan maksimal 4000 karakter.",
            }}), 413

        history = payload.get("history", [])
        if not isinstance(history, list) or len(history) > 12:
            return jsonify({"error": {
                "code": "invalid_history",
                "message": "Riwayat percakapan tidak valid atau terlalu panjang.",
            }}), 400
        messages = []
        context_chars = len(message.strip())
        for item in history:
            if not isinstance(item, dict) or item.get("role") not in ("user", "assistant"):
                return jsonify({"error": {
                    "code": "invalid_history",
                    "message": "Riwayat hanya boleh berisi pesan pengguna dan asisten.",
                }}), 400
            content = item.get("content")
            if not isinstance(content, str) or not content.strip() or len(content) > 4000:
                return jsonify({"error": {
                    "code": "invalid_history",
                    "message": "Isi pesan dalam riwayat tidak valid.",
                }}), 400
            context_chars += len(content.strip())
            if context_chars > MAX_CHAT_CONTEXT_CHARS:
                return jsonify({"error": {
                    "code": "chat_context_too_large",
                    "message": "Gabungan pesan dan riwayat maksimal 16000 karakter.",
                }}), 413
            messages.append({"role": item["role"], "content": content.strip()})
        messages.append({"role": "user", "content": message.strip()})

        agent_plan = agent_core.create_plan(message.strip())
        try:
            memory_entries = memory_store().list_entries()[:20]
        except (OSError, ValueError):
            app.logger.exception("V2 memory store could not be read for chat context")
            return jsonify({"error": {
                "code": "memory_unavailable",
                "message": "Konteks memori belum dapat dibaca.",
            }}), 500
        memories = [
            entry["content"] for entry in memory_entries
            if isinstance(entry.get("content"), str)
        ]
        try:
            reply = generate_reply(messages, memories, agent_plan)
        except ChatProviderNotConfigured:
            return jsonify({"error": {
                "code": "provider_not_configured",
                "message": "Provider AI V2 belum dikonfigurasi.",
            }}), 503
        except ChatProviderError:
            app.logger.warning("V2 chat provider request failed")
            return jsonify({"error": {
                "code": "provider_error",
                "message": "Layanan AI sedang gagal merespons. Coba lagi nanti.",
            }}), 502

        return jsonify({"reply": reply, "agent": {
            "intent": agent_plan["intent"],
            "mode": agent_plan["mode"],
            "execution_enabled": False,
            "approval_required": True,
        }})

    return app
