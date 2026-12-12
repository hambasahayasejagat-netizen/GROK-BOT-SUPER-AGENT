"""Local JSON persistence helpers for task records."""

import json


MAX_TASKS = 200
VALID_PRIORITIES = ("tinggi", "sedang", "rendah")


def load_tasks(path, lock):
    """Load and normalize task records; preserve the app's existing fallback behavior."""
    with lock:
        try:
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
        temp_file = path.with_suffix(".tmp")
        temp_file.write_text(json.dumps(safe, ensure_ascii=False, indent=2), encoding="utf-8")
        temp_file.replace(path)
