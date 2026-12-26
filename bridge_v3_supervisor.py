#!/usr/bin/env python3
"""Foreground-owned supervisor for the Bridge V3 monitor.

Launch this script as a Termux-managed background task (RUN_COMMAND with
EXTRA_BACKGROUND=true), not as a detached Unix daemon. The supervisor remains
the foreground task owner and keeps the monitor as its direct child.
"""
from __future__ import annotations

import base64
import contextlib
import fcntl
import math
import os
import signal
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CANDIDATE = ROOT / "bridge_agent_v3_candidate.py"
LOCK = ROOT / ".bridge-v3-supervisor.lock"
STOP_REQUEST = ROOT / ".bridge-v3-supervisor.stop"
STOP_LOCK = ROOT / ".bridge-v3-supervisor-stop.lock"
LOG = ROOT / "bridge_v3.log"
HEALTH = ROOT / "bridge_v3_health.json"
POLL_SECONDS = 2
HEARTBEAT_STALE_SECONDS = 120
STARTUP_GRACE_SECONDS = 180
MAX_RESTARTS = 3
STOP_GRACE_SECONDS = 10

# Non-secret runtime settings forwarded from the managed launcher shell to the
# Termux RUN_COMMAND app-shell task. The app-shell environment is built by the
# Termux app, so exported shell variables such as the D-Bus session address do
# not propagate to the supervisor unless the launcher passes them explicitly.
RUNTIME_ENV_KEYS = (
    "BRIDGE_WORKSPACE_ROOT", "GH_CONFIG_DIR", "XDG_CONFIG_HOME",
    "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "GNOME_KEYRING_CONTROL",
    "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE", "LANG", "TMPDIR",
)

_STOP = threading.Event()


def runtime_environment_arguments(source=None):
    """Encode allowlisted non-secret runtime settings as argv tokens."""
    source = os.environ if source is None else source
    arguments = []
    for key in RUNTIME_ENV_KEYS:
        value = source.get(key)
        if not value:
            continue
        if (
            not isinstance(value, str)
            or len(value) > 2048
            or any(character in value for character in "\x00\r\n")
        ):
            raise ValueError("V3_RUNTIME_ENV_VALUE_INVALID")
        encoded = base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii")
        arguments.extend(["--runtime-env", key + "=" + encoded])
    return arguments


def _apply_runtime_arguments(argv=None):
    """Apply launcher-supplied runtime settings without accepting token keys."""
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) % 2:
        raise RuntimeError("V3_RUNTIME_ENV_ARGUMENT_INVALID")
    for index in range(0, len(argv), 2):
        if argv[index] != "--runtime-env":
            raise RuntimeError("V3_RUNTIME_ENV_ARGUMENT_INVALID")
        item = argv[index + 1]
        if "=" not in item:
            raise RuntimeError("V3_RUNTIME_ENV_ARGUMENT_INVALID")
        key, encoded = item.split("=", 1)
        if key not in RUNTIME_ENV_KEYS:
            raise RuntimeError("V3_RUNTIME_ENV_KEY_NOT_ALLOWED")
        try:
            value = base64.b64decode(
                encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
            ).decode("utf-8")
        except Exception:
            raise RuntimeError("V3_RUNTIME_ENV_VALUE_INVALID") from None
        if len(value) > 2048 or any(character in value for character in "\x00\r\n"):
            raise RuntimeError("V3_RUNTIME_ENV_VALUE_INVALID")
        os.environ[key] = value


def monitor_environment(source=None):
    """Build a minimal child environment without bearer-token overrides."""
    source = os.environ if source is None else source
    allowed = (
        "PATH", "HOME", "PREFIX", "ANDROID_ROOT", "ANDROID_DATA",
        "LANG", "TMPDIR", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
        "BRIDGE_WORKSPACE_ROOT", "GH_CONFIG_DIR", "XDG_CONFIG_HOME",
        "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS", "GNOME_KEYRING_CONTROL",
    )
    env = {key: source[key] for key in allowed if key in source}
    env["BRIDGE_GITHUB_AUTH_MODE"] = "gh_cli_refresh"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _acquire_lock():
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(LOCK, flags, 0o600)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise RuntimeError("V3_SUPERVISOR_LOCK_UNSAFE")
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise RuntimeError("V3_SUPERVISOR_ALREADY_RUNNING") from None
    os.fchmod(fd, 0o600)
    return fd


