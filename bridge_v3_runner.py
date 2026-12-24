"""Dispatch allowlisted Bridge V3 tasks to a short-lived GitHub-hosted runner.

The Termux monitor is a controller only: it never executes repository-controlled
build/test code locally. The worker workflow checks out an exact commit and runs
a fixed task map on an ephemeral GitHub-hosted VM.
"""
from __future__ import annotations

import re
from typing import Callable

REPOSITORY = "hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT"
WORKFLOW = "bridge-v3-task-runner.yml"
API = "https://api.github.com"
ALLOWED_TASKS = {
    "python_syntax",
    "python_tests",
    "gradle_test",
    "gradle_debug_assemble",
}
_TASK_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
_SHA = re.compile(r"[0-9a-f]{40}")
_BRANCH = re.compile(r"(?!/)(?!.*//)(?!.*\.\.)(?!.*@\{)[A-Za-z0-9._/-]{1,200}")


class RunnerDispatchError(ValueError):
    """A task cannot be safely dispatched to the isolated runner."""


def _validate(payload: dict, source_comment_id: int) -> tuple[str, str, str]:
    if not isinstance(payload, dict):
        raise RunnerDispatchError("Payload runner tidak valid")
    task = payload.get("task")
    task_id = payload.get("id")
    ref = payload.get("ref")
    target_sha = payload.get("target_sha")
    if not isinstance(task, str) or task not in ALLOWED_TASKS:
        raise RunnerDispatchError("Task runner tidak diizinkan")
    if not isinstance(task_id, str) or not _TASK_ID.fullmatch(task_id):
        raise RunnerDispatchError("ID tugas runner tidak valid")
    if not isinstance(ref, str) or not _BRANCH.fullmatch(ref):
        raise RunnerDispatchError("Ref branch runner tidak valid")
    if (
        ref.endswith(("/", ".", ".lock"))
        or ref.startswith("-")
        or any(
            not part
            or part.startswith(".")
            or part.endswith(".")
            or part.endswith(".lock")
            for part in ref.split("/")
        )
    ):
        raise RunnerDispatchError("Ref branch runner tidak valid")
    if not isinstance(target_sha, str) or not _SHA.fullmatch(target_sha):
        raise RunnerDispatchError("Target SHA runner harus berupa commit SHA penuh")
    if type(source_comment_id) is not int or source_comment_id <= 0:
        raise RunnerDispatchError("ID komentar sumber tidak valid")
    return task, ref, target_sha


def dispatch_task(
    payload: dict,
    source_comment_id: int,
    headers_factory: Callable[[], dict[str, str]],
    *,
    post=None,
) -> dict:
    """Dispatch one fixed task; HTTP 204 is the only accepted success response."""
    task, ref, target_sha = _validate(payload, source_comment_id)
    url = f"{API}/repos/{REPOSITORY}/actions/workflows/{WORKFLOW}/dispatches"
    request_json = {
        "ref": ref,
        "inputs": {
            "task": task,
            "task_id": payload["id"],
            "source_comment_id": str(source_comment_id),
            "target_sha": target_sha,
        },
    }
    try:
        headers = headers_factory()
        if post is None:
            import requests
            response = requests.post(
                url, headers=headers, json=request_json,
                timeout=20, allow_redirects=False,
            )
        else:
            response = post(
                url, headers=headers, json=request_json,
                timeout=20, allow_redirects=False,
            )
    except Exception as exc:
        raise RunnerDispatchError(
            "Koneksi atau autentikasi dispatch runner gagal"
        ) from exc
    if 300 <= response.status_code < 400:
        raise RunnerDispatchError("Redirect dispatch runner ditolak")
    if response.status_code != 204:
        raise RunnerDispatchError(
            f"Dispatch runner ditolak GitHub (HTTP {response.status_code}); "
            "periksa workflow tersedia di default branch dan izin Actions:write"
        )
    return {
        "status": "DISPATCHED",
        "task": task,
        "task_id": payload["id"],
        "source_comment_id": source_comment_id,
        "target_sha": target_sha,
        "workflow": WORKFLOW,
    }
