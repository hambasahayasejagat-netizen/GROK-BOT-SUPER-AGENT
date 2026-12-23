"""Bounded, secret-free local health snapshots for Bridge V3.

This module performs no I/O at import time. Call write_snapshot explicitly from
the monitor lifecycle. Snapshots are diagnostic hints, never authority to run tasks.
"""
import json
import math
import os
import stat
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

MAX_SNAPSHOT_BYTES = 4096
_ALLOWED_STATES = {"STARTING", "HEALTHY", "DEGRADED", "STOPPING", "STOPPED"}


def _finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _validate_snapshot(state, poll_ok, last_error, last_comment_id):
    if not isinstance(state, str) or state not in _ALLOWED_STATES:
        raise ValueError("state tidak valid")
    if poll_ok is not True and poll_ok is not False and poll_ok is not None:
        raise ValueError("poll_ok tidak valid")
    if last_error is not None:
        if not isinstance(last_error, str) or len(last_error) > 80:
            raise ValueError("last_error tidak valid")
        if not last_error.replace("_", "").isalnum():
            raise ValueError("last_error harus berupa kode aman")
    if last_comment_id is not None and (
        type(last_comment_id) is not int or last_comment_id < 0
    ):
        raise ValueError("last_comment_id tidak valid")


def write_snapshot(path, *, state, poll_ok, last_error=None,
                   last_comment_id=None, now=None):
    """Atomically write a small snapshot without credentials, URLs, or log text."""
    _validate_snapshot(state, poll_ok, last_error, last_comment_id)
    instant = time.time() if now is None else now
    if (
        not _finite_number(instant)
        or instant < 0
    ):
        raise ValueError("timestamp tidak valid")
    try:
        updated_at = datetime.fromtimestamp(instant, timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("timestamp di luar rentang") from exc
    payload = {
        "schema": 1,
        "state": state,
        "updated_at": updated_at,
        "updated_epoch": instant,
        "poll_ok": poll_ok,
        "last_error": last_error,
        "last_comment_id": last_comment_id,
    }
    encoded = (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode()
    if len(encoded) > MAX_SNAPSHOT_BYTES:
        raise ValueError("snapshot terlalu besar")
    target = Path(path)
    fd, temporary = tempfile.mkstemp(prefix=".bridge-health-", dir=str(target.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        directory_fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return payload


def read_snapshot(path):
    """Read only a regular, bounded, non-symlink snapshot; invalid data fails closed."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SNAPSHOT_BYTES:
            raise ValueError("snapshot bukan file biasa atau terlalu besar")
        raw = os.read(fd, MAX_SNAPSHOT_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise ValueError("snapshot terlalu besar")
    def reject_duplicate_keys(pairs):
        parsed = {}
        for key, value in pairs:
            if key in parsed:
                raise ValueError("kunci JSON snapshot duplikat")
            parsed[key] = value
        return parsed

    def reject_nonfinite(value):
        raise ValueError("angka non-finite dalam snapshot")

    data = json.loads(
        raw.decode("utf-8"), object_pairs_hook=reject_duplicate_keys,
        parse_constant=reject_nonfinite,
    )
    allowed_keys = {
        "schema", "state", "updated_at", "updated_epoch",
        "poll_ok", "last_error", "last_comment_id",
    }
    if (
        not isinstance(data, dict)
        or set(data) != allowed_keys
        or type(data.get("schema")) is not int
        or data.get("schema") != 1
    ):
        raise ValueError("schema snapshot tidak valid")
    _validate_snapshot(
        data.get("state"), data.get("poll_ok"),
        data.get("last_error"), data.get("last_comment_id")
    )
    epoch = data.get("updated_epoch")
    if not _finite_number(epoch) or epoch < 0:
        raise ValueError("updated_epoch tidak valid")
    try:
        expected_updated_at = datetime.fromtimestamp(
            epoch, timezone.utc
        ).isoformat()
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("updated_epoch di luar rentang") from exc
    if data.get("updated_at") != expected_updated_at:
        raise ValueError("updated_at tidak konsisten dengan updated_epoch")
    return data


def health_view(snapshot, *, now=None, stale_after=120):
    """Classify a snapshot by age; no process-liveness claim is made."""
    if (
        isinstance(stale_after, bool)
        or not isinstance(stale_after, (int, float))
        or not math.isfinite(stale_after)
        or stale_after <= 0
    ):
        raise ValueError("stale_after tidak valid")
    current = time.time() if now is None else now
    if isinstance(current, bool) or not isinstance(current, (int, float)) or not math.isfinite(current) or current < 0:
        raise ValueError("now tidak valid")
    age = max(0.0, current - snapshot["updated_epoch"])
    state = snapshot["state"]
    if age > stale_after:
        status = "STALE"
    elif state in {"STOPPING", "STOPPED"}:
        status = state
    elif state == "HEALTHY" and snapshot["poll_ok"] is True:
        status = "HEALTHY"
    elif state == "STARTING":
        status = "STARTING"
    else:
        status = "DEGRADED"
    return {
        "status": status,
        "age_seconds": round(age, 3),
        "last_error": snapshot["last_error"],
        "last_comment_id": snapshot["last_comment_id"],
    }
