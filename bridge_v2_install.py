#!/usr/bin/env python3
"""Safely install the repository's reviewed Bridge V2 candidate in Termux."""
from __future__ import annotations

import os
import base64
import json
import urllib.parse
import urllib.request
import signal
import stat
import subprocess
import sys
import tempfile
import time
import shlex
from pathlib import Path

from dotenv import dotenv_values

REPO_URLS = {
    "https://github.com/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT.git",
    "https://github.com/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT",
    "git@github.com:hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT.git",
}
SOURCES = {
    "bridge_agent_v2_stage68C_candidate.py": "bridge_agent_v2.py",
    "bridge_task_ledger_stage68B_candidate.py": "bridge_task_ledger_stage68B_candidate.py",
    "bridge_update.py": "bridge_update.py",
    "bridge_approval.py": "bridge_approval.py",
    "bridge_runtime_diagnostic.py": "bridge_runtime_diagnostic.py",
    "bridge_v2_provision.py": "bridge_v2_provision.py",
}
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
# Pin every fetched installer payload to the exact CI-tested source commit.
INSTALL_REF = "daf163ddc6b3033ea2c417a0ba2b60e71e498faa"


def _open_regular_read(path: Path) -> tuple[int, os.stat_result]:
    fd = os.open(path, os.O_RDONLY | _NOFOLLOW | _CLOEXEC | getattr(os, "O_NONBLOCK", 0))
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise RuntimeError(f"Target bukan file biasa: {path.name}")
    return fd, info