def _heartbeat_epoch():
    """Read only the timestamp from a bounded regular health snapshot."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(HEALTH, flags)
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
            raise RuntimeError("V3_HEALTH_FILE_UNSAFE")
        import json
        data = json.loads(os.read(fd, 4097).decode("utf-8"))
    finally:
        os.close(fd)
    value = data.get("updated_epoch") if isinstance(data, dict) else None
    if (
        type(value) not in (int, float)
        or not math.isfinite(float(value))
        or value < 0
        or float(value) > time.time() + 30
    ):
        # NaN/Infinity and implausibly future-dated heartbeats must never keep
        # an unresponsive child alive indefinitely (e.g. after clock rollback).
        return None
    return float(value)


def _stop_child(child):
    if child.poll() is not None:
        return
    try:
        child.terminate()
    except ProcessLookupError:
        pass
    try:
        child.wait(timeout=STOP_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        try:
            child.kill()
        except ProcessLookupError:
            pass
        child.wait()



@contextlib.contextmanager
def _stop_request_guard():
    """Serialize stop-marker creation, consumption, and stale cleanup."""
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(STOP_LOCK, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError("V3_STOP_LOCK_UNSAFE")
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _consume_stop_request():
    """Consume a bounded, regular V3-only stop marker without following symlinks."""
    with _stop_request_guard():
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(STOP_REQUEST, flags)
        except FileNotFoundError:
            return False
        except OSError:
            raise RuntimeError("V3_STOP_REQUEST_UNSAFE") from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 16:
                raise RuntimeError("V3_STOP_REQUEST_UNSAFE")
            value = os.read(fd, 17)
        finally:
            os.close(fd)
        if value != b"STOP\n":
            raise RuntimeError("V3_STOP_REQUEST_INVALID")
        STOP_REQUEST.unlink()
        return True


def _clear_stale_stop_request(started_ns=None):
    """Remove only a valid stop marker predating supervisor startup."""
    with _stop_request_guard():
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(STOP_REQUEST, flags)
        except FileNotFoundError:
            return False
        except OSError:
            raise RuntimeError("V3_STOP_REQUEST_UNSAFE") from None
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > 16:
                raise RuntimeError("V3_STOP_REQUEST_UNSAFE")
            value = os.read(fd, 17)
        finally:
            os.close(fd)
        if value != b"STOP\n":
            raise RuntimeError("V3_STOP_REQUEST_INVALID")
        if started_ns is not None and max(info.st_mtime_ns, info.st_ctime_ns) > started_ns:
            return False
        STOP_REQUEST.unlink()
        return True


def _run_once(popen_factory=subprocess.Popen, clock=time.monotonic, sleep=time.sleep):
    if _consume_stop_request():
        _STOP.set()
        return None, "STOP_REQUESTED"
    if not CANDIDATE.is_file() or CANDIDATE.is_symlink():
        raise RuntimeError("V3_CANDIDATE_MISSING_OR_UNSAFE")
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    log_fd = os.open(LOG, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(log_fd).st_mode):
            raise RuntimeError("V3_LOG_PATH_UNSAFE")
        os.fchmod(log_fd, 0o600)
        child = popen_factory(
            [sys.executable, "-B", str(CANDIDATE)],
            cwd=ROOT,
            env=monitor_environment(),
            stdin=subprocess.DEVNULL,
            stdout=log_fd,
            stderr=subprocess.STDOUT,
            close_fds=True,
            # Intentionally no start_new_session / daemonization:
            # the monitor remains a direct child of this managed task.
        )
    finally:
        os.close(log_fd)

    started = clock()
    started_epoch = time.time()
    heartbeat_seen = False
    try:
        while not _STOP.is_set():
            if _consume_stop_request():
                _STOP.set()
                break
            code = child.poll()
            if code is not None:
                return code, "CHILD_EXITED"
            heartbeat = _heartbeat_epoch()
            elapsed = clock() - started
            if heartbeat is not None and heartbeat >= started_epoch:
                heartbeat_seen = True
                if time.time() - heartbeat > HEARTBEAT_STALE_SECONDS:
                    _stop_child(child)
                    return child.returncode, "HEARTBEAT_STALE"
            elif heartbeat_seen:
                # A previously valid heartbeat disappearing or becoming
                # invalid (including a wall-clock rollback) is not healthy.
                _stop_child(child)
                return child.returncode, "HEARTBEAT_INVALID"
            elif elapsed > STARTUP_GRACE_SECONDS:
                _stop_child(child)
                return child.returncode, "HEARTBEAT_START_TIMEOUT"
            sleep(POLL_SECONDS)
    finally:
        # Never leave a monitor orphaned if heartbeat validation or stop-marker
        # handling raises unexpectedly.
        if child.poll() is None:
            _stop_child(child)
    return child.returncode, "STOP_REQUESTED"


def supervise(popen_factory=subprocess.Popen, clock=time.monotonic, sleep=time.sleep):
    """Keep the candidate supervised; bound crash restarts and fail closed."""
    lock_fd = _acquire_lock()
    startup_ns = time.time_ns()
    try:
        _clear_stale_stop_request(startup_ns)
        restarts = 0
        while not _STOP.is_set():
            code, reason = _run_once(popen_factory, clock, sleep)
            if _STOP.is_set():
                print("SUPERVISOR=STOPPED")
                return 0
            print(f"MONITOR_EXIT={code}", flush=True)
            print(f"MONITOR_EXIT_REASON={reason}", flush=True)
            if restarts >= MAX_RESTARTS:
                print("SUPERVISOR=FAILED_RESTART_LIMIT", flush=True)
                return 1
            restarts += 1
            delay = min(30, 2 ** restarts)
            print(f"MONITOR_RESTART={restarts}", flush=True)
            for _ in range(delay):
                if _STOP.is_set() or _consume_stop_request():
                    _STOP.set()
                    break
                sleep(1)
        print("SUPERVISOR=STOPPED")
        return 0
    finally:
        os.close(lock_fd)


def _request_stop(signum, frame):
    _STOP.set()


def _wake_lock_command(name):
    """Resolve Termux's supported wake-lock helper without installing packages."""
    command = shutil.which(name)
    if not command:
        raise RuntimeError("TERMUX_WAKE_LOCK_COMMAND_UNAVAILABLE")
    return command


