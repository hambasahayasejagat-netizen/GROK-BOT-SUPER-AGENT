# Bridge V3 Workspace Capabilities — Design and Rollout

## Goal
Remove the V2 allowlist bottleneck for ordinary project work without creating an unrestricted remote shell. Keep the existing `GROK-CMD:` transport and automatic GitHub reporting.

## Proposed structured operations
- `workspace.list`: bounded recursive file listing under one configured workspace root.
- `workspace.read`: UTF-8 file excerpts with offset/size limits.
- `workspace.search`: bounded text search with file/byte/result caps.
- `workspace.hash`: SHA-256 for file integrity checks.
- `workspace.git_status`: read-only Git status.
- `workspace.run`: named development tasks only (Python syntax/tests and Gradle tasks/build).

## Boundary model
- One explicit `BRIDGE_WORKSPACE_ROOT`; never accept a root path from a command payload.
- Reject absolute paths, traversal, symlinks, non-regular files and paths resolving outside the root.
- Never return environment variables, `.env`, tokens, credentials or arbitrary process environments.
- Never interpolate user strings into shell commands; use fixed argv task definitions and `shell=False`.
- Bound file sizes, search bytes, output bytes and task timeouts.
- Keep build/test separate from install/sign/publish/deploy. Local task execution is unconditionally denied on every host until a separately provisioned isolated runner is integrated. The legacy opt-in variable cannot enable execution.
- All commands retain task IDs, source comment IDs, timestamps, operation names, exit codes and bounded output in the Bridge audit ledger.

## Rollout
1. Add this module as an isolated candidate; do not modify the active V2 process or launcher.
2. Add unit tests for path traversal, symlinks, limits, allowlisted tasks and subprocess boundaries.
3. Integrate the structured `workspace` action into a V3 candidate handler, preserving the V2 protocol.
4. Run CI and static review. No imports/integration tests against the active Termux process.
5. Deploy side-by-side under a separate process/lock and separate log/ledger. Verify health/report delivery.
6. Only after proof and owner approval, switch the launcher. Keep a documented rollback to V2.

## Explicit non-goals
- No unrestricted `shell`, `exec`, arbitrary command strings or arbitrary working directories.
- No reading credentials or files outside the configured workspace.
- No automatic app installation, device gestures, signing, publishing, PR merge, Bridge restart or launcher mutation.

## Isolated command channel
- Bridge V2 continues polling Issue #1.
- The Bridge V3 candidate is pinned to Issue #112 for commands and reports, so both processes cannot execute the same incoming command.
- V3 delivery markers, cursor, task ledger, and process lock use V3-specific names.
- Initial V3 testing is limited to health and read-only workspace operations. The V3 candidate rejects `apply_update`.


## Bounded lock and quarantine delivery
- Ledger sidecar locking uses non-blocking acquisition with a monotonic deadline (default 0.5 seconds), bounded retry sleeps, and a typed timeout. Timeout diagnostics include holder PID, recorded acquisition age and wait duration.
- The lock sidecar retains the last holder metadata (PID, wall-clock acquisition time, host label and optional session label). A stale age is diagnostic only: the process never breaks a lock based on age or PID heuristics.
- A rejected command that cannot be admitted to the main task ledger is first persisted idempotently in `bridge_v3_quarantine_spool.json` using a separate lock, bounded size, fsync and atomic replacement. The polling cursor may advance only after this local persistence succeeds.
- GitHub quarantine reporting is a separate retry queue with exponential backoff and a hard cap of 12 attempts; exhausted items remain in the spool for manual review. A network/reporting failure does not block subsequent commands; local spool corruption, capacity exhaustion or lock timeout still fails closed and prevents cursor advancement.
- The main task ledger and quarantine spool each use same-directory temporary files, fsync and atomic replacement. They are not a cross-file transaction; startup reconciliation and stable spool IDs provide idempotence across crash windows.
- Comments that fail the exact owner-and-prefix check are ignored as commands: they do not call `bridge_task_ledger.begin()` or create task records. The polling cursor (`STATE`) still advances over these comments so the monitor does not repeatedly fetch the same untrusted input; this cursor is distinct from the task ledger and is not a task-execution cursor.
- Local task execution is explicitly refused on every host, even when the legacy local opt-in variable is set. The bridge has no kernel-enforced workspace sandbox, path confinement, or resource isolation. Task execution must move to a separately provisioned ephemeral CI/container/VM runner before being enabled.

## Activation and authentication notes (2026-12-26)
- `scripts/activate_bridge_v3_sidecar.py` is a preflight-only check. It never starts a detached monitor. Managed startup uses `scripts/start_bridge_v3_managed.sh` and `scripts/stop_bridge_v3_managed.py` with the foreground supervisor `bridge_v3_supervisor.py`.
- Persistent V3 processes require `BRIDGE_GITHUB_AUTH_MODE=gh_cli_refresh` and obtain a fresh token from GitHub CLI per request. Static bearer-token environment overrides are stripped from child processes.
- The supervisor holds `.bridge-v3-supervisor.lock`, watches the health snapshot heartbeat, stops a stale or invalid child, restarts at most 3 times, and consumes the V3-only `.bridge-v3-supervisor.stop` marker.
- See `docs/BRIDGE_V3_AUTONOMOUS_WORK_CYCLE.md` and `docs/BRIDGE_V3_READY_FOR_ACTIVATION.md` for the full sequence and checklist.
