"""Provision the reviewed V2 source tree without replacing local data."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import urllib.parse
import urllib.request
from pathlib import Path

V2_INSTALL_REF = "d1026a6b40979b1104540954273d3d02e00affbf"
V2_PATHS = (
    ".github/workflows/v2-foundation.yml",
    "v2/.gitignore",
    "v2/README.md",
    "v2/grok_v2/__init__.py",
    "v2/grok_v2/__main__.py",
    "v2/grok_v2/agent_core.py",
    "v2/grok_v2/chat_service.py",
    "v2/grok_v2/config.py",
    "v2/grok_v2/factory.py",
    "v2/grok_v2/game_vision_store.py",
    "v2/grok_v2/memory_store.py",
    "v2/grok_v2/static/app.css",
    "v2/grok_v2/static/app.js",
    "v2/grok_v2/task_store.py",
    "v2/grok_v2/templates/index.html",
    "v2/grok_v2/vision_service.py",
    "v2/pyproject.toml",
    "v2/scripts/run_termux.sh",
    "v2/tests/test_app.py",
)
MAX_FILE_BYTES = 2_000_000
MAX_TOTAL_BYTES = 12_000_000
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)


def _token(root: Path) -> str:
    from dotenv import dotenv_values

    value = os.getenv("GITHUB_TOKEN") or dotenv_values(root / ".env").get("GITHUB_TOKEN")
    if not isinstance(value, str) or not value.strip():
        raise RuntimeError("GITHUB_TOKEN tidak ditemukan; provisioning V2 dibatalkan.")
    return value.strip()


def _fetch_file(path: str, token: str) -> bytes:
    query = urllib.parse.urlencode({"ref": V2_INSTALL_REF})
    url = (
        "https://api.github.com/repos/"
        "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT/contents/"
        + urllib.parse.quote(path, safe="/") + "?" + query
    )
    request = urllib.request.Request(url, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "GROK-BOT-SUPER-AGENT-V2-Provisioner",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read(3_000_001)
    if len(raw) > 3_000_000:
        raise RuntimeError("Respons source V2 melebihi batas ukuran.")
    item = json.loads(raw.decode("utf-8"))
    if not isinstance(item, dict) or item.get("encoding") != "base64" or item.get("path") != path:
        raise RuntimeError("Metadata source V2 tidak valid.")
    encoded = item.get("content")
    if not isinstance(encoded, str):
        raise RuntimeError("Konten source V2 tidak tersedia.")
    data = base64.b64decode("".join(encoded.split()), validate=True)
    if len(data) > MAX_FILE_BYTES or item.get("size") != len(data):
        raise RuntimeError("Ukuran source V2 tidak cocok atau melebihi batas.")
    git_blob = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\\0" + data).hexdigest()
    if item.get("sha") != git_blob:
        raise RuntimeError("Hash Git source V2 tidak cocok.")
    return data


def _write_exclusive(path: Path, data: bytes) -> tuple[int, int]:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC, 0o600)
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        os.close(fd)
        raise RuntimeError("Target source bukan file biasa.")
    try:
        view = memoryview(data)
        while view:
            count = os.write(fd, view)
            if count <= 0:
                raise OSError("Penulisan source V2 tidak lengkap.")
            view = view[count:]
        os.fsync(fd)
        os.fchmod(fd, 0o600)
        return info.st_dev, info.st_ino
    finally:
        os.close(fd)


def provision_v2(root: Path) -> str:
    """Install V2 only when v2/ is absent; never overwrite an existing tree."""
    root = Path(root)
    destination = root / "v2"
    if destination.exists() or destination.is_symlink():
        return "V2_PROVISION_STATUS: SKIPPED_EXISTING (folder v2/ tidak disentuh)"

    token = _token(root)
    payloads = {}
    total = 0
    for path in V2_PATHS:
        data = _fetch_file(path, token)
        total += len(data)
        if total > MAX_TOTAL_BYTES:
            raise RuntimeError("Total source V2 melebihi batas provisioning.")
        payloads[path] = data

    created_dirs: list[Path] = []
    created_files: list[tuple[Path, int, int]] = []
    try:
        destination.mkdir(mode=0o700)
        created_dirs.append(destination)
        for source, data in payloads.items():
            target = root / source
            parent = target.parent
            relative_parent = parent.relative_to(root)
            cursor = root
            for part in relative_parent.parts:
                cursor = cursor / part
                try:
                    info = cursor.lstat()
                except FileNotFoundError:
                    cursor.mkdir(mode=0o700)
                    created_dirs.append(cursor)
                    continue
                if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
                    raise RuntimeError("Direktori tujuan source V2 tidak aman.")
            device, inode = _write_exclusive(target, data)
            created_files.append((target, device, inode))
        return (
            f"V2_PROVISION_STATUS: SUCCESS\\n"
            f"V2_SOURCE_REF: {V2_INSTALL_REF}\\n"
            f"V2_FILES_INSTALLED: {len(created_files)}"
        )
    except Exception:
        for path, device, inode in reversed(created_files):
            try:
                info = path.lstat()
                if stat.S_ISREG(info.st_mode) and (info.st_dev, info.st_ino) == (device, inode):
                    path.unlink()
            except FileNotFoundError:
                pass
        for directory in reversed(created_dirs):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise
