"""Loopback dashboard authentication and CSRF primitives.

Installed by app.py only when DASHBOARD_AUTH_ENABLED=1; local secret provisioning is required before activation.
"""
import base64
import hashlib
import hmac
import ipaddress
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from datetime import timedelta
from urllib.parse import urlsplit

from flask import jsonify, redirect, request, session

PASSWORD_SCHEME = "pbkdf2_sha256"
MIN_ITERATIONS = 600_000
MAX_ITERATIONS = 2_000_000
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
AUTH_ENDPOINTS = frozenset({"dashboard_login"})
LOGIN_FAILURE_LIMIT = 5
LOGIN_FAILURE_WINDOW_SECONDS = 15 * 60
_LOGIN_DATABASE_LOCK = threading.RLock()


class DashboardAuthError(ValueError):
    pass


def _encode(value):
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def _decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def make_password_hash(password, iterations=MIN_ITERATIONS):
    if not isinstance(password, str) or len(password) < 12:
        raise DashboardAuthError("Password must contain at least 12 characters.")
    if not MIN_ITERATIONS <= int(iterations) <= MAX_ITERATIONS:
        raise DashboardAuthError("Invalid PBKDF2 iteration count.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, int(iterations), dklen=32)
    return f"{PASSWORD_SCHEME}$" + str(int(iterations)) + "$" + _encode(salt) + "$" + _encode(digest)


def verify_password(password, verifier):
    if not isinstance(password, str) or not isinstance(verifier, str):
        return False
    try:
        scheme, raw_iterations, raw_salt, raw_digest = verifier.split("$", 3)
        iterations = int(raw_iterations)
        salt, expected = _decode(raw_salt), _decode(raw_digest)
        if scheme != PASSWORD_SCHEME or not MIN_ITERATIONS <= iterations <= MAX_ITERATIONS:
            return False
        if len(salt) != 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations, dklen=32)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, UnicodeError):
        return False


def _loopback_host(host):
    try:
        return urlsplit("//" + host).hostname in {"127.0.0.1", "localhost", "::1"}
    except (TypeError, ValueError):
        return False


def _loopback_client(remote_addr):
    """Require the TCP peer itself to be loopback; Host headers are client-controlled."""
    try:
        address = ipaddress.ip_address(remote_addr)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        return address.is_loopback
    except (TypeError, ValueError):
        return False


def _is_loopback_request():
    return _loopback_host(request.host) and _loopback_client(request.remote_addr)


def _same_origin():
    origin = request.headers.get("Origin")
    if not origin:
        return False
    try:
        parsed = urlsplit(origin)
        return (
            parsed.scheme == request.scheme
            and parsed.netloc.lower() == request.host.lower()
            and parsed.path in ("", "/")
            and not parsed.query
            and not parsed.fragment
        )
    except ValueError:
        return False


def _valid_verifier(verifier):
    try:
        scheme, raw_iterations, raw_salt, raw_digest = verifier.split("$", 3)
        iterations = int(raw_iterations)
        return (
            scheme == PASSWORD_SCHEME
            and MIN_ITERATIONS <= iterations <= MAX_ITERATIONS
            and len(_decode(raw_salt)) == 16
            and len(_decode(raw_digest)) == 32
        )
    except (ValueError, TypeError):
        return False


def _rate_limit_database():
    raw_path = os.getenv("DASHBOARD_AUTH_DB", "").strip()
    path = Path(raw_path) if raw_path else Path(__file__).resolve().parent / "instance" / "dashboard_auth.sqlite3"
    parent = path.parent
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(parent, 0o700)
    except OSError:
        pass
    if path.is_symlink():
        raise DashboardAuthError("Dashboard auth database must not be a symlink.")
    connection = sqlite3.connect(str(path), timeout=10, isolation_level=None)
    try:
        connection.execute("PRAGMA busy_timeout=10000")
        connection.execute(
            """CREATE TABLE IF NOT EXISTS login_rate_limits (
                client_key TEXT PRIMARY KEY,
                window_started REAL NOT NULL,
                attempts INTEGER NOT NULL CHECK (attempts >= 0)
            )"""
        )
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return connection
    except Exception:
        connection.close()
        raise


def _reserve_login_attempt(client_key):
    """Atomically reserve one of five attempts in a persistent 15-minute window."""
    with _LOGIN_DATABASE_LOCK:
        now = time.time()
        connection = _rate_limit_database()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM login_rate_limits WHERE window_started < ?",
                (now - LOGIN_FAILURE_WINDOW_SECONDS,),
            )
            row = connection.execute(
                "SELECT window_started, attempts FROM login_rate_limits WHERE client_key = ?",
                (client_key,),
            ).fetchone()
            if row is None or now - row[0] >= LOGIN_FAILURE_WINDOW_SECONDS or now < row[0]:
                connection.execute(
                    """INSERT INTO login_rate_limits(client_key, window_started, attempts)
                       VALUES (?, ?, 1)
                       ON CONFLICT(client_key) DO UPDATE SET
                         window_started=excluded.window_started, attempts=1""",
                    (client_key, now),
                )
                allowed = True
            elif row[1] >= LOGIN_FAILURE_LIMIT:
                allowed = False
            else:
                connection.execute(
                    "UPDATE login_rate_limits SET attempts = attempts + 1 WHERE client_key = ?",
                    (client_key,),
                )
                allowed = True
            connection.commit()
            return allowed
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def _clear_login_failures(client_key):
    connection = _rate_limit_database()
    try:
        connection.execute("DELETE FROM login_rate_limits WHERE client_key = ?", (client_key,))
    finally:
        connection.close()


