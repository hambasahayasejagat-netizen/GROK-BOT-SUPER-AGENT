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
- Keep build/test separate from install/sign/publish/deploy. Task execution is denied by default and requires the local device environment variable `BRIDGE_WORKSPACE_ALLOW_TASK_EXECUTION=1`; a remote workspace payload cannot enable it. This is not an OS sandbox: opted-in tasks still execute repository code with the Termux user permissions.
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
