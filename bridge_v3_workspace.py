"""Bounded workspace operations for the Bridge V3 candidate.

This module deliberately exposes structured operations instead of arbitrary shell
execution. The workspace root is explicit and every path is resolved beneath it.
"""
from __future__ import annotations

import hashlib
import os
import signal
import stat
import subprocess
import selectors
import time
import tempfile
from pathlib import Path
from typing import Any

MAX_READ_BYTES = 256_000
MAX_SEARCH_FILES = 2_000
MAX_SEARCH_DIRECTORIES = 2_000
MAX_LIST_ITEMS = 100
MAX_LIST_DIRECTORIES = 2_000
MAX_LIST_FILES_VISITED = 10_000
MAX_DIRECTORY_ENTRIES_VISITED = 20_000
MAX_SEARCH_BYTES = 2_000_000
MAX_OUTPUT_BYTES = 32_000
MAX_TIMEOUT_SECONDS = 300
ALLOW_TASK_EXECUTION_ENV = "BRIDGE_WORKSPACE_ALLOW_TASK_EXECUTION"
SKIP_DIRS = {".git", ".gradle", ".idea", ".venv", "__pycache__", "build", ".env",
             ".ssh", ".aws", ".azure", ".gnupg", ".docker", "secrets", "credentials"}
SENSITIVE_NAMES = {".env", ".npmrc", ".pypirc", ".netrc", ".git-credentials",
                   "local.properties", "key.properties", "keystore.properties",
                   "gradle.properties", "credentials.json", "secrets.json",
                   "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa",
                   "service-account.json", "service_account.json",
                   "google-credentials.json", "firebase-adminsdk.json"}
SKIP_DIRS_CASEFOLD = {name.casefold() for name in SKIP_DIRS}


def _is_sensitive(relative: str) -> bool:
    # Direct requests must not bypass the traversal exclusions. In particular,
    # .git/config can contain remote URLs with embedded credentials.
    blocked_dirs = {name.casefold() for name in SKIP_DIRS}
    for part in Path(relative).parts:
        name = part.casefold()
        if name in blocked_dirs:
            return True
        sensitive_names = {item.casefold() for item in SENSITIVE_NAMES}
        if name in sensitive_names or name.startswith(".env."):
            return True
        if name.endswith((
            ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore",
            ".crt", ".cer", ".der", ".asc", ".gpg", ".kdbx",
            ".mobileprovision", ".provisionprofile",
        )):
            return True
    return False
TASKS = {
    "python_syntax": ("python", "-m", "compileall", "-q", "."),
    "python_tests": ("python", "-m", "unittest", "discover", "-s", "tests", "-v"),
    "gradle_tasks": ("./gradlew", "tasks", "--all"),
    "gradle_test": ("./gradlew", "test"),
    "gradle_debug_assemble": ("./gradlew", "assembleDebug"),
}
_TASKS_WITH_GRADLEW = {"gradle_tasks", "gradle_test", "gradle_debug_assemble"}


class WorkspaceError(ValueError):
    """A request violates workspace boundaries or operation limits."""


def _root(root: str | os.PathLike[str] | None) -> Path:
    raw = root if root is not None else os.environ.get("BRIDGE_WORKSPACE_ROOT")
    if not raw:
        raise WorkspaceError("BRIDGE_WORKSPACE_ROOT belum dikonfigurasi")
    path = Path(raw).expanduser().resolve(strict=True)
    if not path.is_dir():
        raise WorkspaceError("Workspace bukan direktori")
    return path


