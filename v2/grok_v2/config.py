"""Environment-backed configuration for the V2 application."""

import os

from .provider_config import load_provider_settings


# The private local file is V2-only; explicit environment values take precedence.
_PROVIDER_SETTINGS = load_provider_settings()


class Config:
    SECRET_KEY = os.environ.get("GROK_V2_SECRET_KEY")
    HOST = "127.0.0.1"
    PORT = int(os.environ.get("GROK_V2_PORT", "5001"))
    TESTING = False

    # V2 credentials are deliberately separate from all legacy environment keys.
    CHAT_PROVIDER = os.environ.get(
        "GROK_V2_CHAT_PROVIDER", _PROVIDER_SETTINGS.get("chat_provider", "")
    ).strip().lower()
    GROQ_API_KEY = os.environ.get(
        "GROK_V2_GROQ_API_KEY", _PROVIDER_SETTINGS.get("groq_api_key", "")
    ).strip()
    GROQ_MODEL = os.environ.get(
        "GROK_V2_GROQ_MODEL",
        _PROVIDER_SETTINGS.get("groq_model", "openai/gpt-oss-20b"),
    ).strip()
    GROQ_TIMEOUT_SECONDS = 30
    GROQ_VISION_MODEL = os.environ.get(
        "GROK_V2_GROQ_VISION_MODEL",
        _PROVIDER_SETTINGS.get("groq_vision_model", ""),
    ).strip()
    GROQ_VISION_TIMEOUT_SECONDS = 45
