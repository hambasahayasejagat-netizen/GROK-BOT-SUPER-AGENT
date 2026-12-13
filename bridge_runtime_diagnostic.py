"""Fixed, read-only Termux runtime diagnostics for the local Flask service."""
import platform
import re
import sys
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


def runtime_preflight(task_id):
    """Inspect fixed local dependencies and one loopback health endpoint only."""
    flask_version = _module_version("flask", "Flask")
    requests_version = _module_version("requests", "requests")
    pillow_version = _module_version("PIL", "Pillow")
    pillow_ok = bool(re.match(r"^13(?:\\.|$)", pillow_version))

    health_ok = False
    health_detail = "FAIL (unavailable)"
    try:
        response = requests.get(
            HEALTH_URL,
            timeout=HTTP_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        if response.status_code == 200:
            body = response.json()
            if isinstance(body, dict):
                health_ok = True
                health_detail = "PASS (HTTP 200)"
            else:
                health_detail = "FAIL (invalid JSON shape)"
        else:
            health_detail = f"FAIL (HTTP {response.status_code})"
    except Exception as exc:
        health_detail = f"FAIL ({type(exc).__name__})"

    checks_ok = (
        flask_version != "missing"
        and requests_version != "missing"
        and pillow_version != "missing"
        and pillow_ok
        and health_ok
    )
    return (
        f"ID: {task_id}\\n"
        "DIAGNOSTIC: COMPLETE\\n"
        f"PYTHON: {platform.python_version()}\\n"
        f"FLASK: {flask_version}\\n"
        f"REQUESTS: {requests_version}\\n"
        f"PILLOW: {pillow_version}\\n"
        f"PILLOW_COMPATIBLE: {'PASS' if pillow_ok else 'FAIL (requires 13.x)'}\\n"
        f"FLASK_HEALTH: {health_detail}\\n"
        f"RUNTIME_RESULT: {'PASS' if checks_ok else 'FAIL'}"
    )
