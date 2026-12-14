"""Safe chat provider boundary for the V2 application."""

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app


GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"


class ChatProviderNotConfigured(Exception):
    """Raised when no supported provider and V2 key are configured."""


class ChatProviderError(Exception):
    """Raised when the provider cannot return a valid response."""


def is_chat_configured() -> bool:
    return (
        current_app.config.get("CHAT_PROVIDER") == "groq"
        and bool(current_app.config.get("GROQ_API_KEY"))
        and bool(current_app.config.get("GROQ_MODEL"))
    )


def generate_reply(message: str) -> str:
    """Send one user message to Groq using V2-only environment settings."""
    if not is_chat_configured():
        raise ChatProviderNotConfigured

    payload = {
        "model": current_app.config["GROQ_MODEL"],
        "messages": [{"role": "user", "content": message}],
        "temperature": 0.4,
        "max_tokens": 1024,
    }
    request = Request(
        GROQ_CHAT_URL,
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
            timeout=current_app.config.get("GROQ_TIMEOUT_SECONDS", 30),
        ) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        # Never return provider response bodies, headers, or credentials to clients.
        raise ChatProviderError from None

    try:
        reply = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ChatProviderError from None

    if not isinstance(reply, str) or not reply.strip():
        raise ChatProviderError
    return reply.strip()
