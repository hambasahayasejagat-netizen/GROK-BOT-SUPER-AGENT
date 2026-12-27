#!/usr/bin/env python3
"""Create a clean Bridge V3 sidecar checkout without changing the existing checkout.

Run from any directory. Default source workspace: ~/GROK-BOT-SUPER-AGENT.
The sidecar is created at ~/GROK-BOT-SUPER-AGENT-V3-SIDECAR.
Existing paths are never overwritten. Outcomes are reported to Issue #112.
"""
from __future__ import annotations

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
CLONE_URL = "https://github.com/" + REPO + ".git"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
EXPECTED_INTEGRATION = "8d0e057555d6c46ad5e6f6add0669190de5b86e0"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import bridge_v3_github_auth

ACTIVATOR_ENV_ALLOWED = (
    "PATH", "HOME", "PREFIX", "ANDROID_ROOT", "ANDROID_DATA",
    "LANG", "TMPDIR", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
    "GH_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS", "GNOME_KEYRING_CONTROL",
)


class BootstrapError(RuntimeError):
    pass


def run(args, *, cwd=None, env=None, timeout=120):
    return subprocess.run(
        args, cwd=cwd, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=timeout, check=False,
    )


def activator_environment(source_root):
    """Pass only non-secret runtime settings to the activator subprocess."""
    env = {
        key: os.environ[key]
        for key in ACTIVATOR_ENV_ALLOWED
        if key in os.environ
    }
    env["BRIDGE_WORKSPACE_ROOT"] = str(source_root)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def post_report(body):
    request = urllib.request.Request(
        API + f"/repos/{REPO}/issues/{ISSUE}/comments",
        data=json.dumps({"body": body}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": "Bearer " + bridge_v3_github_auth.fresh_github_token(),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "Bridge-V3-Sidecar-Bootstrap",
        },
    )
    try:
        opener = urllib.request.build_opener(NoRedirect)
        with opener.open(request, timeout=20) as response:
            status = response.status
            raw = response.read(256001)
    except urllib.error.HTTPError as exc:
        raise BootstrapError("ISSUE_112_HTTP_" + str(exc.code)) from None
    except urllib.error.URLError:
        raise BootstrapError("ISSUE_112_CONNECTION_FAILED") from None
    try:
        result = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BootstrapError("ISSUE_112_REPORT_INVALID") from None
    if (
        status != 201 or not isinstance(result, dict)
        or type(result.get("id")) is not int or result["id"] <= 0
        or result.get("body") != body
        or not isinstance(result.get("user"), dict)
        or result["user"].get("login") != OWNER
    ):
        raise BootstrapError("ISSUE_112_REPORT_NOT_VERIFIED")
    return result["id"]


def is_expected_remote(value):
    # Accept only canonical GitHub HTTPS/SSH remotes for this exact repository.
    return isinstance(value, str) and value.strip() in {
        "https://github.com/" + REPO,
        "https://github.com/" + REPO + ".git",
        "ssh://git@github.com/" + REPO,
        "ssh://git@github.com/" + REPO + ".git",
        "git@github.com:" + REPO,
        "git@github.com:" + REPO + ".git",
    }


def validate_source_root(source_root):
    if source_root.is_symlink() or not source_root.is_dir():
        raise BootstrapError("SOURCE_WORKSPACE_NOT_FOUND_OR_UNSAFE")
    git_dir = source_root / ".git"
    if not (git_dir.is_dir() or git_dir.is_file()):
        raise BootstrapError("SOURCE_GIT_METADATA_NOT_FOUND")
    remote = run(["git", "remote", "get-url", "origin"], cwd=source_root, timeout=10)
    if remote.returncode or not is_expected_remote(remote.stdout):
        raise BootstrapError("SOURCE_GIT_REMOTE_MISMATCH")
    return source_root.resolve()


