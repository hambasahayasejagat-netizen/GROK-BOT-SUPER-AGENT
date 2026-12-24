# Bridge V3 Autonomous Work Cycle

## Purpose

Bridge V3 is a controller and durable command inbox. It polls only Issue #112 and reports only to Issue #112. Bridge V2 continues to use Issue #1 and its existing launcher; V3 must run as a separate sidecar and must never edit or restart V2.

Repository integration status (2026-12-24):
- PR #116 merged: bootstrap cursor starts at the newest existing comment, so old Issue #112 comments are not replayed on first startup.
- PR #118 merged: task execution and token-bearing Issue #112 reporting run in separate GitHub-hosted jobs. The task job has `contents: read` only; the report job has `issues: write` only and does not check out or execute repository code.
- The workflow `.github/workflows/bridge-v3-task-runner.yml` is present and active on `main`.
- These repository facts do not prove the Termux monitor is running or that the end-to-end cycle is operational.

## Command contract

Only owner-authored `GROK-CMD:` comments on Issue #112 are commands. Supported actions include read-only `health_check`, bounded `workspace` operations, and `isolated_task`.

The isolated runner accepts only:
- `python_syntax`
- `python_tests`
- `gradle_test`
- `gradle_debug_assemble`

It rejects arbitrary shell strings, arbitrary working directories, package installation, signing, publishing, deployment, PR merge, and device gestures. The Termux monitor is a controller only; repository-controlled tests/builds execute on an ephemeral GitHub-hosted runner.

## Security boundaries

- Issue #112 is the exclusive V3 command/report channel; Issue #1 remains reserved for V2.
- V3 uses its own cursor, task ledger, quarantine spool, health snapshot, log, and `.bridge-v3-monitor.lock`.
- Startup bootstrap skips all comments already present at startup. Commands must be posted after the monitor has reported a fresh healthy heartbeat.
- The isolated task job receives `contents: read` only and no issue-write token.
- The separate report job receives `issues: write` only; it does not checkout, install dependencies, or execute repository-controlled code.
- Task output is an untrusted, bounded artifact. The report job rejects symlink/special-file paths and reads at most 12 KB.
- Local execution of repository-controlled tests/builds remains disabled. No arbitrary shell, app gestures, or device input is provided.
- No V3 step may modify the V2 launcher or stop/restart the V2 process.

## Termux activation sequence

The repository cannot remotely start a process on the user's Android/Termux device. Activation therefore requires one explicit device-side invocation of `scripts/activate_bridge_v3_sidecar.py` from the clean, current repository checkout.

That script is designed to:
1. Verify Android/Termux, the expected repository, the current `main` commit, required Python modules, Issue #112 access, and the active runner workflow without printing credentials.
2. Record the V2 launcher hash and refuse any action that would alter it.
3. Post a bounded preflight report to Issue #112.
4. Start the V3 candidate as a detached sidecar only if no V3 instance already owns its exclusive lock.
5. Wait for a fresh `HEALTHY` snapshot, then post a read-only health command.
6. After the health report is verified, submit one bounded `python_syntax` task against the exact current `main` SHA. The task runs only on the isolated GitHub-hosted runner.
7. Wait for the runner's verified report and post a final activation report to Issue #112.

The script does not install packages, read or print secrets to the terminal, edit the V2 launcher, or execute build/test tasks locally. It requires a token that can read/write Issue #112 and dispatch GitHub Actions. A failed permission check or missing report remains fail-closed.

## Acceptance criteria

V3 is considered operational only when:
- A fresh V3 health snapshot reports `HEALTHY`.
- The post-start health command is accepted and reported by the running monitor.
- The isolated `python_syntax` task is dispatched against the exact `main` SHA.
- The separate report job posts a verified `PASS` result to Issue #112.
- The V2 launcher hash remains unchanged and V2 continues untouched.

Until those device-side checks are completed, status is **repository integration complete; Termux activation and end-to-end runtime verification pending**.
