"""Fresh GitHub CLI token provider for long-running Bridge V3 processes.

Never cache the returned access token. GitHub CLI may rotate its refresh
credential while this command runs, so do not impose a short subprocess timeout.
"""
import os
import re
import shutil
import subprocess

# GitHub CLI's refreshable OAuth access token uses gho_. Do not accept ghu_
# (GitHub App user token, expires after 8 hours) or ghs_ (installation token,
# expires after 1 hour): this provider cannot refresh either token family.
_TOKEN = re.compile(r"^(?:ghp_|gho_|github_pat_)[A-Za-z0-9_]{1,4096}$")
_ENV_TOKEN_KEYS = ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN")


def fresh_github_token(*, run=None, which=None, environ=None):
    """Return one fresh github.com API token without retaining it between calls."""
    run = run or subprocess.run
    which = which or shutil.which
    binary = which("gh")
    if not binary:
        raise RuntimeError("GITHUB_CLI_NOT_AVAILABLE")

    child_env = dict(os.environ if environ is None else environ)
    for key in _ENV_TOKEN_KEYS:
        child_env.pop(key, None)
    child_env.pop("GH_HOST", None)
    child_env["GH_PROMPT_DISABLED"] = "1"

    # Intentionally no timeout: killing gh during a rotating-token refresh can
    # invalidate the stored refresh credential and force interactive re-login.
    try:
        result = run(
            [binary, "auth", "token", "--hostname", "github.com"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            check=False,
            env=child_env,
        )
    except OSError:
        raise RuntimeError("GITHUB_CLI_TOKEN_COMMAND_FAILED") from None
    if getattr(result, "returncode", 1) != 0:
        raise RuntimeError("GITHUB_CLI_TOKEN_REFRESH_FAILED")
    value = getattr(result, "stdout", None)
    if not isinstance(value, str):
        raise RuntimeError("GITHUB_CLI_TOKEN_OUTPUT_INVALID")
    token = value.strip()
    if not _TOKEN.fullmatch(token):
        raise RuntimeError("GITHUB_CLI_TOKEN_OUTPUT_INVALID")
    return token
