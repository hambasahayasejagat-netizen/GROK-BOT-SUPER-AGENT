#!/usr/bin/env python3
"""Read-only Termux device inventory for Bridge V3 Stage 1; reports to Issue #112.

Run from the repository root on Termux:
    python scripts/report_termux_device_inventory.py

This script only inspects installed packages, the gh version, command helpers,
and allow-external-apps. It never installs packages, edits configuration files,
or mutates the authentication store. It reads GitHub CLI authentication status
metadata to require tokenSource=keyring, then obtains the token through `gh auth
token --no-refresh` for the Issue #112 request. The token exists in process memory
for authenticated delivery but is never printed or included in the report.
"""
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
OWNER = "hambasahayasejagat-netizen"
ISSUE = 112
API = "https://api.github.com"
PACKAGES = ("gh", "dbus", "gnome-keyring", "termux-tools")
COMMANDS = (
    ("am", "COMMAND_AM"),
    ("getprop", "COMMAND_GETPROP"),
    ("termux-wake-lock", "COMMAND_TERMUX_WAKE_LOCK"),
    ("termux-wake-unlock", "COMMAND_TERMUX_WAKE_UNLOCK"),
)
MIN_GH_VERSION = (2, 81, 0)
MAX_PROPERTIES_BYTES = 65536
MAX_RESPONSE_BYTES = 256000
TOKEN_RE = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})"
)
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import bridge_v3_github_auth


def redact(value):
    value = TOKEN_RE.sub("[REDACTED]", str(value))
    value = re.sub(r"(?i)Bearer\s+\S+", "[REDACTED]", value)
    return value.replace("\r", " ").replace("\n", " ")[:240]


def child_environment():
    env = dict(os.environ)
    for key in (
        "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
        "GITHUB_ENTERPRISE_TOKEN", "GH_HOST", "GITHUB_HOST",
    ):
        env.pop(key, None)
    return env


def run(args, timeout=20):
    """Run one bounded read-only command; return (returncode, output)."""
    try:
        result = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
            env=child_environment(),
        )
    except (OSError, subprocess.SubprocessError):
        return 127, ""
    return result.returncode, (result.stdout or "") + (result.stderr or "")


def installed_packages():
    """Return installed package names from `pkg list-installed`, or None."""
    code, output = run(["pkg", "list-installed"], timeout=30)
    if code != 0:
        return None
    names = set()
    for line in output.splitlines():
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9+._-]*)/", line.strip())
        if match:
            names.add(match.group(1))
    return names


def package_fields():
    names = installed_packages()
    fields = ["PKG_MANAGER=" + ("AVAILABLE" if names is not None else "UNAVAILABLE")]
    for package in PACKAGES:
        key = "PACKAGE_" + package.upper().replace("-", "_")
        if names is None:
            value = "UNKNOWN"
        elif package in names:
            value = "INSTALLED"
        else:
            value = "MISSING"
        fields.append(key + "=" + value)
    return fields


def host_identity_fields():
    """Report host OS, dpkg architecture, and keyring daemon presence safely."""
    fields = []
    try:
        os_release = platform.freedesktop_os_release()
        pretty_name = os_release.get("PRETTY_NAME", "").strip()
    except (OSError, AttributeError, UnicodeError):
        pretty_name = ""
    # Keep this field single-line and bounded; never include arbitrary file data.
    pretty_name = re.sub(r"[^A-Za-z0-9 ._+()/-]", "", pretty_name)[:120]
    fields.append("DISTRO=" + (pretty_name if pretty_name else "UNAVAILABLE"))

    code, output = run(["dpkg", "--print-architecture"], timeout=10)
    architecture = output.strip().splitlines()[0] if code == 0 and output.strip() else ""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", architecture):
        architecture = "UNAVAILABLE"
    fields.append("DPKG_ARCH=" + architecture)
    fields.append(
        "GNOME_KEYRING_DAEMON="
        + ("AVAILABLE" if shutil.which("gnome-keyring-daemon") else "NOT_FOUND")
    )
    return fields


def gh_version_fields():
    code, output = run(["gh", "--version"], timeout=10)
    version = None
    if code == 0:
        match = re.search(r"\bgh version (\d+)\.(\d+)\.(\d+)", output)
        if match:
            version = tuple(int(part) for part in match.groups())
    if version is None:
        return ["GH=UNAVAILABLE", "GH_VERSION=UNAVAILABLE", "GH_VERSION_OK=NO"]
    rendered = ".".join(str(part) for part in version)
    ok = "YES" if version >= MIN_GH_VERSION else "NO"
    return [
        "GH=" + rendered,
        "GH_VERSION=" + rendered,
        "GH_VERSION_OK=" + ok,
    ]


def command_fields():
    return [
        key + "=" + ("AVAILABLE" if shutil.which(command) else "MISSING")
        for command, key in COMMANDS
    ]


def home_directory():
    return Path.home()


