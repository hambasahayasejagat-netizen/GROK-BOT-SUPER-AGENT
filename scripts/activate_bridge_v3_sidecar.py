#!/usr/bin/env python3
"""Safely start Bridge V3 beside V2 and verify one isolated CI smoke task.

Run from the clean, current main checkout on Termux:
    python scripts/activate_bridge_v3_sidecar.py

This never edits/stops V2 or its launcher and never runs repository tests locally.
"""
import fcntl
import hashlib
import json
import os
import platform
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ISSUE = 112
EXPECTED_INTEGRATION = "8d0e057555d6c46ad5e6f6add0669190de5b86e0"
API = "https://api.github.com"
TOKEN_RE = re.compile(r"^(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})$")
ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = ROOT / "bridge_agent_v3_candidate.py"
LOCK = ROOT / ".bridge-v3-monitor.lock"
HEALTH = ROOT / "bridge_v3_health.json"
STATE = ROOT / "bridge_v3_last_comment.txt"
LEDGER = ROOT / "bridge_v3_task_ledger.json"
SPOOL = ROOT / "bridge_v3_quarantine_spool.json"
LOG = ROOT / "bridge_v3.log"
LAUNCHER = Path.home() / ".termux" / "boot" / "start-grok-bridge"
USER_AGENT = "Bridge-V3-Termux-Sidecar-Activator"


def git(*args):
    result = subprocess.run(
        ["git", *args], cwd=ROOT, text=True, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, timeout=15, check=False,
    )
    if result.returncode:
        raise RuntimeError("GIT_" + str(result.returncode))
    return result.stdout.strip()


def token_from_output(value):
    matches = set(re.findall(
        r"(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})",
        value or "",
    ))
    return next(iter(matches)) if len(matches) == 1 else ""


