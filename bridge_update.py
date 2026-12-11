"""Validated, atomic file updates for the local Bridge agent."""
import base64
import errno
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


def _read_regular_file(path):
    """Read a bounded regular file without following a final-component symlink."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError("Target file tidak boleh berupa symlink") from exc
        raise
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Target file bukan file biasa")
        if info.st_size > MAX_SIZE:
            raise ValueError("File lama melebihi batas ukuran")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, MAX_SIZE + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_SIZE:
                raise ValueError("File lama melebihi batas ukuran")
            chunks.append(chunk)
        return b"".join(chunks), stat.S_IMODE(info.st_mode)
    finally:
        os.close(fd)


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
        if target.resolve().parent != root:
            raise ValueError("Target file tidak valid")
        old_data, old_mode = _read_regular_file(target)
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

        try:
            backup_data, _ = _read_regular_file(backup)
            if _digest(backup_data) != old_hash:
                raise RuntimeError("Verifikasi backup gagal")
        except Exception:
            try:
                backup.unlink()
            except OSError:
                pass
            raise

        try:
            _atomic_write(target, new_data, old_mode)
            written_data, _ = _read_regular_file(target)
            if _digest(written_data) != _digest(new_data):
                raise RuntimeError("Verifikasi hasil pembaruan gagal")
        except Exception:
            # Detect a replace that succeeded before a later fsync/verification error.
            try:
                current_data, _ = _read_regular_file(target)
            except (OSError, ValueError):
                current_data = None
            if current_data != old_data:
                _atomic_write(target, old_data, old_mode)
                restored_data, _ = _read_regular_file(target)
                if _digest(restored_data) != old_hash:
                    raise RuntimeError("Rollback gagal; perlu pemeriksaan manual")
            raise

        return {
            "status": "success",
            "filename": filename,
            "old_sha256": old_hash,
            "new_sha256": _digest(new_data),
            "backup": backup.name,
        }
