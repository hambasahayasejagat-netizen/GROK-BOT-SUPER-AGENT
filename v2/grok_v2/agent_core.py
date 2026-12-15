"""Planning-only Agent Core for V2. It never executes tools or shell commands."""

import re
import uuid


class AgentCore:
    MAX_REQUEST_LENGTH = 1000

    INTENTS = {
        "tasks": ("tugas", "task", "deadline", "tenggat"),
        "memory": ("memori", "memory", "catatan"),
        "game_strategy": ("mining power", "daya mining", "optimalkan mining", "optimize mining"),
        "game_vision": ("rollercoin", "game", "screenshot", "permainan"),
        "chat": (),
    }

    def create_plan(self, request_text):
        if not isinstance(request_text, str):
            raise ValueError("Request must be text")
        normalized = request_text.strip()
        if not normalized or len(normalized) > self.MAX_REQUEST_LENGTH:
            raise ValueError("Request must contain 1–1000 characters")

        lowered = normalized.casefold()
        intent = "chat"
        for candidate, keywords in self.INTENTS.items():
            if candidate == "chat":
                continue
            if any(
                re.search(r"(?<!\\w)" + re.escape(word) + r"(?!\\w)", lowered)
                for word in keywords
            ):
                intent = candidate
                break

        descriptions = {
            "tasks": [
                "Periksa permintaan dan detail tugas.",
                "Susun perubahan tugas sebagai usulan.",
                "Tampilkan rencana untuk ditinjau sebelum tindakan apa pun.",
            ],
            "memory": [
                "Periksa informasi yang ingin disimpan atau dicari.",
                "Susun operasi memori sebagai usulan.",
                "Tampilkan rencana untuk ditinjau sebelum perubahan data.",
            ],
            "game_strategy": [
                "Identifikasi tujuan game tingkat tinggi dan metrik sasaran.",
                "Periksa observasi game beserta sumber dan tingkat keyakinannya.",
                "Susun strategi berbasis bukti; tandai data yang belum tersedia sebagai tidak diketahui.",
                "Jangan menjalankan kontrol game dari rencana ini.",
            ],
            "game_vision": [
                "Identifikasi konteks game dan bukti visual yang tersedia.",
                "Susun langkah analisis tanpa mengendalikan game.",
                "Tampilkan hasil rencana untuk ditinjau.",
            ],
            "chat": [
                "Pahami tujuan dan konteks permintaan.",
                "Susun langkah jawaban yang relevan.",
                "Tampilkan rencana sebelum integrasi tindakan lanjutan.",
            ],
        }
        return {
            "plan_id": uuid.uuid4().hex,
            "request": normalized,
            "intent": intent,
            "steps": descriptions[intent],
            "mode": "planning_only",
            "execution_enabled": False,
            "approval_required": True,
            "allowed_to_execute": False,
        }
