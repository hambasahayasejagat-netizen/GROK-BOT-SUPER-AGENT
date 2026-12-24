#!/usr/bin/env python3
"""Safely fetch and fast-forward the Termux checkout without losing local work.

Run from the repository root:
    python scripts/safe_update_bridge_v3_checkout.py

The script reports its audit to Issue #112. It never stashes, resets, cleans,
checks out files, or overwrites local modifications. A dirty checkout is
reported and left untouched.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ISSUE = 112
API = "https://api.github.com"
OWNER = "hambasahayasejagat-netizen"
TOKEN_RE = re.compile(r"^(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})$")
SENSITIVE = re.compile(r"(?:^|[/_.-])(?:\.env|secret|token|credential|keystore|\.jks|\.pem)(?:$|[/_.-])", re.I)


def git(root, *args, check=True):
    result = subprocess.run(
        ["git", *args], cwd=root, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False,
    )
    if check and result.returncode:
        raise RuntimeError("GIT_" + str(result.returncode) + "_" + args[0].upper())
    return result


def load_token(root):
    value = os.environ.get("GITHUB_TOKEN", "").strip()
    if not TOKEN_RE.fullmatch(value):
        value = ""
    if not value:
        try:
            from dotenv import dotenv_values
            value = str(dotenv_values(root / ".env").get("GITHUB_TOKEN") or "").strip()
        except Exception:
            value = ""
    if not TOKEN_RE.fullmatch(value):
        value = ""
    if not value and shutil.which("gh"):
        result = subprocess.run(
            ["gh", "auth", "token", "--hostname", "github.com"],
            cwd=root, text=True, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=10, check=False,
        )
        candidates = re.findall(
            r"(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})",
            result.stdout or "",
        )
        if result.returncode == 0 and len(set(candidates)) == 1:
            value = candidates[0]
    if not TOKEN_RE.fullmatch(value):
        raise RuntimeError("GITHUB_TOKEN_NOT_FOUND_OR_INVALID")
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def github_comment(token, body):
    request = urllib.request.Request(
        API + f"/repos/{REPO}/issues/{ISSUE}/comments",
        data=json.dumps({"body": body}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "Bridge-V3-Termux-Safe-Updater",
        },
    )
    try:
        opener = urllib.request.build_opener(NoRedirect)
        with opener.open(request, timeout=20) as response:
            payload = json.loads(response.read(256001).decode("utf-8"))
            if (
                response.status != 201 or not isinstance(payload, dict)
                or not isinstance(payload.get("id"), int)
                or payload.get("body") != body
                or not isinstance(payload.get("user"), dict)
                or payload["user"].get("login") != OWNER
            ):
                raise RuntimeError("GITHUB_REPORT_NOT_VERIFIED")
            return payload["id"]
    except urllib.error.HTTPError as exc:
        raise RuntimeError("GITHUB_HTTP_" + str(exc.code)) from None
    except urllib.error.URLError:
        raise RuntimeError("GITHUB_CONNECTION_FAILED") from None


def dirty_summary(status):
    lines = [line for line in status.splitlines() if line]
    shown = []
    for line in lines[:30]:
        path = line[3:] if len(line) > 3 else ""
        if SENSITIVE.search(path):
            path = "<redacted-sensitive-path:" + hashlib.sha256(path.encode()).hexdigest()[:12] + ">"
        shown.append(line[:2] + " " + path[:180])
    if len(lines) > 30:
        shown.append("... " + str(len(lines) - 30) + " additional path(s) omitted")
    return len(lines), shown


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="repository root (default: current directory)")
    args = parser.parse_args()
    root = Path(args.repo).expanduser().resolve()
    token = None
    report_verified = False
    result = "BLOCKED"
    reason = "NOT_STARTED"
    local_sha = "UNKNOWN"
    remote_sha = "UNKNOWN"
    dirty_count = 0
    dirty_paths = []
    try:
        if not (root / ".git").exists():
            raise RuntimeError("GIT_REPOSITORY_NOT_FOUND")
        if git(root, "remote", "get-url", "origin").stdout.find(REPO) < 0:
            raise RuntimeError("WRONG_GIT_REMOTE")
        branch = git(root, "branch", "--show-current").stdout.strip()
        if branch != "main":
            raise RuntimeError("LOCAL_BRANCH_NOT_MAIN")
        local_sha = git(root, "rev-parse", "HEAD").stdout.strip()
        status = git(root, "status", "--porcelain=v1", "--untracked-files=all").stdout
        dirty_count, dirty_paths = dirty_summary(status)

        # Fetch updates refs only; it does not touch the working tree or local files.
        git(root, "fetch", "--no-tags", "origin", "main")
        remote_sha = git(root, "rev-parse", "refs/remotes/origin/main").stdout.strip()

        if dirty_count:
            result, reason = "BLOCKED", "LOCAL_WORKTREE_DIRTY"
        else:
            merge = git(root, "merge", "--ff-only", "origin/main", check=False)
            if merge.returncode:
                result, reason = "BLOCKED", "FAST_FORWARD_NOT_POSSIBLE"
            else:
                local_sha = git(root, "rev-parse", "HEAD").stdout.strip()
                if local_sha != remote_sha:
                    result, reason = "BLOCKED", "LOCAL_MAIN_NOT_EQUAL_REMOTE_MAIN"
                else:
                    result, reason = "PASS", "UPDATED_OR_ALREADY_CURRENT"
    except Exception as exc:
        reason = str(exc)[:160]
    finally:
        try:
            token = load_token(root)
            body_lines = [
                "BRIDGE_V3_CHECKOUT_SYNC_REPORT",
                "RESULT=" + result,
                "REASON=" + reason,
                "BRANCH=" + (git(root, "branch", "--show-current", check=False).stdout.strip() or "UNKNOWN"),
                "LOCAL_COMMIT=" + local_sha,
                "REMOTE_MAIN_COMMIT=" + remote_sha,
                "DIRTY_PATH_COUNT=" + str(dirty_count),
                "LOCAL_CHANGES_PRESERVED=YES",
                "RESET_STASH_CLEAN_OR_OVERWRITE=NOT_USED",
            ]
            body_lines.extend("DIRTY_PATH=" + item for item in dirty_paths)
            report_id = github_comment(token, "\n".join(body_lines))
            report_verified = True
            print("ISSUE_112_REPORT_ID=" + str(report_id))
        except Exception as exc:
            print("ISSUE_112_REPORT=FAILED")
            print("REPORT_REASON=" + str(exc)[:120])
    print("CHECKOUT_SYNC=" + result)
    print("REASON=" + reason)
    print("LOCAL_CHANGES_PRESERVED=YES")
    print("ISSUE_112_REPORT_VERIFIED=" + ("YES" if report_verified else "NO"))
    return 0 if result == "PASS" and report_verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
