#!/usr/bin/env python3
"""Read-only Termux checkout audit; posts metadata-only result to Issue #112."""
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
OWNER = "hambasahayasejagat-netizen"
ISSUE = 112
API = "https://api.github.com"
TOKEN_RE = re.compile(r"^(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})$")
SENSITIVE = re.compile(r"(?:^|[/_.-])(?:\.env|secret|token|credential|keystore|\.jks|\.pem)(?:$|[/_.-])", re.I)


def git(root, *args):
    p = subprocess.run(["git", *args], cwd=root, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=20, check=False)
    if p.returncode:
        raise RuntimeError("GIT_" + str(p.returncode) + "_" + args[0].upper())
    return p.stdout.strip()


def token_for(root):
    value = os.environ.get("GITHUB_TOKEN", "").strip()
    if not TOKEN_RE.fullmatch(value):
        try:
            from dotenv import dotenv_values
            value = str(dotenv_values(root / ".env").get("GITHUB_TOKEN") or "").strip()
        except Exception:
            value = ""
    if not TOKEN_RE.fullmatch(value):
        value = ""
    if not value and shutil.which("gh"):
        p = subprocess.run(["gh", "auth", "token", "--hostname", "github.com"], cwd=root,
                           text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=10, check=False)
        found = set(re.findall(r"(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})", p.stdout or ""))
        if p.returncode == 0 and len(found) == 1:
            value = found.pop()
    if not TOKEN_RE.fullmatch(value):
        raise RuntimeError("GITHUB_TOKEN_NOT_FOUND_OR_INVALID")
    return value


def safe_path(path):
    if SENSITIVE.search(path):
        return "<redacted:" + hashlib.sha256(path.encode()).hexdigest()[:12] + ">"
    return path[:180]


def main():
    root = Path(__file__).resolve().parents[1]
    report_verified = False
    try:
        if not (root / ".git").exists():
            raise RuntimeError("GIT_REPOSITORY_NOT_FOUND")
        remote = git(root, "remote", "get-url", "origin")
        if REPO not in remote:
            raise RuntimeError("WRONG_GIT_REMOTE")
        branch = git(root, "branch", "--show-current")
        local = git(root, "rev-parse", "HEAD")
        remote_main = git(root, "rev-parse", "origin/main")
        status = git(root, "status", "--short", "--untracked-files=all")
        staged = git(root, "diff", "--cached", "--stat")
        unstaged = git(root, "diff", "--stat")
        paths = [safe_path(line[3:] if len(line) > 3 else line) for line in status.splitlines()[:40]]
        body = "\n".join([
            "BRIDGE_V3_TERMUX_CHECKOUT_DIAGNOSTIC",
            "MODE=READ_ONLY",
            "BRANCH=" + (branch or "DETACHED"),
            "LOCAL_COMMIT=" + local,
            "ORIGIN_MAIN_COMMIT=" + remote_main,
            "STATUS_ENTRY_COUNT=" + str(len(status.splitlines())),
            "STAGED_DIFF_STAT_BEGIN",
            staged[:5000] or "(none)",
            "STAGED_DIFF_STAT_END",
            "UNSTAGED_DIFF_STAT_BEGIN",
            unstaged[:5000] or "(none)",
            "UNSTAGED_DIFF_STAT_END",
            "STATUS_PATHS_BEGIN",
            *(paths or ["(none)"]),
            "STATUS_PATHS_END",
            "NO_FILE_CONTENTS_OR_DIFFS_UPLOADED=YES",
            "NO_WORKTREE_MUTATION=YES",
        ])
        request = urllib.request.Request(
            API + f"/repos/{REPO}/issues/{ISSUE}/comments",
            data=json.dumps({"body": body}).encode(),
            method="POST",
            headers={"Authorization": "Bearer " + token_for(root),
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28",
                     "Content-Type": "application/json",
                     "User-Agent": "Bridge-V3-Termux-ReadOnly-Diagnostic"},
        )
        opener = urllib.request.build_opener(
            type("NoRedirect", (urllib.request.HTTPRedirectHandler,),
                 {"redirect_request": lambda *args: None})())
        with opener.open(request, timeout=20) as response:
            data = json.loads(response.read(256001).decode())
            if (response.status != 201 or not isinstance(data, dict)
                    or not isinstance(data.get("id"), int) or data.get("body") != body
                    or not isinstance(data.get("user"), dict)
                    or data["user"].get("login") != OWNER):
                raise RuntimeError("GITHUB_REPORT_NOT_VERIFIED")
            report_verified = True
            print("ISSUE_112_REPORT_ID=" + str(data["id"]))
        print("DIAGNOSTIC=PASS")
        print("ISSUE_112_REPORT_VERIFIED=YES")
        return 0
    except urllib.error.HTTPError as exc:
        print("DIAGNOSTIC=FAILED")
        print("REASON=GITHUB_HTTP_" + str(exc.code))
    except urllib.error.URLError:
        print("DIAGNOSTIC=FAILED")
        print("REASON=GITHUB_CONNECTION_FAILED")
    except Exception as exc:
        print("DIAGNOSTIC=FAILED")
        print("REASON=" + str(exc)[:160])
    print("ISSUE_112_REPORT_VERIFIED=" + ("YES" if report_verified else "NO"))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
