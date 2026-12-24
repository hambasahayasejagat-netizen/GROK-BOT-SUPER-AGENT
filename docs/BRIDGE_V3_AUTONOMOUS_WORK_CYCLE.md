# Bridge V3 Autonomous Work Cycle

## Purpose

Bridge V3 is a controller and durable command inbox. It polls only Issue #112 and reports only to Issue #112. Bridge V2 continues to use Issue #1 and its existing launcher; V3 must run as a separate sidecar and must never edit or restart V2.

Repository integration status (2026-12-24):
- PR #116 merged: bootstrap cursor starts at the newest existing comment, so old Issue #112 comments are not replayed on first startup.
- PR #118 merged: task execution and token-bearing Issue #112 reporting run in separate GitHub-hosted jobs. The task job has `contents: read` only; the report job has `issues: write` only and does not check out or execute repository code.
- The workflow `.github/workflows/bridge-v3-task-runner.yml` is present and active on `main`.
- These repository facts do not prove the Termux monitor is running or that the end-to-end cycle is operational.

## Command contract

Only owner-authored `GROK-CMD:` comments on Issue #112 are commands. The monitor permits `health_check`, bounded `workspace` list/read/hash/search operations, and the fixed `isolated_task` allowlist (`python_syntax`, `python_tests`, `gradle_test`, `gradle_debug_assemble`). No arbitrary shell or caller-supplied command string is accepted. Isolated tasks run only on GitHub-hosted ephemeral runners; the Termux monitor never executes repository-controlled tests or builds locally.

## Security boundaries

- Issue #112 is the exclusive V3 command/report channel; Issue #1 remains reserved for V2.
- V3 uses its own cursor, task ledger, quarantine spool, health snapshot, log, and `.bridge-v3-monitor.lock`.
- Startup bootstrap skips all comments already present at startup. Commands must be posted after the monitor has reported a fresh healthy heartbeat.
- The isolated runner workflow definition is restricted to `main`; the requested target SHA must be an ancestor of `main`.
- Local execution of repository-controlled tests/builds remains disabled. No arbitrary shell, app gestures, or device input is provided.
- The candidate monitor enforces a narrow action allowlist. Isolated runner dispatch is limited to fixed task names and the trusted `main` workflow definition; the task job has no Issue write token, while the separate report job has no checkout or repository-code execution.
- No V3 step may modify the V2 launcher or stop/restart the V2 process.

## Termux activation sequence

The repository cannot remotely start a process on the user's Android/Termux device. First run `scripts/safe_update_bridge_v3_checkout.py` from the local repository root. It fetches `origin/main`, audits tracked and untracked changes, and posts a verified metadata-only report to Issue #112. It fast-forwards only when the complete working tree is clean; if local changes exist, it leaves every file untouched and reports the blocking paths (with sensitive path names redacted). It never stashes, resets, cleans, checks out, restores, or uploads file contents.\n\nAfter the safe updater reports `CHECKOUT_SYNC=PASS`, activation requires one explicit device-side invocation of `scripts/activate_bridge_v3_sidecar.py` from the clean, current repository checkout.

That script is designed to:
1. Verify Android/Termux, the expected repository, the exact current `main` commit, required Python modules, and Issue #112 access without printing credentials.
2. Record the V2 launcher hash and refuse any action that would alter it.
3. Post a bounded preflight report to Issue #112.
4. Start the V3 candidate as a detached sidecar only if no V3 instance already owns its exclusive lock.
5. Refuse first startup if stale cursor, ledger, or quarantine state exists; never delete or reset that state automatically.
6. Wait for a fresh `HEALTHY` snapshot, then post a read-only health command and verify its owner-authored report.
7. Post a final activation report to Issue #112. No local build/test task or device gesture is executed.

The updater does not upload local file contents or diffs and never stashes, resets, cleans, checks out, or overwrites local work. The activator does not install packages, read or print secrets to the terminal, edit the V2 launcher, or execute build/test tasks locally. It requires a token that can read and write Issue #112. A failed permission check or missing report remains fail-closed.

## Acceptance criteria

V3 is considered operational only when:
- A fresh V3 health snapshot reports `HEALTHY`.
- The post-start health command is accepted and reported by the running monitor.
- Any isolated task is dispatched only through the fixed GitHub-hosted runner allowlist; no task is run locally on Termux.
- The V2 launcher hash remains unchanged and V2 continues untouched.

Until those device-side checks are completed, status is **repository integration complete; Termux activation and end-to-end runtime verification pending**.
