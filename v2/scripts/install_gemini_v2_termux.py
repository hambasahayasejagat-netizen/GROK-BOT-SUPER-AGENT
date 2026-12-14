#!/usr/bin/env python3
"""Install the reviewed Gemini V2 files from the pinned PR branch, preserving local data."""
from __future__ import annotations
import base64, json, os, shutil, subprocess, sys, tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
REF = "v2/gemini-provider-integration"
FILES = (
    "v2/grok_v2/chat_service.py",
    "v2/grok_v2/config.py",
    "v2/grok_v2/provider_config.py",
    "v2/grok_v2/vision_service.py",
    "v2/scripts/configure_gemini_termux.sh",
    "v2/scripts/configure_gemini_and_report.sh",
    "v2/tests/test_gemini_provider.py",
)
API = "https://api.github.com"

def fail(message: str, code: int = 1) -> int:
    print("INSTALL GAGAL: " + message, file=sys.stderr)
    return code

def main() -> int:
    root = Path(__file__).resolve().parents[2]
    if not (root / ".env").is_file() or not (root / "v2" / "grok_v2").is_dir():
        return fail("jalankan dari instalasi GROK-BOT-SUPER-AGENT yang benar.")
    try:
        from dotenv import dotenv_values
        token = dotenv_values(root / ".env").get("GITHUB_TOKEN")
    except Exception:
        return fail("tidak dapat membaca konfigurasi token lokal.")
    if not isinstance(token, str) or not token.strip():
        return fail("GITHUB_TOKEN tidak tersedia di .env; token tidak diminta atau dicetak.")
    headers = {"Authorization": "Bearer " + token.strip(),
               "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    token = None
    try:
        req = Request(f"{API}/repos/{REPO}/commits/{REF}", headers=headers)
        with urlopen(req, timeout=25) as response:
            commit = json.load(response)
        sha = commit.get("sha")
        if not isinstance(sha, str) or len(sha) != 40:
            return fail("SHA sumber tidak valid.")
        payloads = {}
        for path in FILES:
            req = Request(f"{API}/repos/{REPO}/contents/{path}?ref={sha}", headers=headers)
            with urlopen(req, timeout=25) as response:
                item = json.load(response)
            if item.get("type") != "file" or item.get("encoding") != "base64":
                return fail("format sumber tidak valid: " + path)
            data = base64.b64decode(item["content"], validate=False)
            if not data or len(data) > 1_000_000:
                return fail("ukuran sumber tidak valid: " + path)
            payloads[path] = data
    except HTTPError as exc:
        return fail(f"GitHub API HTTP {exc.code}; pastikan token punya akses repo.")
    except Exception as exc:
        return fail(f"pengambilan sumber gagal ({type(exc).__name__}).")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = Path.home() / ".grok-bot-super-agent-v2" / "backups" / ("gemini-install-" + stamp)
    staged = []
    try:
        backup.mkdir(parents=True, exist_ok=False, mode=0o700)
        os.chmod(backup, 0o700)
        for rel, data in payloads.items():
            target = root / rel
            if not target.parent.is_dir() or target.is_symlink() or not target.parent.resolve().is_relative_to(root.resolve()):
                raise RuntimeError("target V2 tidak aman: " + rel)
            if target.exists():
                if not target.is_file():
                    raise RuntimeError("target bukan file biasa: " + rel)
                saved = backup / rel
                saved.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, saved)
            fd, tmp_name = tempfile.mkstemp(prefix=".gemini-install-", dir=target.parent)
            tmp = Path(tmp_name)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(tmp, 0o755 if rel.endswith(".sh") else 0o644)
            staged.append((tmp, target))
        for tmp, target in staged:
            os.replace(tmp, target)
    except Exception as exc:
        for tmp, _ in staged:
            try: tmp.unlink(missing_ok=True)
            except OSError: pass
        return fail(f"pemasangan dibatalkan ({type(exc).__name__}); backup: {backup}")
    print("Kode Gemini V2 diperbarui dari commit " + sha[:12])
    print("Backup file V2 lama: " + str(backup))
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "v2") + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    checks = [
        [sys.executable, "-m", "py_compile", *[str(root / p) for p in FILES if p.endswith(".py")]],
        [sys.executable, "-m", "unittest", "v2.tests.test_gemini_provider"],
    ]
    for command in checks:
        result = subprocess.run(command, cwd=root, env=env)
        if result.returncode:
            return fail("pemeriksaan lokal gagal; file lama tersedia di " + str(backup), result.returncode)
    print("Pemeriksaan lokal lulus. Memulai konfigurasi API key tersembunyi...")
    result = subprocess.run(["bash", str(root / "v2/scripts/configure_gemini_and_report.sh")], cwd=root, env=env)
    return result.returncode

if __name__ == "__main__":
    raise SystemExit(main())
