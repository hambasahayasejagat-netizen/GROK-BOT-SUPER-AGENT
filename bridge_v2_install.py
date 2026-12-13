#!/usr/bin/env python3
"""Safely install the repository's reviewed Bridge V2 candidate in Termux."""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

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
}


def run_git(root: Path, *args: str) -> str:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        check=True, capture_output=True, text=True, timeout=90, env=env,
        stdin=subprocess.DEVNULL,
    )
    return result.stdout.strip()


def process_matches(root: Path) -> list[int]:
    found = []
    proc = Path("/proc")
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid in (os.getpid(), os.getppid()):
            continue
        try:
            raw = (entry / "cmdline").read_bytes().split(b"\0")
            args = [part.decode("utf-8", "replace") for part in raw if part]
            cwd = (entry / "cwd").resolve()
        except (OSError, PermissionError):
            continue
        if cwd == root and args and args[-1] == "bridge_agent.py":
            found.append(pid)
    return found


def stop_legacy(root: Path) -> None:
    pids = process_matches(root)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        remaining = process_matches(root)
        if not remaining:
            return
        time.sleep(0.25)
    raise RuntimeError("Bridge lama belum berhenti; kandidat tidak dijalankan.")


def restore(backups: Path, root: Path) -> None:
    for target in SOURCES.values():
        saved = backups / target
        if saved.exists():
            shutil.copy2(saved, root / target)
        else:
            (root / target).unlink(missing_ok=True)


def main() -> int:
    root = Path(__file__).resolve().parent
    if not (root / ".git").exists():
        print("DITOLAK: jalankan dari folder repository GROK-BOT-SUPER-AGENT.")
        return 2

    remote = run_git(root, "remote", "get-url", "origin")
    if remote not in REPO_URLS:
        print("DITOLAK: remote origin bukan repository proyek yang diharapkan.")
        return 2

    print("Mengambil source resmi dari origin/main...")
    run_git(root, "fetch", "--no-tags", "origin", "main")
    payloads = {}
    for source, target in SOURCES.items():
        payloads[target] = run_git(root, "show", f"FETCH_HEAD:{source}").encode("utf-8")

    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = root / "bridge_v2_install_backups" / timestamp
    backup_dir.mkdir(parents=True, mode=0o700)
    os.chmod(backup_dir.parent, 0o700)
    os.chmod(backup_dir, 0o700)

    for target in SOURCES.values():
        current = root / target
        if current.exists() or current.is_symlink():
            if current.is_symlink() or not current.is_file():
                raise RuntimeError(f"Target instalasi bukan file biasa: {target}")
            shutil.copy2(current, backup_dir / target)

    try:
        for target, data in payloads.items():
            destination = root / target
            temporary = root / (target + ".install-tmp")
            mode = destination.stat().st_mode & 0o777 if destination.exists() else 0o600
            with temporary.open("wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, mode)
            os.replace(temporary, destination)

        for target in SOURCES.values():
            subprocess.run(
                [sys.executable, "-m", "py_compile", str(root / target)],
                check=True, stdin=subprocess.DEVNULL,
            )
        # Import check is performed before stopping the working legacy monitor.
        subprocess.run(
            [sys.executable, "-c",
             "import requests, dotenv, bridge_update, bridge_approval, "
             "bridge_runtime_diagnostic, bridge_task_ledger_stage68B_candidate"],
            cwd=root, check=True, stdin=subprocess.DEVNULL,
        )

        stop_legacy(root)
        log_path = root / "bridge_v2.log"
        with log_path.open("a", encoding="utf-8") as log:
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
            try:
                log_text = log_path.read_text(encoding="utf-8", errors="replace")[-12000:]
            except OSError:
                log_text = ""
            if "Polling GitHub setiap" in log_text:
                started = True
                break
            time.sleep(0.5)
        if not started:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            raise RuntimeError("Startup Bridge V2 belum terkonfirmasi dalam 25 detik.")

        print("INSTALL_STATUS: SUCCESS")
        print(f"BRIDGE_V2_PID: {process.pid}")
        print(f"BACKUP_DIR: {backup_dir}")
        print("Laporan startup Bridge V2 tercatat di bridge_v2.log.")
        return 0

    except Exception as exc:
        # If V2 did not reach its polling loop, restore all previous files.
        restore(backup_dir, root)
        legacy = root / "bridge_agent.py"
        if legacy.is_file() and not process_matches(root):
            with (root / "bridge.log").open("a", encoding="utf-8") as log:
                subprocess.Popen(
                    [sys.executable, str(legacy)], cwd=root,
                    stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT, start_new_session=True,
                )
        print(f"INSTALL_STATUS: ROLLBACK ({type(exc).__name__}: {exc})")
        print(f"BACKUP_DIR: {backup_dir}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
