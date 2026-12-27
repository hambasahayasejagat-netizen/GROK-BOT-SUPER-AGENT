"""Fresh GitHub CLI token provider for long-running Bridge V3 processes.

Bridge V3 requires GitHub CLI to keep credentials in the OS keyring. GitHub CLI
can fall back to plaintext hosts.yml when no keyring is available, so check the
reported token source before exposing any API token to the bridge.
"""
import json
import os
import re
import shutil
import subprocess

# GitHub CLI's refreshable OAuth access token uses gho_. Do not accept ghu_
# (GitHub App user token, expires after 8 hours) or ghs_ (installation token,
# expires after 1 hour): this provider cannot refresh either token family.
_TOKEN = re.compile(r"^gho_[A-Za-z0-9_]{20,4096}$")
_ENV_TOKEN_KEYS = (
    "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
    "GITHUB_ENTERPRISE_TOKEN", "GH_HOST",
)
_ENV_ALLOWED = (
    "PATH", "HOME", "TMPDIR", "TEMP", "TMP",
    "LANG", "LC_ALL", "LC_CTYPE", "TERM",
    "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR", "GH_CONFIG_DIR",
    "DBUS_SESSION_BUS_ADDRESS", "GNOME_KEYRING_CONTROL",
    "SSH_AUTH_SOCK", "SSL_CERT_FILE", "SSL_CERT_DIR",
    "CURL_CA_BUNDLE", "REQUESTS_CA_BUNDLE",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY",
    "http_proxy", "https_proxy", "no_proxy", "all_proxy",
    "ANDROID_ROOT", "ANDROID_DATA", "PREFIX",
)


def _run_cli(run, binary, args, child_env, error_code):
    """Run one non-interactive CLI command without a short timeout."""
    try:
        result = run(
            [binary, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            env=child_env,
        )
    except OSError:
        raise RuntimeError(error_code) from None
    if getattr(result, "returncode", 1) != 0:
        raise RuntimeError(error_code)
    value = getattr(result, "stdout", None)
    if not isinstance(value, str):
        raise RuntimeError(error_code)
    return value


def _require_secure_keyring(run, binary, child_env, no_refresh=False):
    """Reject GitHub CLI credentials that came from plaintext config or env."""
    args = ["auth", "status", "--json", "hosts", "--hostname", "github.com", "--active"]
    if no_refresh:
        args.append("--no-refresh")
    raw = _run_cli(
        run,
        binary,
        args,
        child_env,
        "GITHUB_CLI_SECURE_STORAGE_STATUS_FAILED",
    )
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise RuntimeError("GITHUB_CLI_SECURE_STORAGE_STATUS_INVALID") from None
    hosts = payload.get("hosts") if isinstance(payload, dict) else None
    entries = hosts.get("github.com") if isinstance(hosts, dict) else None
    if not isinstance(entries, list) or len(entries) != 1:
        raise RuntimeError("GITHUB_CLI_GITHUB_HOST_NOT_UNIQUE")
    active = entries[0]
    if not isinstance(active, dict):
        raise RuntimeError("GITHUB_CLI_AUTH_ENTRY_INVALID")
    if active.get("active") is not True:
        raise RuntimeError("GITHUB_CLI_GITHUB_HOST_NOT_ACTIVE")
    if active.get("state") != "success":
        raise RuntimeError("GITHUB_CLI_AUTH_STATE_NOT_SUCCESS")
    if active.get("tokenSource") != "keyring":
        raise RuntimeError("GITHUB_CLI_TOKEN_SOURCE_NOT_KEYRING")
    if active.get("refreshable") is not True:
        raise RuntimeError("GITHUB_CLI_TOKEN_NOT_REFRESHABLE")
    username = active.get("login")
    if not isinstance(username, str) or not re.fullmatch(r"[A-Za-z0-9-]{1,39}", username):
        raise RuntimeError("GITHUB_CLI_LOGIN_INVALID")
    return username


def fresh_github_token(*, run=None, which=None, environ=None, no_refresh=False):
    """Return one fresh github.com API token from the verified OS keyring.

    Read-only callers pass ``no_refresh=True`` so the GitHub CLI never rotates
    or writes a credential in the authentication store while they audit.
    """
    run = run or subprocess.run
    which = which or shutil.which
    binary = which("gh")
    if not binary:
        raise RuntimeError("GITHUB_CLI_NOT_AVAILABLE")

    source_env = os.environ if environ is None else environ
    child_env = {
        key: source_env[key]
        for key in _ENV_ALLOWED
        if key in source_env
    }
    for key in _ENV_TOKEN_KEYS:
        child_env.pop(key, None)
    child_env["GH_PROMPT_DISABLED"] = "1"

    # Intentionally no timeout: killing gh during a rotating-token refresh can
    # invalidate the stored refresh credential and force interactive re-login.
    username = _require_secure_keyring(run, binary, child_env, no_refresh=no_refresh)
    token_args = ["auth", "token", "--hostname", "github.com", "--user", username]
    if no_refresh:
        token_args.append("--no-refresh")
    value = _run_cli(
        run,
        binary,
        token_args,
        child_env,
        "GITHUB_CLI_TOKEN_REFRESH_FAILED",
    )
    token = value.strip()
    if not _TOKEN.fullmatch(token):
        raise RuntimeError("GITHUB_CLI_TOKEN_OUTPUT_INVALID")
    return token