def install_dashboard_security(app):
    """Install auth guards. Requires local DASHBOARD_PASSWORD_HASH and
    DASHBOARD_SESSION_SECRET; neither value belongs in source control.
    """
    password_hash = os.getenv("DASHBOARD_PASSWORD_HASH", "")
    session_secret = os.getenv("DASHBOARD_SESSION_SECRET", "")
    if not _valid_verifier(password_hash):
        raise DashboardAuthError("DASHBOARD_PASSWORD_HASH is missing or invalid.")
    if len(session_secret.encode("utf-8")) < 32:
        raise DashboardAuthError("DASHBOARD_SESSION_SECRET must contain at least 32 bytes.")

    app.secret_key = session_secret
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        SESSION_COOKIE_SECURE=False,  # HTTP only on loopback; HTTPS required before LAN access.
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SESSION_REFRESH_EACH_REQUEST=True,
    )

    login_html = """<!doctype html><html lang="id"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Login GROK BOT</title>
<body style="font-family:system-ui;max-width:420px;margin:12vh auto;padding:20px;background:#10131b;color:#eef2ff">
<h2>GROK BOT SUPER AGENT</h2><p>Masukkan kata sandi dashboard.</p>
<form id="login"><input id="password" type="password" minlength="12" required autocomplete="current-password" style="box-sizing:border-box;width:100%;padding:12px">
<button style="margin-top:12px;padding:12px">Masuk</button><p id="error" role="alert"></p></form>
<script>
document.getElementById('login').addEventListener('submit',async e=>{
 e.preventDefault();const b=e.target.querySelector('button');b.disabled=true;
 try{const r=await fetch('/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:document.getElementById('password').value})});
 const d=await r.json();if(!r.ok)throw new Error(d.error||'Login gagal');location.replace('/');
 }catch(x){document.getElementById('error').textContent=x.message;}
 finally{b.disabled=false;}
});
</script></body></html>"""

    def login():
        if request.method == "GET":
            return login_html
        if not _is_loopback_request() or not _same_origin():
            return jsonify({"error": "Permintaan login ditolak."}), 403
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        client_key = request.remote_addr or "loopback"
        if not _reserve_login_attempt(client_key):
            return jsonify({"error": "Terlalu banyak percobaan login. Coba lagi setelah 15 menit."}), 429, {"Retry-After": str(LOGIN_FAILURE_WINDOW_SECONDS)}
        if not verify_password(payload.get("password"), password_hash):
            return jsonify({"error": "Kata sandi tidak cocok."}), 401
        _clear_login_failures(client_key)
        session.clear()
        session["authenticated"] = True
        session["csrf_token"] = secrets.token_urlsafe(32)
        session.permanent = True
        return jsonify({"status": "authenticated"})

    def logout():
        session.clear()
        return jsonify({"status": "logged_out"})

    def csrf():
        return jsonify({"csrf_token": session["csrf_token"]})

    app.add_url_rule("/auth/login", endpoint="dashboard_login", view_func=login, methods=["GET", "POST"])
    app.add_url_rule("/auth/logout", endpoint="dashboard_logout", view_func=logout, methods=["POST"])
    app.add_url_rule("/auth/csrf", endpoint="dashboard_csrf", view_func=csrf, methods=["GET"])

    @app.before_request
    def require_dashboard_auth():
        if not _is_loopback_request():
            return jsonify({"error": "Dashboard hanya menerima koneksi loopback."}), 403
        if request.endpoint == "health" or request.endpoint in AUTH_ENDPOINTS:
            return None
        # The companion has no browser session; this endpoint is independently
        # authenticated by a short-lived, one-time pairing token in the route.
        if request.endpoint == "game_vision_live_frame":
            return None
        if not session.get("authenticated"):
            if request.path == "/" and request.method == "GET":
                return redirect("/auth/login")
            return jsonify({"error": "Autentikasi diperlukan."}), 401
        if request.method not in SAFE_METHODS:
            if not _same_origin():
                return jsonify({"error": "Origin tidak valid."}), 403
            supplied = request.headers.get("X-CSRF-Token", "")
            expected = session.get("csrf_token", "")
            if not supplied or not expected or not hmac.compare_digest(supplied, expected):
                return jsonify({"error": "Token CSRF tidak valid."}), 403
        return None

    @app.after_request
    def secure_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        return response
