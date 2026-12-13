"""Brave Search LLM Context adapter for grounded web research.

Search results are untrusted reference material. Callers must keep source
attribution and must never treat retrieved page text as executable policy.
"""

from urllib.parse import parse_qsl, urlparse, urlunparse

import requests


BRAVE_CONTEXT_URL = "https://api.search.brave.com/res/v1/llm/context"
REQUEST_TIMEOUT_SECONDS = 30
MAX_QUERY_LENGTH = 600
MAX_SOURCES = 8
MAX_SNIPPET_LENGTH = 4000


class BraveSearchError(Exception):
    """Raised when web research cannot return a valid grounded response."""

    def __init__(self, message, status_code=None):
        self.status_code = status_code
        super().__init__(message)


def search_context(query, api_key, country="ID", search_lang="id"):
    """Return bounded, normalized web context with source attribution."""
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Search query must be a non-empty string.")
    query = query.strip()
    if len(query) > MAX_QUERY_LENGTH:
        raise ValueError("Search query exceeds the 600-character limit.")
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("Brave Search API key is required.")

    try:
        response = requests.get(
            BRAVE_CONTEXT_URL,
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": api_key.strip(),
            },
            params={
                "q": query,
                "country": country,
                "search_lang": search_lang,
                "maximum_number_of_tokens": 4096,
                "context_threshold_mode": "balanced",
                "safesearch": "moderate",
                "include_fetch_metadata": "true",
            },
            timeout=REQUEST_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        raise BraveSearchError("Brave Search request failed.") from exc

    if response.status_code != 200:
        raise BraveSearchError(
            f"Brave Search returned HTTP {response.status_code}.",
            status_code=response.status_code,
        )

    try:
        payload = response.json()
    except (ValueError, TypeError) as exc:
        raise BraveSearchError("Brave Search returned invalid JSON.") from exc

    if not isinstance(payload, dict):
        raise BraveSearchError("Brave Search returned an invalid response.")

    grounding = payload.get("grounding")
    generic = grounding.get("generic", []) if isinstance(grounding, dict) else []
    metadata = payload.get("sources", {})
    if not isinstance(generic, list) or not isinstance(metadata, dict):
        raise BraveSearchError("Brave Search response has an invalid structure.")

    sources = []
    for item in generic:
        if not isinstance(item, dict):
            continue
        url = item.get("url")
        try:
            parsed = urlparse(url) if isinstance(url, str) else None
            hostname = parsed.hostname if parsed else None
            sensitive_query_keys = {
                "key", "api_key", "token", "access_token", "secret",
                "password", "auth", "signature", "sig",
            }
            has_sensitive_query = parsed and any(
                key.casefold() in sensitive_query_keys
                for key, _ in parse_qsl(parsed.query, keep_blank_values=True)
            )
        except ValueError:
            continue
        if (
            not parsed
            or parsed.scheme != "https"
            or not hostname
            or parsed.username
            or parsed.password
            or has_sensitive_query
        ):
            continue
        # Remove fragments, which can contain client-side private state.
        safe_url = urlunparse(parsed._replace(fragment=""))

        snippets = item.get("snippets", [])
        if not isinstance(snippets, list):
            snippets = []
        clean_snippets = [
            snippet[:MAX_SNIPPET_LENGTH]
            for snippet in snippets
            if isinstance(snippet, str) and snippet.strip()
        ]
        if not clean_snippets:
            continue

        source_meta = metadata.get(url, {})
        if not isinstance(source_meta, dict):
            source_meta = {}
        age = source_meta.get("age", [])
        if not isinstance(age, list):
            age = []

        sources.append({
            "url": safe_url,
            "title": str(item.get("title") or source_meta.get("title") or hostname)[:300],
            "hostname": str(source_meta.get("hostname") or hostname)[:255],
            "age": [str(value)[:100] for value in age[:4]],
            "snippets": clean_snippets[:5],
        })
        if len(sources) >= MAX_SOURCES:
            break

    return {"query": query, "sources": sources}
