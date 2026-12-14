"""Flask application factory for the isolated V2 foundation."""

from flask import Flask, jsonify

from .config import Config


def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "application": "grok-bot-super-agent-v2"})

    return app
