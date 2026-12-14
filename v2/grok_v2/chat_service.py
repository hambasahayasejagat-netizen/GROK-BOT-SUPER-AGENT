"""Chat boundary for V2; no provider or credentials are enabled by default."""

from flask import current_app


class ChatProviderNotConfigured(Exception):
    """Raised when no approved chat provider is configured."""


def generate_reply(message: str) -> str:
    """Generate a reply only when a provider is explicitly configured.

    Provider integration is intentionally deferred. This prevents the UI from
    implying that a live model is connected when it is not.
    """
    provider = current_app.config.get("CHAT_PROVIDER")
    if not provider:
        raise ChatProviderNotConfigured
    raise ChatProviderNotConfigured
