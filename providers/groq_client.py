"""Small HTTP adapter for the Groq chat-completions API."""

import requests


class GroqHTTPError(Exception):
    """Raised when Groq responds with an unsuccessful HTTP status."""

    def __init__(self, status_code):
        self.status_code = status_code
        super().__init__(f"Groq API returned HTTP {status_code}")


def complete_chat(messages, api_key, model, endpoint):
    """Return the assistant text while preserving the existing API contract."""
    response = requests.post(
        endpoint,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "temperature": 0.6,
            "max_tokens": 1200,
        },
        timeout=60,
    )
    if response.status_code >= 400:
        raise GroqHTTPError(response.status_code)
    data = response.json()
    return data["choices"][0]["message"]["content"]
