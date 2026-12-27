#!/usr/bin/env python3
"""Read-only Termux checkout audit; posts metadata-only result to Issue #112."""
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
OWNER = "hambasahayasejagat-netizen"
ISSUE = 112
API = "https://api.github.com"
SENSITIVE = re.compile(r"(?:^|[/_.-])(?:\.env|secret|token|credential|keystore|\.jks|\.pem)(?:$|[/_.-])", re.I)
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import bridge_v3_github_auth


def git(root, *args):
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    p = subprocess.run(["git", *args], cwd=root, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=20, check=False)
    if p.returncode:
        raise RuntimeError("GIT_" + str(p.returncode) + "_" + args[0].upper())
    return p.stdout.strip()


def is_expected_remote(value):
    """Accept only canonical GitHub remotes for this exact repository."""
    return isinstance(value, str) and value.strip() in {
        "https://github.com/" + REPO,
        "https://github.com/" + REPO + ".git",
        "ssh://git@github.com/" + REPO,
        "ssh://git@github.com/" + REPO + ".git",
        "git@github.com:" + REPO,
        "git@github.com:" + REPO + ".git",
    }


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
        if not is_expected_remote(remote):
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
            "TOKEN_ACCESS_METHOD=GH_CLI_NO_REFRESH",
            "TOKEN_PRINTED=NO",
            "AUTH_STORE_CONTENT_EXPOSED=NO",
            "AUTH_STORE_MUTATED=NO",
        ])
        request = urllib.request.Request(
            API + f"/repos/{REPO}/issues/{ISSUE}/comments",
            data=json.dumps({"body": body}).encode(),
            method="POST",
            headers={"Authorization": "Bearer " + bridge_v3_github_auth.fresh_github_token(no_refresh=True),
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28",
                     "Content-Type": "application/json",
                     "User-Agent": "Bridge-V3-Termux-ReadOnly-Diagnostic"},
        )
        opener = urllib.request.build_opener(
            type("NoRedirect", (urllib.request.HTTPRedirectHandler,),
                 {"redirect_request": lambda *args: None})())
        try:
            with opener.open(request, timeout=20) as response:
                raw = response.read(256001)
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise RuntimeError("GITHUB_RESPONSE_INVALID") from None
        if (response.status != 201 or not isinstance(data, dict)
                or type(data.get("id")) is not int or data["id"] <= 0
                or data.get("body") != body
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
