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
TOKEN_FULL_RE = re.compile(r"^(?:gh[po]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})$")
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import bridge_v3_github_auth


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
    """Obtain one fresh GitHub CLI keyring token; never cache or log it."""
    return bridge_v3_github_auth.fresh_github_token()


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
    for key in (
        "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN", "GH_HOST",
    ):
        env.pop(key, None)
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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def _open(request, timeout):
    opener = urllib.request.build_opener(_NoRedirect)
    return opener.open(request, timeout=timeout)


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
        with _open(request, 25) as response:
            status = response.status
            raw = response.read(65536)
    except urllib.error.HTTPError as exc:
        raise RuntimeError("GITHUB_HTTP_" + str(exc.code)) from None
    except urllib.error.URLError:
        raise RuntimeError("GITHUB_CONNECTION_FAILED") from None
    if status != 201:
        raise RuntimeError("GITHUB_RESPONSE_INVALID")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RuntimeError("GITHUB_RESPONSE_INVALID") from None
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
        failed_fields = [
            "RESULT=REPORT_FAILED" if item == "RESULT=PASS" else item
            for item in fields
        ]
        print("\n".join(failed_fields + [
            "REPORT_DELIVERY=FAILED",
            "REPORT_ERROR=" + redact(type(exc).__name__ + ":" + str(exc)),
        ]))
        return 3


if __name__ == "__main__":
    sys.exit(main())