def _write_new_file(path: Path, data: bytes, mode: int = 0o600) -> tuple[int, int]:
    """Create a new regular file exclusively, never following a pre-existing symlink."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC
    fd = os.open(path, flags, mode)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise RuntimeError(f"File baru bukan file biasa: {path.name}")
    try:
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            if written <= 0:
                raise OSError("Penulisan file tidak lengkap")
            view = view[written:]
        os.fsync(fd)
        os.fchmod(fd, mode)
        os.close(fd)
        return info.st_dev, info.st_ino
    except Exception:
        os.close(fd)
        _unlink_if_same(path, info.st_dev, info.st_ino)
        raise


def _unlink_if_same(path: Path, device: int, inode: int) -> None:
    """Remove only the exact regular-file inode created by this process."""
    try:
        current = path.lstat()
        if stat.S_ISREG(current.st_mode) and (current.st_dev, current.st_ino) == (device, inode):
            path.unlink()
    except FileNotFoundError:
        pass


def _atomic_replace(path: Path, data: bytes, mode: int) -> None:
    temporary = path.with_name(path.name + ".install-tmp")
    try:
        device, inode = _write_new_file(temporary, data, mode)
        os.replace(temporary, path)
        # The rename consumed our temporary entry; no cleanup is needed.
    except Exception:
        if "device" in locals() and "inode" in locals():
            _unlink_if_same(temporary, device, inode)
        raise


def _open_append_log(path: Path):
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | _NOFOLLOW | _CLOEXEC
    fd = os.open(path, flags, 0o600)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise RuntimeError(f"File log bukan file biasa: {path.name}")
    os.fchmod(fd, 0o600)
    return os.fdopen(fd, "a", encoding="utf-8")


def _read_log_tail(path: Path, limit: int = 12000) -> str:
    fd, info = _open_regular_read(path)
    try:
        os.lseek(fd, max(0, info.st_size - limit), os.SEEK_SET)
        return os.read(fd, limit).decode("utf-8", "replace")
    finally:
        os.close(fd)


def _read_log_since(path: Path, offset: int, limit: int = 12000) -> str:
    """Read only bytes appended after a known log offset, handling log truncation."""
    fd, info = _open_regular_read(path)
    try:
        start = offset if info.st_size >= offset else 0
        os.lseek(fd, start, os.SEEK_SET)
        return os.read(fd, limit).decode("utf-8", "replace")
    finally:
        os.close(fd)


def _make_backup_dir(root: Path) -> Path:
    parent = root / "bridge_v2_install_backups"
    try:
        parent.mkdir(mode=0o700)
    except FileExistsError:
        pass
    info = parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise RuntimeError("Folder backup bukan direktori privat yang aman")
    os.chmod(parent, 0o700)
    backup = Path(tempfile.mkdtemp(prefix="install-", dir=parent))
    os.chmod(backup, 0o700)
    return backup


def _backup_existing(root: Path, backup_dir: Path, target: str) -> bool:
    source = root / target
    try:
        fd, info = _open_regular_read(source)
    except FileNotFoundError:
        if source.is_symlink():
            raise RuntimeError(f"Target instalasi berupa symlink: {target}")
        return False
    try:
        if info.st_size > 2_000_000:
            raise RuntimeError(f"File lokal terlalu besar untuk backup: {target}")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, 2_000_001 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > 2_000_000:
                raise RuntimeError(f"File lokal terlalu besar untuk backup: {target}")
            chunks.append(chunk)
        data = b"".join(chunks)
        saved = backup_dir / target
        _write_new_file(saved, data, stat.S_IMODE(info.st_mode))
        return True
    finally:
        os.close(fd)


def _boot_paths():
    termux_dir = Path.home() / ".termux"
    boot_dir = termux_dir / "boot"
    return termux_dir, boot_dir, boot_dir / "start-grok-bridge"


def _ensure_boot_dir() -> Path:
    termux_dir, boot_dir, _ = _boot_paths()
    for directory in (termux_dir, boot_dir):
        try:
            directory.mkdir(mode=0o700)
        except FileExistsError:
            pass
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise RuntimeError(f"Direktori Termux boot tidak aman: {directory.name}")
    return boot_dir


def _backup_boot_script(backup_dir: Path) -> None:
    _, _, boot_path = _boot_paths()
    backup = backup_dir / "start-grok-bridge"
    try:
        fd, info = _open_regular_read(boot_path)
    except FileNotFoundError:
        _write_new_file(backup_dir / "boot-script-absent", b"1", 0o600)
        return
    try:
        if info.st_size > 200_000:
            raise RuntimeError("Skrip boot lokal terlalu besar untuk backup")
        chunks = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        _write_new_file(backup, b"".join(chunks), stat.S_IMODE(info.st_mode))
    finally:
        os.close(fd)


def _install_v2_boot_script(root: Path) -> None:
    _ensure_boot_dir()
    _, _, boot_path = _boot_paths()
    python_bin = shlex.quote(sys.executable)
    script = shlex.quote(str(root / "bridge_agent_v2.py"))
    log_file = shlex.quote(str(root / "bridge_v2.log"))
    working_dir = shlex.quote(str(root))
    content = (
        "#!/data/data/com.termux/files/usr/bin/bash\n"
        "termux-wake-lock\n"
        f"cd {working_dir} || exit 1\n"
        "sleep 15\n"
        "# Bridge V2 enforces a repository-local exclusive instance lock.\n"
        f"nohup {python_bin} {script} >> {log_file} 2>&1 &\n"
    ).encode("utf-8")
    _atomic_replace(boot_path, content, 0o700)


def _restore_boot_script(backup_dir: Path) -> None:
    _ensure_boot_dir()
    _, _, boot_path = _boot_paths()
    backup = backup_dir / "start-grok-bridge"
    if backup.is_file() and not backup.is_symlink():
        fd, info = _open_regular_read(backup)
        try:
            chunks = []
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
            _atomic_replace(boot_path, b"".join(chunks), stat.S_IMODE(info.st_mode))
        finally:
            os.close(fd)
        return
    if (backup_dir / "boot-script-absent").is_file():
        try:
            fd, info = _open_regular_read(boot_path)
        except FileNotFoundError:
            return
        else:
            os.close(fd)
            _unlink_if_same(boot_path, info.st_dev, info.st_ino)


def run_git(root: Path, *args: str) -> str:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True, capture_output=True, text=True, timeout=90, env=env,
        stdin=subprocess.DEVNULL,
    )
    return result.stdout.strip()


def fetch_install_payloads(root: Path) -> dict[str, bytes]:
    """Fetch reviewed Bridge files through the authenticated GitHub Contents API.

    This avoids requiring a separately configured Git HTTPS credential on Termux.
    The token is read locally and is never printed or embedded in subprocess arguments.
    """
    token = os.getenv("GITHUB_TOKEN") or dotenv_values(root / ".env").get("GITHUB_TOKEN")
    if not isinstance(token, str) or not token.strip():
        raise RuntimeError("GITHUB_TOKEN tidak ditemukan; source non scaricabile.")
    headers = {
        "Authorization": "Bearer " + token.strip(),
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "GROK-BOT-SUPER-AGENT-Bridge-Installer",
    }
    payloads: dict[str, bytes] = {}
    for source, target in SOURCES.items():
        query = urllib.parse.urlencode({"ref": INSTALL_REF})
        url = (
            "https://api.github.com/repos/"
            "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT/contents/"
            + urllib.parse.quote(source, safe="/") + "?" + query
        )
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read(3_000_001)
            if len(raw) > 3_000_000:
                raise RuntimeError("Source installer melebihi batas ukuran.")
            item = json.loads(raw.decode("utf-8"))
            if not isinstance(item, dict) or item.get("encoding") != "base64":
                raise RuntimeError("Respons GitHub Contents API tidak valid.")
            encoded = item.get("content")
            if not isinstance(encoded, str):
                raise RuntimeError("Konten source GitHub tidak tersedia.")
            data = base64.b64decode(encoded, validate=False)
            if len(data) > 2_000_000:
                raise RuntimeError("File source melebihi batas ukuran.")
            payloads[target] = data
        except Exception as exc:
            raise RuntimeError(
                "Gagal mengambil source terverifikasi dari GitHub Contents API "
                f"({source}); instalasi dibatalkan: {type(exc).__name__}"
            ) from exc
    if b"runtime_preflight" not in payloads["bridge_agent_v2.py"]:
        raise RuntimeError("Source Bridge tidak memiliki runtime_preflight; instalasi dibatalkan.")
    return payloads


def _bridge_script_name(raw_cmdline: bytes, cwd: Path, root: Path):
    args = [
        part.decode("utf-8", "replace")
        for part in raw_cmdline.split(bytes((0,)))
        if part
    ]
    if not args:
        return None
    script_path = Path(args[-1])
    if not script_path.is_absolute():
        script_path = cwd / script_path
    try:
        resolved_script = script_path.resolve()
        resolved_root = root.resolve()
    except OSError:
        return None
    if resolved_script.parent != resolved_root:
        return None
    name = resolved_script.name
    return name if name in {"bridge_agent.py", "bridge_agent_v2.py"} else None


def process_matches(root: Path, script_names=("bridge_agent.py",)) -> list[int]:
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in (os.getpid(), os.getppid()):
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
            cwd = (entry / "cwd").resolve()
        except (OSError, PermissionError):
            continue
        if _bridge_script_name(raw, cwd, root) in script_names:
            found.append(pid)
    return found


def _bridge_scripts_from_processes(processes, root: Path) -> list[str]:
    """Preserve one entry per matching process so duplicate instances are visible."""
    scripts = []
    for raw_cmdline, cwd in processes:
        script = _bridge_script_name(raw_cmdline, cwd, root)
        if script:
            scripts.append(script)
    return scripts


def running_bridge_scripts(root: Path) -> list[str]:
    processes = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in (os.getpid(), os.getppid()):
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
            cwd = (entry / "cwd").resolve()
        except (OSError, PermissionError):
            continue
        processes.append((raw, cwd))
    return _bridge_scripts_from_processes(processes, root)


def stop_bridge(root: Path, script_name: str) -> None:
    pids = process_matches(root, (script_name,))
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not process_matches(root, (script_name,)):
            return
        time.sleep(0.25)
    raise RuntimeError(f"{script_name} belum berhenti; kandidat tidak dijalankan.")


def restore(backups: Path, root: Path) -> None:
    for target in SOURCES.values():
        saved = backups / target
        try:
            fd, info = _open_regular_read(saved)
        except FileNotFoundError:
            destination = root / target
            if destination.exists() or destination.is_symlink():
                current_fd, current_info = _open_regular_read(destination)
                os.close(current_fd)
                _unlink_if_same(destination, current_info.st_dev, current_info.st_ino)
            continue
        try:
            chunks = []
            if info.st_size > 2_000_000:
                raise RuntimeError(f"Backup terlalu besar: {target}")
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
            _atomic_replace(root / target, b"".join(chunks), stat.S_IMODE(info.st_mode))
        finally:
            os.close(fd)


def _v2_setup_environment() -> dict[str, str]:
    allowed = (
        "PATH", "HOME", "LANG", "PREFIX", "ANDROID_ROOT", "ANDROID_DATA",
        "TMPDIR", "LD_LIBRARY_PATH", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
    )
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env.update({
        "PIP_CONFIG_FILE": os.devnull,
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_NO_INPUT": "1",
        "PYTHONNOUSERSITE": "1",
    })
    return env


def prepare_v2_environment(root: Path, provision_result: str) -> str:
    """Create/install only a new V2 venv; never mutate an existing venv or source tree."""
    if "V2_PROVISION_STATUS: SUCCESS" not in provision_result:
        return "V2_ENV_SETUP: SKIPPED (V2 source was not newly provisioned)"
    app_dir = Path(root) / "v2"
    venv_dir = app_dir / ".venv"
    interpreter = venv_dir / "bin" / "python"
    if venv_dir.exists() or venv_dir.is_symlink():
        if interpreter.is_file() and not interpreter.is_symlink():
            return "V2_ENV_SETUP: SKIPPED_EXISTING_VENV"
        return "V2_ENV_SETUP: SKIPPED_EXISTING_INCOMPLETE_VENV"
    try:
        venv_dir.mkdir(mode=0o700)
        env = _v2_setup_environment()
        subprocess.run(
            [sys.executable, "-m", "venv", str(venv_dir)],
            cwd=app_dir, env=env, check=True, timeout=180,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
        )
        if not interpreter.is_file() or interpreter.is_symlink():
            raise RuntimeError("V2 virtual environment interpreter was not created.")
        subprocess.run(
            [
                str(interpreter), "-m", "pip", "install",
                "--disable-pip-version-check", "--no-input", "-e", ".",
            ],
            cwd=app_dir, env=env, check=True, timeout=600,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True,
        )
        return "V2_ENV_SETUP: SUCCESS"
    except Exception as exc:
        return f"V2_ENV_SETUP: FAIL ({type(exc).__name__})"


def run_v2_runtime_check(root: Path, provision_result: str) -> str:
    if "V2_PROVISION_STATUS: SUCCESS" not in provision_result:
        return "V2_RUNTIME_RESULT: NOT_RUN (existing V2 tree preserved and not executed)"
    try:
        from bridge_runtime_diagnostic import v2_runtime_preflight
        return v2_runtime_preflight(
            "v2-termux-smoke-" + str(os.getpid()), Path(root)
        )
    except Exception as exc:
        return (
            f"V2_RUNTIME_RESULT: ERROR ({type(exc).__name__})"
        )


def validate_bridge_runtime(root: Path) -> str:
    """Validate Bridge-only imports without requiring the separate Flask/Game Vision app.

    Pillow and the local Flask /health endpoint belong to the main application
    diagnostic, not to the GitHub polling Bridge. A stopped Flask app or an
    older app-only Pillow package must not block a safe Bridge handoff.
    """
    result = subprocess.run(
        [sys.executable, "-c",
         "import requests, dotenv, bridge_update, bridge_approval, "
         "bridge_runtime_diagnostic, bridge_task_ledger_stage68B_candidate; "
         "print('BRIDGE_RUNTIME_RESULT: PASS')"],
        cwd=root, check=True, capture_output=True, text=True,
        timeout=10, stdin=subprocess.DEVNULL,
    )
    output = result.stdout.strip()
    if "BRIDGE_RUNTIME_RESULT: PASS" not in output:
        raise RuntimeError("Bridge runtime preflight gagal; Bridge aktif tidak dihentikan. " + output[-1200:])
    return output


def main() -> int:
    root = Path(__file__).resolve().parent
    if not (root / ".git").exists():
        print("DITOLAK: jalankan dari folder repository GROK-BOT-SUPER-AGENT.")
        return 2

    remote = run_git(root, "remote", "get-url", "origin")
    if remote not in REPO_URLS:
        print("DITOLAK: remote origin bukan repository proyek yang diharapkan.")
        return 2

    print(f"Mengambil source kandidat teruji dari origin/{INSTALL_REF}...")
    payloads = fetch_install_payloads(root)

    active_scripts = running_bridge_scripts(root)
    if len(active_scripts) > 1:
        raise RuntimeError("Lebih dari satu Bridge terdeteksi; installer menolak perubahan.")
    active_script = active_scripts[0] if active_scripts else None

    backup_dir = _make_backup_dir(root)
    for target in SOURCES.values():
        _backup_existing(root, backup_dir, target)
    _backup_boot_script(backup_dir)

    process = None
    boot_changed = False
    v2_provision_result = "V2_PROVISION_STATUS: NOT_RUN"
    v2_env_result = "V2_ENV_SETUP: NOT_RUN"
    v2_runtime_result = "V2_RUNTIME_RESULT: NOT_RUN"
    try:
        for target, data in payloads.items():
            destination = root / target
            try:
                fd, info = _open_regular_read(destination)
            except FileNotFoundError:
                if destination.is_symlink():
                    raise RuntimeError(f"Target instalasi berupa symlink: {target}")
                mode = 0o600
            else:
                mode = stat.S_IMODE(info.st_mode)
                os.close(fd)
            _atomic_replace(destination, data, mode)

        from bridge_v2_provision import provision_v2
        v2_provision_result = provision_v2(root)
        v2_env_result = prepare_v2_environment(root, v2_provision_result)
        v2_runtime_result = run_v2_runtime_check(root, v2_provision_result)

        for target in SOURCES.values():
            subprocess.run(
                [sys.executable, "-m", "py_compile", str(root / target)],
                check=True, stdin=subprocess.DEVNULL,
            )
        subprocess.run(
            [sys.executable, "-c",
             "import requests, dotenv, bridge_update, bridge_approval, "
             "bridge_runtime_diagnostic, bridge_task_ledger_stage68B_candidate, "
             "bridge_v2_provision"],
            cwd=root, check=True, stdin=subprocess.DEVNULL,
        )

        validate_bridge_runtime(root)

        if active_script:
            stop_bridge(root, active_script)
        log_path = root / "bridge_v2.log"
        with _open_append_log(log_path) as log:
            # Ignore stale startup markers left by earlier Bridge instances.
            startup_log_offset = os.fstat(log.fileno()).st_size
            process = subprocess.Popen(
                [sys.executable, str(root / "bridge_agent_v2.py")],
                cwd=root, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )

        deadline = time.monotonic() + 25
        started = False
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError("Bridge V2 berhenti saat startup; periksa bridge_v2.log.")
            log_text = _read_log_since(log_path, startup_log_offset)
            if "Polling GitHub setiap" in log_text:
                started = True
                break
            time.sleep(0.5)
        if not started:
            raise RuntimeError("Startup Bridge V2 belum terkonfirmasi dalam 25 detik.")

        _install_v2_boot_script(root)
        boot_changed = True

        print("INSTALL_STATUS: SUCCESS")
        print("BOOT_SCRIPT: UPDATED_WITH_BACKUP")
        print(v2_provision_result)
        print(f"BRIDGE_V2_PID: {process.pid}")
        print(f"BACKUP_DIR: {backup_dir}")
        print("Laporan startup Bridge V2 tercatat di bridge_v2.log.")
        return 0

    except Exception as exc:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        if boot_changed:
            try:
                _restore_boot_script(backup_dir)
            except Exception as boot_exc:
                print(f"BOOT_ROLLBACK_ERROR: {type(boot_exc).__name__}")
        restore(backup_dir, root)
        previous_bridge = root / active_script if active_script else None
        if previous_bridge and previous_bridge.is_file() and not process_matches(root, (active_script,)):
            previous_log = root / ("bridge_v2.log" if active_script == "bridge_agent_v2.py" else "bridge.log")
            with _open_append_log(previous_log) as log:
                subprocess.Popen(
                    [sys.executable, str(previous_bridge)], cwd=root,
                    stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT, start_new_session=True,
                )
        print(f"INSTALL_STATUS: ROLLBACK ({type(exc).__name__}: {exc})")
        print(f"BACKUP_DIR: {backup_dir}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
