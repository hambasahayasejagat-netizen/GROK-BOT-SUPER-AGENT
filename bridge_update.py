"""Validated, atomic file updates for the local Bridge agent."""
import base64
import fcntl
import hashlib
import os
import re
import stat
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ALLOWED_FILES = {"README.md", "agent_api.py", "agent_core.py"}
MAX_SIZE = 200_000
_HASH_RE = re.compile(r"[0-9a-f]{64}\Z")


@contextmanager
def _file_lock(path):
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError("File kunci pembaruan bukan file biasa")
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path, data, mode):
    fd, temporary = tempfile.mkstemp(prefix=".bridge-update-", dir=str(path.parent))
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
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


def apply_update(filename, encoded_content, expected_sha256):
    """Replace one allowlisted file only when its current SHA-256 matches."""
    if not isinstance(filename, str) or filename not in ALLOWED_FILES:
        raise ValueError("Nama file tidak diizinkan")
    if not isinstance(expected_sha256, str) or not _HASH_RE.fullmatch(expected_sha256):
        raise ValueError("SHA-256 lama tidak valid")
    if not isinstance(encoded_content, str) or len(encoded_content) > ((MAX_SIZE + 2) // 3) * 4:
        raise ValueError("Konten Base64 tidak valid atau terlalu besar")

    try:
        new_data = base64.b64decode(encoded_content, validate=True)
    except Exception as exc:
        raise ValueError("Base64 tidak valid") from exc
    if len(new_data) > MAX_SIZE:
        raise ValueError("Konten melebihi batas ukuran")

    try:
        new_text = new_data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("Konten harus UTF-8") from exc
    if filename.endswith(".py"):
        compile(new_text, filename, "exec")

    root = Path(ROOT).resolve()
    target = root / filename
    lock_path = root / f".{filename}.bridge-update.lock"
    with _file_lock(lock_path):
        if target.is_symlink() or target.resolve().parent != root or not target.is_file():
            raise ValueError("Target file tidak valid")
        old_stat = target.stat(follow_symlinks=False)
        old_mode = stat.S_IMODE(old_stat.st_mode)
        old_data = target.read_bytes()
        old_hash = _digest(old_data)
        if old_hash != expected_sha256:
            raise RuntimeError("SHA-256 file lama tidak cocok")

        backup = root / f"{filename}.bak.{uuid.uuid4().hex}"
        backup_fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            os.fchmod(backup_fd, 0o600)
            with os.fdopen(backup_fd, "wb") as stream:
                stream.write(old_data)
                stream.flush()
                os.fsync(stream.fileno())
            # Persist the backup directory entry before replacing the live file.
            directory_fd = os.open(root, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except Exception:
            try:
                backup.unlink()
            except OSError:
                pass
            raise

        if _digest(backup.read_bytes()) != old_hash:
            raise RuntimeError("Verifikasi backup gagal")

        try:
            _atomic_write(target, new_data, old_mode)
            if _digest(target.read_bytes()) != _digest(new_data):
                raise RuntimeError("Verifikasi hasil pembaruan gagal")
        except Exception:
            # Detect a replace that succeeded before a later fsync/verification error.
            if target.exists() and _digest(target.read_bytes()) != old_hash:
                _atomic_write(target, old_data, old_mode)
                if _digest(target.read_bytes()) != old_hash:
                    raise RuntimeError("Rollback gagal; perlu pemeriksaan manual")
            raise

        return {
            "status": "success",
            "filename": filename,
            "old_sha256": old_hash,
            "new_sha256": _digest(new_data),
            "backup": backup.name,
        }
