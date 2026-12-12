"""Endpoint pemeriksaan Agent Core; tidak menjalankan tindakan perangkat."""

from flask import Blueprint, jsonify, request

from agent_core import create_plan, evaluate_action

agent_api = Blueprint("agent_api", __name__)


@agent_api.get("/agent/status")
def agent_status():
    return jsonify({
        "agent": "GROK BOT SUPER AGENT",
        "status": "online",
        "mode": "planning_only",
        "execution_enabled": False,
    })


@agent_api.post("/agent/plan")
def agent_plan():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Format JSON harus berupa objek."}), 400
    message = payload.get("message")

    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Pesan belum diisi."}), 400

    return jsonify(create_plan(message.strip()[:6000]))


@agent_api.post("/agent/check")
def agent_check():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Format JSON harus berupa objek."}), 400
    action = payload.get("action")

    if not isinstance(action, str) or not action.strip():
        return jsonify({"error": "Nama action belum diisi."}), 400

    # Endpoint ini sengaja tidak menerima persetujuan dari klien.
    # Persetujuan Android harus ditangani oleh alur persetujuan lokal.
    return jsonify(evaluate_action(action.strip(), approved=False))
