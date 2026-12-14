#!/usr/bin/env python3
"""One-time, fail-closed Termux bootstrap for isolated V2 + Bridge V2."""
from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
V2_REF = "d1026a6b40979b1104540954273d3d02e00affbf"
BRIDGE_INSTALL_REF = "64379b229888e7857bf2341ff804688983cde183"
MAX_ARCHIVE = 40_000_000
MAX_FILES = 250
MAX_FILE = 10_000_000
MAX_TOTAL = 40_000_000


def token_from_env(root: Path) -> str:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token
    env_file = root / ".env"
    if not env_file.is_file() or env_file.is_symlink():
        raise RuntimeError("GITHUB_TOKEN tidak tersedia dari environment atau .env lokal.")
    # Parse only the one credential key; never print or copy .env.
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("GITHUB_TOKEN="):
            value = line.split("=", 1)[1].strip().strip("\"'")
            if value:
                return value
    raise RuntimeError("GITHUB_TOKEN tidak ditemukan; tidak ada perubahan dilakukan.")


def request_bytes(url: str, token: str, limit: int) -> bytes:
    req = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "GROK-BOT-SUPER-AGENT-Termux-Bootstrap",
    })
    with urllib.request.urlopen(req, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError("Payload GitHub melewati batas ukuran.")
    return data


def provision_v2(root: Path, token: str) -> None:
    destination = root / "v2"
    if destination.exists() or destination.is_symlink():
        raise RuntimeError("Folder v2/ sudah ada; bootstrap menolak menimpa atau menggabungkannya.")
    archive = request_bytes(
        f"https://api.github.com/repos/{REPO}/tarball/{V2_REF}", token, MAX_ARCHIVE
    )
    staging_parent = Path(tempfile.mkdtemp(prefix=".v2-bootstrap-", dir=root))
    stage = staging_parent / "v2"
    stage.mkdir(mode=0o700)
    count = total = 0
    required = {"pyproject.toml", "scripts/run_termux.sh", "grok_v2/__main__.py"}
    found: set[str] = set()
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
            for member in tf:
                parts = Path(member.name).parts
                if len(parts) < 2 or parts[1] != "v2":
                    continue
                relative = Path(*parts[2:])
                if not relative.parts:
                    continue
                if relative.is_absolute() or ".." in relative.parts:
                    raise RuntimeError("Path arsip tidak aman.")
                if member.issym() or member.islnk() or not (member.isdir() or member.isfile()):
                    raise RuntimeError("Tipe file arsip tidak diizinkan.")
                target = stage / relative
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                count += 1
                if count > MAX_FILES or member.size > MAX_FILE:
                    raise RuntimeError("Jumlah atau ukuran file V2 melewati batas.")
                total += member.size
                if total > MAX_TOTAL:
                    raise RuntimeError("Total source V2 melewati batas.")
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tf.extractfile(member)
                if source is None:
                    raise RuntimeError("File source arsip tidak dapat dibaca.")
                data = source.read(MAX_FILE + 1)
                if len(data) != member.size or len(data) > MAX_FILE:
                    raise RuntimeError("Ukuran file arsip tidak konsisten.")
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as out:
                    out.write(data)
                if relative.as_posix() in required:
                    found.add(relative.as_posix())
        if found != required:
            raise RuntimeError("Source V2 tidak lengkap; folder staging dibuang.")
        script = stage / "scripts/run_termux.sh"
        script.chmod(0o700)
        # Atomic same-filesystem rename; no existing v2/ is ever replaced.
        if destination.exists() or destination.is_symlink():
            raise RuntimeError("Folder v2/ muncul saat bootstrap; batal tanpa menimpa.")
        os.replace(stage, destination)
    finally:
        shutil.rmtree(staging_parent, ignore_errors=True)


def start_or_check_v2(root: Path) -> tuple[str, int | None]:
    import urllib.request as http
    url = "http://127.0.0.1:5001/health"
    def healthy() -> bool:
        try:
            with http.urlopen(url, timeout=1) as response:
                data = json.loads(response.read(65536).decode("utf-8"))
            return response.status == 200 and data.get("application") == "grok-bot-super-agent-v2"
        except Exception:
            return False

    if healthy():
        return "ALREADY_RUNNING_HEALTHY", None
    # If anything owns the port but is not the expected V2 service, fail closed.
    import socket
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", 5001)) == 0:
            raise RuntimeError("Port 5001 digunakan layanan lain atau health V2 tidak valid; tidak dihentikan.")
    process = subprocess.Popen(
        ["bash", "scripts/run_termux.sh"], cwd=root / "v2",
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True,
        env={k: v for k, v in os.environ.items() if k not in {"GITHUB_TOKEN"}},
    )
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"V2 launcher encer sebelum health OK (exit {process.returncode}).")
        if healthy():
            return "STARTED_AND_HEALTHY", process.pid
        time.sleep(1)
    process.terminate()
    raise RuntimeError("V2 tidak mencapai /health dalam 180 detik; launcher dihentikan.")


