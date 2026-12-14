"""Optional Groq vision adapter for screenshot analysis; no game control."""

import base64
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app


VISION_URL = "https://api.groq.com/openai/v1/chat/completions"
MIME_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_RESPONSE_BYTES = 1024 * 1024


class VisionProviderNotConfigured(Exception):
    """Raised when no V2 vision model is configured."""


class VisionProviderError(Exception):
    """Raised when screenshot analysis fails."""


def is_vision_configured():
    return (
        current_app.config.get("CHAT_PROVIDER") == "groq"
        and bool(current_app.config.get("GROQ_API_KEY"))
        and bool(current_app.config.get("GROQ_VISION_MODEL"))
    )


def analyze_screenshot(image_path, image_format):
    if not is_vision_configured():
        raise VisionProviderNotConfigured
    mime_type = MIME_TYPES.get(str(image_format).lower())
    if not mime_type:
        raise VisionProviderError
    try:
        image_data = Path(image_path).read_bytes()
    except OSError:
        raise VisionProviderError from None
    if not image_data or len(image_data) > MAX_IMAGE_BYTES:
        raise VisionProviderError

    encoded = base64.b64encode(image_data).decode("ascii")
    payload = {
        "model": current_app.config["GROQ_VISION_MODEL"],
        "messages": [
            {
                "role": "system",
                "content": (
                    "Kamu menganalisis screenshot game untuk membantu pengguna. "
                    "Laporkan hanya informasi yang benar-benar terlihat, tandai "
                    "ketidakpastian, dan jangan mengarang angka. Jangan mengendalikan "
                    "game, menjalankan perintah, atau mengklaim melakukan tindakan."
                ),
            },
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Analisis screenshot ini dalam bahasa Indonesia. Ringkas "
                            "tampilan, angka/status yang terbaca, dan hal yang belum "
                            "dapat dipastikan. Jangan menyimpulkan data yang tidak terlihat."
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
                    },
                ],
            },
        ],
        "temperature": 0.2,
        "max_tokens": 900,
    }
    request = Request(
        VISION_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {current_app.config['GROQ_API_KEY']}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(
            request,
            timeout=current_app.config.get("GROQ_VISION_TIMEOUT_SECONDS", 45),
        ) as response:
            response_data = response.read(MAX_RESPONSE_BYTES + 1)
        if len(response_data) > MAX_RESPONSE_BYTES:
            raise VisionProviderError
        result = json.loads(response_data.decode("utf-8"))
    except VisionProviderError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        raise VisionProviderError from None

    try:
        answer = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise VisionProviderError from None
    if isinstance(answer, list):
        answer = " ".join(
            part.get("text", "") for part in answer
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        )
    if not isinstance(answer, str) or not answer.strip():
        raise VisionProviderError
    return answer.strip()
