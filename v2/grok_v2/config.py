"""Environment-backed V2 application configuration."""
import os
from .provider_config import load_provider_settings
_PROVIDER_SETTINGS = load_provider_settings()

class Config:
    SECRET_KEY = os.environ.get("GROK_V2_SECRET_KEY")
    HOST = "127.0.0.1"
    PORT = int(os.environ.get("GROK_V2_PORT", "5001"))
    TESTING = False
    CHAT_PROVIDER = os.environ.get("GROK_V2_CHAT_PROVIDER", _PROVIDER_SETTINGS.get("chat_provider", "")).strip().lower()
    GROQ_API_KEY = os.environ.get("GROK_V2_GROQ_API_KEY", _PROVIDER_SETTINGS.get("groq_api_key", "")).strip()
    GROQ_MODEL = os.environ.get("GROK_V2_GROQ_MODEL", _PROVIDER_SETTINGS.get("groq_model", "openai/gpt-oss-20b")).strip()
    GROQ_TIMEOUT_SECONDS = 30
    GROQ_VISION_MODEL = os.environ.get("GROK_V2_GROQ_VISION_MODEL", _PROVIDER_SETTINGS.get("groq_vision_model", "")).strip()
    GROQ_VISION_TIMEOUT_SECONDS = 45
    GEMINI_API_KEY = os.environ.get("GROK_V2_GEMINI_API_KEY", _PROVIDER_SETTINGS.get("gemini_api_key", "")).strip()
    GEMINI_MODEL = os.environ.get("GROK_V2_GEMINI_MODEL", _PROVIDER_SETTINGS.get("gemini_model", "gemini-2.5-flash")).strip()
    GEMINI_TIMEOUT_SECONDS = 45
