import os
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
import bridge_update
import bridge_approval
from bridge_runtime_diagnostic import runtime_preflight
import bridge_task_ledger_stage68B_candidate as bridge_task_ledger
import base64
import hashlib

BASE = "https://api.github.com"
REPO = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
ISSUE = 1
TRUSTED_GITHUB_LOGIN = "hambasahayasejagat-netizen"
TRUSTED_GITHUB_USER_ID = 366860106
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
STATE = ROOT / "bridge_last_comment.txt"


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

token = os.getenv("GITHUB_TOKEN") or dotenv_values(ROOT / ".env").get("GITHUB_TOKEN")
if not token:
    raise RuntimeError("GITHUB_TOKEN tidak ditemukan")

HEADERS = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28"
}

def _is_trusted_pagination_url(value):
    """Accept only HTTPS pagination URLs hosted by the GitHub API."""
    if not isinstance(value, str) or len(value) > 2048:
        return False
    try:
        parsed = urlsplit(value)
        return (
            parsed.scheme == "https"
            and parsed.hostname == "api.github.com"
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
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
            url, headers=HEADERS, params=params, timeout=20,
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
            page = json.loads(b"".join(page_chunks).decode("utf-8"))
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
        elif page_ids and ordering is None:
            ordering = "desc"

        # The observed GitHub endpoint can paginate oldest-to-newest despite
        # direction=desc. Discover rel=last once, then walk backward efficiently.
        if (
            after_id is not None
            and not first_page_seen
            and ordering == "asc"
        ):
            first_page_seen = True
            last_url = links.get("last", {}).get("url")
            if last_url is not None and last_url != url:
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
    """Start immediately before the oldest item in the fetched page.

    This lets the first poll process commands already present at startup instead
    of silently treating the entire newest page as previously consumed.
    """
    if not isinstance(comments, list):
        raise ValueError("Daftar komentar bootstrap tidak valid")
    if not comments:
        return 0
    ids = [item.get("id") for item in comments if isinstance(item, dict)]
    if len(ids) != len(comments) or any(type(value) is not int or value <= 0 for value in ids):
        raise ValueError("ID komentar bootstrap tidak valid")
    return min(ids) - 1


def report(message, delivery_marker, source_id, task_id):
    url = f"{BASE}/repos/{REPO}/issues/{ISSUE}/comments"
    body = (
        f"GROK-DELIVERY-ID: {delivery_marker}\n"
        f"SOURCE_COMMENT_ID: {source_id}\n"
        f"TASK_ID: {task_id}\n"
        + message
    )
    r = requests.post(
        url, headers=HEADERS,
        json={"body": body[:60000]}, timeout=20,
        allow_redirects=False,
    )
    if 300 <= r.status_code < 400:
        raise RuntimeError("Pengalihan HTTP laporan GitHub tidak diizinkan")
    r.raise_for_status()
    log(f"Laporan berhasil dikirim ke GitHub (HTTP {r.status_code})")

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

    if action == "health_check":
        return f"ID: {task_id}\nSTATUS: Bridge V2 aktif"

    if action == "runtime_preflight":
        return runtime_preflight(task_id)

    if action == "project_status":
        r = subprocess.run(
            ["git", "-C", str(ROOT), "status", "--short", "--branch"],
            capture_output=True, text=True, timeout=15
        )
        return f"ID: {task_id}\nEXIT: {r.returncode}\n{r.stdout}\n{r.stderr}"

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

    if action == "apply_update_from_github":
        filename = payload.get("filename")
        source_ref = payload.get("ref")
        expected = payload.get("expected_sha256")
        expected_new = payload.get("new_sha256")
        expected_blob = payload.get("expected_blob_sha")

        if filename != "app.py" or filename not in bridge_update.ALLOWED_FILES:
            return f"ID: {task_id}\nDITOLAK: file sumber tidak diizinkan"
        if not isinstance(source_ref, str) or not re.fullmatch(r"[0-9a-f]{40}", source_ref):
            return f"ID: {task_id}\nDITOLAK: ref GitHub harus berupa commit SHA"
        if any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value)
               for value in (expected, expected_new)):
            return f"ID: {task_id}\nDITOLAK: SHA-256 tidak valid"
        if not isinstance(expected_blob, str) or not re.fullmatch(r"[0-9a-f]{40}", expected_blob):
            return f"ID: {task_id}\nDITOLAK: Git blob SHA tidak valid"
        if (
            not isinstance(ledger_context, dict)
            or not isinstance(ledger_context.get("ledger_path"), Path)
            or type(ledger_context.get("comment_id")) is not int
        ):
            return f"ID: {task_id}\nDITOLAK: konteks ledger pembaruan tidak tersedia"

        author_id = ledger_context.get("author_id")
        if type(author_id) is not int or author_id != TRUSTED_GITHUB_USER_ID:
            return f"ID: {task_id}\nDITOLAK: otorisasi pemilik repo tidak valid"

        target = ROOT / filename
        try:
            old_data, _ = bridge_update._read_regular_file(target)
        except (OSError, ValueError):
            return f"ID: {task_id}\nDITOLAK: file target tidak valid atau terlalu besar"
        old_hash = hashlib.sha256(old_data).hexdigest()
        if old_hash != expected:
            return f"ID: {task_id}\nDITOLAK: SHA-256 file lama tidak cocok"

        url = f"{BASE}/repos/{REPO}/contents/{filename}"
        try:
            response = requests.get(
                url,
                headers=HEADERS,
                params={"ref": source_ref},
                timeout=30,
                allow_redirects=False,
            )
            if 300 <= response.status_code < 400:
                return f"ID: {task_id}\nDITOLAK: pengalihan GitHub tidak diizinkan"
            response.raise_for_status()
            source = response.json()
        except (requests.RequestException, ValueError, TypeError):
            return f"ID: {task_id}\nDITOLAK: sumber GitHub tidak dapat diverifikasi"

        if (
            not isinstance(source, dict)
            or source.get("type") != "file"
            or source.get("path") != filename
            or source.get("sha") != expected_blob
            or source.get("encoding") != "base64"
            or type(source.get("size")) is not int
            or source["size"] > bridge_update.MAX_SIZE
            or not isinstance(source.get("content"), str)
            or len(source["content"]) > 266668
        ):
            return f"ID: {task_id}\nDITOLAK: metadata sumber GitHub tidak cocok"

        try:
            encoded = "".join(source["content"].split())
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            return f"ID: {task_id}\nDITOLAK: konten GitHub bukan Base64 valid"

        if len(content) != source["size"] or hashlib.sha256(content).hexdigest() != expected_new:
            return f"ID: {task_id}\nDITOLAK: hash konten GitHub tidak cocok"

        bridge_task_ledger.prepare_update(
            ledger_context["ledger_path"],
            ledger_context["comment_id"],
            task_id,
            filename,
            old_hash,
            expected_new,
        )
        bridge_task_ledger.set_phase(
            ledger_context["ledger_path"],
            ledger_context["comment_id"],
            task_id,
            "APPROVAL_CONSUMED",
        )
        result = bridge_update.apply_update(
            filename, base64.b64encode(content).decode("ascii"), expected
        )
        bridge_task_ledger.set_phase(
            ledger_context["ledger_path"],
            ledger_context["comment_id"],
            task_id,
            "UPDATE_APPLIED",
        )
        return f"ID: {task_id}\nHASIL: {json.dumps(result)}"

    if action == "apply_update":
        filename = payload.get("filename")
        encoded = payload.get("content_base64")
        expected = payload.get("expected_sha256")

        if not isinstance(filename, str) or filename not in bridge_update.ALLOWED_FILES:
            return f"ID: {task_id}\nDITOLAK: file tidak diizinkan"

        if not isinstance(encoded, str):
            return f"ID: {task_id}\nDITOLAK: konten tidak valid"

        if not isinstance(expected, str) or not re.fullmatch(
            r"[0-9a-f]{64}", expected
        ):
            return f"ID: {task_id}\nDITOLAK: SHA-256 tidak valid"

        if len(encoded) > 266668:
            return f"ID: {task_id}\nDITOLAK: konten terlalu besar"

        try:
            content = base64.b64decode(encoded, validate=True)
        except Exception:
            return f"ID: {task_id}\nDITOLAK: Base64 tidak valid"

        if len(content) > bridge_update.MAX_SIZE:
            return f"ID: {task_id}\nDITOLAK: konten terlalu besar"

        new_hash = hashlib.sha256(content).hexdigest()

        if (
            not isinstance(ledger_context, dict)
            or not isinstance(ledger_context.get("ledger_path"), Path)
            or type(ledger_context.get("comment_id")) is not int
        ):
            return f"ID: {task_id}\nDITOLAK: konteks ledger pembaruan tidak tersedia"

        target = ROOT / filename
        try:
            old_data, _ = bridge_update._read_regular_file(target)
        except (OSError, ValueError):
            return f"ID: {task_id}\nDITOLAK: file target tidak valid atau terlalu besar"

        old_hash = hashlib.sha256(old_data).hexdigest()
        if old_hash != expected:
            return f"ID: {task_id}\nDITOLAK: SHA-256 file lama tidak cocok"

        bridge_task_ledger.prepare_update(
            ledger_context["ledger_path"],
            ledger_context["comment_id"],
            task_id,
            filename,
            old_hash,
            new_hash,
        )

        author_id = ledger_context.get("author_id")
        owner_authorized = (
            type(author_id) is int
            and author_id == TRUSTED_GITHUB_USER_ID
        )
        approved = owner_authorized or bridge_approval.consume(
            task_id, ledger_context["comment_id"], filename, expected, new_hash
        )

        if not approved:
            return f"ID: {task_id}\nDITOLAK: otorisasi pemilik repo tidak valid"

        bridge_task_ledger.set_phase(
            ledger_context["ledger_path"],
            ledger_context["comment_id"],
            task_id,
"APPROVAL_CONSUMED",
        )
        result = bridge_update.apply_update(filename, encoded, expected)
        bridge_task_ledger.set_phase(
            ledger_context["ledger_path"],
            ledger_context["comment_id"],
            task_id,
            "UPDATE_APPLIED",
        )
        return f"ID: {task_id}\nHASIL: {json.dumps(result)}"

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

    if action == "health_check":
        status_lines = [
            line for line in lines
            if line.startswith("STATUS:")
        ]
        if (
            len(status_lines) == 1
            and status_lines[0] == "STATUS: Bridge V2 aktif"
        ):
            return "SUCCEEDED"
        return "NEEDS_REVIEW"

    if action == "runtime_preflight":
        diagnostic_complete = "DIAGNOSTIC: COMPLETE" in lines
        runtime_passed = "RUNTIME_RESULT: PASS" in lines
        return "SUCCEEDED" if diagnostic_complete and runtime_passed else "NEEDS_REVIEW"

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
        exits = [line for line in lines if line.startswith("EXIT: ")]
        if len(exits) != 1:
            return "NEEDS_REVIEW"
        try:
            code = int(exits[0][6:].strip())
        except ValueError:
            return "NEEDS_REVIEW"
        return "SUCCEEDED" if code == 0 else "NEEDS_REVIEW"

    if action in ("apply_update", "apply_update_from_github"):
        results = [line for line in lines if line.startswith("HASIL: ")]
        if len(results) != 1:
            return "NEEDS_REVIEW"
        try:
            import json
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
    try:
        after_id = int(source_id)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("ID sumber laporan tidak valid") from exc
    comments = get_comments(after_id=after_id)
    if not isinstance(comments, list):
        raise RuntimeError("Hasil pencarian komentar tidak valid")

    marker_line = f"GROK-DELIVERY-ID: {delivery_marker}"
    source_line = f"SOURCE_COMMENT_ID: {source_id}"
    task_line = f"TASK_ID: {task_id}"
    matches = []

    for comment in comments:
        if not isinstance(comment, dict):
            raise RuntimeError("Data komentar tidak valid")
        body = comment.get("body")
        if not isinstance(body, str):
            raise RuntimeError("Isi komentar tidak valid")
        lines = body.splitlines()
        if marker_line in lines:
            author = comment.get("user")
            if (
                not isinstance(author, dict)
                or author.get("login") != "hambasahayasejagat-netizen"
            ):
                raise RuntimeError("Delivery marker berasal dari akun yang tidak tepercaya")
            if source_line not in lines or task_line not in lines:
                raise RuntimeError("Konflik identitas delivery marker")
            matches.append(comment)

    if len(matches) > 1:
        raise RuntimeError("Marker laporan ditemukan lebih dari sekali")
    return matches[0] if matches else None


