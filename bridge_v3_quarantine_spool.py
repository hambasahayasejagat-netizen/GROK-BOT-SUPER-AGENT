"""Durable, idempotent local quarantine spool for Bridge V3.

External report delivery is deliberately independent from cursor advancement.
The spool is a bounded JSON document replaced atomically under its own lock.
"""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import math
import re
import os
import stat
import tempfile
import time
from pathlib import Path

MAX_BYTES = 2_000_000
MAX_ITEMS = 5000
MAX_ATTEMPTS = 12


def _finite_timestamp(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(float(value)) and value >= 0
    except (OverflowError, ValueError):
        return False


class SpoolError(RuntimeError):
    pass


class SpoolLockTimeout(TimeoutError):
    pass


@contextlib.contextmanager
def _lock(path: Path, timeout_sec: float = 0.5):
    if type(timeout_sec) not in (int, float):
        raise ValueError("Timeout quarantine lock tidak valid")
    try:
        valid_timeout = math.isfinite(float(timeout_sec)) and 0 < timeout_sec <= 30
    except (OverflowError, ValueError):
        valid_timeout = False
    if not valid_timeout:
        raise ValueError("Timeout quarantine lock tidak valid")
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
        def reject_duplicate_keys(pairs):
            parsed = {}
            for key, value in pairs:
                if key in parsed:
                    raise ValueError("Kunci JSON quarantine duplikat")
                parsed[key] = value
            return parsed

        def reject_nonfinite(value):
            raise ValueError("Angka non-finite tidak valid dalam quarantine")

        data = json.loads(
            b"".join(chunks).decode("utf-8"),
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_nonfinite,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise SpoolError("Quarantine spool rusak atau tidak valid") from exc
    finally:
        os.close(fd)
    if not isinstance(data, list) or len(data) > MAX_ITEMS:
        raise SpoolError("Struktur quarantine spool tidak valid")
    seen = set()
    for item in data:
        if not isinstance(item, dict):
            raise SpoolError("Record quarantine spool bukan objek")
        cid = item.get("comment_id")
        task_id = item.get("task_id")
        spool_id = item.get("spool_id")
        allowed_keys = {
            "spool_id", "comment_id", "task_id", "action", "reason",
            "status", "created_at", "attempts", "next_attempt_at",
            "report_delivered", "retry_exhausted", "delivered_at",
        }
        required_keys = allowed_keys - {"delivered_at"}
        if (
            not required_keys.issubset(item)
            or not set(item).issubset(allowed_keys)
            or not isinstance(cid, str) or not re.fullmatch(r"[1-9][0-9]{0,19}", cid)
            or not isinstance(task_id, str) or not task_id or len(task_id) > 100
            or not isinstance(spool_id, str) or not re.fullmatch(r"[0-9a-f]{64}", spool_id)
            or spool_id != hashlib.sha256(f"bridge-v3-quarantine:{cid}:{task_id}".encode()).hexdigest()
            or spool_id in seen
            or not isinstance(item.get("action"), str) or len(item["action"]) > 64
            or not isinstance(item.get("reason"), str) or len(item["reason"]) > 500
            or item.get("status") != "NEEDS_REVIEW"
            or type(item.get("attempts")) is not int or not 0 <= item["attempts"] <= MAX_ATTEMPTS
            or type(item.get("report_delivered")) is not bool
            or type(item.get("retry_exhausted", False)) is not bool
            or item.get("retry_exhausted", False) != (item.get("attempts") == MAX_ATTEMPTS)
            or (item.get("report_delivered") and item.get("retry_exhausted", False))
            or not _finite_timestamp(item.get("created_at"))
            or not _finite_timestamp(item.get("next_attempt_at"))
            or ("delivered_at" in item and not _finite_timestamp(item["delivered_at"]))
            or (item.get("report_delivered") != ("delivered_at" in item))
        ):
            raise SpoolError("Record quarantine spool tidak valid")
        seen.add(spool_id)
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
    with _lock(path):
        items = _load(path)
        for item in items:
            if item.get("spool_id") == spool_id:
                return item.copy()
        item = {
            "spool_id": spool_id, "comment_id": str(comment_id),
            "task_id": task_id, "action": action, "reason": reason,
            "status": "NEEDS_REVIEW", "created_at": time.time(),
            "attempts": 0, "next_attempt_at": 0.0, "report_delivered": False, "retry_exhausted": False,
        }
        items.append(item)
        _save(path, items)
        return item.copy()


def list_due(path, now=None, limit=100):
    if now is not None and not _finite_timestamp(now):
        raise ValueError("Timestamp quarantine tidak valid")
    if type(limit) is not int or not 1 <= limit <= MAX_ITEMS:
        raise ValueError("Batas hasil quarantine tidak valid")
    path = Path(path)
    with _lock(path):
        items = _load(path)
        current = time.time() if now is None else now
        return [item.copy() for item in items if not item.get("report_delivered") and not item.get("retry_exhausted") and item.get("next_attempt_at", 0) <= current][:limit]


def mark_delivered(path, spool_id):
    path = Path(path)
    with _lock(path):
        items = _load(path)
        for item in items:
            if item.get("spool_id") == spool_id:
                if item.get("retry_exhausted"):
                    raise SpoolError("Laporan quarantine sudah mencapai batas retry")
                if item.get("report_delivered"):
                    return item.copy()
                item["report_delivered"] = True
                item["delivered_at"] = time.time()
                _save(path, items)
                return item.copy()
        raise SpoolError("Spool ID tidak ditemukan")


def mark_failed(path, spool_id):
    path = Path(path)
    with _lock(path):
        items = _load(path)
        for item in items:
            if item.get("spool_id") == spool_id:
                if item.get("report_delivered"):
                    raise SpoolError("Laporan quarantine sudah terkirim")
                item["attempts"] = min(MAX_ATTEMPTS, item["attempts"] + 1)
                item["retry_exhausted"] = item["attempts"] >= MAX_ATTEMPTS
                delay = min(3600, 5 * (2 ** min(item["attempts"] - 1, 10)))
                item["next_attempt_at"] = time.time() + delay
                _save(path, items)
                return item.copy()
        raise SpoolError("Spool ID tidak ditemukan")
