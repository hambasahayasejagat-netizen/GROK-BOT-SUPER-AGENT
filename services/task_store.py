"""Local JSON persistence helpers for task records."""

import json
import os
import tempfile


MAX_TASKS = 200
VALID_PRIORITIES = ("tinggi", "sedang", "rendah")


def load_tasks(path, lock):
    """Load and normalize task records; preserve the app's existing fallback behavior."""
    with lock:
        try:
            if path.is_symlink() or path.parent.is_symlink():
                return []
            if path.exists() and not path.is_file():
                return []
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return [
                    {
                        "title": item["title"][:240],
                        "done": bool(item.get("done", False)),
                        "priority": item.get("priority", "sedang")
                        if item.get("priority") in VALID_PRIORITIES
                        else "sedang",
                        "deadline": item.get("deadline")
                        if isinstance(item.get("deadline"), str)
                        else "",
                    }
                    for item in data
                    if isinstance(item, dict) and isinstance(item.get("title"), str)
                ][:MAX_TASKS]
        except (FileNotFoundError, json.JSONDecodeError, OSError, KeyError):
            pass
        return []


def save_tasks(tasks, path, lock):
    """Normalize and atomically persist at most MAX_TASKS task records."""
    safe = []
    for item in tasks[:MAX_TASKS]:
        if not isinstance(item, dict) or not isinstance(item.get("title"), str):
            continue
        priority = item.get("priority", "sedang")
        if priority not in VALID_PRIORITIES:
            priority = "sedang"
        safe.append({
            "title": item["title"][:240],
            "done": bool(item.get("done", False)),
            "priority": priority,
            "deadline": item.get("deadline", "")[:40]
            if isinstance(item.get("deadline", ""), str)
            else "",
        })
    with lock:
        if path.is_symlink() or path.parent.is_symlink():
            raise OSError("Task storage path must not be a symbolic link.")
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and not path.is_file():
            raise OSError("Task storage path must be a regular file.")
        fd, temp_name = tempfile.mkstemp(
            prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(safe, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            # mkstemp creates an owner-only file (0600).
            os.replace(temp_name, path)
        except Exception:
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise
