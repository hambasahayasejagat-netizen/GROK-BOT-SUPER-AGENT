"""Fixed, read-only Termux runtime diagnostics for the local Flask service."""
import platform
import re
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version

import requests

HEALTH_URL = "http://127.0.0.1:5000/health"
HTTP_TIMEOUT_SECONDS = 3


def _module_version(module_name, distribution_name):
    try:
        import_module(module_name)
        try:
            return version(distribution_name)
        except PackageNotFoundError:
            return "unknown"
    except Exception:
        return "missing"


def _version_in_range(value, minimum, maximum_exclusive):
    """Accept stable numeric versions within a declared inclusive/exclusive range."""
    match = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", value)
    if not match:
        return False
    parsed = tuple(int(part or 0) for part in match.groups())
    return minimum <= parsed < maximum_exclusive


def runtime_preflight(task_id):
    """Inspect fixed local dependencies and one loopback health endpoint only."""
    flask_version = _module_version("flask", "Flask")
    requests_version = _module_version("requests", "requests")
    pillow_version = _module_version("PIL", "Pillow")
    flask_ok = _version_in_range(flask_version, (3, 0, 0), (4, 0, 0))
    requests_ok = _version_in_range(requests_version, (2, 31, 0), (3, 0, 0))
    pillow_ok = _version_in_range(pillow_version, (13, 0, 0), (14, 0, 0))

    health_ok = False
    health_detail = "FAIL (unavailable)"
    try:
        with requests.Session() as session:
            # The diagnostic must contact loopback directly, never an environment proxy.
            session.trust_env = False
            response = session.get(
                HEALTH_URL,
                timeout=HTTP_TIMEOUT_SECONDS,
                allow_redirects=False,
            )
        if response.status_code == 200:
            body = response.json()
            if isinstance(body, dict) and body.get("status") == "ok":
                health_ok = True
                health_detail = "PASS (HTTP 200, status=ok)"
            else:
                health_detail = "FAIL (unexpected health payload)"
        else:
            health_detail = f"FAIL (HTTP {response.status_code})"
    except Exception as exc:
        health_detail = f"FAIL ({type(exc).__name__})"

    checks_ok = flask_ok and requests_ok and pillow_ok and health_ok
    return (
        f"ID: {task_id}\n"
        "DIAGNOSTIC: COMPLETE\n"
        f"PYTHON: {platform.python_version()}\n"
        f"FLASK: {flask_version}\n"
        f"REQUESTS: {requests_version}\n"
        f"PILLOW: {pillow_version}\n"
        f"FLASK_COMPATIBLE: {'PASS' if flask_ok else 'FAIL (requires >=3.0,<4.0)'}\n"
        f"REQUESTS_COMPATIBLE: {'PASS' if requests_ok else 'FAIL (requires >=2.31,<3.0)'}\n"
        f"PILLOW_COMPATIBLE: {'PASS' if pillow_ok else 'FAIL (requires >=13.0,<14.0)'}\n"
        f"FLASK_HEALTH: {health_detail}\n"
        f"RUNTIME_RESULT: {'PASS' if checks_ok else 'FAIL'}"
    )


def v2_runtime_preflight(task_id, root=None):
    """Start the reviewed V2 module briefly and probe its loopback health route.

    This never installs packages, inherits credentials, or stops an existing
    listener. Only the child process created by this diagnostic is terminated.
    """
    import os
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path

    root = Path(root) if root is not None else Path(__file__).resolve().parent
    app_dir = root / "v2"
    required = (
        app_dir / "pyproject.toml",
        app_dir / "grok_v2" / "__init__.py",
        app_dir / "grok_v2" / "__main__.py",
        app_dir / "grok_v2" / "factory.py",
    )
    missing = [str(p.relative_to(root)) for p in required if not p.is_file()]
    if missing:
        return (
            f"ID: {task_id}\nV2_SOURCE: MISSING\n"
            f"MISSING_FILES: {', '.join(missing)}\nV2_RUNTIME_RESULT: NOT_RUN"
        )

    try:
        with socket.create_connection(("127.0.0.1", 5001), timeout=0.25):
            try:
                with requests.Session() as session:
                    session.trust_env = False
                    response = session.get(
                        "http://127.0.0.1:5001/health",
                        timeout=0.5, allow_redirects=False,
                    )
                body = response.json() if response.status_code == 200 else {}
                if (
                    response.status_code == 200
                    and isinstance(body, dict)
                    and body.get("status") == "ok"
                    and body.get("application") == "grok-bot-super-agent-v2"
                ):
                    return (
                        f"ID: {task_id}\nV2_SOURCE: PRESENT\n"
                        "V2_PORT: 5001 ALREADY_IN_USE\n"
                        "V2_HEALTH: PASS (existing V2 service verified)\n"
                        "V2_RUNTIME_RESULT: PASS (existing service preserved)"
                    )
            except Exception:
                pass
            return (
                f"ID: {task_id}\nV2_SOURCE: PRESENT\n"
                "V2_PORT: 5001 ALREADY_IN_USE\n"
                "V2_HEALTH: UNVERIFIED\n"
                "V2_RUNTIME_RESULT: NOT_RUN (existing service preserved)"
            )
    except OSError:
        pass

    interpreter = app_dir / ".venv" / "bin" / "python"
    if not interpreter.is_file():
        return (
            f"ID: {task_id}\nV2_SOURCE: PRESENT\n"
            "V2_VENV: MISSING (jalankan launcher V2 terlebih dahulu)\n"
            "V2_RUNTIME_RESULT: NOT_RUN"
        )

    # Do not pass legacy .env values or API credentials to the temporary process.
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "LANG": os.environ.get("LANG", "C.UTF-8"),
        "PYTHONDONTWRITEBYTECODE": "1",
        "GROK_V2_PORT": "5001",
    }
    process = None
    detail = "FAIL (startup timeout)"
    healthy = False
    try:
        process = subprocess.Popen(
            [str(interpreter), "-m", "grok_v2"],
            cwd=str(app_dir), env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            close_fds=True, start_new_session=True,
        )
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if process.poll() is not None:
                detail = f"FAIL (process exited {process.returncode})"
                break
            try:
                with requests.Session() as session:
                    session.trust_env = False
                    response = session.get(
                        "http://127.0.0.1:5001/health",
                        timeout=0.5, allow_redirects=False,
                    )
                body = response.json() if response.status_code == 200 else {}
                if (
                    response.status_code == 200
                    and isinstance(body, dict)
                    and body.get("status") == "ok"
                    and body.get("application") == "grok-bot-super-agent-v2"
                ):
                    healthy = True
                    detail = "PASS (HTTP 200, V2 identity verified)"
                    break
            except Exception:
                pass
            time.sleep(0.2)
    except Exception as exc:
        detail = f"FAIL ({type(exc).__name__})"
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)

    return (
        f"ID: {task_id}\nV2_SOURCE: PRESENT\n"
        f"V2_PYTHON: {interpreter}\nV2_HEALTH: {detail}\n"
        "V2_PROCESS_CLEANUP: PASS (diagnostic child only)\n"
        f"V2_RUNTIME_RESULT: {'PASS' if healthy else 'FAIL'}"
    )
