"""Single-use local approvals with process locking and a short TTL."""
import fcntl
import json
import math
import os
import re
import stat
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from bridge_update import ALLOWED_FILES

ROOT = Path(__file__).resolve().parent
STORE = ".bridge_approvals.json"
LOCK = ".bridge_approvals.lock"
TTL_SECONDS = 300
MAX_ENTRIES = 500
_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")


@contextmanager
def _locked_store():
    root = Path(ROOT).resolve()
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(root / LOCK, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError("File kunci persetujuan bukan file biasa")
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield root / STORE
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _valid(task_id, comment_id, filename, old_hash, new_hash):
    return (
        isinstance(task_id, str) and _ID_RE.fullmatch(task_id)
        and type(comment_id) is int and 0 < comment_id < 10**20
        and isinstance(filename, str) and filename in ALLOWED_FILES
        and isinstance(old_hash, str) and _HASH_RE.fullmatch(old_hash)
        and isinstance(new_hash, str) and _HASH_RE.fullmatch(new_hash)
    )


def _load(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return {}
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise RuntimeError("Penyimpanan persetujuan bukan file biasa")
        # Existing stores may predate the private-mode writer; repair permissions
        # on the already-open descriptor to avoid a path-swap race.
        os.fchmod(fd, 0o600)
        if info.st_size > 256_000:
            raise RuntimeError("Penyimpanan persetujuan terlalu besar")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > 256_000:
                raise RuntimeError("Penyimpanan persetujuan terlalu besar")
            chunks.append(chunk)
        def reject_duplicate_keys(pairs):
            parsed = {}
            for key, value in pairs:
                if key in parsed:
                    raise ValueError("Kunci JSON persetujuan duplikat")
                parsed[key] = value
            return parsed

        def reject_nonfinite(value):
            raise ValueError("Angka non-finite tidak valid")

        data = json.loads(
            b"".join(chunks).decode("utf-8"),
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_nonfinite,
        )
    except (OSError, ValueError, UnicodeError) as exc:
        raise RuntimeError("Penyimpanan persetujuan rusak; gagal tertutup") from exc
    finally:
        os.close(fd)
    if not isinstance(data, dict) or set(data) != {"approvals"}:
        raise RuntimeError("Struktur penyimpanan persetujuan tidak valid")
    approvals = data["approvals"]
    if not isinstance(approvals, dict):
        raise RuntimeError("Daftar persetujuan tidak valid")
    for key, item in approvals.items():
        if (
            not isinstance(key, str) or not _ID_RE.fullmatch(key)
            or not isinstance(item, dict)
            or set(item) != {"comment_id", "filename", "old_hash", "new_hash", "created_at", "expires_at"}
            or not _valid(key, item.get("comment_id"), item.get("filename"), item.get("old_hash"), item.get("new_hash"))
            or type(item.get("created_at")) not in (int, float)
            or type(item.get("expires_at")) not in (int, float)
            or not math.isfinite(item.get("created_at"))
            or not math.isfinite(item.get("expires_at"))
            or item["expires_at"] <= item["created_at"]
            or item["expires_at"] - item["created_at"] > TTL_SECONDS
        ):
            raise RuntimeError("Record persetujuan tidak valid")
    return approvals


def _save(path, approvals):
    fd, temporary = tempfile.mkstemp(prefix=".bridge-approvals-", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        payload = json.dumps({"approvals": approvals}, sort_keys=True).encode("utf-8")
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _prune(approvals, now):
    expired = [key for key, item in approvals.items() if item["expires_at"] <= now]
    for key in expired:
        del approvals[key]
    return bool(expired)


def grant(task_id, comment_id, filename, old_hash, new_hash):
    """Create or replace a time-limited, one-use approval."""
    if not _valid(task_id, comment_id, filename, old_hash, new_hash):
        raise ValueError("Data persetujuan tidak valid")
    now = time.time()
    with _locked_store() as path:
        approvals = _load(path)
        changed = _prune(approvals, now)
        if task_id in approvals:
            raise ValueError("Persetujuan untuk tugas ini sudah ada")
        if len(approvals) >= MAX_ENTRIES:
            if changed:
                _save(path, approvals)
            raise RuntimeError("Batas penyimpanan persetujuan tercapai")
        approvals[task_id] = {
            "comment_id": comment_id,
            "filename": filename,
            "old_hash": old_hash,
            "new_hash": new_hash,
            "created_at": now,
            "expires_at": now + TTL_SECONDS,
        }
        _save(path, approvals)
    return True


def consume(task_id, comment_id, filename, old_hash, new_hash):
    """Atomically consume a matching approval; concurrent calls cannot reuse it."""
    if not _valid(task_id, comment_id, filename, old_hash, new_hash):
        return False
    now = time.time()
    with _locked_store() as path:
        approvals = _load(path)
        changed = _prune(approvals, now)
        item = approvals.get(task_id)
        if item is None:
            if changed:
                _save(path, approvals)
            return False
        if (
            item["comment_id"] != comment_id
            or item["filename"] != filename
            or item["old_hash"] != old_hash
            or item["new_hash"] != new_hash
        ):
            if changed:
                _save(path, approvals)
            return False
        del approvals[task_id]
        _save(path, approvals)
        return True
