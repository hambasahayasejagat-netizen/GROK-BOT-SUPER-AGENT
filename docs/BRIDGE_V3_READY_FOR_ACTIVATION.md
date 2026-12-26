# Bridge V3 — READY FOR ACTIVATION Checklist

Status date: 2026-12-26. Scope: repository integration and safe automated checks only. No device action, no Bridge V2 change, no activation, no merge, and no deploy was performed during preparation.

Legend: DONE = verified in repository or automated tests. PENDING = needs owner review/merge. DEVICE = needs on-device verification after merge.

## Requirements

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | `main` CI passes | PENDING | `main` is currently broken by `tests/test_bridge_v3_supervisor.py` (`SyntaxError` at line 115). Draft hotfix PR #132 (clean single commit) removes the accidental file; its checks pass. PR #130 is a duplicate draft with integration commits in its history and must not be merged. Owner merge required. |
| 2 | All Bridge V3 modules present and integrated | PENDING | Integration draft PR #131 combines PR #126, #127, #128, #129 and merges PR #132. Local compile check passes. Owner merge required. |
| 3 | GitHub auth is secure and refreshable | PENDING | `bridge_v3_github_auth.py` uses `gh` keyring check plus fresh token per request; static bearer env is not passed to monitor/supervisor/bootstrap child. Safe updater, diagnostics reporter, verification reporter, managed start, and managed stop also use fresh CLI credentials. Device keyring/D-Bus test still required. |
| 4 | Supervisor, heartbeat, lock, stop, recovery correct | DONE (tests) | `tests/test_bridge_v3_supervisor.py` covers token-stripped env, foreground ownership, stop marker symlink rejection, non-finite/future heartbeat rejection, heartbeat loss child stop, child reap on exception, monotonic clock, wake-lock failure handling, bounded restarts, stop prevents restart, and wake-lock preflight. |
| 5 | GitHub reporting works and is verifiable | DONE (static/tests) | Candidate, activator, bootstrap, start, and stop verify created comment ID/body/author. Workflow tests cover owner gate, isolated permissions, artifact bounds, and untrusted output markers. Live Issue #112 post is not executed by tests. |
| 6 | Workflow and task queue secure | DONE (tests) | PR #129 event gate merged into integration branch; scheduled and direct comment workflows validate owner, Issue #112, exact fields, allowlisted tasks, and `ref=main`. Task job has `contents: read`; report job has `issues: write` and no checkout. |
| 7 | CI green on integration candidate | DONE (draft PR) / PENDING merge | Latest PR #131 head checks pass: `Python check` on Python 3.12/3.13/3.14 and `Bridge V3 candidate checks` on 3.12/3.13. `main` itself stays red until PR #132 is merged. |
| 8 | No unexplained test failures | DONE (local safe tests) | Bridge V3 tests: 207 passed. Safe checkout updater/diagnostics tests: 8 passed. All other test modules passed individually against local venv except `test_pillow_cve_2026_137940.py`, which crashed because local PyPI Pillow 13.0.0 lacks the pinned upstream fix commit `f1d7ae17...`; CI installs the pinned commit. |
| 9 | Integration conflicts resolved | DONE | Merge conflicts in `bridge-v3-check.yml` and `tests/test_bridge_v3_supervisor.py` resolved to the corrected supervisor version. The integration branch also merges PR #132 (delete broken test file); the modify/delete conflict was resolved by keeping the corrected supervisor test, so merging #132 first and then #131 has no conflict. |
| 10 | Documentation matches implementation | DONE | `docs/BRIDGE_V3_AUTONOMOUS_WORK_CYCLE.md` updated for preflight-only activator, managed supervisor, stop marker, wake lock, and GitHub CLI keyring auth. |
| 11 | Traceable commits and PRs | DONE (draft) / PENDING merge | PR #132 (main CI hotfix, 1 file deletion, clean history) and PR #131 (integration, 25 files, includes merge of PR #132) are open drafts. Commits in #131 include merges of PR #126, #127, #128, #129 branches plus follow-up commits `9abaa34`, `d0125d6`, `3d721c1`, `c4af27c`, and the final review commit. Merge order: #132 first, then #131. PR #130 is a duplicate and must be closed without merge. |
| 12 | Device activation acceptance | DEVICE | Requires clean Termux checkout, `gh` keyring check, `termux-wake-lock`, `allow-external-apps=true`, managed start, fresh `HEALTHY` snapshot, Issue #112 health report, stop test, and V2 launcher hash unchanged. |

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
3. Verify `gh auth status --json hosts --hostname github.com --active` reports `tokenSource: keyring` on Termux and that GNOME Keyring/D-Bus unlock works on the device.
4. Verify `termux-wake-lock`/`termux-wake-unlock` exist and `~/.termux/termux.properties` has `allow-external-apps = true`.
5. Run the device activation checks in `docs/BRIDGE_V3_AUTONOMOUS_WORK_CYCLE.md` only after explicit approval. Do not modify the V2 launcher or authentication store without separate approval.
