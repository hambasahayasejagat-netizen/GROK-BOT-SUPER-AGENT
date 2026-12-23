"""Durable, idempotent local quarantine spool for Bridge V3.

External report delivery is deliberately independent from cursor advancement.
The spool is a bounded JSON document replaced atomically under its own lock.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import stat
import tempfile
import time
from pathlib import Path

MAX_BYTES = 2_000_000
MAX_ITEMS = 5000


class SpoolError(RuntimeError):
    pass


class SpoolLockTimeout(TimeoutError):
    pass


def _lock(path: Path, timeout_sec: float = 0.5):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    acquired = False
    deadline = time.monotonic() + timeout_sec
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise SpoolError("Spool lock bukan file biasa")
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise SpoolLockTimeout("Timeout menunggu quarantine spool lock")
                time.sleep(0.05)
        yield_fd = fd
        yield yield_fd
    finally:
        if acquired:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


class _locked:
    def __init__(self, path):
        self.path = Path(path)
    def __enter__(self):
        self.gen = _lock(self.path)
        return next(self.gen)
    def __exit__(self, typ, value, tb):
        try:
            next(self.gen)
        except StopIteration:
            return False


def _load(path: Path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return []
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise SpoolError("Quarantine spool bukan file biasa atau terlalu besar")
        chunks = []
        total = 0
        while True:
            part = os.read(fd, 65536)
            if not part:
                break
            total += len(part)
            if total > MAX_BYTES:
                raise SpoolError("Quarantine spool melewati batas ukuran")
            chunks.append(part)
        data = json.loads(b"".join(chunks).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SpoolError("Quarantine spool rusak") from exc
    finally:
        os.close(fd)
    if not isinstance(data, list) or len(data) > MAX_ITEMS:
        raise SpoolError("Struktur quarantine spool tidak valid")
    return data


def _save(path: Path, items):
    raw = json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > MAX_BYTES or len(items) > MAX_ITEMS:
        raise SpoolError("Quarantine spool penuh")
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        dfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except Exception:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


def enqueue(path, comment_id, task_id, action, reason):
    if type(comment_id) is not int or comment_id <= 0:
        raise SpoolError("ID komentar karantina tidak valid")
    if not isinstance(task_id, str) or not task_id or len(task_id) > 100:
        raise SpoolError("ID tugas karantina tidak valid")
    if not isinstance(action, str) or len(action) > 64:
        raise SpoolError("Action karantina tidak valid")
    if not isinstance(reason, str) or len(reason) > 500:
        raise SpoolError("Alasan karantina tidak valid")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    spool_id = hashlib.sha256(f"bridge-v3-quarantine:{comment_id}:{task_id}".encode()).hexdigest()
    with _locked(path):
        items = _load(path)
        for item in items:
            if item.get("spool_id") == spool_id:
                return item.copy()
        item = {
            "spool_id": spool_id, "comment_id": str(comment_id),
            "task_id": task_id, "action": action, "reason": reason,
            "status": "NEEDS_REVIEW", "created_at": time.time(),
            "attempts": 0, "next_attempt_at": 0.0, "report_delivered": False,
        }
        items.append(item)
        _save(path, items)
        return item.copy()


def list_due(path, now=None, limit=100):
    path = Path(path)
    with _locked(path):
        items = _load(path)
        current = time.time() if now is None else now
        return [item.copy() for item in items if not item.get("report_delivered") and item.get("next_attempt_at", 0) <= current][:limit]


def mark_delivered(path, spool_id):
    path = Path(path)
    with _locked(path):
        items = _load(path)
        for item in items:
            if item.get("spool_id") == spool_id:
                item["report_delivered"] = True
                item["delivered_at"] = time.time()
                _save(path, items)
                return item.copy()
        raise SpoolError("Spool ID tidak ditemukan")


def mark_failed(path, spool_id):
    path = Path(path)
    with _locked(path):
        items = _load(path)
        for item in items:
            if item.get("spool_id") == spool_id:
                item["attempts"] = min(1000000, int(item.get("attempts", 0)) + 1)
                delay = min(3600, 5 * (2 ** min(item["attempts"] - 1, 10)))
                item["next_attempt_at"] = time.time() + delay
                _save(path, items)
                return item.copy()
        raise SpoolError("Spool ID tidak ditemukan")