def install_bridge_v2(root: Path, token: str) -> None:
    # Fetch the reviewed installer at its exact CI-tested commit.
    url = f"https://api.github.com/repos/{REPO}/contents/bridge_v2_install.py?ref={BRIDGE_INSTALL_REF}"
    item = json.loads(request_bytes(url, token, 3_000_000).decode("utf-8"))
    if item.get("encoding") != "base64" or not isinstance(item.get("content"), str):
        raise RuntimeError("Installer Bridge V2 tidak valid.")
    data = base64.b64decode(item["content"])
    if len(data) > 2_000_000:
        raise RuntimeError("Installer Bridge V2 terlalu besar.")
    candidate = root / ".bridge_v2_install_candidate.py"
    if candidate.exists() or candidate.is_symlink():
        raise RuntimeError("File kandidat installer sudah ada; tidak ditimpa.")
    fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        subprocess.run([sys.executable, str(candidate)], cwd=root, check=True, timeout=180)
    finally:
        try:
            candidate.unlink()
        except FileNotFoundError:
            pass


def report_issue(root: Path, token: str, body: str) -> None:
    url = f"https://api.github.com/repos/{REPO}/issues/1/comments"
    payload = json.dumps({"body": body}).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST", headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "GROK-BOT-SUPER-AGENT-Termux-Bootstrap",
    })
    with urllib.request.urlopen(req, timeout=30) as response:
        result = json.loads(response.read(65536).decode("utf-8"))
    if not isinstance(result.get("id"), int):
        raise RuntimeError("GitHub tidak mengonfirmasi komentar Issue #1.")


def main() -> int:
    root = Path(__file__).resolve().parent
    token = ""
    exit_code = 1
    detail = "BOOTSTRAP_STATUS: FAILED\\nBootstrap belum dimulai."
    try:
        if not (root / ".git").is_dir():
            raise RuntimeError("Jalankan dari root repository proyek.")
        token = token_from_env(root)
        provision_v2(root, token)
        install_bridge_v2(root, token)
        v2_state, pid = start_or_check_v2(root)
        detail = (
            "BOOTSTRAP_STATUS: SUCCESS\\n"
            f"V2_SOURCE: {V2_REF}\\nV2_HEALTH: {v2_state}\\n"
            f"V2_PID: {pid or 'existing'}\\nBRIDGE_INSTALL: SUCCESS"
        )
        exit_code = 0
        print(detail)
    except Exception as exc:
        detail = (
            "BOOTSTRAP_STATUS: FAILED\\n"
            f"ERROR_TYPE: {type(exc).__name__}\\nDETAIL: {str(exc)[:500]}"
        )
        print(detail, file=sys.stderr)

    if token:
        try:
            report_issue(root, token, "GROK-REPORT: TERMUX-V2-BOOTSTRAP\\n" + detail)
            print("ISSUE_1_REPORT: CONFIRMED")
        except Exception as report_exc:
            print(f"ISSUE_1_REPORT: FAILED ({type(report_exc).__name__})", file=sys.stderr)
            exit_code = 2
    else:
        print("ISSUE_1_REPORT: NOT_SENT (token unavailable)", file=sys.stderr)
        exit_code = 2
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
