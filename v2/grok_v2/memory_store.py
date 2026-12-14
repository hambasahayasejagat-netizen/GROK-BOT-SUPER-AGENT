"""Small, opt-in JSON memory store for V2; never imports legacy data."""

import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path


class MemoryStore:
    MAX_ENTRIES = 500
    MAX_CONTENT_LENGTH = 2000

    def __init__(self, path):
        self.path = Path(path)
        self._lock = threading.RLock()

    def _read(self):
        if not self.path.exists():
            return []
        with self.path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, list) or any(not isinstance(entry, dict) for entry in data):
            raise ValueError("Invalid memory store format")
        return data

    def list_entries(self):
        with self._lock:
            return list(reversed(self._read()))

    def add(self, content):
        content = content.strip()
        if not content or len(content) > self.MAX_CONTENT_LENGTH:
            raise ValueError("Memory content must contain 1–2000 characters")
        with self._lock:
            entries = self._read()
            if len(entries) >= self.MAX_ENTRIES:
                raise OverflowError("Memory capacity reached")
            entry = {
                "id": uuid.uuid4().hex,
                "content": content,
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            entries.append(entry)
            self._write(entries)
            return entry

    def delete(self, entry_id):
        with self._lock:
            entries = self._read()
            updated = [entry for entry in entries if entry.get("id") != entry_id]
            if len(updated) == len(entries):
                return False
            self._write(updated)
            return True

    def _write(self, entries):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=".memory-", suffix=".tmp", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(entries, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
