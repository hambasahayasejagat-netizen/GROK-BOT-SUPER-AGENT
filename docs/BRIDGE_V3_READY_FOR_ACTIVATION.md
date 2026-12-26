# Bridge V3 — READY FOR ACTIVATION Checklist

Status date: 2026-12-26. Scope: repository integration and safe automated checks only. No device action, no Bridge V2 change, no activation, no merge, and no deploy was performed during preparation.

Legend: DONE = verified in repository or automated tests. PENDING = needs owner review/merge. DEVICE = needs on-device verification after merge.

## Requirements

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | `main` CI passes | PENDING | `main` is currently broken by `tests/test_bridge_v3_supervisor.py` (`SyntaxError` at line 115). Draft hotfix PR #132 (clean single commit) removes the accidental file; its checks pass. PR #130 is a duplicate draft with integration commits in its history and must not be merged. Owner merge required. |
| 2 | All Bridge V3 modules present and integrated | PENDING | Integration draft PR #131 combines PR #126, #127, #128, #129 and merges PR #132. Local compile check passes. Owner merge required. |
| 3 | GitHub auth is secure and refreshable | PENDING (device) | `bridge_v3_github_auth.py` uses `gh auth status --json hosts --hostname github.com --active` (gh >= 2.81) and requires `state: success` with `tokenSource: keyring`; static bearer env is not passed to monitor/supervisor/bootstrap child. Managed start verifies a fresh keyring token before submitting a task and forwards allowlisted D-Bus/keyring settings to the RUN_COMMAND supervisor. Termux `gh` 2.108.0 is available, but GNOME Keyring/D-Bus unlock on the device is still unverified. |
| 4 | Supervisor, heartbeat, lock, stop, recovery correct | DONE (tests) | `tests/test_bridge_v3_supervisor.py` covers token-stripped env, runtime-env allowlist handoff, foreground ownership, stop marker symlink rejection, non-finite/future heartbeat rejection, heartbeat loss child stop, child reap on exception, monotonic clock, wake-lock/unlock preflight, keyring preflight before submit, bounded restarts, stop prevents restart, and wake-lock preflight. |
| 5 | GitHub reporting works and is verifiable | DONE (static/tests) | Candidate, activator, bootstrap, start, and stop verify created comment ID/body/author. Workflow tests cover owner gate, isolated permissions, artifact bounds, and untrusted output markers. Live Issue #112 post is not executed by tests. |
| 6 | Workflow and task queue secure | DONE (tests) | PR #129 event gate merged into integration branch; scheduled and direct comment workflows validate owner, Issue #112, exact fields, allowlisted tasks, and `ref=main`. Task job has `contents: read`; report job has `issues: write` and no checkout. |
| 7 | CI green on integration candidate | DONE (draft PR) / PENDING merge | Last CI-verified head before the device-readiness audit: `33a5ed2`, `Python check` run `51916072133` on Python 3.12/3.13/3.14 and `Bridge V3 candidate checks` run `51916072103` on 3.12/3.13 all SUCCESS. The follow-up device-readiness audit commit adds `.gitignore`/script/checklist hardening; check the current PR #131 head checks for its CI result. `main` itself stays red until PR #132 is merged. |
| 8 | No unexplained test failures | DONE (local safe tests) | Bridge V3 tests: 212 passed. Safe checkout updater/diagnostics tests: 8 passed. All other test modules passed individually against local venv except `test_pillow_cve_2026_137940.py`, which crashed because local PyPI Pillow 13.0.0 lacks the pinned upstream fix commit `f1d7ae17...`; CI installs the pinned commit. |
| 9 | Integration conflicts resolved | DONE | Merge conflicts in `bridge-v3-check.yml` and `tests/test_bridge_v3_supervisor.py` resolved to the corrected supervisor version. The integration branch also merges PR #132 (delete broken test file); the modify/delete conflict was resolved by keeping the corrected supervisor test, so merging #132 first and then #131 has no conflict. |
| 10 | Documentation matches implementation | DONE | `docs/BRIDGE_V3_AUTONOMOUS_WORK_CYCLE.md` updated for preflight-only activator, managed supervisor, stop marker, wake lock, runtime-env handoff, and GitHub CLI keyring auth. `docs/BRIDGE_V3_TERMUX_READINESS_AUDIT.md` records the Xiaomi Android 13 / Termux readiness matrix and the follow-up checklist/script audit. The device checklist now uses `gh auth status ... --no-refresh` for manual inspection and ignores V3 runtime state files in `.gitignore`. |
| 11 | Traceable commits and PRs | DONE (draft) / PENDING merge | PR #132 (main CI hotfix, 1 file deletion, clean history, head `b4ebf76`) and PR #131 (integration, 26 files, includes merge of PR #132, latest head `33a5ed2`) are open drafts. Commits in #131 include merges of PR #126, #127, #128, #129 branches plus follow-up commits `9abaa34`, `d0125d6`, `3d721c1`, `c4af27c`, `1a1d65a`, `700641b`, and `33a5ed2`. Merge order: #132 first, then #131. PR #130 is a duplicate (same tree as PR #132) and must be closed without merge. |
| 12 | Device activation acceptance | DEVICE | Requires clean Termux checkout, `gh` keyring check, unlocked Secret Service (D-Bus + gnome-keyring), `am`, `termux-wake-lock` and `termux-wake-unlock`, `allow-external-apps=true`, Xiaomi battery/autostart/background settings, managed start, fresh `HEALTHY` snapshot, Issue #112 health report, stop test, and V2 launcher hash unchanged. V3 runtime state files are now gitignored so the post-test preflight is not blocked by untracked runtime files. Follow the staged checklist in `docs/BRIDGE_V3_XIAOMI_ANDROID13_DEVICE_CHECKLIST.md`; readiness matrix is in `docs/BRIDGE_V3_TERMUX_READINESS_AUDIT.md`. |

