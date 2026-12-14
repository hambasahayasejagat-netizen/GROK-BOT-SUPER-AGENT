"""Environment-backed configuration for the V2 application."""

import os


class Config:
    SECRET_KEY = os.environ.get("GROK_V2_SECRET_KEY")
    HOST = "127.0.0.1"
    PORT = int(os.environ.get("GROK_V2_PORT", "5001"))
    TESTING = False
