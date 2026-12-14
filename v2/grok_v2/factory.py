"""Flask application factory for the isolated V2 application."""

from flask import Flask, jsonify, render_template, request

from .chat_service import (
    ChatProviderError,
    ChatProviderNotConfigured,
    generate_reply,
    is_chat_configured,
)
from .config import Config


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)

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
            "memory": "not_implemented",
            "tasks": "not_implemented",
            "agent": "not_implemented",
            "game_vision": "not_implemented",
        })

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
