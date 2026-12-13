"""Small HTTP adapter for the Groq chat-completions API."""

import requests


class GroqHTTPError(Exception):
    """Raised when Groq responds with an unsuccessful HTTP status."""

    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f"Groq API returned HTTP {status_code}")


def complete_chat(messages, api_key, model, endpoint, max_completion_tokens=None):
    """Return the assistant text while preserving the existing API contract."""
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.6,
    }
    if max_completion_tokens is None:
        payload["max_tokens"] = 1200
    else:
        if (
            isinstance(max_completion_tokens, bool)
            or not isinstance(max_completion_tokens, int)
            or not 1 <= max_completion_tokens <= 8192
        ):
            raise ValueError("max_completion_tokens must be an integer from 1 to 8192.")
        payload["max_completion_tokens"] = max_completion_tokens

    response = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=60,
        allow_redirects=False,
    )
    if not 200 <= response.status_code < 300:
        raise GroqHTTPError(response.status_code)
    try:
        data = response.json()
        content = data["choices"][0]["message"]["content"]
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        raise ValueError("Groq API returned a malformed chat response.") from exc
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Groq API returned empty or invalid chat content.")
    return content.strip()