def read_properties(path):
    """Read one small regular properties file without following symlinks."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PROPERTIES_BYTES:
            return None
        raw = os.read(fd, MAX_PROPERTIES_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_PROPERTIES_BYTES:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def allow_external_apps_location(path):
    """Read one properties location; never silently pick one of several values."""
    if path.is_symlink():
        return "INVALID"
    if not path.exists():
        return "ABSENT"
    if not path.is_file():
        return "INVALID"
    text = read_properties(path)
    if text is None:
        return "INVALID"
    values = []
    for line in text.splitlines():
        candidate = line.split("#", 1)[0].strip()
        if "=" not in candidate:
            continue
        key, value = candidate.split("=", 1)
        if key.strip() == "allow-external-apps":
            values.append(value.strip().lower())
    if len(values) > 1:
        return "DUPLICATE"
    if not values:
        return "NOT_FOUND"
    if values[0] == "true":
        return "TRUE"
    if values[0] == "false":
        return "FALSE"
    return "INVALID"


def allow_external_apps_fields(home=None):
    home = home_directory() if home is None else home
    termux_path = home / ".termux" / "termux.properties"
    config_path = home / ".config" / "termux" / "termux.properties"
    termux_status = allow_external_apps_location(termux_path)
    config_status = allow_external_apps_location(config_path)
    statuses = (termux_status, config_status)
    if "INVALID" in statuses:
        effective = "INVALID"
    elif "DUPLICATE" in statuses:
        effective = "DUPLICATE"
    elif ({termux_status, config_status} == {"TRUE", "FALSE"}):
        effective = "CONFLICT"
    elif termux_status != "ABSENT":
        effective = termux_status
    elif config_status != "ABSENT":
        effective = config_status
    else:
        effective = "NOT_FOUND"
    if effective in ("CONFLICT", "INVALID", "DUPLICATE"):
        source = "BOTH"
    elif termux_status != "ABSENT":
        source = "TERMUX_DIR"
    elif config_status != "ABSENT":
        source = "CONFIG_DIR"
    else:
        source = "NONE"
    return [
        "TERMUX_PROPERTIES_TERMUX_DIR=.termux/termux.properties",
        "TERMUX_PROPERTIES_CONFIG_DIR=.config/termux/termux.properties",
        "ALLOW_EXTERNAL_APPS_TERMUX_DIR=" + termux_status,
        "ALLOW_EXTERNAL_APPS_CONFIG_DIR=" + config_status,
        "ALLOW_EXTERNAL_APPS_SOURCE=" + source,
        "ALLOW_EXTERNAL_APPS=" + effective,
        "ALLOW_EXTERNAL_APPS_EFFECTIVE=" + effective,
    ]


def build_report():
    fields = [
        "BRIDGE_V3_TERMUX_DEVICE_INVENTORY",
        "PHASE=1",
        "MODE=READ_ONLY",
        "AUTH_STORE_READ_ONLY=YES",
        "TOKEN_PRINTED=NO",
        "DEVICE=" + platform.machine(),
    ]
    fields.extend(host_identity_fields())
    fields.extend(package_fields())
    fields.extend(gh_version_fields())
    fields.extend(command_fields())
    fields.extend(allow_external_apps_fields())
    fields.append("NO_PACKAGE_INSTALL=YES")
    fields.append("NO_CONFIG_CHANGE=YES")
    fields.append("TOKEN_ACCESSED_VIA_GH_CLI=YES")
    fields.append("TOKEN_PRINTED=NO")
    fields.append("AUTH_STORE_CONTENT_EXPOSED=NO")
    fields.append("AUTH_STORE_MUTATED=NO")
    complete = (
        all(
            line.split("=", 1)[1] == "INSTALLED"
            for line in fields
            if line.startswith("PACKAGE_")
        )
        and "GH_VERSION_OK=YES" in fields
        and "GNOME_KEYRING_DAEMON=AVAILABLE" in fields
        and all(
            line.split("=", 1)[1] == "AVAILABLE"
            for line in fields
            if line.startswith("COMMAND_")
        )
        and "ALLOW_EXTERNAL_APPS=TRUE" in fields
    )
    result = "PASS" if complete else "INCOMPLETE"
    fields.append("RESULT=" + result)
    return "\n".join(fields), result


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def post_verified(body):
    """Post one Issue #112 comment and verify its identity; never print token."""
    token = bridge_v3_github_auth.fresh_github_token(no_refresh=True)
    request = urllib.request.Request(
        API + f"/repos/{REPO}/issues/{ISSUE}/comments",
        data=json.dumps({"body": body}).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "Bridge-V3-Termux-ReadOnly-Inventory",
        },
    )
    token = None
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=20) as response:
            status = response.status
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise RuntimeError("GITHUB_HTTP_" + str(exc.code)) from None
    except (urllib.error.URLError, TimeoutError):
        raise RuntimeError("GITHUB_CONNECTION_FAILED") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise RuntimeError("GITHUB_RESPONSE_TOO_LARGE")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise RuntimeError("GITHUB_RESPONSE_INVALID") from None
    if (
        status != 201
        or not isinstance(data, dict)
        or type(data.get("id")) is not int
        or data["id"] <= 0
        or data.get("body") != body
        or not isinstance(data.get("user"), dict)
        or data["user"].get("login") != OWNER
    ):
        raise RuntimeError("GITHUB_REPORT_NOT_VERIFIED")
    return data["id"]


def main():
    body, result = build_report()
    # Inventory is useful independently of delivery. Emit it before auth/network
    # work so a reporting failure never hides the read-only device findings.
    print(body)
    print("INVENTORY=" + result)
    try:
        report_id = post_verified(body)
    except Exception as exc:
        print("ISSUE_112_REPORT=FAILED")
        print("REPORT_DELIVERY=FAILED")
        print("REASON=" + redact(type(exc).__name__ + ":" + str(exc)))
        print("ISSUE_112_REPORT_VERIFIED=NO")
        return 1
    print("ISSUE_112_REPORT_ID=" + str(report_id))
    print("ISSUE_112_REPORT_VERIFIED=YES")
    return 0 if result == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