def load_token():
    value = os.environ.get("GITHUB_TOKEN", "").strip()
    if not TOKEN_RE.fullmatch(value):
        value = ""
    if not value:
        try:
            from dotenv import dotenv_values
            value = str(dotenv_values(ROOT / ".env").get("GITHUB_TOKEN") or "").strip()
        except Exception:
            value = ""
    if not TOKEN_RE.fullmatch(value):
        value = ""
    if not value and shutil.which("gh"):
        result = subprocess.run(
            ["gh", "auth", "token", "--hostname", "github.com"],
            cwd=ROOT, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=10, check=False,
        )
        if result.returncode == 0:
            value = token_from_output(result.stdout)
    if not TOKEN_RE.fullmatch(value):
        raise RuntimeError("GITHUB_TOKEN_NOT_FOUND_OR_INVALID")
    return value


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def api(token, method, path, body=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        API + path, data=data, method=method,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        opener = urllib.request.build_opener(_NoRedirect)
        with opener.open(request, timeout=20) as response:
            raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise RuntimeError("GITHUB_RESPONSE_TOO_LARGE")
            if not raw:
                return response.status, {}
            return response.status, json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError("GITHUB_HTTP_" + str(exc.code)) from None
    except urllib.error.URLError:
        raise RuntimeError("GITHUB_CONNECTION_FAILED") from None


def post_verified(token, body):
    status, result = api(token, "POST", f"/repos/{REPO}/issues/{ISSUE}/comments", {"body": body})
    if (
        status != 201 or not isinstance(result, dict)
        or type(result.get("id")) is not int or result["id"] <= 0
        or result.get("body") != body
        or not isinstance(result.get("user"), dict)
        or result["user"].get("login") != "hambasahayasejagat-netizen"
    ):
        raise RuntimeError("GITHUB_COMMENT_NOT_VERIFIED")
    return result["id"]


def launcher_hash():
    if LAUNCHER.is_symlink():
        raise RuntimeError("V2_LAUNCHER_PATH_NOT_REGULAR")
    if not LAUNCHER.exists():
        return "ABSENT"
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(LAUNCHER, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 65536:
            raise RuntimeError("V2_LAUNCHER_PATH_NOT_REGULAR")
        content = os.read(fd, 65537)
        if len(content) > 65536:
            raise RuntimeError("V2_LAUNCHER_TOO_LARGE")
        return hashlib.sha256(content).hexdigest()
    finally:
        os.close(fd)


def check_environment(token):
    if not (os.environ.get("ANDROID_ROOT") or os.environ.get("ANDROID_DATA")):
        raise RuntimeError("ANDROID_ENVIRONMENT_NOT_DETECTED")
    if not str(os.environ.get("PREFIX", "")).startswith("/data/data/com.termux"):
        raise RuntimeError("TERMUX_PREFIX_NOT_DETECTED")
    if git("remote", "get-url", "origin").find(REPO) < 0:
        raise RuntimeError("WRONG_GIT_REMOTE")
    if git("branch", "--show-current") != "main":
        raise RuntimeError("LOCAL_BRANCH_NOT_MAIN")
    if git("status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("TRACKED_WORKTREE_NOT_CLEAN")
    local_sha = git("rev-parse", "HEAD")
    status, ref = api(token, "GET", f"/repos/{REPO}/git/ref/heads/main")
    remote_sha = ref.get("object", {}).get("sha") if isinstance(ref, dict) else None
    if status != 200 or not isinstance(remote_sha, str) or local_sha != remote_sha:
        raise RuntimeError("LOCAL_MAIN_NOT_CURRENT")
    if git("merge-base", "--is-ancestor", EXPECTED_INTEGRATION, "HEAD") != "":
        raise RuntimeError("INTEGRATION_COMMIT_NOT_PRESENT")
    if not CANDIDATE.is_file() or CANDIDATE.is_symlink():
        raise RuntimeError("V3_CANDIDATE_MISSING_OR_UNSAFE")
    for module in ("requests", "dotenv"):
        __import__(module)
    status, issue = api(token, "GET", f"/repos/{REPO}/issues/{ISSUE}")
    if status != 200 or issue.get("state") != "open":
        raise RuntimeError("ISSUE_112_UNAVAILABLE")
    status, workflow = api(token, "GET", f"/repos/{REPO}/actions/workflows/bridge-v3-task-runner.yml")
    if status != 200 or workflow.get("state") != "active":
        raise RuntimeError("V3_RUNNER_WORKFLOW_NOT_ACTIVE")
    return local_sha


def monitor_lock_is_free():
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    fd = os.open(LOCK, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError("V3_LOCK_FILE_UNSAFE")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    finally:
        os.close(fd)


def ensure_no_stale_state():
    for path in (STATE, LEDGER, SPOOL):
        if path.exists() or path.is_symlink():
            raise RuntimeError("EXISTING_V3_STATE_REQUIRES_RECONCILIATION")


def monitor_environment(token):
    allowed = (
        "PATH", "HOME", "PREFIX", "ANDROID_ROOT", "ANDROID_DATA",
        "LANG", "TMPDIR", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
        "BRIDGE_WORKSPACE_ROOT",
    )
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env["GITHUB_TOKEN"] = token
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def fresh_healthy(started):
    try:
        if HEALTH.is_symlink() or not HEALTH.is_file() or HEALTH.stat().st_size > 4096:
            return False
        data = json.loads(HEALTH.read_text(encoding="utf-8"))
        return (
            data.get("state") == "HEALTHY"
            and data.get("poll_ok") is True
            and isinstance(data.get("updated_epoch"), (int, float))
            and data["updated_epoch"] >= started
            and time.time() - data["updated_epoch"] <= 120
        )
    except Exception:
        return False


def wait_for_report(token, task_id, timeout, expected_prefix):
    deadline = time.monotonic() + timeout
    query = urllib.parse.urlencode({"per_page": 100, "sort": "created", "direction": "desc"})
    allowed_authors = {"hambasahayasejagat-netizen"}
    if expected_prefix == "GROK-REPORT: BRIDGE-V3-ISOLATED-RUNNER":
        allowed_authors.add("github-actions[bot]")
    while time.monotonic() < deadline:
        _, comments = api(token, "GET", f"/repos/{REPO}/issues/{ISSUE}/comments?{query}")
        if not isinstance(comments, list):
            raise RuntimeError("GITHUB_COMMENTS_INVALID")
        for comment in comments:
            if not isinstance(comment, dict) or not isinstance(comment.get("body"), str):
                continue
            author = comment.get("user")
            body = comment["body"]
            if (
                isinstance(author, dict)
                and author.get("login") in allowed_authors
                and body.startswith(expected_prefix)
                and f"TASK_ID: {task_id}" in body.splitlines()
            ):
                return body
        time.sleep(10)
    raise RuntimeError("REPORT_TIMEOUT_" + task_id)


def main():
    started = time.time()
    token = None
    child = None
    initial_launcher_hash = None
    task_id = "v3_activation_syntax_" + str(int(started))
    try:
        initial_launcher_hash = launcher_hash()
        token = load_token()
        commit = check_environment(token)
        preflight_id = post_verified(token, "\n".join([
            "BRIDGE_V3_ACTIVATION_PREFLIGHT",
            "RESULT=PASS",
            "COMMIT=" + commit,
            "DEVICE=" + platform.machine(),
            "PYTHON=" + sys.version.split()[0],
            "V2_LAUNCHER_SHA256=" + initial_launcher_hash,
            "V2_LAUNCHER=UNCHANGED",
            "LOCAL_TASK_EXECUTION=DISABLED",
        ]))

        if monitor_lock_is_free():
            flags = (
                os.O_WRONLY | os.O_CREAT | os.O_APPEND
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
            )
            log_fd = os.open(LOG, flags, 0o600)
            try:
                if not stat.S_ISREG(os.fstat(log_fd).st_mode):
                    raise RuntimeError("V3_LOG_PATH_NOT_REGULAR")
                os.fchmod(log_fd, 0o600)
                env = monitor_environment(token)
                child = subprocess.Popen(
                    [sys.executable, "-B", str(CANDIDATE)],
                    cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
                    stdout=log_fd, stderr=subprocess.STDOUT,
                    close_fds=True, start_new_session=True,
                )
            finally:
                os.close(log_fd)
        else:
            child = None

        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and not fresh_healthy(started):
            if child is not None and child.poll() is not None:
                raise RuntimeError("V3_MONITOR_EXITED_" + str(child.returncode))
            time.sleep(1)
        if not fresh_healthy(started):
            raise RuntimeError("V3_HEALTHY_HEARTBEAT_NOT_VERIFIED")

        health_id = "v3_activation_health_" + str(int(time.time()))
        health_comment = post_verified(token, 'GROK-CMD: {"id":"' + health_id + '","action":"health_check"}')
        health_report = wait_for_report(token, health_id, 120, "GROK-DELIVERY-ID:")
        if (
            "HEALTH: HEALTHY" not in health_report.splitlines()
            or f"SOURCE_COMMENT_ID: {health_comment}" not in health_report.splitlines()
        ):
            raise RuntimeError("V3_HEALTH_COMMAND_NOT_HEALTHY")

        task_command = {
            "id": task_id,
            "action": "isolated_task",
            "task": "python_syntax",
            "ref": "main",
            "target_sha": commit,
        }
        task_comment = post_verified(token, "GROK-CMD: " + json.dumps(task_command, separators=(",", ":")))
        dispatch_report = wait_for_report(token, task_id, 120, "GROK-DELIVERY-ID:")
        if "RUNNER: DISPATCHED" not in dispatch_report.splitlines():
            raise RuntimeError("ISOLATED_RUNNER_DISPATCH_NOT_ACCEPTED")
        runner_report = wait_for_report(
            token, task_id, 1800, "GROK-REPORT: BRIDGE-V3-ISOLATED-RUNNER"
        )
        status_line = next((line for line in runner_report.splitlines() if line.startswith("STATUS: ")), "")
        if (
            status_line != "STATUS: PASS"
            or f"SOURCE_COMMENT_ID: {task_comment}" not in runner_report.splitlines()
            or f"TARGET_SHA: {commit}" not in runner_report.splitlines()
            or "TASK: python_syntax" not in runner_report.splitlines()
        ):
            raise RuntimeError("ISOLATED_RUNNER_" + (status_line or "IDENTITY_MISMATCH"))

        final_body = "\n".join([
            "BRIDGE_V3_ACTIVATION_RESULT",
            "RESULT=PASS",
            "COMMIT=" + commit,
            "PREFLIGHT_COMMENT_ID=" + str(preflight_id),
            "HEALTH_COMMAND_COMMENT_ID=" + str(health_comment),
            "HEALTH_REPORT=PASS",
            "TASK_COMMAND_COMMENT_ID=" + str(task_comment),
            "ISOLATED_TASK=" + task_id,
            "ISOLATED_TASK_RESULT=PASS",
            "V3_MONITOR=HEALTHY",
            "V2_LAUNCHER=UNCHANGED",
            "LOCAL_TASK_EXECUTION=DISABLED",
        ])
        final_id = post_verified(token, final_body)
        if launcher_hash() != initial_launcher_hash:
            raise RuntimeError("V2_LAUNCHER_HASH_CHANGED")
        print("BRIDGE_V3_ACTIVATION=PASS")
        print("V3_MONITOR=HEALTHY")
        print("ISOLATED_RUNNER=PASS")
        print("V2_LAUNCHER=UNCHANGED")
        print("ISSUE_112_FINAL_REPORT_ID=" + str(final_id))
        return 0
    except Exception as exc:
        error = type(exc).__name__ + ":" + str(exc)
        try:
            if token:
                report_id = post_verified(token, "\n".join([
                    "BRIDGE_V3_ACTIVATION_RESULT",
                    "RESULT=BLOCKED_OR_FAILED",
                    "ERROR=" + error[:200],
                    "V2_LAUNCHER=UNCHANGED" if (
                        initial_launcher_hash is not None
                        and launcher_hash() == initial_launcher_hash
                    ) else "V2_LAUNCHER=CHECK_REQUIRED",
                    "LOCAL_TASK_EXECUTION=DISABLED",
                ]))
                print("ISSUE_112_FAILURE_REPORT_ID=" + str(report_id))
        except Exception:
            print("ISSUE_112_REPORT=FAILED")
        print("BRIDGE_V3_ACTIVATION=BLOCKED_OR_FAILED")
        print("REASON=" + error[:240])
        return 1
    finally:
        token = None


if __name__ == "__main__":
    raise SystemExit(main())