def _target(root: Path, relative: str, *, must_exist: bool = True) -> Path:
    if not isinstance(relative, str) or not relative or len(relative) > 1024:
        raise WorkspaceError("Path tidak valid")
    candidate = Path(relative)
    if candidate.is_absolute() or any(part in ("..", "") for part in candidate.parts):
        raise WorkspaceError("Path absolut atau traversal ditolak")
    if _is_sensitive(relative):
        raise WorkspaceError("Berkas kredensial/rahasia tidak dapat diakses")
    target = root / candidate
    # Reject symlinks in every existing path component, not only the leaf.
    cursor = root
    for part in candidate.parts:
        if part in (".", ""):
            continue
        cursor = cursor / part
        try:
            info = cursor.lstat()
        except FileNotFoundError:
            if must_exist:
                raise WorkspaceError("Path tidak ditemukan")
            break
        except OSError as exc:
            raise WorkspaceError("Path tidak dapat diperiksa") from exc
        if stat.S_ISLNK(info.st_mode):
            raise WorkspaceError("Symlink tidak diizinkan")
    try:
        resolved = target.resolve(strict=must_exist)
    except (OSError, RuntimeError) as exc:
        raise WorkspaceError("Path tidak dapat diresolusikan") from exc
    if resolved != root and root not in resolved.parents:
        raise WorkspaceError("Path keluar dari workspace")
    return resolved


