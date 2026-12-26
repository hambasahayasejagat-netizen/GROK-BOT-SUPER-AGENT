#!/usr/bin/env python3
"""Request a V3-only TermuxService task and report the request to Issue #112.

This submits a task request only. It does not claim that Termux started the
task or that Bridge V3 passed runtime health checks.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ISSUE = 112
API = "https://api.github.com"
sys.path.insert(0, str(ROOT))
import bridge_v3_github_auth
import bridge_v3_supervisor


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def _open(request, timeout):
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(request, timeout=timeout)


def _post_report(result, detail):
    body = "\n".join([
        "BRIDGE_V3_MANAGED_TASK_REQUEST",
        "RESULT=" + result,
        "DETAIL=" + detail[:160],
        "TASK_OWNERSHIP=TERMUX_SERVICE_REQUESTED",
        "V2_LAUNCHER=UNTOUCHED",
        "RUNTIME_VERIFICATION=NOT_PERFORMED",
    ])
    request = urllib.request.Request(
        API + f"/repos/{REPO}/issues/{ISSUE}/comments",
        data=json.dumps({"body": body}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": "Bearer " + bridge_v3_github_auth.fresh_github_token(),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "Bridge-V3-Termux-Managed-Task-Launcher",
        },
    )
    try:
        with _open(request, 20) as response:
            status = response.status
            payload = json.loads(response.read(65537).decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, ValueError):
        raise RuntimeError("ISSUE_112_REPORT_FAILED") from None
    if (
        status != 201
        or not isinstance(payload, dict)
        or type(payload.get("id")) is not int
        or payload["id"] <= 0
        or payload.get("body") != body
        or not isinstance(payload.get("user"), dict)
        or payload["user"].get("login") != "hambasahayasejagat-netizen"
    ):
        raise RuntimeError("ISSUE_112_REPORT_NOT_VERIFIED")
    return payload["id"]



def android_command_environment():
    """Pass only non-secret runtime settings to the Android `am` helper."""
    allowed = (
        "PATH", "HOME", "PREFIX", "ANDROID_ROOT", "ANDROID_DATA", "TMPDIR",
    )
    return {key: os.environ[key] for key in allowed if key in os.environ}


def _run_command_enabled():
    """Fail closed unless Termux explicitly enables its RUN_COMMAND service."""
    home = Path.home()
    properties = home / ".termux" / "termux.properties"
    if not properties.exists():
        properties = home / ".config" / "termux" / "termux.properties"
    if properties.is_symlink() or not properties.is_file():
        return False
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(properties, flags)
    except OSError:
        return False
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            return False
        raw = os.read(fd, 65537)
    finally:
        os.close(fd)
    if len(raw) > 65536:
        return False
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return False
    values = []
    for line in lines:
        candidate = line.split("#", 1)[0].strip()
        if "=" not in candidate:
            continue
        key, value = candidate.split("=", 1)
        if key.strip() == "allow-external-apps":
            values.append(value.strip().lower())
    return values == ["true"]



def _blocked(reason):
    try:
        report_id = _post_report("REQUEST_BLOCKED", reason)
        print("ISSUE_112_REPORT=PASS")
        print("ISSUE_112_REPORT_ID=" + str(report_id))
    except Exception:
        print("ISSUE_112_REPORT=FAILED")
        report_failed = True
    else:
        report_failed = False
    print("TASK=bridge_v3_managed_start")
    print("RESULT=BLOCKED")
    print("REASON=" + reason)
    print("V2_LAUNCHER=UNTOUCHED")
    if report_failed:
        print("REPORT_REASON=ISSUE_112_REPORT_FAILED")
        return 1
    return 2

def main():
    if not (os.environ.get("ANDROID_ROOT") or os.environ.get("ANDROID_DATA")):
        return _blocked("ANDROID_ENVIRONMENT_NOT_DETECTED")
    prefix = os.environ.get("PREFIX", "")
    if not prefix.startswith("/data/data/com.termux"):
        return _blocked("TERMUX_PREFIX_NOT_DETECTED")

    supervisor = ROOT / "bridge_v3_supervisor.py"
    python = Path(sys.executable)
    am = shutil.which("am")
    wake_lock = shutil.which("termux-wake-lock")
    wake_unlock = shutil.which("termux-wake-unlock")
    if not _run_command_enabled():
        return _blocked("TERMUX_RUN_COMMAND_NOT_ENABLED")
    if not wake_lock or not wake_unlock:
        return _blocked("TERMUX_WAKE_LOCK_HELPER_UNAVAILABLE")
    if (
        not supervisor.is_file() or supervisor.is_symlink()
        or not python.is_file() or not am
    ):
        return _blocked("V3_RUNTIME_FILES_UNAVAILABLE")
    try:
        bridge_v3_github_auth.fresh_github_token()
    except Exception:
        return _blocked("GITHUB_CLI_KEYRING_UNAVAILABLE")
    try:
        runtime_arguments = bridge_v3_supervisor.runtime_environment_arguments(os.environ)
    except ValueError:
        return _blocked("RUNTIME_ENVIRONMENT_INVALID")

    command = [
        am, "startservice",
        "-n", "com.termux/com.termux.app.RunCommandService",
        "-a", "com.termux.RUN_COMMAND",
        "--es", "com.termux.RUN_COMMAND_PATH", str(python),
        "--esa", "com.termux.RUN_COMMAND_ARGUMENTS",
        ",".join(["-B", str(supervisor), *runtime_arguments]),
        "--es", "com.termux.RUN_COMMAND_WORKDIR", str(ROOT),
        "--es", "com.termux.RUN_COMMAND_RUNNER", "app-shell",
        "--ez", "com.termux.RUN_COMMAND_BACKGROUND", "true",
    ]
    try:
        result = subprocess.run(
            command, cwd=ROOT, env=android_command_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=20, check=False,
        )
    except subprocess.TimeoutExpired:
        result = None
        detail = "TERMUX_RUN_COMMAND_TIMEOUT"
    else:
        detail = (
            "TERMUX_RUN_COMMAND_ACCEPTED"
            if result.returncode == 0
            else "TERMUX_RUN_COMMAND_EXIT_" + str(result.returncode)
        )

    submitted = result is not None and result.returncode == 0
    try:
        report_id = _post_report(
            "REQUEST_SUBMITTED" if submitted else "REQUEST_FAILED",
            detail,
        )
        print("ISSUE_112_REPORT=PASS")
        print("ISSUE_112_REPORT_ID=" + str(report_id))
    except Exception:
        print("ISSUE_112_REPORT=FAILED")
        report_failed = True
    else:
        report_failed = False

    print("TASK=bridge_v3_managed_start")
    print("RESULT=" + ("REQUEST_SUBMITTED" if submitted else "REQUEST_FAILED"))
    print("TASK_OWNERSHIP=TERMUX_SERVICE_REQUESTED")
    print("V2_LAUNCHER=UNTOUCHED")
    print("RUNTIME_VERIFICATION=NOT_PERFORMED")
    if not submitted:
        print("REASON=" + detail)
        return 1
    if report_failed:
        print("REASON=ISSUE_112_REPORT_FAILED")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
