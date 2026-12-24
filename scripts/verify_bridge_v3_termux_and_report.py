#!/usr/bin/env python3
"""Run isolated Bridge V3 hardening tests and report KEY=VALUE results to Issue #112."""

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
ISSUE_NUMBER = 112
TASK = "bridge-v3-postfix-fresh-checkout-20261223"
TEST_PATTERN = "test_bridge_v3_hardening.py"
TEST_TIMEOUT_SECONDS = 180
TOKEN_RE = re.compile(r"(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})")
TOKEN_FULL_RE = re.compile(r"^(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})$")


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


def validate_token(value):
    value = str(value).strip()
    if not TOKEN_FULL_RE.fullmatch(value):
        return ""
    return value


def token_from_cli_output(output):
    # gh may print an authentication-expiry warning as well as the token.
    # Extract only a GitHub token; never pass warning text to HTTP.
    candidates = TOKEN_RE.findall(output or "")
    unique = set(candidates)
    if len(unique) != 1:
        return ""
    return validate_token(next(iter(unique)))


def get_token(root):
    token = validate_token(os.environ.get("GITHUB_TOKEN", ""))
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
                token = validate_token(value.strip().strip("\"'"))
                if token:
                    return token

    # Reuse existing GitHub CLI auth, ignoring non-token warning lines.
    try:
        result = run(
            ["gh", "auth", "token", "--hostname", "github.com"],
            cwd=root, timeout=10,
        )
        if result.returncode == 0:
            token = token_from_cli_output(result.stdout)
            if token:
                return token
    except Exception:
        pass

    raise RuntimeError("GITHUB_TOKEN_NOT_FOUND_OR_INVALID")


def redact(value):
    value = str(value)
    value = TOKEN_RE.sub("[REDACTED]", value)
    value = re.sub(r"(?i)Bearer\s+\S+", "[REDACTED]", value)
    return value.replace("\r", " ").replace("\n", " ")[:240]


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
    token = validate_token(token)
    if not token:
        raise RuntimeError("GITHUB_TOKEN_INVALID")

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
            if (
                not isinstance(data, dict)
                or type(data.get("id")) is not int
                or data["id"] <= 0
                or data.get("body") != body
                or not isinstance(data.get("user"), dict)
                or data["user"].get("login") != "hambasahayasejagat-netizen"
            ):
                raise RuntimeError("GITHUB_COMMENT_RESPONSE_NOT_VERIFIED")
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
    match = re.search(r"Ran (\d+) tests? in ", output)
    total = match.group(1) if match else "UNKNOWN"

    failed_match = re.search(r"FAILED \((.*?)\)", output)
    if failed_match:
        counts = [
            int(n) for n in re.findall(
                r"(?:failures|errors)=(\d+)", failed_match.group(1)
            )
        ]
        failed = str(sum(counts)) if counts else "UNKNOWN"
    else:
        failed = "0" if code == 0 else "UNKNOWN"

    test_result = "PASS" if code == 0 else (
        "TIMEOUT" if code == 124 else "TEST_FAILED"
    )
    fields = [
        "TASK=" + TASK,
        "DEVICE=" + device,
        "ANDROID=" + android,
        "TARGET=" + target,
        "COMMIT=" + commit,
        "TESTS_TOTAL=" + total,
        "TESTS_PASSED=" + (total if code == 0 and total != "UNKNOWN" else "UNKNOWN"),
        "TESTS_FAILED=" + failed,
        "EXIT_CODE=" + str(code),
        "DURATION_SECONDS=" + format(duration, ".3f"),
        "RESULT=" + test_result,
    ]

    try:
        token = get_token(root)
        try:
            comment_id = send_comment(
                token,
                "\n".join(fields + ["REPORT_DELIVERY=POSTED_TO_ISSUE_112"]),
            )
        finally:
            token = None
        print("\n".join(fields + [
            "REPORT_DELIVERY=POSTED_TO_ISSUE_112",
            "GITHUB_COMMENT_ID=" + str(comment_id),
        ]))
        return code
    except Exception as exc:
        print("\n".join(fields + [
            "REPORT_DELIVERY=FAILED",
            "REPORT_ERROR=" + redact(type(exc).__name__ + ":" + str(exc)),
        ]))
        return 3


if __name__ == "__main__":
    sys.exit(main())
