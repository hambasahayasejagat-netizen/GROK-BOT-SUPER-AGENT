import contextlib
import fcntl
import json
import math
import os
import stat
import socket
import tempfile
import time
from pathlib import Path

MAX_LEDGER_BYTES = 2_000_000
MAX_RECORDS = 5000
MAX_RESULT_CHARS = 60000
FINAL_STATUSES = {"SUCCEEDED", "REJECTED", "FAILED", "NEEDS_REVIEW"}


def _comment_key(comment_id):
    if type(comment_id) is int:
        if comment_id <= 0:
            raise ValueError("ID komentar tidak valid")
        key = str(comment_id)
    elif isinstance(comment_id, str):
        key = comment_id
    else:
        raise ValueError("ID komentar tidak valid")
    if (
        not key.isascii()
        or not key.isdecimal()
        or key[0] not in "123456789"
        or len(key) > 20
    ):
        raise ValueError("ID komentar tidak valid")
    return key


class LockTimeoutError(TimeoutError):
    """Ledger lock was not acquired before its monotonic deadline."""


def _finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _lock_owner(fd):
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        raw = os.read(fd, 2048)
        owner = json.loads(raw.decode("utf-8")) if raw else {}
        return owner if isinstance(owner, dict) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}


@contextlib.contextmanager
def _locked(path, timeout_sec=0.5, stale_sec=30.0):
    """Acquire the sidecar lock with a bounded, signal-interruptible wait."""
    if type(timeout_sec) not in (int, float):
        raise ValueError("Timeout lock ledger tidak valid")
    try:
        valid_timeout = math.isfinite(float(timeout_sec)) and 0 < timeout_sec <= 30
    except (OverflowError, ValueError):
        valid_timeout = False
    if not valid_timeout:
        raise ValueError("Timeout lock ledger tidak valid")
    if not _finite_number(stale_sec) or stale_sec <= 0:
        raise ValueError("Ambang stale lock tidak valid")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_name(path.name + ".lock")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(lock_path, flags, 0o600)
    acquired = False
    started = time.monotonic()
    deadline = started + float(timeout_sec)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("File kunci ledger bukan file biasa")
        os.fchmod(fd, 0o600)
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
                break
            except BlockingIOError:
                now = time.monotonic()
                owner = _lock_owner(fd)
                acquired_at = owner.get("acquired_at")
                age_sec = max(0.0, time.time() - float(acquired_at)) if _finite_number(acquired_at) else None
                wait_ms = (now - started) * 1000.0
                if now >= deadline:
                    raise LockTimeoutError(
                        "Ledger lock timeout "
                        f"holder_pid={owner.get('pid', 'unknown')} "
                        f"age_sec={age_sec if age_sec is not None else 'unknown'} "
                        f"wait_ms={wait_ms:.1f}"
                    )
                if age_sec is not None and age_sec >= stale_sec:
                    # Stale is telemetry only. Never break another process's lock.
                    pass
                time.sleep(min(0.1, max(0.0, deadline - now)))
        owner = {
            "pid": os.getpid(),
            "acquired_at": time.time(),
            "host": os.environ.get("HOSTNAME") or socket.gethostname(),
            "session": os.environ.get("BRIDGE_SESSION_ID", "unknown"),
        }
        encoded = json.dumps(owner, separators=(",", ":")).encode("utf-8")
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, encoded)
        os.fsync(fd)
        yield
    finally:
        if acquired:
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _empty():
    return {"version": 1, "records": {}}


