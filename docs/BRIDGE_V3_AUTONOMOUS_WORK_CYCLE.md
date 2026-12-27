# Bridge V3 Autonomous Work Cycle

## Purpose

Bridge V3 is a controller and durable command inbox. It polls only Issue #112 and reports only to Issue #112. Bridge V2 continues to use Issue #1 and its existing launcher; V3 must run as a separate sidecar and must never edit or restart V2.

Repository integration status (2026-12-26):
- PR #116 (bootstrap cursor) and PR #118 (separate task/report jobs) are already on `main`.
- PR #126 (partial sidecar bootstrap reporting and exact remote validation), PR #127 (reject expiring static tokens), PR #128 (GitHub CLI refresh per request, foreground supervisor, managed start/stop), and PR #129 (owner-only `issue_comment` event gate) are open draft PRs. Integration draft PR #131 combines them for review and CI.
- `main` contains a broken `tests/test_bridge_v3_supervisor.py` from commits `7d21aaa` and `d8615d1`. Hotfix draft PR #132 is a clean single commit that removes that accidental file so `main` CI can pass. Merge order: #132 first, then #131; PR #131 already contains the #132 merge with the corrected supervisor test retained. PR #130 is a duplicate draft with integration commits in its history and must not be merged.
- These repository facts do not prove the Termux monitor is running or that the end-to-end cycle is operational.

## Command contract

Only owner-authored `GROK-CMD:` comments on Issue #112 are commands. The monitor permits `health_check`, bounded `workspace` list/read/hash/search operations, and the fixed `isolated_task` allowlist (`python_syntax`, `python_tests`, `gradle_test`, `gradle_debug_assemble`). No arbitrary shell or caller-supplied command string is accepted. Isolated tasks run only on GitHub-hosted ephemeral runners; the Termux monitor never executes repository-controlled tests or builds locally.

## Security boundaries

- Issue #112 is the exclusive V3 command/report channel; Issue #1 remains reserved for V2.
- V3 uses its own cursor, task ledger, quarantine spool, health snapshot, log, supervisor lock (`.bridge-v3-supervisor.lock`), stop marker (`.bridge-v3-supervisor.stop`), and monitor lock (`.bridge-v3-monitor.lock`).
- Startup bootstrap skips all comments already present at startup. Commands must be posted after the monitor has reported a fresh healthy heartbeat.
- The isolated runner workflow definition is restricted to `main`; the requested target SHA must be an ancestor of `main`.
- The scheduled runner accepts `issue_comment` events only for new comments on Issue #112 by the repository owner. Schedule, manual dispatch, and the path-filtered `.bridge-v3/trigger.txt` push remain available.
- Local execution of repository-controlled tests/builds remains disabled. No arbitrary shell, app gestures, or device input is provided.
- The candidate monitor enforces a narrow action allowlist. Isolated runner dispatch is limited to fixed task names and the trusted `main` workflow definition; the task job has no Issue write token, while the separate report job has no checkout or repository-code execution.
- No V3 step may modify the V2 launcher or stop/restart the V2 process.

## GitHub authentication