def reconcile_pending_reports(ledger_path):
    """Recover final pending reports independently of the polling cursor."""
    pending = bridge_task_ledger.list_pending(ledger_path)

    if not isinstance(pending, list):
        raise RuntimeError("Daftar laporan tertunda tidak valid")

    for rec in pending:
        if not isinstance(rec, dict):
            raise RuntimeError("Record laporan tertunda tidak valid")

        cid = rec.get("comment_id")
        task_id = rec.get("task_id")
        result = rec.get("result")

        if (
            not isinstance(cid, str) or not cid.isdigit()
            or not isinstance(task_id, str) or not task_id
            or not isinstance(result, str)
            or rec.get("status") not in (
                "SUCCEEDED", "REJECTED", "FAILED", "NEEDS_REVIEW"
            )
            or rec.get("report_status") != "PENDING"
        ):
            raise RuntimeError("Isi record laporan tertunda tidak valid")

        marker = hashlib.sha256(
            f"bridge-v2:{cid}:{task_id}".encode("utf-8")
        ).hexdigest()

        existing = find_existing_report(marker, cid, task_id)

        if existing is None:
            report(
                "GROK-REPORT: BRIDGE-V2\n" + result,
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


def _monitor_loop():
    ledger_path = ROOT / "bridge_task_ledger.json"

    # Recovery and cursor bootstrap retry on transient network/server errors.
    # The exclusive instance lock is already held before stale RUNNING tasks are recovered.
    bridge_task_ledger.recover_running(ledger_path)
    # Invalid ledger/comment data still fails closed and is not silently skipped.
    while True:
        try:
            reconcile_pending_reports(ledger_path)

            if STATE.exists() or STATE.is_symlink():
                last_id = _read_cursor(STATE)
            else:
                initial_comments = get_comments()
                if not isinstance(initial_comments, list):
                    raise RuntimeError("Daftar komentar awal tidak valid")
                last_id = bootstrap_cursor(initial_comments)
                _save_cursor(STATE, last_id)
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
            log(
                f"Gangguan sementara saat bootstrap: {type(exc).__name__}; "
                "akan mencoba lagi."
            )
            time.sleep(INTERVAL)

    log("=== GROK BRIDGE V2 ===")
    log(f"Polling GitHub setiap {INTERVAL} detik")

    while True:
        try:
            reconcile_pending_reports(ledger_path)
            comments = get_comments(after_id=last_id)
            if not isinstance(comments, list):
                raise RuntimeError("Daftar komentar baru tidak valid")

            for c in comments:
                if not isinstance(c, dict) or type(c.get("id")) is not int:
                    raise RuntimeError("Struktur komentar tidak valid")

                cid = c["id"]
                if cid <= last_id:
                    continue

                body = c.get("body")
                if not isinstance(body, str):
                    raise RuntimeError("Isi komentar tidak valid")

                author_data = c.get("user")
                if not isinstance(author_data, dict):
                    raise RuntimeError("Data penulis komentar tidak valid")
                author = author_data.get("login")
                author_id = author_data.get("id")

                is_command = (
                    body.startswith("GROK-CMD:")
                    and author == TRUSTED_GITHUB_LOGIN
                    and type(author_id) is int
                    and author_id == TRUSTED_GITHUB_USER_ID
                )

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

                started = bridge_task_ledger.begin(
                    ledger_path, cid, task_id, action
                )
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
                                if action in ("apply_update", "apply_update_from_github"):
                                    result = handle(payload, {
                                        "ledger_path": ledger_path,
                                        "comment_id": cid,
                                        "author_id": author_data.get("id"),
                                    })
                                else:
                                    result = handle(payload)

                            status = classify_result(action, result)
                            bridge_task_ledger.complete(
                                ledger_path, cid, task_id, status, result
                            )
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
                        f"bridge-v2:{cid}:{task_id}".encode("utf-8")
                    ).hexdigest()

                    existing = find_existing_report(
                        delivery_marker, cid, task_id
                    )

                    if existing is None:
                        report(
                            "GROK-REPORT: BRIDGE-V2\n" + record["result"],
                            delivery_marker, cid, task_id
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

        except requests.RequestException as exc:
            log(f"Gangguan jaringan: {type(exc).__name__}")
        except Exception as exc:
            log(f"Kesalahan monitor: {type(exc).__name__}")

        time.sleep(INTERVAL)

def monitor():
    with _monitor_instance_lock(ROOT / ".bridge-monitor.lock"):
        _monitor_loop()


if __name__ == "__main__":
    try:
        monitor()
    except KeyboardInterrupt:
        log("Bridge V2 dihentikan dengan aman.")