def _load(path):
    path = Path(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return _empty()

    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Ledger bukan file biasa")
        if info.st_size > MAX_LEDGER_BYTES:
            raise ValueError("Ledger terlalu besar")
        chunks = []
        total = 0
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_LEDGER_BYTES:
                raise ValueError("Ledger terlalu besar")
            chunks.append(chunk)
        def reject_duplicate_keys(pairs):
            parsed = {}
            for key, value in pairs:
                if key in parsed:
                    raise ValueError("Kunci JSON ledger duplikat")
                parsed[key] = value
            return parsed

        def reject_nonfinite(value):
            raise ValueError("Angka non-finite tidak valid dalam ledger")

        data = json.loads(
            b"".join(chunks).decode("utf-8"),
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_nonfinite,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("JSON ledger rusak atau bukan UTF-8 valid") from exc
    finally:
        os.close(fd)

    if (
        not isinstance(data, dict)
        or type(data.get("version")) is not int
        or data.get("version") != 1
        or not isinstance(data.get("records"), dict)
    ):
        raise ValueError("Struktur ledger tidak valid")

    if len(data["records"]) > MAX_RECORDS:
        raise ValueError("Jumlah record ledger melewati batas")

    for key, rec in data["records"].items():
        if (
            not isinstance(key, str) or not key.isascii() or not key.isdecimal() or not key or key[0] not in "123456789" or len(key) > 20
            or not isinstance(rec, dict) or rec.get("comment_id") != key
            or not isinstance(rec.get("task_id"), str) or not rec.get("task_id")
            or len(rec.get("task_id", "")) > 100
            or not isinstance(rec.get("action"), str) or not rec.get("action")
            or len(rec.get("action", "")) > 64
        ):
            raise ValueError("Record ledger tidak valid")

        status = rec.get("status")
        if not isinstance(status, str) or status not in FINAL_STATUSES | {"RUNNING"}:
            raise ValueError("Status tugas ledger tidak dikenal")
        report_status = rec.get("report_status")
        if not isinstance(report_status, str) or report_status not in {"PENDING", "SENT"}:
            raise ValueError("Status laporan ledger tidak dikenal")
        if status == "RUNNING" and report_status != "PENDING":
            raise ValueError("Record RUNNING tidak konsisten")
        result = rec.get("result")
        if status == "RUNNING":
            if result is not None or report_status != "PENDING":
                raise ValueError("Record RUNNING tidak konsisten")
        elif not isinstance(result, str) or len(result) > MAX_RESULT_CHARS:
            raise ValueError("Hasil akhir ledger tidak valid")

        timestamps = []
        for timestamp in ("created_at", "updated_at"):
            value = rec.get(timestamp)
            if not _finite_number(value) or value < 0:
                raise ValueError("Timestamp ledger tidak valid")
            timestamps.append(float(value))
        if timestamps[1] < timestamps[0]:
            raise ValueError("Urutan timestamp ledger tidak valid")

        update = rec.get("update")
        if update is not None:
            import re
            if (
                not isinstance(update, dict)
                or set(update) != {"filename", "old_sha256", "new_sha256"}
                or not isinstance(update.get("filename"), str)
                or not update["filename"]
                or Path(update["filename"]).name != update["filename"]
                or not re.fullmatch(r"[0-9a-f]{64}", str(update.get("old_sha256", "")))
                or not re.fullmatch(r"[0-9a-f]{64}", str(update.get("new_sha256", "")))
                or update["old_sha256"] == update["new_sha256"]
            ):
                raise ValueError("Metadata pembaruan ledger tidak valid")
            phase = rec.get("phase", "PREPARED")
            if not isinstance(phase, str) or phase not in {
                "PREPARED", "APPROVAL_CONSUMED", "UPDATE_APPLIED"
            }:
                raise ValueError("Tahap pembaruan ledger tidak valid")
        elif "phase" in rec:
            raise ValueError("Tahap pembaruan tanpa metadata tidak valid")

    return data


def _save(path, data):
    path = Path(path)
    raw = json.dumps(
        data, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")

    if len(raw) > MAX_LEDGER_BYTES:
        raise ValueError("Ukuran ledger melewati batas")

    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
        dir_fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def begin(path, comment_id, task_id, action):
    key = _comment_key(comment_id)
    if not isinstance(task_id, str) or not task_id or len(task_id) > 100:
        raise ValueError("ID tugas tidak valid")
    if not isinstance(action, str) or not action or len(action) > 64:
        raise ValueError("Action tidak valid")

    with _locked(path):
        data = _load(path)
        old = data["records"].get(key)

        # A task ID is globally unique across comments, preventing cross-comment replay.
        for existing_key, existing_record in data["records"].items():
            if existing_key != key and existing_record.get("task_id") == task_id:
                raise ValueError("ID tugas sudah terikat ke komentar GitHub lain")

        if old is not None:
            if old["task_id"] != task_id or old["action"] != action:
                raise ValueError("ID komentar sudah terikat ke tugas lain")
            return {"created": False, "record": old.copy()}

        if len(data["records"]) >= MAX_RECORDS:
            raise ValueError("Ledger penuh; perlu retensi terencana")

        now = time.time()
        rec = {
            "comment_id": key,
            "task_id": task_id,
            "action": action,
            "status": "RUNNING",
            "result": None,
            "report_status": "PENDING",
            "created_at": now,
            "updated_at": now,
        }
        data["records"][key] = rec
        _save(path, data)
        return {"created": True, "record": rec.copy()}


def complete(path, comment_id, task_id, status, result):
    key = _comment_key(comment_id)
    if not isinstance(status, str) or status not in FINAL_STATUSES:
        raise ValueError("Status akhir tidak valid")
    if not isinstance(result, str) or len(result) > MAX_RESULT_CHARS:
        raise ValueError("Hasil tidak valid atau terlalu besar")

    with _locked(path):
        data = _load(path)
        rec = data["records"].get(key)
        if rec is None or rec["task_id"] != task_id:
            raise ValueError("Record tugas tidak ditemukan atau tidak cocok")
        if rec["status"] != "RUNNING":
            raise ValueError("Tugas bukan dalam status RUNNING")

        rec["status"] = status
        rec["result"] = result
        rec["report_status"] = "PENDING"
        rec["updated_at"] = time.time()
        _save(path, data)
        return rec.copy()


def mark_reported(path, comment_id, task_id):
    key = _comment_key(comment_id)
    with _locked(path):
        data = _load(path)
        rec = data["records"].get(key)
        if rec is None or rec["task_id"] != task_id:
            raise ValueError("Record tugas tidak ditemukan atau tidak cocok")
        if rec["status"] not in FINAL_STATUSES:
            raise ValueError("Tugas belum memiliki hasil akhir")
        rec["report_status"] = "SENT"
        rec["updated_at"] = time.time()
        _save(path, data)
        return rec.copy()



def prepare_update(path, comment_id, task_id, filename, old_sha256, new_sha256):
    import re

    key = _comment_key(comment_id)
    if not isinstance(filename, str) or not filename or Path(filename).name != filename:
        raise ValueError("Nama file tidak valid")
    for digest in (old_sha256, new_sha256):
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("SHA256 tidak valid")
    if old_sha256 == new_sha256:
        raise ValueError("Hash lama dan baru tidak boleh sama")

    with _locked(path):
        data = _load(path)
        rec = data["records"].get(key)
        if rec is None or rec["task_id"] != task_id:
            raise ValueError("Record tugas tidak ditemukan atau tidak cocok")
        if rec["status"] != "RUNNING":
            raise ValueError("Tugas bukan dalam status RUNNING")

        metadata = {
            "filename": filename,
            "old_sha256": old_sha256,
            "new_sha256": new_sha256,
        }
        existing = rec.get("update")
        if existing is not None and existing != metadata:
            raise ValueError("Metadata pembaruan sudah terikat ke nilai lain")

        rec["update"] = metadata
        rec.setdefault("phase", "PREPARED")
        rec["updated_at"] = time.time()
        _save(path, data)
        return rec.copy()


def set_phase(path, comment_id, task_id, phase):
    allowed = {
        "PREPARED": 0,
        "APPROVAL_CONSUMED": 1,
        "UPDATE_APPLIED": 2,
    }
    if not isinstance(phase, str) or phase not in allowed:
        raise ValueError("Tahap pembaruan tidak valid")

    key = _comment_key(comment_id)
    with _locked(path):
        data = _load(path)
        rec = data["records"].get(key)
        if rec is None or rec["task_id"] != task_id:
            raise ValueError("Record tugas tidak ditemukan atau tidak cocok")
        if rec["status"] != "RUNNING" or not isinstance(rec.get("update"), dict):
            raise ValueError("Metadata pembaruan belum disiapkan")
        current = rec.get("phase", "PREPARED")
        if current not in allowed:
            raise ValueError("Tahap saat ini tidak valid")
        if allowed[phase] < allowed[current] or allowed[phase] > allowed[current] + 1:
            raise ValueError("Tahap harus maju satu langkah secara berurutan")
        rec["phase"] = phase
        rec["updated_at"] = time.time()
        _save(path, data)
        return rec.copy()


def mark_needs_review(path, comment_id, task_id, result):
    return complete(path, comment_id, task_id, "NEEDS_REVIEW", result)



def list_pending(path):
    """Fail-closed enumeration of all final records awaiting reports."""
    with _locked(path):
        records = _load(path)["records"]
        pending = []

        for key, rec in records.items():
            if (
                not isinstance(key, str)
                or not key.isascii()
                or not key.isdecimal()
                or not key
                or key[0] not in "123456789"
                or len(key) > 20
                or not isinstance(rec, dict)
                or rec.get("comment_id") != key
                or not isinstance(rec.get("task_id"), str)
                or not rec.get("task_id")
                or len(rec.get("task_id", "")) > 100
                or not isinstance(rec.get("action"), str)
                or not rec.get("action")
                or len(rec.get("action", "")) > 64
            ):
                raise ValueError("Record ledger tidak valid")

            status = rec.get("status")
            report_status = rec.get("report_status")
            result = rec.get("result")

            if status == "RUNNING":
                if result is not None or report_status != "PENDING":
                    raise ValueError("Record RUNNING tidak konsisten")
                continue

            if status not in FINAL_STATUSES:
                raise ValueError("Status ledger tidak dikenal")

            if report_status not in {"PENDING", "SENT"}:
                raise ValueError("Status laporan tidak dikenal")

            if not isinstance(result, str) or len(result) > MAX_RESULT_CHARS:
                raise ValueError("Hasil akhir ledger tidak valid")

            if report_status == "PENDING":
                pending.append(rec.copy())

        return sorted(pending, key=lambda item: int(item["comment_id"]))


def get(path, comment_id):
    with _locked(path):
        rec = _load(path)["records"].get(_comment_key(comment_id))
        return rec.copy() if rec else None


def recover_running(path):
    """Mark every RUNNING record for manual review after exclusive monitor startup."""
    with _locked(path):
        data = _load(path)
        recovered = []
        for rec in data["records"].values():
            if rec.get("status") != "RUNNING":
                continue
            detail = (
                "ID: " + rec["task_id"] + "\n"
                "STATUS: NEEDS_REVIEW\n"
                "DETAIL: Proses monitor sebelumnya terputus; "
                "tugas tidak dijalankan ulang otomatis."
            )
            update = rec.get("update")
            if isinstance(update, dict):
                detail += (
                    "\nUPDATE_RECOVERY: periksa manual file "
                    + update["filename"]
                    + " OLD_SHA256=" + update["old_sha256"]
                    + " NEW_SHA256=" + update["new_sha256"]
                    + " PHASE=" + rec.get("phase", "PREPARED")
                )
            rec["status"] = "NEEDS_REVIEW"
            rec["result"] = detail
            rec["report_status"] = "PENDING"
            rec["updated_at"] = time.time()
            recovered.append(rec.copy())
        if recovered:
            _save(path, data)
        return recovered
