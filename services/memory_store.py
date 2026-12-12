"""Local persistence helpers for chat history and user profile facts.

These stores intentionally remain separate from automatically learned knowledge.
Callers own file locations and synchronization locks so Flask wrappers and tests
can retain their existing configuration seams.
"""
import json
import os
import tempfile


def _read_json_list(path):
    try:
        if path.is_symlink() or path.parent.is_symlink():
            return []
        if path.exists() and not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return []


def _atomic_write_list(items, path):
    if path.is_symlink() or path.parent.is_symlink():
        raise OSError("Local storage path must not be a symbolic link.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.is_file():
        raise OSError("Local storage path must be a regular file.")
    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(items, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        # mkstemp creates the file with owner-only permissions (0600).
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def load_memory(path, lock, max_messages=80):
    with lock:
        data = _read_json_list(path)
        return [
            item for item in data
            if isinstance(item, dict)
            and item.get("role") in ("user", "assistant")
            and isinstance(item.get("content"), str)
        ][-max_messages:]


def save_memory(messages, path, lock, max_messages=80):
    safe = messages[-max_messages:]
    with lock:
        _atomic_write_list(safe, path)


def append_chat_exchange(user_message, assistant_reply, path, lock, max_messages=80):
    """Append one complete chat exchange atomically against concurrent replies."""
    with lock:
        messages = load_memory(path, lock, max_messages)
        messages.extend([
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": assistant_reply},
        ])
        save_memory(messages, path, lock, max_messages)


def load_facts(path, lock, max_facts=100):
    with lock:
        data = _read_json_list(path)
        return [item[:1000] for item in data if isinstance(item, str)][-max_facts:]


def save_facts(facts, path, lock, max_facts=100):
    safe = facts[-max_facts:]
    with lock:
        _atomic_write_list(safe, path)
