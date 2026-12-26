import os
import signal
import stat
import fcntl
import contextlib
import tempfile
import time
from datetime import datetime
import json
import re
import py_compile
import subprocess
import requests
from pathlib import Path
from urllib.parse import urlsplit
from dotenv import dotenv_values
import bridge_task_ledger_stage68B_candidate as bridge_task_ledger
import bridge_v3_quarantine_spool
import bridge_v3_health
import bridge_v3_workspace
import bridge_v3_runner
import bridge_v3_github_auth
import hashlib

BASE = "https://api.github.com"
REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ISSUE = 112
INTERVAL = 30

def _reject_json_constant(value):
    """Reject JavaScript-style NaN and Infinity values (not valid JSON)."""
    raise ValueError(f"Konstanta JSON tidak valid: {value}")


def _reject_duplicate_json_keys(pairs):
    """Reject ambiguous JSON objects containing repeated property names."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Properti JSON duplikat: {key}")
        result[key] = value
    return result


def log(message):
    now = datetime.now().astimezone().strftime("%H:%M:%S")
    print(f"[{now}] {message}", flush=True)

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "bridge_v3_last_comment.txt"
HEALTH_STATE = ROOT / "bridge_v3_health.json"


def _write_health(state, poll_ok, last_error=None, last_comment_id=None):
    """Persist a bounded, secret-free monitor heartbeat; diagnostics never authorize work."""
    try:
        bridge_v3_health.write_snapshot(
            HEALTH_STATE, state=state, poll_ok=poll_ok,
            last_error=last_error, last_comment_id=last_comment_id,
        )
    except (OSError, ValueError) as exc:
        log(f"Health snapshot gagal ditulis: {type(exc).__name__}")


def _health_check_result(task_id):
    try:
        snapshot = bridge_v3_health.read_snapshot(HEALTH_STATE)
        view = bridge_v3_health.health_view(snapshot)
    except (OSError, ValueError, KeyError, TypeError):
        return f"ID: {task_id}\nHEALTH: UNKNOWN\nDETAIL: snapshot tidak tersedia atau tidak valid"
    return (
        f"ID: {task_id}\nHEALTH: {view['status']}\n"
        f"AGE_SECONDS: {view['age_seconds']}\n"
        f"LAST_ERROR: {view['last_error'] or 'NONE'}\n"
        f"LAST_COMMENT_ID: {view['last_comment_id'] if view['last_comment_id'] is not None else 'NONE'}"
    )


def _read_bounded_regular_file(path, max_bytes=200000):
    """Read a regular file through a no-follow descriptor with a hard byte limit."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Target bukan file biasa")
        if info.st_size > max_bytes:
            raise ValueError("File terlalu besar")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, min(65536, max_bytes + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError("File terlalu besar")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)

