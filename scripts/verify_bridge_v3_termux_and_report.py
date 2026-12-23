#!/usr/bin/env python3
"""Run isolated Bridge V3 hardening tests and report KEY=VALUE results to Issue #1."""

import json
import os
import platform
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPOSITORY = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ISSUE_NUMBER = 1
TASK = "bridge-v3-postfix-fresh-checkout-20261223"
TEST_PATTERN = "test_bridge_v3_hardening.py"
TEST_TIMEOUT_SECONDS = 180


def run(args, *, cwd=None, env=None, timeout=10):
    return subprocess.run(
        args, cwd=cwd, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=timeout, check=False,
    )


def getprop(name, fallback):
    try:
        value = run(["getprop", name], timeout=3).stdout.strip()
        return value or fallback
    except Exception:
        return fallback


def git_value(root, *args):
    try:
        result = run(["git", *args], cwd=root, timeout=5)
        return result.stdout.strip() if result.returncode == 0 else "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def get_token(root):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        return token

    env_file = root / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "GITHUB_TOKEN":
                token = value.strip().strip("\"'")
                if token:
                    return token

    # Reuse the user's existing GitHub CLI authentication without printing it.
    try:
        result = run(["gh", "auth", "token"], cwd=root, timeout=10)
        token = result.stdout.strip() if result.returncode == 0 else ""
        if token:
            return token
    except Exception:
        pass

    raise RuntimeError("GITHUB_TOKEN_NOT_FOUND")


def redact(value):
    value = str(value)
    value = re.sub(r"gh[pousr]_[A-Za-z0-9_]{20,}", "[REDACTED]", value)
    value = re.sub(r"github_pat_[A-Za-z0-9_]{20,}", "[REDACTED]", value)
    value = re.sub(r"(?i)Bearer\s+\S+", "[REDACTED]", value)
    return value


def run_tests(root):
    test_file = root / "tests" / TEST_PATTERN
    if not test_file.is_file():
        return 127, 0.0, "TEST_FILE_NOT_FOUND"

    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    args = [
        sys.executable, "-B", "-m", "unittest",
        "discover", "-s", "tests", "-p", TEST_PATTERN, "-v",
    ]

    started = time.monotonic()
    try:
        result = run(args, cwd=root, env=env, timeout=TEST_TIMEOUT_SECONDS)
        return result.returncode, time.monotonic() - started, result.stdout
    except subprocess.TimeoutExpired:
        return 124, time.monotonic() - started, "TEST_TIMEOUT"
    except Exception as exc:
        return 127, time.monotonic() - started, "TEST_ERROR_" + type(exc).__name__


def send_comment(token, body):
    url = (
        f"https://api.github.com/repos/{REPOSITORY}"
        f"/issues/{ISSUE_NUMBER}/comments"
    )
    payload = json.dumps({"body": body}).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + token,
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "Bridge-V3-Termux-Test-Reporter",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            data = json.loads(response.read(65536).decode("utf-8"))
            if response.status not in (200, 201):
                raise RuntimeError("GITHUB_RESPONSE_INVALID")
            if not isinstance(data.get("id"), int):
                raise RuntimeError("GITHUB_COMMENT_ID_MISSING")
            return data["id"]
    except urllib.error.HTTPError as exc:
        raise RuntimeError("GITHUB_HTTP_" + str(exc.code)) from None
    except urllib.error.URLError:
        raise RuntimeError("GITHUB_CONNECTION_FAILED") from None


def main():
    root = Path(__file__).resolve().parent.parent
    device = getprop("ro.product.model", platform.machine())
    android = getprop("ro.build.version.release", "UNKNOWN")
    target = str(root)
    commit = git_value(root, "rev-parse", "HEAD")

    code, duration, output = run_tests(root)
    status = "PASS" if code == 0 else (
        "TIMEOUT" if code == 124 else "TEST_FAILED"
    )

    match = re.search(r"Ran (\d+) tests? in ", output)
    total = match.group(1) if match else "UNKNOWN"
    passed = total if code == 0 and total != "UNKNOWN" else "UNKNOWN"

    failed_match = re.search(
        r"FAILED \(failures=(\d+), errors=(\d+)\)", output
    )
    failed = (
        str(int(failed_match.group(1)) + int(failed_match.group(2)))
        if failed_match else ("0" if code == 0 else "UNKNOWN")
    )

    fields = [
        "TASK=" + TASK,
        "DEVICE=" + device,
        "ANDROID=" + android,
        "TARGET=" + target,
        "COMMIT=" + commit,
        "TESTS_TOTAL=" + total,
        "TESTS_PASSED=" + passed,
        "TESTS_FAILED=" + failed,
        "EXIT_CODE=" + str(code),
        "DURATION_SECONDS=" + format(duration, ".3f"),
        "RESULT=" + status,
        "REPORT_DELIVERY=POSTED_TO_ISSUE_1",
    ]
    body = "\n".join(fields)

    token = get_token(root)
    try:
        comment_id = send_comment(token, body)
    finally:
        token = None

    print(body)
    print("GITHUB_COMMENT_ID=" + str(comment_id))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("RESULT=REPORT_FAILED")
        print("REPORT_DELIVERY=FAILED")
        print("ERROR=" + redact(type(exc).__name__ + ":" + str(exc)))
        sys.exit(3)