def clone_environment():
    """Use the verified GitHub CLI credential helper without exposing tokens."""
    env = {
        key: os.environ[key]
        for key in ACTIVATOR_ENV_ALLOWED
        if key in os.environ
    }
    env["GH_PROMPT_DISABLED"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def clone_sidecar(target, *, on_created=None):
    if target.exists() or target.is_symlink():
        raise BootstrapError("SIDECAR_PATH_ALREADY_EXISTS")
    # Private repositories require an authenticated clone. Verify that GitHub
    # CLI is backed by the OS keyring before creating the sidecar; Git obtains
    # credentials through gh's helper, never through argv or a token env var.
    try:
        bridge_v3_github_auth.fresh_github_token(no_refresh=True)
    except Exception:
        raise BootstrapError("GITHUB_CLI_KEYRING_UNAVAILABLE") from None
    target.mkdir(mode=0o700, parents=False, exist_ok=False)
    # Tell the caller immediately after exclusive creation so failures during
    # clone or validation are reported as a retained partial sidecar.
    if on_created is not None:
        on_created()
    result = run(
        [
            "git", "-c", "credential.helper=",
            "-c", "credential.helper=!gh auth git-credential",
            "clone", "--branch", "main", "--single-branch", CLONE_URL, str(target),
        ],
        env=clone_environment(), timeout=300,
    )
    if result.returncode:
        raise BootstrapError("GIT_CLONE_FAILED")
    branch = run(["git", "branch", "--show-current"], cwd=target, timeout=10)
    head = run(["git", "rev-parse", "HEAD"], cwd=target, timeout=10)
    status = run(
        ["git", "status", "--porcelain=v1", "--untracked-files=all"],
        cwd=target, timeout=10,
    )
    ancestor = run(
        ["git", "merge-base", "--is-ancestor", EXPECTED_INTEGRATION, "HEAD"],
        cwd=target, timeout=10,
    )
    if (
        branch.returncode or branch.stdout.strip() != "main"
        or head.returncode or not SHA_RE.fullmatch(head.stdout.strip())
        or status.returncode or status.stdout
        or ancestor.returncode != 0
    ):
        raise BootstrapError("SIDECAR_CHECKOUT_VALIDATION_FAILED")
    return head.stdout.strip()


def main():
    source_arg = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else Path.home() / "GROK-BOT-SUPER-AGENT"
    source_root = source_arg
    target = Path.home() / "GROK-BOT-SUPER-AGENT-V3-SIDECAR"
    result = "BLOCKED"
    reason = "NOT_STARTED"
    commit = "UNKNOWN"
    activation_exit = "NOT_RUN"
    report_id = None
    target_created = False
    try:
        source_root = validate_source_root(source_root)

        def mark_target_created():
            nonlocal target_created
            target_created = True

        commit = clone_sidecar(target, on_created=mark_target_created)
        env = activator_environment(source_root)
        activation = run(
            [sys.executable, "-B", str(target / "scripts" / "activate_bridge_v3_sidecar.py")],
            cwd=target, env=env, timeout=240,
        )
        activation_exit = str(activation.returncode)
        activation_output = activation.stdout or ""
        preflight_blocked = (
            activation.returncode == 2
            and "BRIDGE_V3_ACTIVATION=BLOCKED" in activation_output
            and "REASON=V3_MANAGED_SUPERVISOR_REQUIRED" in activation_output
        )
        if preflight_blocked:
            result, reason = "BLOCKED", "SIDECAR_PREFLIGHT_PASSED_ACTIVATION_BLOCKED"
        elif activation.returncode != 0:
            raise BootstrapError("SIDECAR_ACTIVATION_FAILED")
        else:
            result, reason = "PASS", "SIDECAR_ACTIVE_HEALTH_VERIFIED"
    except Exception as exc:
        reason = str(exc)[:160] if isinstance(exc, BootstrapError) else type(exc).__name__
        if target_created:
            reason = "SIDECAR_RETAINED_FOR_DIAGNOSTICS;" + reason
    finally:
        body = "\n".join([
            "BRIDGE_V3_SIDECAR_BOOTSTRAP",
            "RESULT=" + result,
            "REASON=" + reason,
            "SOURCE_WORKSPACE=" + str(source_root),
            "SIDECAR_PATH=" + str(target),
            "SIDECAR_COMMIT=" + commit,
            "ACTIVATOR_EXIT_CODE=" + activation_exit,
            "EXISTING_CHECKOUT_MODIFIED=NO",
            "BRIDGE_V2_OR_LAUNCHER_TOUCHED=NO",
            "LOCAL_REPOSITORY_TASKS_EXECUTED=NO",
            "DEVICE_GESTURES_EXECUTED=NO",
        ])
        try:
            report_id = post_report(body)
        except Exception as exc:
            reason = reason + ";REPORT_FAILED_" + (
                str(exc)[:80] if isinstance(exc, BootstrapError) else type(exc).__name__
            )
    if report_id is None and result == "PASS":
        result = "REPORT_FAILED"
    print("TASK=bridge_v3_sidecar_bootstrap")
    print("RESULT=" + result)
    print("REASON=" + reason)
    print("SIDECAR_PATH=" + str(target))
    print("SIDECAR_COMMIT=" + commit)
    print("ACTIVATOR_EXIT_CODE=" + activation_exit)
    print("ISSUE_112_REPORT=" + ("VERIFIED" if report_id else "FAILED_OR_TOKEN_UNAVAILABLE"))
    if report_id:
        print("ISSUE_112_COMMENT_ID=" + str(report_id))
    return 0 if result == "PASS" and report_id else 1


if __name__ == "__main__":
    raise SystemExit(main())
