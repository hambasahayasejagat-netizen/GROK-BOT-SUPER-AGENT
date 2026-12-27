# Prepared PR #131 description

Status: not applied by the assistant because this workspace has no GitHub PR metadata write credential. Copy this text into the PR #131 description with an account that has permission, or let the owner apply it. This file is not a GitHub comment.

---

## Scope

Integration draft branch based on `main` that brings together open Bridge V3 PRs and follow-up hardening. Existing source PRs are not merged; owner decides whether to merge this branch or merge the source PRs in order.

Includes:
- PR #129: owner-only `issue_comment` event gate on Issue #112.
- PR #126: partial sidecar bootstrap reporting and exact GitHub remote validation.
- PR #127: reject expiring static token families (`ghs_`, `ghu_`, `ghr_`).
- PR #128: GitHub CLI keyring refresh per API request, foreground supervisor, managed start/stop scripts, wake-lock support.
- Follow-up hardening commits `1a1d65a`, `700641b`, `33a5ed2`, `54f3e2f`, and `ba01ebf`.

## Latest verified state

- Last CI-verified head before the final device-readiness audit: `ba01ebf` (`fix(bridge-v3): harden Issue 112 report failure handling`). CI 5/5 SUCCESS: `Python check` run `51950068163` (Python 3.12, 3.13, 3.14) and `Bridge V3 candidate checks` run `51950068167` (Python 3.12, 3.13).
- The device-readiness audit commit adds `.gitignore` entries for V3 runtime state, `GIT_OPTIONAL_LOCKS=0` for the read-only checkout diagnostic, no-redirect HTTP reporting in start/stop/verify helpers, and checklist fixes including `--no-refresh` for manual `gh auth status`.
- The final reporting/failure-handling audit commit requires HTTP 201 plus positive integer ID/body/owner verification on every Issue #112 report, maps invalid responses to fixed error codes, prevents `PASS` output when delivery fails, and adds `tests/test_bridge_v3_reporting_failures.py` with mock-only network, HTTP error, redirect, invalid response, and missing token/keyring tests.
- The final device-readiness preparation commit (current PR #131 head) makes preflight and read-only checkout diagnostics use `fresh_github_token(no_refresh=True)` so `gh auth status`/`gh auth token` never refresh or write the authentication store; changes `bootstrap_bridge_v3_sidecar.py` to report the activator's expected exit 2 preflight block as `RESULT=BLOCKED` (not FAILED or PASS); and adds 10 explicit STOP conditions plus a V3-only rollback section to the checklist.
- Local regression evidence for this preparation commit (targeted tests touched by the change): 105 tests PASS across `test_bridge_v3_reporting_failures`, `test_bridge_v3_github_auth`, `test_bridge_v3_activation_script`, `test_safe_bridge_v3_checkout_updater`, `test_bridge_v3_sidecar_bootstrap`, `test_bridge_v3_supervisor`, and `test_bridge_v3_hardening`; `py_compile` PASS; `bash -n scripts/start_bridge_v3_managed.sh` PASS. Earlier full Bridge V3 suite evidence: 212 tests PASS; compile check PASS; `bash -n scripts/update_termux_safe.sh scripts/start_bridge_v3_managed.sh` PASS.
- No Bridge V2, V2 launcher, or authentication store change is in the diff.
- Merge order remains PR #132 first, then PR #131. PR #131 already contains the PR #132 merge with the corrected supervisor test retained. PR #130 is a duplicate of PR #132 and must be closed without merge.

## Termux readiness audit summary

- `gh` Termux 2.108.0 is available and meets the gh >= 2.81 requirement for `gh auth status --json hosts`. The V3 code requires `state: success` and `tokenSource: keyring`.
- `dbus` 1.16.6 and `gnome-keyring` 51.1 (x11 repo) are available, but Termux's `gnome-keyring` is built with PAM/systemd disabled, so the Secret Service keyring must be started and unlocked manually. It does not unlock automatically at boot.
- `termux-wake-lock` and `termux-wake-unlock` come from `termux-tools`. Managed start checks both helpers and verifies a fresh keyring token before submitting the Termux task.
- `RUN_COMMAND` requires `allow-external-apps = true` in `~/.termux/termux.properties`.
- Managed start forwards only an allowlisted non-secret runtime environment (including D-Bus/keyring settings and `XDG_RUNTIME_DIR`) through base64url `--runtime-env` arguments; token environment variables are stripped by the supervisor and auth helper.
- Xiaomi MIUI/Android 13 needs unrestricted battery, background autostart, Termux notification, and recents lock. Wake lock does not guarantee survival against vendor force-stop or low-memory kill.
- Staged owner checklist with automatic Issue #112 reporting: `docs/BRIDGE_V3_XIAOMI_ANDROID13_DEVICE_CHECKLIST.md`. Readiness matrix: `docs/BRIDGE_V3_TERMUX_READINESS_AUDIT.md`.

## Not performed / still blocked

- No device test has been run.
- Bridge V3 has not been activated.
- GNOME Keyring/D-Bus unlock, `gh` keyring token source, wake-lock behavior, `allow-external-apps`, MIUI background survival, managed start/stop, heartbeat/Issue #112 reporting, and V2 launcher hash stability still need device verification.
- A live GitHub API report with real credentials was not posted; all failure tests use mocks.
- Owner actions still required: close PR #130 without merge, merge PR #132 then PR #131, install/verify packages, start/unlock keyring manually, then follow the device checklist. Do not change the authentication store without separate approval. If the stored OAuth token needs a refresh, preflight/diagnostic fail closed with `--no-refresh`; that must be handled manually by the owner.
- PR #131 metadata update is still blocked in this workspace because it has no GitHub PR metadata write credential; the prepared text in this file is ready to apply.
- Unrelated local working-tree changes (`requirements.txt` temporalio addition and `temporal/`) are not part of this branch.