def _run_wake_lock(name):
    command = _wake_lock_command(name)
    try:
        result = subprocess.run(
            [command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("TERMUX_WAKE_LOCK_COMMAND_FAILED") from None
    if result.returncode != 0:
        raise RuntimeError("TERMUX_WAKE_LOCK_COMMAND_FAILED")


def main():
    if not (os.environ.get("ANDROID_ROOT") or os.environ.get("ANDROID_DATA")):
        print("SUPERVISOR=BLOCKED", flush=True)
        print("REASON=ANDROID_ENVIRONMENT_NOT_DETECTED", flush=True)
        return 2
    if not str(os.environ.get("PREFIX", "")).startswith("/data/data/com.termux"):
        print("SUPERVISOR=BLOCKED", flush=True)
        print("REASON=TERMUX_PREFIX_NOT_DETECTED", flush=True)
        return 2
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, _request_stop)
    wake_lock_acquired = False
    try:
        _run_wake_lock("termux-wake-lock")
        wake_lock_acquired = True
        print("DEVICE_WAKE_LOCK=ACQUIRED", flush=True)
        return supervise()
    except Exception as exc:
        print("SUPERVISOR=BLOCKED", flush=True)
        print("REASON=" + type(exc).__name__ + ":" + str(exc)[:160], flush=True)
        return 1
    finally:
        if wake_lock_acquired:
            try:
                _run_wake_lock("termux-wake-unlock")
                print("DEVICE_WAKE_LOCK=RELEASED", flush=True)
            except Exception:
                print("DEVICE_WAKE_LOCK=RELEASE_FAILED", flush=True)


if __name__ == "__main__":
    try:
        _apply_runtime_arguments()
    except RuntimeError as exc:
        print("SUPERVISOR=BLOCKED", flush=True)
        print("REASON=" + str(exc), flush=True)
        raise SystemExit(2)
    raise SystemExit(main())
