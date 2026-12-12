"""Non-destructive runtime preflight for Stage68C on Termux/Android.

Run with: python termux_preflight_stage68C.py
This checks required Python modules and filesystem primitives in a temporary
directory. It does not read secrets, contact GitHub, or modify project files.
"""
import fcntl
import importlib
from importlib.metadata import PackageNotFoundError, version
import json
import os
import platform
import stat
import sys
import tempfile
from pathlib import Path


def check(name, operation):
    try:
        detail = operation()
        return {"name": name, "ok": True, "detail": detail}
    except Exception as exc:
        return {
            "name": name,
            "ok": False,
            "detail": f"{type(exc).__name__}: {exc}",
        }


def check_module(module_name, display_name=None):
    importlib.import_module(module_name)
    package_name = display_name or module_name
    try:
        installed_version = version(package_name)
    except PackageNotFoundError:
        installed_version = "available"
    return f"{package_name}: {installed_version}"


def check_filesystem():
    # os.replace exposes src_dir_fd/dst_dir_fd on supported Python builds,
    # but is not consistently listed in os.supports_dir_fd across versions.
    required = (os.open, os.unlink)
    missing = [fn.__name__ for fn in required if fn not in os.supports_dir_fd]
    if missing:
        raise RuntimeError("dir_fd unsupported for: " + ", ".join(missing))
    if not hasattr(os, "O_NOFOLLOW") or not hasattr(os, "O_DIRECTORY"):
        raise RuntimeError("O_NOFOLLOW/O_DIRECTORY unavailable")

    with tempfile.TemporaryDirectory(prefix="grok-stage68c-") as temp:
        root = Path(temp)
        root_fd = os.open(
            root,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
        try:
            first_fd = os.open(
                "before.txt",
                os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                0o600,
                dir_fd=root_fd,
            )
            with os.fdopen(first_fd, "wb") as stream:
                stream.write(b"stage68c-preflight")
                stream.flush()
                os.fsync(stream.fileno())

            read_fd = os.open(
                "before.txt", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root_fd
            )
            try:
                if not stat.S_ISREG(os.fstat(read_fd).st_mode):
                    raise RuntimeError("opened target is not a regular file")
                if os.read(read_fd, 64) != b"stage68c-preflight":
                    raise RuntimeError("bounded file read mismatch")
            finally:
                os.close(read_fd)

            os.replace(
                "before.txt",
                "after.txt",
                src_dir_fd=root_fd,
                dst_dir_fd=root_fd,
            )
            os.fsync(root_fd)

            disposable_fd = os.open(
                ".unlink-check",
                os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
                0o600,
                dir_fd=root_fd,
            )
            os.close(disposable_fd)
            os.unlink(".unlink-check", dir_fd=root_fd)

            lock_fd = os.open(
                ".lock",
                os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
                0o600,
                dir_fd=root_fd,
            )
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            finally:
                os.close(lock_fd)

            final_fd = os.open("after.txt", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=root_fd)
            try:
                if os.read(final_fd, 64) != b"stage68c-preflight":
                    raise RuntimeError("atomic replace verification mismatch")
            finally:
                os.close(final_fd)
        finally:
            os.close(root_fd)

    return "dir_fd open/replace, O_NOFOLLOW, fsync and flock passed"


def main():
    is_android = bool(os.environ.get("ANDROID_ROOT") or os.environ.get("ANDROID_DATA"))
    results = [
        check("python", lambda: sys.version.split()[0]),
        check("platform", lambda: f"{platform.system()} {platform.machine()}"),
        check("android_environment", lambda: "detected" if is_android else "not detected (may be desktop CI)"),
        check("flask", lambda: check_module("flask")),
        check("requests", lambda: check_module("requests")),
        check("python_dotenv", lambda: check_module("dotenv", "python-dotenv")),
        check("fcntl", lambda: "available"),
        check("filesystem_primitives", check_filesystem),
    ]
    report = {
        "tool": "GROK BOT SUPER AGENT Stage68C Termux preflight",
        "python": sys.version.split()[0],
        "android_detected": is_android,
        "passed": sum(item["ok"] for item in results),
        "total": len(results),
        "ok": all(item["ok"] for item in results),
        "checks": results,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