def _read_cursor(path):
    """Read a canonical, nonnegative GitHub comment cursor without following symlinks."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > 20:
            raise RuntimeError("File cursor bukan file biasa atau ukurannya tidak valid")
        os.fchmod(fd, 0o600)
        chunks = []
        remaining = 33
        while remaining:
            chunk = os.read(fd, min(remaining, 33))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)
    try:
        value = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise RuntimeError("Encoding cursor tidak valid") from exc
    if not re.fullmatch(r"0|[1-9][0-9]{0,19}", value):
        raise RuntimeError("Nilai cursor tidak valid")
    return int(value)


def _save_cursor(path, comment_id):
    """Atomically persist the cursor and its directory entry."""
    if (
        type(comment_id) is not int
        or comment_id < 0
        or len(str(comment_id)) > 20
    ):
        raise ValueError("ID cursor tidak valid")
    path = Path(path)
    fd, temporary = tempfile.mkstemp(prefix=".bridge-cursor-", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(str(comment_id).encode("ascii"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
ALLOWED_FILES = {
    "app.py", "agent_api.py", "agent_core.py",
    "bridge_agent.py", "bridge_agent_v2.py", "README.md"
}

def _github_headers():
    """Obtain a freshly refreshed CLI credential for each GitHub API operation."""
    if os.getenv("BRIDGE_GITHUB_AUTH_MODE") != "gh_cli_refresh":
        raise RuntimeError("GITHUB_CLI_REFRESH_AUTH_MODE_REQUIRED")
    token_value = bridge_v3_github_auth.fresh_github_token()
    return {
        "Authorization": f"Bearer {token_value}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }


def _workspace_root():
    configured = os.getenv("BRIDGE_WORKSPACE_ROOT")
    candidate = Path(configured).expanduser() if configured else Path.home() / "UniversalGameAI-Android"
    if not candidate.exists() or not candidate.is_dir():
        raise bridge_v3_workspace.WorkspaceError(
            "Workspace belum tersedia; konfigurasi BRIDGE_WORKSPACE_ROOT diperlukan"
        )
    return candidate.resolve(strict=True)

def _is_trusted_pagination_url(value):
    """Accept only HTTPS pagination URLs hosted by the GitHub API."""
    if not isinstance(value, str) or len(value) > 2048:
        return False
    try:
        parsed = urlsplit(value)
        expected_path = f"/repos/{REPO}/issues/{ISSUE}/comments"
        return (
            parsed.scheme == "https"
            and parsed.hostname == "api.github.com"
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and parsed.path == expected_path
            and not parsed.fragment
        )
    except ValueError:
        return False


def get_comments(after_id=None):
    """Fetch comments newer than a durable cursor with bounded bidirectional paging.

    GitHub may expose ascending page order even when direction=desc is requested.
    In that case, jump to rel=last and walk rel=prev until the saved cursor is met.
    """
    if after_id is not None and (type(after_id) is not int or after_id < 0):
        raise ValueError("Cursor komentar tidak valid")

    url = f"{BASE}/repos/{REPO}/issues/{ISSUE}/comments"
    params = {"per_page": 100, "sort": "created", "direction": "desc"}
    result = []
    total_bytes = 0
    max_comments = 1000
    max_total_bytes = 10_000_000
    max_page_bytes = 8_000_000
    max_body_bytes = 65_536
    pages = 0
    ordering = None
    previous_id = None
    previous_page_min = None
    reverse_pages = False
    first_page_seen = False

    while url:
        pages += 1
        if pages > 10:
            raise RuntimeError("Jumlah halaman komentar baru GitHub melebihi batas")

        response = requests.get(
            url, headers=_github_headers(), params=params, timeout=20,
            allow_redirects=False, stream=True,
        )
        page_chunks = []
        page_size = 0
        try:
            if 300 <= response.status_code < 400:
                raise RuntimeError("Pengalihan HTTP GitHub tidak diizinkan")
            response.raise_for_status()
            for chunk in response.iter_content(chunk_size=65536):
                if not chunk:
                    continue
                page_size += len(chunk)
                if page_size > max_page_bytes:
                    raise RuntimeError("Respons halaman komentar melebihi batas ukuran")
                if total_bytes + page_size > max_total_bytes:
                    raise RuntimeError("Total data komentar baru GitHub melebihi batas")
                page_chunks.append(chunk)
            links = response.links
        finally:
            response.close()
        # Validate every advertised pagination target before any early exit,
        # including bootstrap calls and links that are not selected this pass.
        for link in links.values():
            if not isinstance(link, dict):
                raise RuntimeError("Metadata pagination GitHub tidak valid")
            page_url = link.get("url")
            if page_url is not None and not _is_trusted_pagination_url(page_url):
                raise RuntimeError("URL pagination GitHub tidak tepercaya")
        total_bytes += page_size
        try:
            page = json.loads(
                b"".join(page_chunks).decode("utf-8"),
                object_pairs_hook=_reject_duplicate_json_keys,
                parse_constant=_reject_json_constant,
            )
        except (UnicodeDecodeError, ValueError) as exc:
            raise RuntimeError("JSON respons komentar GitHub tidak valid") from exc
        if not isinstance(page, list):
            raise RuntimeError("Respons komentar GitHub bukan daftar")

        page_ids = []
        for comment in page:
            if (
                not isinstance(comment, dict)
                or type(comment.get("id")) is not int
                or comment["id"] <= 0
            ):
                raise RuntimeError("Struktur komentar GitHub tidak valid")
            page_ids.append(comment["id"])

        if len(page_ids) > 1:
            ascending = all(a < b for a, b in zip(page_ids, page_ids[1:]))
            descending = all(a > b for a, b in zip(page_ids, page_ids[1:]))
            if not (ascending or descending):
                raise RuntimeError("Urutan komentar GitHub tidak konsisten")
            page_order = "asc" if ascending else "desc"
            if ordering is not None and ordering != page_order:
                raise RuntimeError("Arah pagination komentar GitHub berubah")
            ordering = page_order
        # A one-item page does not reveal its ordering. During bootstrap,
        # fail closed if more pages exist rather than guessing which end is newest.
        has_next_page = links.get("next", {}).get("url") is not None
        if after_id is None and has_next_page and len(page_ids) < 2:
            raise RuntimeError(
                "Pagination bootstrap GitHub tidak menyediakan halaman terbaru"
            )

        # The observed GitHub endpoint can paginate oldest-to-newest despite
        # direction=desc. Only a positively observed ascending page may jump
        # to rel=last; a descending page is already the newest page.
        if not first_page_seen and ordering == "asc":
            first_page_seen = True
            # With no next page, this is the only page and therefore already
            # contains the newest comments; rel=last is unnecessary.
            if has_next_page:
                last_url = links.get("last", {}).get("url")
                if last_url is None or last_url == url:
                    raise RuntimeError(
                        "Pagination bootstrap GitHub tidak menyediakan halaman terbaru"
                    )
                if not _is_trusted_pagination_url(last_url):
                    raise RuntimeError("URL pagination GitHub tidak tepercaya")
                url = last_url
                params = None
                reverse_pages = True
                previous_page_min = None
                continue
        first_page_seen = True

        if reverse_pages and page_ids:
            page_min = min(page_ids)
            page_max = max(page_ids)
            if previous_page_min is not None and page_max >= previous_page_min:
                raise RuntimeError("Urutan pagination balik komentar GitHub tidak valid")
            previous_page_min = page_min
        elif not reverse_pages:
            for comment_id in page_ids:
                if previous_id is not None:
                    if ordering == "asc" and comment_id <= previous_id:
                        raise RuntimeError("Urutan pagination komentar GitHub tidak valid")
                    if ordering == "desc" and comment_id >= previous_id:
                        raise RuntimeError("Urutan pagination komentar GitHub tidak valid")
                previous_id = comment_id

        reached_cursor = False
        for comment in page:
            comment_id = comment["id"]
            body = comment.get("body")
            if not isinstance(body, str):
                raise RuntimeError("Isi komentar GitHub tidak valid")
            if len(body.encode("utf-8")) > max_body_bytes:
                raise RuntimeError("Komentar GitHub melebihi batas ukuran")
            if after_id is None or comment_id > after_id:
                result.append(comment)
                if len(result) > max_comments:
                    raise RuntimeError("Jumlah komentar baru GitHub melebihi batas")
            else:
                reached_cursor = True

        if after_id is None:
            break
        # In forward ascending mode, the cursor may be on an early page;
        # continue through rel=next to collect every newer page. Stop at the
        # cursor only when walking backward (or when pages are descending).
        if reached_cursor and (reverse_pages or ordering == "desc"):
            break

        relation = "prev" if reverse_pages else "next"
        page_url = links.get(relation, {}).get("url")
        if page_url is None:
            break
        if not _is_trusted_pagination_url(page_url):
            raise RuntimeError("URL pagination GitHub tidak tepercaya")
        url = page_url
        params = None

    return sorted(result, key=lambda x: x["id"])

def bootstrap_cursor(comments):
    """Start at the newest existing comment so activation never replays history.

    The first poll is an activation boundary, not a backlog replay. Only comments
    created after this cursor may become commands for the newly started monitor.
    """
    if not isinstance(comments, list):
        raise ValueError("Daftar komentar bootstrap tidak valid")
    if not comments:
        return 0
    ids = [item.get("id") for item in comments if isinstance(item, dict)]
    if len(ids) != len(comments) or any(type(value) is not int or value <= 0 for value in ids):
        raise ValueError("ID komentar bootstrap tidak valid")
    return max(ids)


def _bounded_report_body(message, delivery_marker, source_id, task_id):
    """Keep identity markers intact and cap UTF-8 bytes with an explicit truncation notice."""
    prefix = (
        f"GROK-DELIVERY-ID: {delivery_marker}\n"
        f"SOURCE_COMMENT_ID: {source_id}\n"
        f"TASK_ID: {task_id}\n"
    )
    if not isinstance(message, str):
        raise ValueError("Isi laporan harus berupa teks")
    body = prefix + message
    if len(body.encode("utf-8")) <= 60000:
        return body

    suffix = "\n\n[REPORT TRUNCATED: batas 60000 byte UTF-8 tercapai; hasil lengkap tetap tersimpan di ledger lokal.]"
    available = 60000 - len((prefix + suffix).encode("utf-8"))
    if available < 0:
        raise ValueError("Header laporan melebihi batas ukuran")
    excerpt = message.encode("utf-8")[:available].decode("utf-8", errors="ignore")
    return prefix + excerpt + suffix


def report(message, delivery_marker, source_id, task_id):
    url = f"{BASE}/repos/{REPO}/issues/{ISSUE}/comments"
    body = _bounded_report_body(message, delivery_marker, source_id, task_id)
    r = requests.post(
        url, headers=_github_headers(),
        json={"body": body}, timeout=20,
        allow_redirects=False,
    )
    if 300 <= r.status_code < 400:
        raise RuntimeError("Pengalihan HTTP laporan GitHub tidak diizinkan")
    r.raise_for_status()
    if r.status_code != 201:
        raise RuntimeError("Respons pembuatan komentar GitHub bukan HTTP 201")
    try:
        created = r.json()
    except (ValueError, requests.exceptions.JSONDecodeError) as exc:
        raise RuntimeError("Respons pembuatan komentar GitHub bukan JSON valid") from exc

    expected_body = body
    if (
        not isinstance(created, dict)
        or type(created.get("id")) is not int
        or created["id"] <= 0
        or created.get("body") != expected_body
        or not isinstance(created.get("user"), dict)
        or created["user"].get("login") != "hambasahayasejagat-netizen"
        or f"GROK-DELIVERY-ID: {delivery_marker}" not in created["body"].splitlines()
        or f"SOURCE_COMMENT_ID: {source_id}" not in created["body"].splitlines()
        or f"TASK_ID: {task_id}" not in created["body"].splitlines()
    ):
        raise RuntimeError("Respons komentar GitHub tidak cocok dengan laporan yang dikirim")
    log(f"Laporan terverifikasi di GitHub (comment_id={created['id']})")

INITIAL_ALLOWED_ACTIONS = frozenset({"health_check", "workspace", "isolated_task"})
INITIAL_ALLOWED_WORKSPACE_OPERATIONS = frozenset({"list", "read", "hash", "search"})


def handle(payload, ledger_context=None):
    if not isinstance(payload, dict):
        return "DITOLAK: format perintah tidak valid"

    task_id = payload.get("id")
    if not isinstance(task_id, str) or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,100}", task_id
    ):
        return "DITOLAK: ID tugas tidak valid"

    action = payload.get("action")
    if not isinstance(action, str):
        return f"ID: {task_id}\nDITOLAK: tindakan tidak valid"

    if action not in INITIAL_ALLOWED_ACTIONS:
        return f"ID: {task_id}\nDITOLAK: tindakan di luar protokol read-only awal"
    if action == "workspace" and payload.get("operation") not in INITIAL_ALLOWED_WORKSPACE_OPERATIONS:
        return f"ID: {task_id}\nDITOLAK: operasi workspace di luar protokol read-only awal"

    if action == "isolated_task":
        source_comment_id = (
            ledger_context.get("comment_id")
            if isinstance(ledger_context, dict) else None
        )
        try:
            dispatched = bridge_v3_runner.dispatch_task(
                payload, source_comment_id, _github_headers
            )
            encoded = json.dumps(dispatched, ensure_ascii=False, separators=(",", ":"))
            return (
                f"ID: {task_id}\nRUNNER: DISPATCHED\n"
                "RESULT_PENDING: laporan hasil runner akan dikirim terpisah ke Issue #112\n"
                f"DISPATCH_JSON: {encoded}"
            )
        except bridge_v3_runner.RunnerDispatchError as exc:
            return f"ID: {task_id}\nDITOLAK: isolated runner: {exc}"

    if action == "health_check":
        return _health_check_result(task_id)
    if action == "workspace":
        try:
            result = bridge_v3_workspace.handle_workspace(payload, _workspace_root())
            encoded_result = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
            return f"ID: {task_id}\nWORKSPACE: PASS\nRESULT_JSON: {encoded_result}"
        except (bridge_v3_workspace.WorkspaceError, OSError, ValueError) as exc:
            return f"ID: {task_id}\nDITOLAK: workspace: {type(exc).__name__}: {exc}"

    if action == "apply_update":
        return f"ID: {task_id}\nDITOLAK: apply_update belum tersedia pada Bridge V3 candidate"

    if action == "project_status":
        try:
            result = bridge_v3_workspace.git_status(ROOT)
        except (bridge_v3_workspace.WorkspaceError, OSError, subprocess.SubprocessError) as exc:
            return f"ID: {task_id}\nPROJECT_STATUS: ERROR: {type(exc).__name__}: {exc}"
        encoded_result = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
        return f"ID: {task_id}\nPROJECT_STATUS_JSON: {encoded_result}"

    if action == "read_file":
        name = payload.get("filename")
        if not isinstance(name, str) or name not in ALLOWED_FILES:
            return f"ID: {task_id}\nDITOLAK: file tidak diizinkan"
        try:
            raw = _read_bounded_regular_file(ROOT / name)
        except FileNotFoundError:
            return f"ID: {task_id}\nFILE: tidak ditemukan"
        except ValueError:
            return f"ID: {task_id}\nDITOLAK: target file tidak valid atau terlalu besar"
        content = raw.decode("utf-8")
        offset = payload.get("offset", 0)
        if type(offset) is not int or not 0 <= offset <= len(content):
            return f"ID: {task_id}\nDITOLAK: offset tidak valid"
        excerpt = content[offset:offset + 8000]
        return (
            f"ID: {task_id}\nFILE: {name}\n"
            f"TOTAL: {len(content)}\nBERIKUTNYA: {offset + len(excerpt)}\n"
            f"ISI:\n{excerpt}"
        )

    if action == "python_syntax":
        name = payload.get("filename")
        if not isinstance(name, str) or name not in ALLOWED_FILES or not name.endswith(".py"):
            return f"ID: {task_id}\nDITOLAK: file Python tidak diizinkan"
        try:
            raw = _read_bounded_regular_file(ROOT / name)
        except FileNotFoundError:
            return f"ID: {task_id}\nFILE: tidak ditemukan"
        except ValueError:
            return f"ID: {task_id}\nDITOLAK: target file tidak valid atau terlalu besar"
        source = raw.decode("utf-8")
        compile(source, name, "exec")
        return f"ID: {task_id}\nPYTHON_SYNTAX: PASS\nFILE: {name}"

    return f"ID: {task_id}\nDITOLAK: tindakan tidak dikenal"




def classify_result(action, result):
    if not isinstance(result, str):
        return "NEEDS_REVIEW"

    lines = result.splitlines()

    # Only the protocol header can carry control markers. Payloads such as
    # file contents or git output are untrusted and may contain these strings.
    if len(lines) > 1 and lines[1].startswith("DITOLAK:"):
        return "REJECTED"

    id_lines = [line for line in lines[:1] if line.startswith("ID: ")]
    if len(id_lines) != 1 or not id_lines[0][4:].strip():
        return "NEEDS_REVIEW"

    if action == "workspace":
        markers = [line for line in lines if line == "WORKSPACE: PASS"]
        payload_lines = [line for line in lines if line.startswith("RESULT_JSON: ")]
        if len(markers) == 1 and len(payload_lines) == 1:
            try:
                value = json.loads(payload_lines[0][13:])
            except (ValueError, TypeError):
                return "NEEDS_REVIEW"
            if not isinstance(value, dict):
                return "NEEDS_REVIEW"
            process_fields = {"exit_code", "timed_out", "process_reaped"}
            present_fields = process_fields.intersection(value)
            if present_fields:
                if present_fields != process_fields:
                    return "NEEDS_REVIEW"
                if (
                    type(value["exit_code"]) is not int
                    or value["exit_code"] != 0
                    or value["timed_out"] is not False
                    or value["process_reaped"] is not True
                ):
                    return "NEEDS_REVIEW"
            return "SUCCEEDED"
        return "NEEDS_REVIEW"

    if action == "isolated_task":
        markers = [line for line in lines if line == "RUNNER: DISPATCHED"]
        pending = [line for line in lines if line.startswith("RESULT_PENDING: ")]
        payloads = [line for line in lines if line.startswith("DISPATCH_JSON: ")]
        if len(markers) == len(pending) == len(payloads) == 1:
            try:
                value = json.loads(payloads[0][len("DISPATCH_JSON: "):])
            except (ValueError, TypeError):
                return "NEEDS_REVIEW"
            if (
                isinstance(value, dict)
                and value.get("status") == "DISPATCHED"
                and value.get("task_id") == lines[0][4:]
            ):
                return "SUCCEEDED"
        return "NEEDS_REVIEW"

    if action == "health_check":
        health_lines = [
            line for line in lines
            if line.startswith("HEALTH:")
        ]
        if len(health_lines) == 1 and health_lines[0] == "HEALTH: HEALTHY":
            return "SUCCEEDED"
        return "NEEDS_REVIEW"

    if action == "read_file":
        if "FILE: tidak ditemukan" in lines:
            return "NEEDS_REVIEW"

        file_lines = [x for x in lines if x.startswith("FILE: ")]
        total_lines = [x for x in lines if x.startswith("TOTAL: ")]
        next_lines = [x for x in lines if x.startswith("BERIKUTNYA: ")]
        isi_indices = [i for i, x in enumerate(lines) if x == "ISI:"]

        if not (
            len(file_lines) == 1
            and file_lines[0][6:].strip()
            and len(total_lines) == 1
            and len(next_lines) == 1
            and len(isi_indices) == 1
        ):
            return "NEEDS_REVIEW"

        try:
            total = int(total_lines[0][7:].strip())
            next_offset = int(next_lines[0][12:].strip())
        except ValueError:
            return "NEEDS_REVIEW"

        if total < 0 or next_offset < 0 or next_offset > total:
            return "NEEDS_REVIEW"

        if isi_indices[0] < max(
            lines.index(file_lines[0]),
            lines.index(total_lines[0]),
            lines.index(next_lines[0])
        ):
            return "NEEDS_REVIEW"

        return "SUCCEEDED"

    if action == "python_syntax":
        markers = [
            line for line in lines
            if line.startswith("PYTHON_SYNTAX:")
        ]
        file_lines = [line for line in lines if line.startswith("FILE: ")]

        if (
            len(markers) == 1
            and markers[0] == "PYTHON_SYNTAX: PASS"
            and len(file_lines) == 1
            and bool(file_lines[0][6:].strip())
        ):
            return "SUCCEEDED"
        return "NEEDS_REVIEW"

    if action == "project_status":
        payloads = [
            line for line in lines
            if line.startswith("PROJECT_STATUS_JSON: ")
        ]
        if len(payloads) != 1 or len(lines) != 2:
            return "NEEDS_REVIEW"
        try:
            value = json.loads(payloads[0][len("PROJECT_STATUS_JSON: "):])
        except (ValueError, TypeError):
            return "NEEDS_REVIEW"
        if not isinstance(value, dict):
            return "NEEDS_REVIEW"
        return (
            "SUCCEEDED"
            if (
                type(value.get("exit_code")) is int
                and value["exit_code"] == 0
                and value.get("timed_out") is False
                and value.get("process_reaped") is True
            )
            else "NEEDS_REVIEW"
        )

    if action == "apply_update":
        results = [line for line in lines if line.startswith("HASIL: ")]
        if len(results) != 1:
            return "NEEDS_REVIEW"
        try:
            data = json.loads(results[0][7:])
        except (ValueError, TypeError):
            return "NEEDS_REVIEW"
        return (
            "SUCCEEDED"
            if isinstance(data, dict) and data.get("status") == "success"
            else "NEEDS_REVIEW"
        )

    return "NEEDS_REVIEW"





def find_existing_report(delivery_marker, source_id, task_id):
    if (
        not isinstance(source_id, str) or not source_id.isascii()
        or not source_id.isdecimal() or source_id.startswith("0")
        or len(source_id) > 20
        or not isinstance(task_id, str) or not task_id or len(task_id) > 100
        or not isinstance(delivery_marker, str)
        or not re.fullmatch(r"[0-9a-f]{64}", delivery_marker)
    ):
        raise RuntimeError("Identitas pencarian laporan tidak valid")
    after_id = int(source_id)
    comments = get_comments(after_id=after_id)
    if not isinstance(comments, list) or len(comments) > 1000:
        raise RuntimeError("Hasil pencarian komentar melewati batas")

    marker_line = f"GROK-DELIVERY-ID: {delivery_marker}"
    source_line = f"SOURCE_COMMENT_ID: {source_id}"
    task_line = f"TASK_ID: {task_id}"
    matches = []
    seen_ids = set()

    for comment in comments:
        if (
            not isinstance(comment, dict)
            or type(comment.get("id")) is not int
            or comment["id"] <= after_id
            or comment["id"] in seen_ids
        ):
            raise RuntimeError("Data komentar pencarian tidak valid atau duplikat")
        seen_ids.add(comment["id"])
        body = comment.get("body")
        if not isinstance(body, str) or len(body.encode("utf-8")) > 65_536:
            raise RuntimeError("Isi komentar pencarian tidak valid atau terlalu besar")
        lines = body.splitlines()
        marker_count = lines.count(marker_line)
        if marker_count:
            author = comment.get("user")
            if (
                marker_count != 1
                or not isinstance(author, dict)
                or author.get("login") != "hambasahayasejagat-netizen"
            ):
                raise RuntimeError("Delivery marker ganda atau berasal dari akun yang tidak tepercaya")
            if lines.count(source_line) != 1 or lines.count(task_line) != 1:
                raise RuntimeError("Konflik identitas delivery marker")
            matches.append(comment)

    if len(matches) > 1:
        raise RuntimeError("Marker laporan ditemukan lebih dari sekali")
    return matches[0] if matches else None


def reconcile_pending_reports(ledger_path):
    """Recover each final pending report independently; retain failed items for retry."""
    pending = bridge_task_ledger.list_pending(ledger_path)

    if not isinstance(pending, list):
        raise RuntimeError("Daftar laporan tertunda tidak valid")

    for index, rec in enumerate(pending):
        try:
            if not isinstance(rec, dict):
                raise RuntimeError("Record laporan tertunda tidak valid")

            cid = rec.get("comment_id")
            task_id = rec.get("task_id")
            result = rec.get("result")

            if (
                not isinstance(cid, str) or not cid.isascii()
                or not cid.isdecimal() or cid.startswith("0")
                or len(cid) > 20
                or not isinstance(task_id, str) or not task_id
                or len(task_id) > 100
                or not isinstance(result, str)
                or rec.get("status") not in (
                    "SUCCEEDED", "REJECTED", "FAILED", "NEEDS_REVIEW"
                )
                or rec.get("report_status") != "PENDING"
            ):
                raise RuntimeError("Isi record laporan tertunda tidak valid")

            marker = hashlib.sha256(
                f"bridge-v3:{cid}:{task_id}".encode("utf-8")
            ).hexdigest()

            existing = find_existing_report(marker, cid, task_id)

            if existing is None:
                report(
                    "GROK-REPORT: BRIDGE-V3\n" + result,
                    marker, cid, task_id
                )

            bridge_task_ledger.mark_reported(
                ledger_path, int(cid), task_id
            )

            confirmed = bridge_task_ledger.get(ledger_path, int(cid))
            if (
                not isinstance(confirmed, dict)
                or confirmed.get("report_status") != "SENT"
            ):
                raise RuntimeError("Status laporan belum terkonfirmasi")

        except bridge_task_ledger.LockTimeoutError:
            # A bounded lock timeout is a monitor-level stop condition, not a
            # per-record delivery failure.
            raise
        except Exception as exc:
            # Keep the ledger item PENDING. A bad or temporarily unavailable
            # report must not prevent later pending items or new comments
            # from being processed; the next reconciliation retries it.
            log(
                f"Rekonsiliasi laporan tertunda indeks {index} gagal; "
                f"tetap PENDING untuk dicoba ulang ({type(exc).__name__})."
            )
            continue



@contextlib.contextmanager
def _monitor_instance_lock(path):
    """Hold an exclusive nonblocking process lock for the monitor lifetime."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise RuntimeError("File pengunci monitor bukan file biasa")
        os.fchmod(fd, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Monitor lain sudah berjalan") from exc
        yield
    finally:
        os.close(fd)



def _is_quarantinable_ledger_admission_error(exc):
    """Recognize expected per-comment ledger conflicts/capacity failures."""
    return (
        isinstance(exc, ValueError)
        and str(exc) in {
            "ID tugas sudah terikat ke komentar GitHub lain",
            "ID komentar sudah terikat ke tugas lain",
            "Ledger penuh; perlu retensi terencana",
            "Ukuran ledger melewati batas",
        }
    )


def _report_unledgered_needs_review(cid, task_id, action, error):
    """Persist quarantine locally; never wait for the external report sink."""
    spool_path = ROOT / "bridge_v3_quarantine_spool.json"
    item = bridge_v3_quarantine_spool.enqueue(
        spool_path, cid, task_id, action, str(error)[:500]
    )
    log(
        f"Komentar {cid} tersimpan pada quarantine spool "
        f"(spool_id={item['spool_id'][:12]}); laporan eksternal tertunda."
    )
    return True


def reconcile_quarantine_spool():
    """Retry external quarantine reports independently of the command cursor."""
    spool_path = ROOT / "bridge_v3_quarantine_spool.json"
    try:
        due = bridge_v3_quarantine_spool.list_due(spool_path)
    except FileNotFoundError:
        return
    for item in due:
        try:
            cid = item["comment_id"]
            task_id = item["task_id"]
            marker = item["spool_id"]
            existing = find_existing_report(marker, cid, task_id)
            if existing is None:
                report(
                    "GROK-REPORT: BRIDGE-V3\n"
                    f"ID: {task_id}\nSTATUS: NEEDS_REVIEW\n"
                    f"ACTION: {item['action']}\n"
                    "DETAIL: Perintah ditolak dan tersimpan dalam karantina lokal.\n"
                    f"REASON: {item['reason']}\nSPOOL_ID: {marker}",
                    marker, cid, task_id,
                )
            bridge_v3_quarantine_spool.mark_delivered(spool_path, marker)
        except bridge_v3_quarantine_spool.SpoolLockTimeout:
            # Do not hide a bounded lock timeout as an ordinary delivery error.
            raise
        except Exception as exc:
            try:
                failed_item = bridge_v3_quarantine_spool.mark_failed(
                    spool_path, item["spool_id"]
                )
                if failed_item.get("retry_exhausted"):
                    log(
                        f"Laporan karantina {failed_item['spool_id'][:12]} "
                        "mencapai batas retry; perlu pemeriksaan manual."
                    )
            except bridge_v3_quarantine_spool.SpoolLockTimeout:
                raise
            except Exception as spool_exc:
                log(f"Gagal memperbarui retry spool: {type(spool_exc).__name__}")
            log(f"Retry laporan karantina tertunda: {type(exc).__name__}")


def _is_owner_command(comment):
    """Recognize commands only from the configured owner; malformed authors are untrusted."""
    if not isinstance(comment, dict):
        return False
    body = comment.get("body")
    author_data = comment.get("user")
    return (
        isinstance(body, str)
        and body.startswith("GROK-CMD:")
        and isinstance(author_data, dict)
        and author_data.get("login") == "hambasahayasejagat-netizen"
    )


def _monitor_loop():
    ledger_path = ROOT / "bridge_v3_task_ledger.json"
    _write_health("STARTING", None)

    # Recovery and cursor bootstrap retry on transient network/server errors.
    # The exclusive instance lock is already held before stale RUNNING tasks are recovered.
    bridge_task_ledger.recover_running(ledger_path)
    # Invalid ledger/comment data still fails closed and is not silently skipped.
    while True:
        try:
            reconcile_pending_reports(ledger_path)
            reconcile_quarantine_spool()

            if STATE.exists() or STATE.is_symlink():
                last_id = _read_cursor(STATE)
            else:
                initial_comments = get_comments()
                if not isinstance(initial_comments, list):
                    raise RuntimeError("Daftar komentar awal tidak valid")
                last_id = bootstrap_cursor(initial_comments)
                _save_cursor(STATE, last_id)
            _write_health("HEALTHY", True, last_comment_id=last_id)
            break
        except requests.RequestException as exc:
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
            transient = (
                isinstance(exc, (requests.ConnectionError, requests.Timeout))
                or status_code in (408, 425, 429)
                or (isinstance(status_code, int) and status_code >= 500)
            )
            if not transient:
                raise
            _write_health("DEGRADED", False, "BOOTSTRAP_NETWORK_ERROR")
            log(
                f"Gangguan sementara saat bootstrap: {type(exc).__name__}; "
                "akan mencoba lagi."
            )
            time.sleep(INTERVAL)

    log("=== GROK BRIDGE V3 CANDIDATE ===")
    log(f"Polling GitHub setiap {INTERVAL} detik")

    while True:
        try:
            reconcile_pending_reports(ledger_path)
            reconcile_quarantine_spool()
            comments = get_comments(after_id=last_id)
            if not isinstance(comments, list):
                raise RuntimeError("Daftar komentar baru tidak valid")
            _write_health("HEALTHY", True, last_comment_id=last_id)

            for c in comments:
                if not isinstance(c, dict) or type(c.get("id")) is not int:
                    raise RuntimeError("Struktur komentar tidak valid")

                cid = c["id"]
                if cid <= last_id:
                    continue

                body = c.get("body")
                if not isinstance(body, str):
                    raise RuntimeError("Isi komentar tidak valid")

                is_command = _is_owner_command(c)

                if not is_command:
                    last_id = cid
                    _save_cursor(STATE, last_id)
                    continue

                task_id = f"invalid-comment-{cid}"
                action = "invalid"
                payload = None

                try:
                    parsed = json.loads(
                        body[len("GROK-CMD:"):].strip(),
                        object_pairs_hook=_reject_duplicate_json_keys,
                        parse_constant=_reject_json_constant,
                    )
                    if isinstance(parsed, dict):
                        payload = parsed
                        raw_id = parsed.get("id")
                        raw_action = parsed.get("action")
                        if isinstance(raw_id, str) and re.fullmatch(
                            r"[A-Za-z0-9_-]{1,100}", raw_id
                        ):
                            task_id = raw_id
                        if isinstance(raw_action, str) and re.fullmatch(
                            r"[a-z_]{1,64}", raw_action
                        ):
                            action = raw_action
                        if not (
                            isinstance(raw_id, str)
                            and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", raw_id)
                            and isinstance(raw_action, str)
                            and re.fullmatch(r"[a-z_]{1,64}", raw_action)
                        ):
                            # Reject malformed identifiers before calling any handler.
                            payload = None
                except Exception:
                    payload = None

                try:
                    started = bridge_task_ledger.begin(
                        ledger_path, cid, task_id, action
                    )
                except ValueError as exc:
                    if not _is_quarantinable_ledger_admission_error(exc):
                        raise
                    # A duplicate task ID or exhausted ledger must not pin
                    # the global cursor. Quarantine as NEEDS_REVIEW, never run
                    # the rejected command, then continue with the next comment.
                    # Durable local quarantine is the cursor gate. External
                    # GitHub reporting is retried independently and cannot pin
                    # later commands behind a network outage.
                    _report_unledgered_needs_review(cid, task_id, action, exc)
                    last_id = cid
                    _save_cursor(STATE, last_id)
                    continue

                record = started["record"]

                # Eksekusi hanya untuk record baru yang masih RUNNING.
                if record["status"] == "RUNNING":
                    if not started["created"]:
                        prior_update = record.get("update")
                        update_detail = ""
                        if action == "apply_update" and isinstance(prior_update, dict):
                            update_detail = (
                                "\nUPDATE_RECOVERY: periksa manual file "
                                f"{prior_update.get('filename')} "
                                f"OLD_SHA256={prior_update.get('old_sha256')} "
                                f"NEW_SHA256={prior_update.get('new_sha256')} "
                                f"PHASE={record.get('phase', 'PREPARED')}"
                            )
                        result = (
                            f"ID: {task_id}\n"
                            "STATUS: NEEDS_REVIEW\n"
                            "DETAIL: Eksekusi sebelumnya terputus; "
                            "tidak dijalankan ulang otomatis."
                            + update_detail
                        )
                        bridge_task_ledger.mark_needs_review(
                            ledger_path, cid, task_id, result
                        )
                    else:
                        try:
                            if payload is None:
                                result = (
                                    f"ID: {task_id}\n"
                                    "DITOLAK: JSON perintah tidak valid"
                                )
                            else:
                                result = handle(payload, {
                                    "ledger_path": ledger_path,
                                    "comment_id": cid,
                                })

                            status = classify_result(action, result)
                            bridge_task_ledger.complete(
                                ledger_path, cid, task_id, status, result
                            )
                        except bridge_task_ledger.LockTimeoutError:
                            # A bounded ledger lock timeout is a monitor-level
                            # stop condition. Never downgrade it to NEEDS_REVIEW.
                            raise
                        except Exception as exc:
                            result = (
                                f"ID: {task_id}\n"
                                "STATUS: NEEDS_REVIEW\n"
                                f"DETAIL: {type(exc).__name__}: {exc}"
                            )
                            bridge_task_ledger.mark_needs_review(
                                ledger_path, cid, task_id, result
                            )

                # Rekonsiliasi berjalan terpisah dari status eksekusi.
                record = bridge_task_ledger.get(ledger_path, cid)
                if not isinstance(record, dict):
                    raise RuntimeError("Record ledger tidak ditemukan")

                if record.get("status") not in (
                    "SUCCEEDED", "REJECTED", "FAILED", "NEEDS_REVIEW"
                ):
                    raise RuntimeError("Status tugas belum final")

                report_status = record.get("report_status")
                if report_status == "PENDING":
                    delivery_marker = hashlib.sha256(
                        f"bridge-v3:{cid}:{task_id}".encode("utf-8")
                    ).hexdigest()

                    existing = find_existing_report(
                        delivery_marker, str(cid), task_id
                    )

                    if existing is None:
                        report(
                            "GROK-REPORT: BRIDGE-V3\n" + record["result"],
                            delivery_marker, str(cid), task_id
                        )

                    bridge_task_ledger.mark_reported(
                        ledger_path, cid, task_id
                    )

                    record = bridge_task_ledger.get(ledger_path, cid)
                    if not isinstance(record, dict) or (
                        record.get("report_status") != "SENT"
                    ):
                        raise RuntimeError(
                            "Status pengiriman belum terkonfirmasi"
                        )

                elif report_status != "SENT":
                    raise RuntimeError("Status laporan ledger tidak dikenal")

                # Cursor hanya maju setelah laporan terkonfirmasi SENT.
                last_id = cid
                _save_cursor(STATE, last_id)

            log("Pemeriksaan komentar selesai")

        except bridge_task_ledger.LockTimeoutError as exc:
            _write_health("STOPPED", False, "LEDGER_LOCK_TIMEOUT", last_id)
            log(f"Ledger lock timeout; monitor dihentikan secara fail-bounded: {exc}")
            raise
        except bridge_v3_quarantine_spool.SpoolLockTimeout as exc:
            _write_health("STOPPED", False, "QUARANTINE_LOCK_TIMEOUT", last_id)
            log(f"Quarantine spool lock timeout; monitor dihentikan secara fail-bounded: {exc}")
            raise
        except requests.RequestException as exc:
            _write_health("DEGRADED", False, "NETWORK_ERROR", last_id)
            log(f"Gangguan jaringan: {type(exc).__name__}")
        except Exception as exc:
            _write_health("DEGRADED", False, "MONITOR_ERROR", last_id)
            log(f"Kesalahan monitor: {type(exc).__name__}")

        time.sleep(INTERVAL)

def monitor():
    with _monitor_instance_lock(ROOT / ".bridge-v3-monitor.lock"):
        _monitor_loop()


if __name__ == "__main__":
    def _terminate_cleanly(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _terminate_cleanly)
    try:
        monitor()
    except KeyboardInterrupt:
        _write_health("STOPPED", False, "INTERRUPTED")
        log("Bridge V3 candidate dihentikan dengan aman.")
    except bridge_task_ledger.LockTimeoutError as exc:
        log(f"Bridge V3 candidate dihentikan karena ledger lock timeout: {exc}")
    except bridge_v3_quarantine_spool.SpoolLockTimeout as exc:
        log(f"Bridge V3 candidate dihentikan karena quarantine spool lock timeout: {exc}")