- Bridge V3 uses GitHub CLI managed credentials in `gh_cli_refresh` mode (`BRIDGE_GITHUB_AUTH_MODE=gh_cli_refresh`). Each GitHub API request obtains a fresh token through `bridge_v3_github_auth.fresh_github_token()`.
- `fresh_github_token()` builds a minimal allowlist environment for the `gh` subprocess, strips `GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, and `GH_HOST`, and does not copy unrelated secrets such as provider API keys. It then checks `gh auth status --json hosts --hostname github.com --active`. The active credential must report `state: success` and `tokenSource: keyring`. Read-only callers (preflight activator and checkout diagnostic) pass `no_refresh=True`, which adds `--no-refresh` to both `gh auth status` and `gh auth token` so they never refresh or write the authentication store.
- Accepted token families are `gho_` (refreshable OAuth), `ghp_`, and `github_pat_`. Tokens `ghs_` (installation, 1 hour), `ghu_` (GitHub App user, 8 hours), and `ghr_` (refresh token) are rejected.
- `ghp_` and `github_pat_` are accepted for compatibility, but GitHub CLI does not rotate them automatically. An expiring PAT still requires manual replacement.
- `gh auth token` runs without a short timeout on purpose: stopping `gh` during a rotating refresh can invalidate the stored refresh credential and force an interactive login.
- The supervisor, bootstrap, managed starter, and Termux verification test runner pass only restricted environments to child processes. Bearer-token environment variables are not copied, and the managed starter passes only non-secret runtime settings to `am`.
- The safe checkout updater, checkout diagnostics reporter, Termux verification reporter, managed starter, and managed stop helper also obtain a fresh GitHub CLI keyring token per report instead of reading static `GITHUB_TOKEN` values from the environment or `.env`.
- GitHub CLI can use plaintext configuration when no keyring is available, so the keyring check fails closed. Termux `gh` is currently 2.108.0; `gh auth status --json hosts` requires gh >= 2.81. Termux `gnome-keyring` 51.1 (x11 repo) is built with PAM/systemd disabled, so the Secret Service keyring must be started and unlocked manually. `DBUS_SESSION_BUS_ADDRESS` and `GNOME_KEYRING_CONTROL` exported in the terminal are not inherited by a Termux RUN_COMMAND app-shell task; managed start forwards the allowlisted values (base64url `--runtime-env` arguments) to the supervisor. Device keyring/D-Bus behavior remains unverified.

## Termux activation sequence

The repository cannot remotely start a process on the user's Android/Termux device.

1. Run `scripts/safe_update_bridge_v3_checkout.py` from the local repository root. It fetches `origin/main`, audits tracked and untracked changes, fast-forwards only when the complete working tree is clean, and posts a verified metadata-only report to Issue #112. It never stashes, resets, cleans, checks out, restores, or uploads file contents.
2. Optionally run `scripts/bootstrap_bridge_v3_sidecar.py` to create a separate clean checkout at `~/GROK-BOT-SUPER-AGENT-V3-SIDECAR`. It clones `main`, validates the exact GitHub remote and integration commit, reports partial clone failures with diagnostic retention, and never modifies the original checkout. Bearer tokens are not passed to the activator subprocess. Because the activator is preflight-only, bootstrap now handles its expected exit 2 (`BRIDGE_V3_ACTIVATION=BLOCKED` / `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`) as `RESULT=BLOCKED` with reason `SIDECAR_PREFLIGHT_PASSED_ACTIVATION_BLOCKED`, not PASS; other non-zero exits remain `SIDECAR_ACTIVATION_FAILED`.
3. Run the preflight-only activator `scripts/activate_bridge_v3_sidecar.py` from a clean, current `main` checkout. It verifies Android/Termux, the exact `main` commit, required modules, the V2 launcher hash (read-only), GitHub CLI keyring credentials, and Issue #112 access. It reads the token with `no_refresh=True` so it does not modify the authentication store. It posts a bounded preflight report and returns `BRIDGE_V3_ACTIVATION=BLOCKED` with `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`. It never spawns a detached monitor.
4. Start V3 through the V3-only Termux managed entry point `scripts/start_bridge_v3_managed.sh` (which execs `scripts/start_bridge_v3_managed.py`). It requires `allow-external-apps = true` in `termux.properties`, both `termux-wake-lock` and `termux-wake-unlock` from `termux-tools`, and a verified GitHub CLI keyring token. It submits a background Termux `RUN_COMMAND` app-shell task for `bridge_v3_supervisor.py` and forwards only allowlisted non-secret runtime settings (D-Bus/keyring address, workspace, TLS/locale) to it. It then reports `REQUEST_SUBMITTED` or `REQUEST_BLOCKED` to Issue #112. Submission does not prove the task started.
5. The foreground supervisor `bridge_v3_supervisor.py` holds `.bridge-v3-supervisor.lock`, acquires `termux-wake-lock`, runs `bridge_agent_v3_candidate.py` as a direct child, and checks the health snapshot heartbeat. It stops the child if the heartbeat is stale, invalid, or missing after the startup grace period. It restarts the child at most 3 times with backoff, then exits with `SUPERVISOR=FAILED_RESTART_LIMIT`. It releases the wake lock when it exits.
6. Stop only the V3 supervisor with `scripts/stop_bridge_v3_managed.py`. It creates the V3-only stop marker `.bridge-v3-supervisor.stop` with exclusive create, validates existing markers, and never stops Termux globally or touches the V2 launcher. This stop path is also the safe Bridge V3 rollback: V2 keeps its own launcher and process, and no reset/clean or authentication-store change is needed.

The activator does not install packages, read or print secrets to the terminal, edit the V2 launcher, execute build/test tasks locally, or perform device gestures. On Xiaomi MIUI/Android 13, the owner must also set Termux battery use to unrestricted, allow background autostart, keep the Termux notification, and lock Termux in recents; wake lock does not guarantee survival against vendor force-stop or low-memory kill. See `docs/BRIDGE_V3_TERMUX_READINESS_AUDIT.md` for the readiness matrix and `docs/BRIDGE_V3_XIAOMI_ANDROID13_DEVICE_CHECKLIST.md` for the staged owner checklist with automatic Issue #112 reporting.

## Acceptance criteria

V3 is considered operational only when:
- A fresh V3 health snapshot reports `HEALTHY`.
- The post-start health command is accepted and reported by the running monitor.
- The managed start/stop path works on the device, including wake lock, heartbeat loss recovery, bounded restarts, and stop marker.
- GitHub CLI keyring refresh works on the device and no static bearer token is used by the persistent monitor.
- Any isolated task is dispatched only through the fixed GitHub-hosted runner allowlist; no task is run locally on Termux.
- The V2 launcher hash remains unchanged and V2 continues untouched.

Until those device-side checks are completed, status is **repository integration ready for review; Termux activation and end-to-end runtime verification pending**.
