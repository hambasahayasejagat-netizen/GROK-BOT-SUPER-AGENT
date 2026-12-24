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
ALLOWED_FILES = {"README.md", "agent_api.py", "agent_core.py", "app.py", "bridge_update.py"}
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


@contextmanager
def _file_lock_at(dir_fd, name):
    """Lock a per-file update using a trusted, already-open directory descriptor."""
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(name, flags, 0o600, dir_fd=dir_fd)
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



def _open_root_dir(root):
    """Open the trusted root directory once; subsequent file operations are dir-fd relative."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    return os.open(root, flags)


def _read_regular_at(dir_fd, name):
    """Read a bounded regular file relative to an already-open directory descriptor."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(name, flags, dir_fd=dir_fd)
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
        chunks, total = [], 0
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


def _atomic_write_at(dir_fd, name, data, mode):
    """Write and replace a directory entry without resolving it through a mutable path."""
    temporary = f".bridge-update-{uuid.uuid4().hex}.tmp"
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(temporary, flags, mode, dir_fd=dir_fd)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        os.fsync(dir_fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=dir_fd)
        except FileNotFoundError:
            pass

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
    lock_name = f".{filename}.bridge-update.lock"
    root_fd = _open_root_dir(root)
    old_hash = None
    backup_name = None
    try:
        lock_fd = os.open(lock_name, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=root_fd)
        try:
            if not stat.S_ISREG(os.fstat(lock_fd).st_mode):
                raise RuntimeError("File kunci pembaruan bukan file biasa")
            os.fchmod(lock_fd, 0o600)
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            old_data, old_mode = _read_regular_at(root_fd, filename)
            old_hash = _digest(old_data)
            if old_hash != expected_sha256:
                raise RuntimeError("SHA-256 file lama tidak cocok")

            backup_name = f"{filename}.bak.{uuid.uuid4().hex}"
            backup_fd = os.open(backup_name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0), 0o600, dir_fd=root_fd)
            try:
                os.fchmod(backup_fd, 0o600)
                with os.fdopen(backup_fd, "wb") as stream:
                    stream.write(old_data)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.fsync(root_fd)
            except Exception:
                try:
                    os.unlink(backup_name, dir_fd=root_fd)
                except OSError:
                    pass
                raise

            backup_data, _ = _read_regular_at(root_fd, backup_name)
            if _digest(backup_data) != old_hash:
                os.unlink(backup_name, dir_fd=root_fd)
                raise RuntimeError("Verifikasi backup gagal")

            try:
                _atomic_write_at(root_fd, filename, new_data, old_mode)
                written_data, _ = _read_regular_at(root_fd, filename)
                if _digest(written_data) != _digest(new_data):
                    raise RuntimeError("Verifikasi hasil pembaruan gagal")
            except Exception:
                try:
                    current_data, _ = _read_regular_at(root_fd, filename)
                except (OSError, ValueError):
                    current_data = None
                if current_data != old_data:
                    _atomic_write_at(root_fd, filename, old_data, old_mode)
                    restored_data, _ = _read_regular_at(root_fd, filename)
                    if _digest(restored_data) != old_hash:
                        raise RuntimeError("Rollback gagal; perlu pemeriksaan manual")
                raise
        finally:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)
    finally:
        os.close(root_fd)

    return {
        "status": "success",
        "filename": filename,
        "old_sha256": old_hash,
        "new_sha256": _digest(new_data),
        "backup": backup_name,
    }
