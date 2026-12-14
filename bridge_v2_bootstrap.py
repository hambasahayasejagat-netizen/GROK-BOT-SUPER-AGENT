#!/usr/bin/env python3
"""One-time, pinned bootstrap for the safe Bridge/V2 installer."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPOSITORY = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
BOOTSTRAP_REF = "452ec3b59ee70d51a453d513d0b89c7782800599"
INSTALLER_PATH = "bridge_v2_install.py"


def _credentials(root: Path) -> str:
    from dotenv import dotenv_values

    token = os.getenv("GITHUB_TOKEN") or dotenv_values(root / ".env").get("GITHUB_TOKEN")
    if not isinstance(token, str) or not token.strip():
        raise RuntimeError("GITHUB_TOKEN tidak tersedia secara lokal.")
    return token.strip()


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "GROK-BOT-SUPER-AGENT-Termux-Bootstrap",
    }


def _fetch_pinned_installer(token: str) -> bytes:
    query = urllib.parse.urlencode({"ref": BOOTSTRAP_REF})
    url = (
        f"https://api.github.com/repos/{REPOSITORY}/contents/"
        f"{INSTALLER_PATH}?{query}"
    )
    request = urllib.request.Request(url, headers=_headers(token))
    with urllib.request.urlopen(request, timeout=30) as response:
        raw = response.read(3_000_001)
    if len(raw) > 3_000_000:
        raise RuntimeError("Installer melebihi batas ukuran.")
    item = json.loads(raw.decode("utf-8"))
    if (
        not isinstance(item, dict)
        or item.get("path") != INSTALLER_PATH
        or item.get("encoding") != "base64"
    ):
        raise RuntimeError("Metadata installer dari GitHub tidak valid.")
    encoded = item.get("content")
    if not isinstance(encoded, str):
        raise RuntimeError("Konten installer tidak tersedia.")
    data = base64.b64decode("".join(encoded.split()), validate=True)
    expected = hashlib.sha1(
        b"blob " + str(len(data)).encode("ascii") + b"\0" + data
    ).hexdigest()
    if item.get("size") != len(data) or item.get("sha") != expected:
        raise RuntimeError("Hash installer tidak cocok.")
    if b"V2_PROVISION_STATUS" not in data or b"INSTALL_REF" not in data:
        raise RuntimeError("Installer tidak memiliki fitur provisioning V2.")
    return data


def _post_report(token: str, body: str) -> None:
    url = f"https://api.github.com/repos/{REPOSITORY}/issues/1/comments"
    request = urllib.request.Request(
        url,
        data=json.dumps({"body": body}).encode("utf-8"),
        headers={**_headers(token), "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status not in (200, 201):
            raise RuntimeError("GitHub tidak menerima laporan deployment.")


def main() -> int:
    root = Path.cwd().resolve()
    if not (root / ".git").is_dir():
        print("BOOTSTRAP_STATUS: REJECTED (jalankan dari root repository)")
        return 2
    try:
        remote_result = subprocess.run(
            ["git", "-C", str(root), "remote", "get-url", "origin"],
            check=True, capture_output=True, text=True, timeout=15,
            stdin=subprocess.DEVNULL,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        remote = remote_result.stdout.strip()
        allowed = {
            "https://github.com/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT.git",
            "https://github.com/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT",
            "git@github.com:hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT.git",
        }
        if remote not in allowed:
            raise RuntimeError("Remote repository tidak sesuai.")
        token = _credentials(root)
        installer_data = _fetch_pinned_installer(token)
        temporary = root / ".bridge_v2_install_bootstrap.py"
        fd = os.open(
            temporary,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
            0o600,
        )
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(installer_data)
                stream.flush()
                os.fsync(stream.fileno())
        except Exception:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
            raise

        try:
            result = subprocess.run(
                [sys.executable, str(temporary)],
                cwd=root, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=1800,
            )
        finally:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass

        selected = []
        for line in (result.stdout + "\n" + result.stderr).splitlines():
            if line.startswith((
                "INSTALL_STATUS:", "V2_PROVISION_STATUS:", "V2_SOURCE_REF:",
                "V2_FILES_INSTALLED:", "V2_ENV_SETUP:", "V2_RUNTIME_RESULT:",\n                "V2_HEALTH:", "BRIDGE_V2_PID:", "BACKUP_DIR:", "BOOT_SCRIPT:",
            )):
                selected.append(line[:500])
        bridge_ok = result.returncode == 0 and any(
            line.startswith("INSTALL_STATUS: SUCCESS") for line in selected
        )
        v2_ok = any(line.startswith("V2_RUNTIME_RESULT: PASS") for line in selected)
        status = "SUCCESS" if bridge_ok and v2_ok else "PARTIAL" if bridge_ok else "FAIL"
        task_id = "bridge-v2-deploy-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        report = (
            "GROK-REPORT: BRIDGE-V2-DEPLOY\n"
            f"ID: {task_id}\n"
            f"STATUS: {status}\n"
            f"INSTALLER_REF: {BOOTSTRAP_REF}\n"
            + ("\n".join(selected) if selected else "DETAIL: no safe installer status lines")
        )
        _post_report(token, report)
        print(report)
        print("ISSUE_1_REPORT: SENT")
        return 0 if status == "SUCCESS" else 1
    except Exception as exc:
        print(f"BOOTSTRAP_STATUS: FAIL ({type(exc).__name__})")
        try:
            token = locals().get("token")
            if token:
                task_id = "bridge-v2-bootstrap-fail-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                _post_report(
                    token,
                    "GROK-REPORT: BRIDGE-V2-DEPLOY\n"
                    f"ID: {task_id}\nSTATUS: FAIL\n"
                    f"BOOTSTRAP_ERROR: {type(exc).__name__}",
                )
                print("ISSUE_1_REPORT: SENT")
        except Exception:
            print("ISSUE_1_REPORT: FAILED")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
