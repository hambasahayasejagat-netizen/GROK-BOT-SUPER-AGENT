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
- Follow-up hardening commits `1a1d65a`, `700641b`, and `33a5ed2`.

## Latest verified state

- Last CI-verified head before the device-readiness audit: `33a5ed2` (`docs: align Termux readiness environment allowlist`), parent hardening commit `700641b` (`fix(bridge-v3): harden managed start and document Termux readiness audit`).
- CI on `33a5ed2`: `Python check` run `51916072133` (Python 3.12, 3.13, 3.14) SUCCESS; `Bridge V3 candidate checks` run `51916072103` (Python 3.12, 3.13) SUCCESS.
- The follow-up device-readiness audit commit (see the current PR #131 head and its checks) adds `.gitignore` entries for V3 runtime state, `GIT_OPTIONAL_LOCKS=0` for the read-only checkout diagnostic, no-redirect HTTP reporting in start/stop/verify helpers, and checklist fixes including `--no-refresh` for manual `gh auth status`.
- The final reporting/failure-handling audit commit requires HTTP 201 plus positive integer ID/body/owner verification on every Issue #112 report, maps invalid responses to fixed error codes, prevents `PASS` output when delivery fails, and adds `tests/test_bridge_v3_reporting_failures.py` with mock-only network, HTTP error, redirect, invalid response, and missing token/keyring tests.
- Local regression evidence from the final review: 212 Bridge V3 tests PASS (`python -m unittest discover -s tests -p 'test_bridge_v3_*.py'`); 8 safe checkout updater/diagnostics tests PASS (`test_safe_bridge_v3_checkout_updater.py`); compile check PASS; `bash -n scripts/start_bridge_v3_managed.sh scripts/update_termux_safe.sh` PASS.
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
- Owner actions still required: close PR #130 without merge, merge PR #132 then PR #131, install/verify packages, start/unlock keyring manually, then follow the device checklist. Do not change the authentication store without separate approval.
- Unrelated local working-tree changes (`requirements.txt` temporalio addition and `temporal/`) are not part of this branch.
