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
from .memory_store import MemoryStore
from .task_store import TaskStore


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)
    agent_core = AgentCore()
    data_dir = Path.home() / ".grok-bot-super-agent-v2"
    app.config.setdefault("MEMORY_FILE", str(data_dir / "memory.json"))
    app.config.setdefault("TASKS_FILE", str(data_dir / "tasks.json"))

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

    def same_origin_request():
        origin = request.headers.get("Origin", "").rstrip("/")
        return bool(origin) and origin == request.host_url.rstrip("/")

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
            "game_vision": "not_implemented",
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

    @app.post("/api/chat")
    def chat():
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

        try:
            reply = generate_reply(message.strip())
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

        return jsonify({"reply": reply})

    return app
