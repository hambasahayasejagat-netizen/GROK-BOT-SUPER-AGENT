"""Stage 68D: constrained read-only access from the existing Bridge V2 to AI-GAMER.

This is a launcher wrapper. It imports the installed Bridge V2 module, adds only
three fixed read-only actions, then delegates polling, ledger, reporting and
locking to the existing monitor. It does not expose arbitrary shell execution.
"""
from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from pathlib import Path

import bridge_agent_v2 as base

EXPECTED_BRANCH = "work/media-projection-session-generation-guard"
EXPECTED_COMMIT = "cbffe081aacd5d0a2c1bbb2695946e57a50be33e"
AI_ROOT = base.ROOT.parent / "AI-GAMER-SUPER-AGENT-READONLY"
MAX_FILE_BYTES = 200_000
MAX_EXCERPT_CHARS = 8_000

_original_handle = base.handle
_original_classify_result = base.classify_result

AI_ALLOWED_FILES = frozenset({
    "app/src/main/java/com/example/aigamebuddy/ScreenCaptureService.kt",
    "app/src/main/java/com/example/aigamebuddy/MainActivity.kt",
    "app/src/main/java/com/example/aigamebuddy/CryptoHexCaptureDiagnostics.kt",
    "app/src/main/java/com/example/aigamebuddy/CryptoHexRuntimeMemoryDiagnostics.kt",
    "app/src/main/java/com/example/aigamebuddy/CaptureSessionGenerationGuard.kt",
    "app/src/test/java/com/example/aigamebuddy/CryptoHexCaptureDiagnosticsTest.kt",
    "app/src/test/java/com/example/aigamebuddy/CaptureSessionGenerationGuardTest.kt",
    "docs/PASSIVE_RUNTIME_VALIDATION_PLAN.md",
})

def _repo_check():
    home = Path.home().resolve(strict=True)
    bridge_root = base.ROOT.resolve(strict=True)
    root = AI_ROOT
    if bridge_root.parent != home:
        raise RuntimeError("Lokasi Bridge bukan direktori langsung HOME; akses ditolak")
    if root.parent.resolve(strict=True) != home or root.is_symlink():
        raise RuntimeError("Lokasi AI-GAMER tidak sesuai atau berupa symlink")
    if not root.is_dir() or not (root / ".git").is_dir():
        raise RuntimeError("Checkout AI-GAMER tidak ditemukan sebagai repository lokal")

    def git(*args):
        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        clean_env.update({
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        })
        result = subprocess.run(
            ["git", "-C", str(root), "-c", "core.fsmonitor=false", *args],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            env=clean_env,
        )
        if result.returncode != 0:
            raise RuntimeError("Pemeriksaan Git gagal: " + " ".join(args))
        return result.stdout.strip()

    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    commit = git("rev-parse", "HEAD")
    if branch != EXPECTED_BRANCH or commit != EXPECTED_COMMIT:
        raise RuntimeError(
            "Checkout tidak cocok dengan branch/commit yang diizinkan; "
            f"branch={branch}, commit={commit}"
        )
    status = git("status", "--porcelain", "--untracked-files=no")
    dirty_count = sum(1 for line in status.splitlines() if line.strip())
    return root, branch, commit, dirty_count

def _read_ai_file(name: str, offset: int, task_id: str, repo_info=None):
    if not isinstance(name, str) or name not in AI_ALLOWED_FILES:
        raise ValueError("File AI-GAMER tidak ada dalam allowlist")
    if type(offset) is not int or offset < 0:
        raise ValueError("Offset tidak valid")

    root, branch, commit, dirty_count = repo_info or _repo_check()
    parts = name.split("/")
    current = root
    for part in parts[:-1]:
        current = current / part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
            raise ValueError("Komponen path bukan direktori aman")

    target = current / parts[-1]
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(target, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            raise ValueError("Target bukan file biasa atau melebihi batas ukuran")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, MAX_FILE_BYTES + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_FILE_BYTES:
                raise ValueError("File melebihi batas ukuran")
            chunks.append(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)

    text = raw.decode("utf-8")
    if offset > len(text):
        raise ValueError("Offset melewati akhir file")
    excerpt = text[offset:offset + MAX_EXCERPT_CHARS]
    next_offset = offset + len(excerpt)
    digest = hashlib.sha256(raw).hexdigest()
    return (
        f"ID: {task_id}\n"
        f"AI_REPO: {root.name}\nBRANCH: {branch}\nCOMMIT: {commit}\n"
        f"TRACKED_DIRTY_COUNT: {dirty_count}\nFILE: {name}\n"
        f"TOTAL_CHARS: {len(text)}\nSHA256: {digest}\n"
        f"BERIKUTNYA: {next_offset}\nISI:\n{excerpt}"
    )

def _handle_extended(payload, ledger_context=None):
    action = payload.get("action") if isinstance(payload, dict) else None
    if action not in {"ai_gamer_preflight", "ai_gamer_status", "ai_gamer_read_file"}:
        return _original_handle(payload, ledger_context)

    task_id = payload.get("id")
    if not isinstance(task_id, str):
        return "DITOLAK: ID tugas tidak valid"

    try:
        root, branch, commit, dirty_count = _repo_check()
        if action == "ai_gamer_preflight":
            return (
                f"ID: {task_id}\nAI_GAMER_PREFLIGHT: PASS\n"
                f"BRANCH: {branch}\nCOMMIT: {commit}\n"
                f"TRACKED_DIRTY_COUNT: {dirty_count}\n"
                "ACCESS: READ_ONLY\nSHELL: NOT_EXPOSED"
            )
        if action == "ai_gamer_status":
            return (
                f"ID: {task_id}\nAI_GAMER_STATUS: PASS\n"
                f"BRANCH: {branch}\nCOMMIT: {commit}\n"
                f"TRACKED_DIRTY_COUNT: {dirty_count}\nACCESS: READ_ONLY"
            )
        name = payload.get("filename")
        offset = payload.get("offset", 0)
        return _read_ai_file(name, offset, task_id, (root, branch, commit, dirty_count))
    except (OSError, UnicodeError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        return f"ID: {task_id}\nAI_GAMER_PREFLIGHT: BLOCKED\nDETAIL: {type(exc).__name__}: {exc}"

def _classify_extended(action, result):
    if action not in {"ai_gamer_preflight", "ai_gamer_status", "ai_gamer_read_file"}:
        return _original_classify_result(action, result)
    if not isinstance(result, str):
        return "NEEDS_REVIEW"
    if "AI_GAMER_PREFLIGHT: BLOCKED" in result:
        return "NEEDS_REVIEW"
    if action == "ai_gamer_read_file":
        return "SUCCEEDED" if (
            "\nFILE: " in result and "\nSHA256: " in result and "\nISI:\n" in result
        ) else "NEEDS_REVIEW"
    marker = "AI_GAMER_PREFLIGHT: PASS" if action == "ai_gamer_preflight" else "AI_GAMER_STATUS: PASS"
    return "SUCCEEDED" if marker in result and "ACCESS: READ_ONLY" in result else "NEEDS_REVIEW"

base.handle = _handle_extended
base.classify_result = _classify_extended

if __name__ == "__main__":
    base.monitor()
