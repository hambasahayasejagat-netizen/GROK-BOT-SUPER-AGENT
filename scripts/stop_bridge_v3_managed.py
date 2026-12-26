#!/usr/bin/env python3
"""Request graceful shutdown of only the Bridge V3 supervisor.

Never stops TermuxService globally: doing so could also terminate Bridge V2.
"""
import fcntl
import json
import os
import stat
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = bridge_v3_supervisor.LOCK
STOP_REQUEST = bridge_v3_supervisor.STOP_REQUEST
REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ISSUE = 112
API = "https://api.github.com"
sys.path.insert(0, str(ROOT))
import bridge_v3_github_auth
import bridge_v3_supervisor


def _supervisor_is_running():
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(LOCK, flags)
    except FileNotFoundError:
        return False
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError("V3_SUPERVISOR_LOCK_UNSAFE")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _request_stop():
    with bridge_v3_supervisor._stop_request_guard():
        # Recheck under the same mutex used by startup cleanup. This prevents
        # stale-stop cleanup from deleting a newly issued request.
        if not _supervisor_is_running():
            return "NOT_RUNNING"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(STOP_REQUEST, flags, 0o600)
        except FileExistsError:
            read_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            fd = os.open(STOP_REQUEST, read_flags)
            try:
                info = os.fstat(fd)
                value = os.read(fd, 17)
                if not stat.S_ISREG(info.st_mode) or info.st_size > 16 or value != b"STOP\\n":
                    raise RuntimeError("V3_STOP_REQUEST_UNSAFE")
            finally:
                os.close(fd)
            return "ALREADY_REQUESTED"
        try:
            os.fchmod(fd, 0o600)
            written = os.write(fd, b"STOP\\n")
            if written != 5:
                raise RuntimeError("V3_STOP_REQUEST_WRITE_FAILED")
            os.fsync(fd)
        finally:
            os.close(fd)
        return "REQUESTED"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def _open(request, timeout):
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(request, timeout=timeout)


def _report(result):
    body = "\n".join([
        "BRIDGE_V3_MANAGED_TASK_STOP",
        "RESULT=" + result,
        "TARGET=BRIDGE_V3_SUPERVISOR_ONLY",
        "V2_LAUNCHER=UNTOUCHED",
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
            "User-Agent": "Bridge-V3-Termux-Managed-Task-Stop",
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


def main():
    try:
        if not _supervisor_is_running():
            result = "NOT_RUNNING"
        else:
            result = _request_stop()
    except Exception as exc:
        result = "BLOCKED"
        print("REASON=" + type(exc).__name__ + ":" + str(exc)[:120])
    try:
        report_id = _report(result)
        print("ISSUE_112_REPORT=PASS")
        print("ISSUE_112_REPORT_ID=" + str(report_id))
    except Exception:
        print("ISSUE_112_REPORT=FAILED")
        report_failed = True
    else:
        report_failed = False
    print("TASK=bridge_v3_managed_stop")
    print("RESULT=" + result)
    print("TARGET=BRIDGE_V3_SUPERVISOR_ONLY")
    print("V2_LAUNCHER=UNTOUCHED")
    if report_failed:
        print("REASON=ISSUE_112_REPORT_FAILED")
        return 1
    return 0 if result in {"REQUESTED", "ALREADY_REQUESTED", "NOT_RUNNING"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
