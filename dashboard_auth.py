"""Loopback dashboard authentication and CSRF primitives.

Not installed by app.py yet: integration requires local secret provisioning.
"""
import base64
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import deque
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
_LOGIN_FAILURES = {}
_LOGIN_FAILURES_LOCK = threading.Lock()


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


def _login_is_limited(client_key):
    now = time.monotonic()
    with _LOGIN_FAILURES_LOCK:
        attempts = _LOGIN_FAILURES.setdefault(client_key, deque())
        while attempts and now - attempts[0] >= LOGIN_FAILURE_WINDOW_SECONDS:
            attempts.popleft()
        return len(attempts) >= LOGIN_FAILURE_LIMIT


def _record_login_failure(client_key):
    now = time.monotonic()
    with _LOGIN_FAILURES_LOCK:
        attempts = _LOGIN_FAILURES.setdefault(client_key, deque())
        while attempts and now - attempts[0] >= LOGIN_FAILURE_WINDOW_SECONDS:
            attempts.popleft()
        attempts.append(now)
        if len(_LOGIN_FAILURES) > 128:
            for key in list(_LOGIN_FAILURES):
                values = _LOGIN_FAILURES[key]
                while values and now - values[0] >= LOGIN_FAILURE_WINDOW_SECONDS:
                    values.popleft()
                if not values:
                    _LOGIN_FAILURES.pop(key, None)


def _clear_login_failures(client_key):
    with _LOGIN_FAILURES_LOCK:
        _LOGIN_FAILURES.pop(client_key, None)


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
        if not _loopback_host(request.host) or not _same_origin():
            return jsonify({"error": "Permintaan login ditolak."}), 403
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            payload = {}
        client_key = request.remote_addr or "loopback"
        if _login_is_limited(client_key):
            return jsonify({"error": "Terlalu banyak percobaan login. Coba lagi setelah 15 menit."}), 429, {"Retry-After": str(LOGIN_FAILURE_WINDOW_SECONDS)}
        if not verify_password(payload.get("password"), password_hash):
            _record_login_failure(client_key)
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
        if not _loopback_host(request.host):
            return jsonify({"error": "Dashboard hanya menerima koneksi loopback."}), 403
        if request.endpoint == "health" or request.endpoint in AUTH_ENDPOINTS:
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
