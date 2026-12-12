"""Server-side, single-use approval records.

This module is an isolated security primitive. It is deliberately not wired
into Flask routes until authentication and CSRF middleware are implemented.
"""
import hashlib
from contextlib import closing
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path


ALLOWED_ACTIONS = frozenset({
    "task.create", "task.update", "task.delete",
    "fact.create", "fact.delete", "history.clear",
})


class ApprovalError(Exception):
    """Base class for rejected approval operations."""


class ApprovalNotFound(ApprovalError):
    pass


class ApprovalRejected(ApprovalError):
    pass


def _canonical_payload(payload):
    try:
        return json.dumps(
            payload, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ApprovalRejected("Payload must be finite JSON data.") from exc


def _payload_digest(payload_json):
    return hashlib.sha256(payload_json.encode("utf-8")).hexdigest()


class ApprovalStore:
    """SQLite-backed pending approvals with session binding and atomic consume."""

    def __init__(self, database_path, ttl_seconds=180):
        self.path = Path(database_path)
        if self.path.exists() and self.path.is_symlink():
            raise ApprovalRejected("Approval database must not be a symlink.")
        if not 15 <= int(ttl_seconds) <= 900:
            raise ValueError("ttl_seconds must be between 15 and 900.")
        self.ttl_seconds = int(ttl_seconds)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            # Permission enforcement is platform-dependent; deployment must
            # verify the containing directory and database permissions.
            pass

    def _connect(self):
        connection = sqlite3.connect(str(self.path), timeout=5, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _initialize(self):
        with closing(self._connect()) as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS pending_approvals (
                    operation_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    payload_sha256 TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    state TEXT NOT NULL CHECK (state IN ('pending','consumed','expired'))
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS pending_approvals_expiry
                ON pending_approvals(state, expires_at)
            """)

    def create(self, session_id, action, payload, now=None):
        if not isinstance(session_id, str) or len(session_id) < 32:
            raise ApprovalRejected("A strong authenticated session identifier is required.")
        if not isinstance(action, str) or action not in ALLOWED_ACTIONS:
            raise ApprovalRejected("Action is not eligible for approval.")
        payload_json = _canonical_payload(payload)
        created_at = int(time.time() if now is None else now)
        operation_id = secrets.token_urlsafe(32)
        with closing(self._connect()) as db:
            db.execute(
                """INSERT INTO pending_approvals
                (operation_id, session_id, action, payload_json, payload_sha256,
                 created_at, expires_at, state)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
                (operation_id, session_id, action, payload_json,
                 _payload_digest(payload_json), created_at,
                 created_at + self.ttl_seconds),
            )
        return {
            "operation_id": operation_id,
            "action": action,
            "payload": json.loads(payload_json),
            "expires_at": created_at + self.ttl_seconds,
        }

    def consume(self, operation_id, session_id, action, payload, now=None):
        """Atomically consume only when session, action and exact payload match."""
        payload_json = _canonical_payload(payload)
        current_time = int(time.time() if now is None else now)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM pending_approvals WHERE operation_id = ?",
                (operation_id,),
            ).fetchone()
            if row is None:
                db.rollback()
                raise ApprovalNotFound("Pending operation does not exist.")
            if row["state"] != "pending":
                db.rollback()
                raise ApprovalRejected("Pending operation was already consumed or expired.")
            if row["expires_at"] <= current_time:
                db.execute(
                    "UPDATE pending_approvals SET state='expired' "
                    "WHERE operation_id=? AND state='pending'",
                    (operation_id,),
                )
                db.commit()
                raise ApprovalRejected("Pending operation has expired.")
            if (
                not isinstance(session_id, str)
                or not secrets.compare_digest(row["session_id"], session_id)
                or row["action"] != action
                or not secrets.compare_digest(row["payload_sha256"], _payload_digest(payload_json))
                or row["payload_json"] != payload_json
            ):
                db.rollback()
                raise ApprovalRejected("Session, action, or payload does not match.")
            changed = db.execute(
                "UPDATE pending_approvals SET state='consumed' "
                "WHERE operation_id=? AND state='pending'",
                (operation_id,),
            ).rowcount
            if changed != 1:
                db.rollback()
                raise ApprovalRejected("Pending operation could not be consumed.")
            db.commit()
        return json.loads(payload_json)