def _regular_bytes(path: Path, limit: int) -> bytes:
    """Read a regular file without following a symlink at the final component."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise WorkspaceError("Target bukan file biasa")
        if info.st_size > limit:
            raise WorkspaceError("File melewati batas ukuran")
        return _read_fd(fd, limit)
    finally:
        os.close(fd)


def _read_fd(fd: int, limit: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = os.read(fd, min(65536, limit + 1 - total))
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise WorkspaceError("File melewati batas ukuran")
        chunks.append(chunk)
    return b"".join(chunks)


def _regular_bytes_beneath(root: Path, relative: str, limit: int) -> bytes:
    """Open every path component relative to pinned directory FDs (no symlink race)."""
    parts = Path(relative).parts
    if not parts or any(part in ("", ".", "..") for part in parts):
        raise WorkspaceError("Path relatif tidak valid")
    if _is_sensitive(relative):
        raise WorkspaceError("Berkas kredensial/rahasia tidak dapat diakses")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    flags = os.O_RDONLY | nofollow | directory
    current_fd = os.open(root, flags)
    try:
        for part in parts[:-1]:
            next_fd = os.open(part, flags, dir_fd=current_fd)
            os.close(current_fd)
            current_fd = next_fd
        file_fd = os.open(parts[-1], os.O_RDONLY | nofollow | getattr(os, "O_NONBLOCK", 0),
                          dir_fd=current_fd)
        try:
            info = os.fstat(file_fd)
            if not stat.S_ISREG(info.st_mode):
                raise WorkspaceError("Target bukan file biasa")
            if info.st_size > limit:
                raise WorkspaceError("File melewati batas ukuran")
            return _read_fd(file_fd, limit)
        finally:
            os.close(file_fd)
    except OSError as exc:
        raise WorkspaceError("Path berubah atau tidak dapat dibuka dengan aman") from exc
    finally:
        os.close(current_fd)


_TRAVERSAL_TRUNCATED = object()


def _iter_workspace_files(base: Path, relative: str):
    """Stream a bounded walk through pinned no-follow directory FDs."""
    parts = () if relative == "." else Path(relative).parts
    if any(part in ("", ".", "..") for part in parts):
        raise WorkspaceError("Path direktori relatif tidak valid")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    flags = os.O_RDONLY | nofollow | directory
    pending = [parts]
    directories_discovered = 1
    entries_visited = 0
    truncated = False
    while pending:
        current_parts = pending.pop()
        fd = os.open(base, flags)
        try:
            for part in current_parts:
                next_fd = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = next_fd
            prefix = Path(*current_parts) if current_parts else Path()
            yield None, None
            with os.scandir(fd) as entries:
                for entry in entries:
                    entries_visited += 1
                    if entries_visited > MAX_DIRECTORY_ENTRIES_VISITED:
                        yield _TRAVERSAL_TRUNCATED, None
                        return
                    name = entry.name
                    if name.casefold() in SKIP_DIRS_CASEFOLD:
                        continue
                    try:
                        info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    except OSError as exc:
                        raise WorkspaceError(
                            "Entri workspace berubah atau tidak dapat diperiksa"
                        ) from exc
                    relative_path = (prefix / name).as_posix()
                    if stat.S_ISDIR(info.st_mode):
                        if directories_discovered >= MAX_LIST_DIRECTORIES:
                            truncated = True
                        else:
                            directories_discovered += 1
                            pending.append(current_parts + (name,))
                    elif stat.S_ISREG(info.st_mode):
                        yield relative_path, info
        except OSError as exc:
            raise WorkspaceError(
                "Direktori workspace berubah atau tidak dapat dibaca"
            ) from exc
        finally:
            os.close(fd)
    if truncated:
        yield _TRAVERSAL_TRUNCATED, None


def list_files(root: str | os.PathLike[str] | None, relative: str = ".") -> dict[str, Any]:
    base = _root(root)
    if relative != ".":
        _target(base, relative)
    items = []
    directories_seen = 0
    files_seen = 0
    truncated = False
    for relative_path, info in _iter_workspace_files(base, relative):
        if relative_path is _TRAVERSAL_TRUNCATED:
            truncated = True
            break
        if relative_path is None:
            directories_seen += 1
            if directories_seen > MAX_LIST_DIRECTORIES:
                truncated = True
                break
            continue
        files_seen += 1
        if files_seen > MAX_LIST_FILES_VISITED:
            truncated = True
            break
        if _is_sensitive(relative_path) or len(relative_path) > 512:
            continue
        items.append({"path": relative_path, "size": info.st_size})
        if len(items) >= MAX_LIST_ITEMS:
            return {"items": items, "truncated": True}
    return {"items": items, "truncated": truncated}


def read_file(root: str | os.PathLike[str] | None, relative: str, offset: int = 0,
              limit: int = 8000) -> dict[str, Any]:
    base = _root(root)
    if type(offset) is not int or offset < 0 or type(limit) is not int or not 1 <= limit <= 8000:
        raise WorkspaceError("Offset/limit tidak valid")
    path = _target(base, relative)
    raw = _regular_bytes_beneath(base, relative, MAX_READ_BYTES)
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise WorkspaceError("File bukan UTF-8; gunakan hash untuk pemeriksaan biner") from exc
    if offset > len(content):
        raise WorkspaceError("Offset melewati panjang file")
    excerpt = content[offset:offset + limit]
    return {"path": relative, "total_chars": len(content), "offset": offset,
            "next_offset": offset + len(excerpt), "content": excerpt,
            "truncated": offset + len(excerpt) < len(content)}


def file_hash(root: str | os.PathLike[str] | None, relative: str) -> dict[str, str]:
    base = _root(root)
    path = _target(base, relative)
    data = _regular_bytes_beneath(base, relative, 20_000_000)
    return {"path": relative, "sha256": hashlib.sha256(data).hexdigest(),
            "size": str(len(data))}


def search_text(root: str | os.PathLike[str] | None, query: str,
                relative: str = ".", max_results: int = 40) -> dict[str, Any]:
    base = _root(root)
    if not isinstance(query, str) or not query or len(query) > 256:
        raise WorkspaceError("Query pencarian tidak valid")
    if type(max_results) is not int or not 1 <= max_results <= 40:
        raise WorkspaceError("Batas hasil tidak valid")
    if relative != ".":
        _target(base, relative)
    results = []
    scanned = 0
    files_seen = 0
    truncated = False
    directories_seen = 0
    needle = query.casefold()
    for name, info in _iter_workspace_files(base, relative):
        if name is _TRAVERSAL_TRUNCATED:
            truncated = True
            break
        if name is None:
            directories_seen += 1
            if directories_seen > MAX_SEARCH_DIRECTORIES:
                truncated = True
                break
            continue
        if _is_sensitive(name) or info.st_size > 256_000:
            continue
        files_seen += 1
        if files_seen > MAX_SEARCH_FILES:
            truncated = True
            break
        if scanned >= MAX_SEARCH_BYTES:
            truncated = True
            break
        try:
            data = _regular_bytes_beneath(base, name, min(256_000, MAX_SEARCH_BYTES - scanned))
            scanned += len(data)
            content = data.decode("utf-8")
        except UnicodeDecodeError:
            # Binary/non-text files are outside the text-search domain.
            continue
        except (WorkspaceError, OSError) as exc:
            raise WorkspaceError(
                "File workspace berubah atau tidak dapat dibaca saat pencarian"
            ) from exc
        for line_no, line in enumerate(content.splitlines(), 1):
            if needle in line.casefold():
                results.append({"path": name, "line": line_no, "text": line[:300]})
                if len(results) >= max_results:
                    return {"results": results, "truncated": True,
                            "bytes_scanned": scanned, "files_scanned": files_seen}
    return {"results": results, "truncated": truncated, "bytes_scanned": scanned,
            "files_scanned": files_seen}


def _kill_and_reap(process: subprocess.Popen) -> int | None:
    """Request termination and reap only with finite waits; never block indefinitely."""
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass

    try:
        return process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        try:
            process.kill()
        except ProcessLookupError:
            pass
        try:
            return process.wait(timeout=0)
        except subprocess.TimeoutExpired:
            # The OS has not confirmed termination yet. Report this explicitly;
            # do not turn cleanup into an unbounded wait.
            return process.poll()


def _run_bounded_process(command: list[str], cwd: Path, timeout: int,
                          env: dict[str, str]) -> dict[str, Any]:
    """Run fixed argv with bounded output and bounded pipe-drain cleanup."""
    process = subprocess.Popen(
        command, cwd=cwd, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, shell=False, close_fds=True, start_new_session=True,
    )
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    totals = {"stdout": 0, "stderr": 0}
    selector = selectors.DefaultSelector()
    streams = {"stdout": process.stdout, "stderr": process.stderr}
    timed_out = False
    exit_code = None
    drain_deadline = None
    cleanup_attempted = False

    def retain(name: str, chunk: bytes) -> None:
        buffer = buffers[name]
        totals[name] += len(chunk)
        buffer.extend(chunk)
        excess = len(buffer) - MAX_OUTPUT_BYTES
        if excess > 0:
            del buffer[:excess]

    def close_registered() -> None:
        for key in list(selector.get_map().values()):
            try:
                selector.unregister(key.fileobj)
            except (KeyError, ValueError):
                pass
            try:
                key.fileobj.close()
            except OSError:
                pass

    try:
        for name, stream in streams.items():
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)

        deadline = time.monotonic() + timeout
        while True:
            now = time.monotonic()
            current_code = process.poll()
            # A child may close both output streams while continuing useful
            # work. Pipe EOF must not be mistaken for process completion.
            if not selector.get_map() and current_code is not None:
                exit_code = current_code
                break
            if cleanup_attempted and drain_deadline is not None and now >= drain_deadline:
                close_registered()
                break
            if current_code is None and now >= deadline and not cleanup_attempted:
                timed_out = True
                exit_code = _kill_and_reap(process)
                cleanup_attempted = True
                drain_deadline = time.monotonic() + 0.25
            elif current_code is not None:
                exit_code = current_code
                if drain_deadline is None:
                    # A descendant may have escaped the process group while
                    # retaining a pipe. Never wait for its EOF indefinitely.
                    drain_deadline = now + 0.25

            if drain_deadline is not None and now >= drain_deadline:
                close_registered()
                break

            if drain_deadline is None:
                wait_for = min(0.1, max(0.0, deadline - now))
            else:
                wait_for = min(0.1, max(0.0, drain_deadline - now))

            if selector.get_map():
                ready = selector.select(wait_for)
            else:
                time.sleep(wait_for)
                ready = []

            for key, _ in ready:
                try:
                    chunk = os.read(key.fd, 65536)
                except BlockingIOError:
                    continue
                if not chunk:
                    selector.unregister(key.fileobj)
                    key.fileobj.close()
                else:
                    retain(key.data, chunk)

        if exit_code is None:
            exit_code = process.poll()
    finally:
        if process.poll() is None and not cleanup_attempted:
            _kill_and_reap(process)
        close_registered()
        selector.close()
        for stream in streams.values():
            if stream and not stream.closed:
                stream.close()

    return {
        "exit_code": exit_code,
        "process_reaped": process.poll() is not None,
        "timed_out": timed_out,
        "stdout": bytes(buffers["stdout"]).decode("utf-8", "replace"),
        "stderr": bytes(buffers["stderr"]).decode("utf-8", "replace"),
        "stdout_truncated": totals["stdout"] > MAX_OUTPUT_BYTES,
        "stderr_truncated": totals["stderr"] > MAX_OUTPUT_BYTES,
    }


def git_status(root: str | os.PathLike[str] | None) -> dict[str, Any]:
    base = _root(root)
    result = _run_bounded_process(
        ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
         "-C", str(base), "status", "--short", "--branch"],
        base, 15,
        {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
         "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
         "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull},
    )
    return result


def run_task(root: str | os.PathLike[str] | None, task: str,
             timeout: int = 120) -> dict[str, Any]:
    base = _root(root)
    # A fixed argv allowlist is not an OS sandbox. Termux tasks execute with
    # the Android app's full Termux-user filesystem permissions, so this
    # candidate refuses local task execution there even when the old opt-in is set.
    prefix = os.environ.get("PREFIX", "")
    if os.environ.get("TERMUX_VERSION") or prefix.startswith("/data/data/com.termux/"):
        raise WorkspaceError(
            "Eksekusi task lokal Termux dinonaktifkan: gunakan runner CI/container terisolasi"
        )
    if os.environ.get(ALLOW_TASK_EXECUTION_ENV) != "1":
        raise WorkspaceError("Eksekusi task dinonaktifkan; perlu opt-in lokal di runner non-Termux")
    if not isinstance(task, str) or task not in TASKS:
        raise WorkspaceError("Task tidak diizinkan")
    if type(timeout) is not int or not 1 <= timeout <= MAX_TIMEOUT_SECONDS:
        raise WorkspaceError("Timeout di luar batas")
    command = TASKS[task]
    if task in _TASKS_WITH_GRADLEW:
        wrapper = base / "gradlew"
        if not wrapper.is_file() or wrapper.is_symlink():
            raise WorkspaceError("Gradle wrapper tidak ditemukan sebagai file biasa")
        if not os.access(wrapper, os.X_OK):
            raise WorkspaceError("Gradle wrapper tidak executable")
    # Give build tools a disposable home/cache. Do not inherit HOME,
    # GRADLE_USER_HOME, token variables, or arbitrary user environment entries.
    with tempfile.TemporaryDirectory(prefix="bridge-v3-task-") as task_home:
        safe_env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": task_home,
            "CI": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GRADLE_USER_HOME": str(Path(task_home) / ".gradle"),
        }
        for key in ("JAVA_HOME", "ANDROID_HOME", "ANDROID_SDK_ROOT", "TMPDIR", "LANG", "LC_ALL"):
            value = os.environ.get(key)
            if value:
                safe_env[key] = value
        result = _run_bounded_process(list(command), base, timeout, safe_env)
    return {"task": task, **result}


def handle_workspace(payload: dict[str, Any], workspace_root: str | os.PathLike[str] | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise WorkspaceError("Payload harus berupa objek")
    action = payload.get("operation")
    if action == "list":
        return list_files(workspace_root, payload.get("path", "."))
    if action == "read":
        return read_file(workspace_root, payload.get("path", ""),
                         payload.get("offset", 0), payload.get("limit", 8000))
    if action == "hash":
        return file_hash(workspace_root, payload.get("path", ""))
    if action == "search":
        return search_text(workspace_root, payload.get("query", ""),
                           payload.get("path", "."), payload.get("max_results", 40))
    if action == "git_status":
        return git_status(workspace_root)
    if action == "run":
        return run_task(workspace_root, payload.get("task", ""),
                        payload.get("timeout", 120))
    raise WorkspaceError("Operasi workspace tidak dikenal")