## Local verification commands

Run from a clean checkout with the pinned CI dependencies:

```bash
python -m compileall -q app.py agent_core.py agent_api.py approval_security.py dashboard_auth.py dashboard_auth_setup.py bridge_task_ledger_stage68B_candidate.py bridge_agent_v2_stage68C_candidate.py bridge_v3_workspace.py bridge_v3_github_auth.py bridge_v3_supervisor.py bridge_v3_runner.py bridge_agent_v3_candidate.py bridge_v3_quarantine_spool.py bridge_v3_health.py bridge_update.py bridge_approval.py bridge_local_approve.py bridge_runtime_diagnostic.py bridge_v2_install.py termux_preflight_stage68C.py providers services scripts tests
bash -n scripts/update_termux_safe.sh scripts/start_bridge_v3_managed.sh
python -m unittest discover -s tests -p 'test_bridge_v3_*.py' -v
python termux_preflight_stage68C.py
```

## Owner actions required before activation

1. Close PR #130 without merge. It is a duplicate with integration commits in its branch history; use PR #132 instead.
2. Review and merge PR #132 first (clean single-commit removal of accidental `tests/test_bridge_v3_supervisor.py` from `main`). This makes `main` CI green.
3. Review and merge PR #131 second (integration branch already contains PR #132 and keeps the corrected supervisor test). Optionally close PR #126–#129 as superseded after verifying.
4. Verify `gh --version` is at least 2.81 and `gh auth status --json hosts --hostname github.com --active --no-refresh` reports `tokenSource: keyring` on Termux. Use `--no-refresh` for manual inspection so the read-only check does not rotate the stored credential; never add `--show-token`. Start D-Bus session bus and `gnome-keyring-daemon --start --components=secrets`; unlock the keyring manually because Termux's `gnome-keyring` is built with PAM/systemd disabled. Export `DBUS_SESSION_BUS_ADDRESS`, `GNOME_KEYRING_CONTROL`, and `XDG_RUNTIME_DIR` in the same shell before managed start so the launcher can forward them to the task.
5. Verify `am`, `termux-wake-lock`, and `termux-wake-unlock` exist (`termux-tools` provides the wake-lock helpers; Termux:API is not required), and `~/.termux/termux.properties` or `~/.config/termux/termux.properties` has `allow-external-apps = true` (reload Termux settings after changes).
6. On Xiaomi MIUI/Android 13, set Termux battery use to unrestricted/no restrictions, allow background autostart, keep the Termux notification, and lock Termux in recents. Wake lock does not guarantee survival against vendor force-stop or low-memory kill.
7. Run the staged device checklist in `docs/BRIDGE_V3_XIAOMI_ANDROID13_DEVICE_CHECKLIST.md` only after explicit approval. Each reporting step posts a verified metadata report to Issue #112. Do not modify the V2 launcher or authentication store without separate approval.
