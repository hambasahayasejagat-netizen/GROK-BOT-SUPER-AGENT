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
    pillow_ok = _version_in_range(pillow_version, (12, 2, 0), (14, 0, 0))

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
        f"PILLOW_COMPATIBLE: {'PASS' if pillow_ok else 'FAIL (requires >=12.2,<14.0)'}\n"
        f"FLASK_HEALTH: {health_detail}\n"
        f"RUNTIME_RESULT: {'PASS' if checks_ok else 'FAIL'}"
    )
