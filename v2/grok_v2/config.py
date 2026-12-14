"""Environment-backed configuration for the V2 application."""

import os


class Config:
    SECRET_KEY = os.environ.get("GROK_V2_SECRET_KEY")
    HOST = "127.0.0.1"
    PORT = int(os.environ.get("GROK_V2_PORT", "5001"))
    TESTING = False

    # V2 credentials are deliberately separate from all legacy environment keys.
    CHAT_PROVIDER = os.environ.get("GROK_V2_CHAT_PROVIDER", "").strip().lower()
    GROQ_API_KEY = os.environ.get("GROK_V2_GROQ_API_KEY", "").strip()
    GROQ_MODEL = os.environ.get("GROK_V2_GROQ_MODEL", "openai/gpt-oss-20b").strip()
    GROQ_TIMEOUT_SECONDS = 30
    GROQ_VISION_MODEL = os.environ.get("GROK_V2_GROQ_VISION_MODEL", "").strip()
    GROQ_VISION_TIMEOUT_SECONDS = 45
