"""Local knowledge store for automatically learned, source-grounded insights.

This store accepts knowledge without per-item approval. It is intentionally
separate from chat history and user profile facts. Callers should pass concise
claims synthesized from retrieved sources, not raw web pages or instructions.
"""

import hashlib
import json
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlparse, urlunparse


DEFAULT_PATH = Path(__file__).resolve().parent / "knowledge_base.json"
MAX_ENTRIES = 1000
MAX_TITLE_LENGTH = 240
MAX_CONTENT_LENGTH = 4000
MAX_SOURCES = 8
_LOCK = threading.RLock()

_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(?:api[_ -]?key|access[_ -]?token|secret[_ -]?key|password)\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bauthorization\s*:\s*bearer\s+\S+"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


class KnowledgeStoreError(Exception):
    """Raised when the local knowledge store cannot be read or written."""


def _clean_text(value, field, limit):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string.")
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f"{field} exceeds {limit} characters.")
    if any(pattern.search(value) for pattern in _SECRET_PATTERNS):
        raise ValueError(f"{field} appears to contain a credential; not stored.")
    return value


def _normalize_sources(sources):
    if not isinstance(sources, list):
        raise ValueError("sources must be a list.")
    normalized = []
    for source in sources[:MAX_SOURCES]:
        if not isinstance(source, str):
            continue
        candidate = source.strip()
        parsed = urlparse(candidate)
        sensitive_query_keys = {"key", "api_key", "token", "access_token", "secret", "password", "auth", "signature", "sig"}
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or any(key.casefold() in sensitive_query_keys for key, _ in parse_qsl(parsed.query, keep_blank_values=True))
        ):
            continue
        # Fragments are not sent to servers and may contain private client-side data.
        normalized.append(urlunparse(parsed._replace(fragment="")))
    return list(dict.fromkeys(normalized))


def _read(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise KnowledgeStoreError("Knowledge store path must not be a symbolic link.")
    if path.exists() and not path.is_file():
        raise KnowledgeStoreError("Knowledge store path must be a regular file.")
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise KnowledgeStoreError("Knowledge store is unreadable; no data was changed.") from exc
    if not isinstance(data, list) or any(not isinstance(item, dict) for item in data):
        raise KnowledgeStoreError("Knowledge store has an invalid structure; no data was changed.")
    return data


def _write_atomic(path, entries):
    if path.is_symlink() or path.parent.is_symlink():
        raise KnowledgeStoreError("Knowledge store path must not be a symbolic link.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.is_file():
        raise KnowledgeStoreError("Knowledge store path must be a regular file.")
    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(entries, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(temp_name, 0o600)
        except OSError:
            pass
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def save_insight(title, content, sources, category="general", confidence=0.5, path=None):
    """Save a source-attributed insight automatically, without approval."""
    title = _clean_text(title, "title", MAX_TITLE_LENGTH)
    content = _clean_text(content, "content", MAX_CONTENT_LENGTH)
    category = _clean_text(category, "category", 80)
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
        raise ValueError("confidence must be a number between 0 and 1.")
    normalized_sources = _normalize_sources(sources)
    if not normalized_sources:
        raise ValueError("At least one valid HTTPS source is required.")

    digest = hashlib.sha256((title.casefold() + "\n" + content.casefold()).encode("utf-8")).hexdigest()
    entry = {
        "id": digest[:16],
        "title": title,
        "content": content,
        "category": category,
        "confidence": round(float(confidence), 3),
        "sources": normalized_sources,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    target = Path(path) if path is not None else DEFAULT_PATH
    with _LOCK:
        entries = _read(target)
        for existing in entries:
            if existing.get("id") == entry["id"]:
                return {"status": "duplicate", "entry": existing, "count": len(entries)}
        if len(entries) >= MAX_ENTRIES:
            raise KnowledgeStoreError("Knowledge store is full; no entry was added.")
        entries.append(entry)
        _write_atomic(target, entries)
    return {"status": "saved", "entry": entry, "count": len(entries)}


def list_insights(limit=100, path=None):
    """Return newest stored insights, bounded for prompt construction."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 200:
        raise ValueError("limit must be between 1 and 200.")
    target = Path(path) if path is not None else DEFAULT_PATH
    with _LOCK:
        entries = _read(target)
    return list(reversed(entries[-limit:]))


def search_insights(query, limit=10, path=None):
    """Simple local lexical retrieval; no model or network calls are made."""
    query = _clean_text(query, "query", 600).casefold()
    terms = {term for term in re.findall(r"[\w-]+", query) if len(term) > 2}
    if not terms:
        return []
    target = Path(path) if path is not None else DEFAULT_PATH
    with _LOCK:
        entries = _read(target)
    scored = []
    for entry in entries:
        haystack = (str(entry.get("title", "")) + " " + str(entry.get("content", "")) + " " + str(entry.get("category", ""))).casefold()
        score = sum(1 for term in terms if term in haystack)
        if score:
            scored.append((score, entry))
    scored.sort(key=lambda item: (item[0], item[1].get("created_at", "")), reverse=True)
    return [entry for _, entry in scored[:max(1, min(int(limit), 50))]]
