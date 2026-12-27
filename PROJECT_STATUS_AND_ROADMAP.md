# GROK BOT SUPER AGENT — Project History, Status, and Roadmap

Last reviewed: 2026-12-13
Repository: https://github.com/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT
GitHub coordination: Issue #1

> This document is the durable project handover/source of truth for future ChatGPT sessions. Read it before proposing more audits, creating branches/PRs, or asking the user to repeat project history. Update it when verified project state changes.

## 1. Project purpose and operating environment

GROK BOT SUPER AGENT is a locally hosted Indonesian-first AI assistant using Groq's OpenAI-compatible API. It runs on the user's Android phone through Termux and Flask. The configured default model is `openai/gpt-oss-20b`.

Known device/runtime context:
- Xiaomi M2101K6G, Android 13, MIUI V14.
- Termux Play Store build, Python 3.13.x.
- Wi-Fi only; no cellular internet.
- Flask previously used `127.0.0.1:5000`; historical local/LAN curl tests returned HTTP 200, but current live process status must be freshly verified before device integration.
- Local app data includes `memory.json`, `profile_facts.json`, and `tasks.json`.
- Termux session convention: Termux 1 runs Flask/GROK app, Termux 2 runs GitHub bridge, Termux 3 is for one-off commands.
- Never ask the user to reveal API keys, tokens, passwords, or .env contents.

## 2. Project history and completed foundations

### Stage A — Initial Flask assistant
- Flask dashboard and chat interface.
- Groq API integration; model defaults to `openai/gpt-oss-20b`.
- Local chat history and memory.
- Long-term profile facts and task management.
- Indonesian-first system behavior.
- Dashboard endpoints include health, history, facts, tasks, and chat.
- README documents Termux setup and dependency constraints.

### Stage B — Local data and dashboard security
- Private local storage hardening for memory/task data (atomic writes, symlink rejection, owner-only permissions, fsync/replace and tests across security PRs).
- Dashboard authentication/security foundation and approval-related controls.
- Security work includes PRs #43, #44, and #50 (check each PR's merge state before assuming any open-branch change is active on main).

### Stage C — Agent Core
- `agent_core.py` classifies requests and returns plans without directly executing device actions.
- `agent_api.py` exposes Agent Core status/plan/check interfaces.
- Flask registers the Agent API and includes the plan in chat responses while preserving chat/memory behavior.
- Policy examples:
  - allowed: chat response, memory read, task list, game observation/analysis;
  - approval required: memory writes/deletes, task create/update/delete, Android control;
  - blocked: wagers, transactions, shell execution, credential reads.
- PR #24, “Enforce Agent Core safety decisions before chat requests”, is confirmed merged to main (merge commit recorded as `7df6db4faa32eb2d16791ab3be98cb17efb6e83b`).
- Historical tests showed planning-only mode, no client-only approval bypass, blocked actions rejected before Groq, and Flask/chat integration.
- Do not claim Agent Core can execute Android actions; current design is planning/permission checking, not unrestricted execution.

### Stage D — Research / knowledge / modularization
- There have been follow-on branches/PRs around provider separation, chat context, research with sources, knowledge storage, and policy tests (historically PRs #29, #33, #36, #41).
- Their current merge status and compatibility with main must be checked before use. Do not assume open PR contents are present in the installed Termux checkout.
- Automated skill learning is not complete.

### Stage E — RollerCoin Game Vision
- Original screenshot-based analysis workflow and later restoration work.
- Upload validation for PNG/JPEG/WebP, bounded size/count, image decode checks, image dimension limits, private/randomized storage, and bounded analysis history.
- Manual analysis is initiated by the user; do not claim continuous autonomous gameplay observation.
- PR #51 “Restore private local RollerCoin Game Vision workflow” remains open/unmerged at last verification. It was based on a prior security branch; inspect its complete dependency chain and CI before integrating.
- PR #55 “Use recent Game Vision history as bounded chat context” remains open/unmerged at last verification; it uses bounded/read-only history context.
- Game stats previously extracted from user screenshots included R balance 0.673874, power 58.879 Eh/s (+290.13%), battery 74, device battery 68%, and PC Cyber Turbo X99 Level 3. Treat these as historical screenshot values, not current live stats.

### Stage F — Android Companion / live observation
- PR #53 “Add secure local pairing API for Android screen observation” was open/unmerged at last verification.
- PR #54 “Build Android MediaProjection companion for live Game Vision” was open/unmerged at last verification.
- Design: user manually pastes a pairing token, taps Start, and approves Android MediaProjection consent each session; visible foreground service with persistent Stop notification; capture at up to 1 fps, downscaled to max 768 px, JPEG quality 40, max 2 MiB; sends to `http://localhost:5000/game-vision/live-frame` with `X-Game-Vision-Token`; token remains in memory and frame has short TTL.
- Analysis is still a manual user-triggered Flask action. Android client must not invoke Groq directly.
- No boot receiver, hidden capture, root/ADB, AccessibilityService, input injection, gameplay automation, betting, or transactions.
- Android CI previously built a debug APK successfully, but this does NOT mean APK is installed or tested on the user's phone.
- Xiaomi MIUI 14 MediaProjection behavior, localhost routing, and live frame delivery remain unverified on-device.

### Stage G — Additional Game Vision security/privacy
At last review, these PRs were open/unmerged:
- PR #56: reject symlinked Game Vision history/live-frame paths.
- PR #57: protect local pairing controls from cross-origin requests.
- PR #58: explicit deletion of the local live Game Vision frame; pairing must be inactive, token/timestamp cleared, analysis history retained.
- Historical CI runs for PRs #56, #57, and #58 were reported successful on Python 3.12 and 3.13. Recheck current PR checks before relying on that result. PR #58 was stacked on the PR #56 branch; avoid creating further stacked branches until dependencies are resolved.

## 3. Bridge status — do not repeatedly audit without evidence

- GitHub Issue #1 is the coordination channel for Termux commands and reports.
- The bridge polls Issue #1 for `GROK-CMD:` instructions and posts `GROK-REPORT:` responses.
- Most recent positive end-to-end evidence on 2026-12-13: a newly issued `health_check` command was received and a matching `BRIDGE AKTIF` report was posted. Earlier test comment IDs included command `7662562809` and response `7662564798` (verify exact comments in Issue #1 if needed).
- This proves polling and report posting for that health_check command, not that every API endpoint works, the Flask app is currently running, or Android pairing works.
- Earlier local GitHub API probe returned HTTP 403 “Resource not accessible by personal access token”; the user adjusted PAT permissions (Issues read/write was identified as needed). Do not ask to expose the token.
- Rule: do not re-audit/rebuild Bridge just because it was historically problematic. Revisit only when a current report demonstrates a blocker. A matching new health_check is sufficient evidence for the command/report path; it is not a substitute for app/device checks.

## 4. Current verified PR snapshot (last checked 2026-12-13)

| PR | Title | Last known state | Dependency / note |
|---|---|---|---|
| #24 | Enforce Agent Core safety decisions before chat requests | MERGED | Main; merge commit 7df6db4... |
| #51 | Restore private local RollerCoin Game Vision workflow | OPEN | Based on security/atomic-private-task-storage branch |
| #53 | Add secure local pairing API for Android screen observation | OPEN | Based on Android design branch |
| #54 | Build Android MediaProjection companion for live Game Vision | OPEN | Based on PR #53 branch |
| #55 | Use recent Game Vision history as bounded chat context | OPEN | Based on PR #54 branch |
| #56 | Reject symlinked Game Vision history and live-frame paths | OPEN | Based on PR #55 branch |
| #57 | Protect local pairing controls from cross-origin requests | OPEN | Based on PR #53 branch (parallel security line) |
| #58 | Add explicit deletion for local live Game Vision frame | OPEN | Based on PR #56 branch |

Important: PR states and branch bases above are a historical snapshot. Re-fetch current PR metadata and CI checks before deciding the next integration action. The list is not guaranteed to cover every PR in the repository.

## 5. What is genuinely complete vs not complete

### Completed / supported by evidence
- Initial Flask/chat foundation and local memory/task features exist.
- Agent Core planning and policy-check architecture exists.
- PR #24 is merged to main.
- Bridge has recently demonstrated a successful Issue #1 command/report round trip.
- Several Game Vision/Android security changes have had successful CI in prior checks (recheck before merge).

### Not yet proven complete
- Current Flask process and `/health` endpoint on the phone.
- All Game Vision PR changes integrated into a single stable main branch.
- Android Companion installed on the phone.
- Pairing works on the actual Xiaomi/MIUI device.
- Live frames arrive reliably and can be analyzed from the Flask dashboard.
- Dashboard authentication is configured and enabled on the device.
- Full end-to-end acceptance test and recovery/stop behavior on device.
- Research/knowledge-store workflow complete.
- Automated skill learning complete.
- Permissioned Android action execution complete.

## 6. Overall progress estimate (scope-based, not a test result)

Historical planning estimate as of 2026-12-13: **about 48% overall**.

This is a rough scope-weighted planning estimate, not an objective CI metric and not proof of runtime readiness. Do not present it as an exact measurement. Update it only after reviewing actual merged code, CI, and device acceptance tests.

Historical subsystem estimates:
- Flask/chat/memory/tasks foundation: 100% foundation scope.
- Agent Core planning and security: about 95% of current planning/policy scope; execution features remain out of scope/incomplete.
- Research/knowledge/modularization: about 45%.
- Game Vision screenshot workflow: about 85% implementation scope, pending integration/acceptance.
- Live pairing + Android Companion: about 75% implementation scope, pending integration and device test.
- Actual Xiaomi device acceptance: 0% verified at that time.
- Automated skill learning / permissioned Android execution: about 10%.

## 7. Correct next sequence — do one finding to completion

Do not open new feature work until the current integration item has been fully inspected, tested, and CI is complete.

1. **Reconcile branches and dependencies first.** Fetch all open PRs, base/head refs, changed files, merge state, and checks. Identify the smallest coherent dependency chain. Do not create another PR just to restate an existing change.
2. **Complete the Game Vision Flask integration as one bounded work item.** Review PR #51, #53, #56, #57, #58 and the dependencies among them. Avoid parallel stacked changes. Run relevant tests and CI; fix any failure before moving on. Do not merge to main without explicit user approval.
3. **Run a single Termux backend preflight.** Only after code/CI is coherent: check Flask process, `/health`, and required Game Vision routes. Send the result to Issue #1 automatically where supported; do not ask the user to paste long logs. Do not repeatedly re-check Bridge unless its new report fails.
4. **Verify Android artifact and compatibility.** Check CI artifact availability, package/application ID, permissions, and build provenance. Do not install until the user separately approves installation.
5. **On-device acceptance test.** With explicit user approval for installation/testing, test MediaProjection consent, visible foreground notification, localhost frame delivery, manual analysis, Stop, and frame clear. Confirm no capture persists after Stop.
6. **Return to Agent Core follow-on work.** Reconcile research/provider/context/knowledge PRs after Game Vision/device stability; implement only one verified gap at a time.
7. **Longer-term learning and Android capabilities.** Design permissioned knowledge/skill learning and any Android control only after the above foundations are stable. Never implement betting, payment, credential extraction, hidden capture, or unapproved device actions.

## 8. User workflow and approval boundaries

- User shorthand: `L` / `l` / “Lanjut” = continue; `S` / `s` = last requested step was executed, inspect Issue #1 rather than asking for pasted output.
- Keep Indonesian responses short, direct, and status-oriented.
- Prefer GitHub-connected operations and remote verification over unnecessary manual Termux commands.
- If a device-only action is unavoidable, give one concise, purposeful command and make its report post to Issue #1 when feasible.
- Never ask the user to paste secrets or expose tokens.
- User explicitly authorized end-to-end project work, including merging integration PRs and installing the companion. Do not change credentials/secrets or account security settings without separate explicit approval. Android's OS installer and MediaProjection consent still require the user's on-device confirmation.
- Do not claim device execution, APK installation, current Flask health, or live capture unless directly verified.

## 9. Update discipline

Whenever this document is revisited:
1. Read this file first.
2. Fetch current PR and CI state from GitHub; historical statuses are not current truth.
3. Inspect the actual code and dependency chain before proposing changes.
4. Finish one work item and its tests/CI before starting another.
5. Update this document only with verified changes; include date, commit/PR references, tests, and any remaining device-only verification.
6. Keep the overall percentage conservative and explain what was counted.

## 10. Verified continuation update — 2026-12-13

- Re-fetched the open PR inventory. PRs #51–#59 remain open and unmerged; #51 depends on the preceding storage/security branch chain, #52 is the companion design, #53–#56 form the pairing/client/chat-context/symlink line, #57 is the parallel Origin-guard line, and #58 is stacked on #56. The wider open backlog also includes PRs #27–#50; do not assume the older PR snapshot is complete.
- Rechecked CI for PRs #50–#59. Their latest recorded Python syntax/test matrix jobs were successful at the time of this update; PR #54 also has a successful Android build job. For PR #57 specifically, both Python 3.12 and 3.13 completed dependency audit, syntax compilation, every discovered test module, and the non-destructive runtime preflight successfully after the additional Origin checks.
- Security review found that screenshot upload, screenshot analysis, and live-frame analysis were browser-triggered POST endpoints without an explicit same-origin check when optional dashboard authentication was disabled. PR #57 was extended to require a same-origin Origin header for those endpoints, while the companion frame-upload endpoint remains separately protected by loopback and short-lived pairing-token checks.
- PR #57 latest head: `3c5d8ee8bc9abcad283cb64dac89ef0f3db39d55`; title: “Protect Game Vision browser mutations from cross-origin requests”; state OPEN, unmerged. Regression tests cover missing and foreign Origin headers and preserve same-origin flows.
- This is branch/CI evidence only. No PR was merged, no device was accessed, no APK was installed, and no Termux runtime or Flask health check was performed.
- Overall scope estimate remains approximately 48%; do not increase it until the relevant integration is accepted and runtime/device validation is completed.

## 11. Consolidated integration candidate — 2026-12-13

- Opened draft PR #60, targeting `main`, from `privacy/explicit-live-frame-clear-20261213`: https://github.com/hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT/pull/60
- Purpose: replace the long dependent backend/Game Vision review chain with one consolidated review surface. It currently contains 158 commits, 47 changed files, 4,209 additions, and 137 deletions relative to `main`.
- It includes the backend/provider/research/knowledge/storage chain, screenshot Game Vision, Android Companion, chat-context integration, symlink hardening, Origin protection, and live-frame deletion. The same-origin fix from PR #57 was applied to the consolidated branch.
- PR #60 is a DRAFT and remains unmerged. Initial GitHub metadata reports mergeable=true; mergeable_state=unstable while CI is pending. Python 3.12/3.13 checks and Android build checks were queued/in progress at creation.
- Existing PRs #33–#59 have deliberately been left open; do not close them until PR #60's full CI and review prove the consolidated candidate is complete and there is a deliberate cleanup decision.
- No device installation, Termux execution, or Xiaomi acceptance test has occurred. Do not claim the app is ready for use based only on CI.

### PR #60 CI status refresh

- The pull-request event matrix for PR #60 completed Python 3.12 and Python 3.13 successfully, including dependency audit, syntax compilation, all discovered test modules, and non-destructive runtime preflight.
- The Android job is still running at the time of this update. Debug APK build/test and artifact upload are not yet confirmed.
- A separate push-event Python 3.12/3.13 matrix also completed successfully. Treat the pull-request matrix as the required review result; do not call PR #60 fully green until Android job finishes.

## 12. Android build completed — installation gated on backend deployment

- PR #60 latest observed CI state: all Python 3.12/3.13 jobs and the Android job completed successfully; PR metadata reports mergeable=true and mergeable_state=clean. PR remains DRAFT, OPEN, and unmerged.
- Android workflow run: `49045849951`; artifact `grok-game-vision-companion-debug`, artifact ID `16646164999`, 872,372 bytes, expires 2026-12-27.
- Downloaded artifact was inspected: ZIP contains `app-debug.apk` (880,747 bytes). SHA-256: `d47f71eaae3b10b550b5322ea8dc191834afabdc9b77d232e7166beeb8a84b51`.
- App ID `io.grokbot.companion`, version `0.1.0`, min SDK 26, target SDK 35. Manifest requests INTERNET, FOREGROUND_SERVICE, FOREGROUND_SERVICE_MEDIA_PROJECTION, and POST_NOTIFICATIONS; no AccessibilityService, boot receiver, or input-injection component is declared.
- Critical deployment gate: `docs/ANDROID_COMPANION_DEVICE_VALIDATION.md` explicitly says do not install/start the companion against the currently deployed Termux Flask app until the matching backend endpoints from the integration branch have been merged and deployed. Installing before that would produce unsupported endpoint errors (e.g. 404) and would not constitute a valid device test.
- User has now explicitly expressed desire for end-to-end work including APK installation. This is recorded as installation intent, but no installation has occurred. The existing separate approval requirement for merging to `main` remains until the user explicitly confirms that merge.
- The assistant cannot directly interact with the user's Android system installer or Termux session from the GitHub connector. Installation still requires the phone's system confirmation and a verified deployment of the matching Flask backend.

## 13. Integration merged — 2026-12-13

- User explicitly authorized end-to-end progress, including integration merge and companion installation.
- PR #60 was changed from draft to ready after rechecking the exact head and all pull-request workflow runs; Python 3.12, Python 3.13, and Android companion build all completed successfully.
- Rechecked the consolidated diff and confirmed same-origin enforcement is present for /game-vision/upload, /game-vision/analyze, and /game-vision/analyze-live.
- PR #60 merged successfully into main using squash merge. Merge commit: 12ff1a917b1d784575afdc95cee3ebf9f5e1be13. PR state is CLOSED / MERGED.
- Android validation checklist was updated on main: integration is merged, but deployment to Termux is still a prerequisite before installing or starting the companion.
- The APK artifact remains the previously inspected debug build from workflow run 49045849951, artifact grok-game-vision-companion-debug; recorded SHA-256: d47f71eaae3b10b550b5322ea8dc191834afabdc9b77d232e7166beeb8a84b51. Artifact expires 2026-12-27.
- No Termux deployment, Flask health check on the phone, APK installation, pairing, or live-frame acceptance test has yet been verified. Do not claim those actions have occurred.
- Candidate bridge implementation bridge_agent_v2_stage68C_candidate.py exposes bounded operations such as health_check, project_status, read_file, python_syntax, and approval-gated file updates; it is not a general remote shell. The active bridge version on the phone has not been verified from this GitHub snapshot.
- Overall project estimate remains 48% until the merged backend is deployed and verified on-device; installation and device acceptance are subsequent milestones.

## 14. Post-merge reconciliation — 2026-12-13

- Rechecked PR #60 on the repository: its squash merge is present on `main` at `12ff1a917b1d784575afdc95cee3ebf9f5e1be13`; the main-branch Python and Android push workflows passed (runs `49046852678` and `49046852664`).
- Rechecked the exact 47 changed paths in PR #60 against the changed-path lists of PRs #51, #52, #53, #54, #55, #56, #57, and #58. Every path in each of those earlier PRs is included in the consolidated PR #60 change set. Key file blob IDs for `app.py`, `game_vision_service.py`, Android `MainActivity.java`, Android `ScreenCaptureService.java`, `requirements.txt`, and `constraints-ci.txt` are identical between `main` and the former PR #58 integration branch. Their code is therefore represented in the merged main tree; the old PRs remain open as historical review threads and are not additional deployment prerequisites.
- PR #59 remains open, non-draft, documentation-only, and mergeable. Its handover document is still on `docs/project-history-roadmap-status-20261213`; this update keeps its historical sections but corrects the current state below. No merge to main was performed for PR #59.
- The open PR inventory also contains older research/provider/knowledge work (#45–#50 and earlier). These are not part of the immediate Android deployment gate; reconcile them only after the device runtime is stable, and do not assume they are already deployed to Termux.
- Main dependency pins currently require `Pillow==13.0.0` via `constraints-ci.txt` (and `Pillow>=13.0.0` in `requirements.txt`). The user's previously reported Termux package was Pillow 12.2.0. Before the next device update, check whether Termux can install the pinned version cleanly; do not assume the existing package satisfies the new requirement or overwrite local files/data. If installation fails, investigate a Termux-compatible dependency strategy on a separate branch rather than weakening the security pin without tests.
- The prior Termux deployment command has been supplied, but there is no new matching `project_status` report or device health result in Issue #1. Therefore deployment, current Flask health, pairing endpoints, and APK installation remain unverified.
- APK build provenance remains workflow run `49045849951`, artifact ID `16646164999`, expiry `2026-12-27`; it is a debug artifact and has not been installed.
- Next action remains one controlled Termux update/preflight. Stop if the local Git working tree is dirty; preserve `.env`, memory, tasks, screenshots, and other local data. After update, verify `/health`, pairing-code creation, live-frame route availability, and manual analysis route before installing the APK. Android installer and MediaProjection prompts still require on-device confirmation.
- Overall estimate remains **48%** because repository integration and CI are complete but no post-merge Termux or Xiaomi device acceptance evidence has been received.

### PR backlog cleanup — 2026-12-13

- Closed PRs #45–#58 as superseded by PR #60 after verifying that every changed path in each earlier PR is included in PR #60's 47-file integration set. Main and the consolidated branch have matching blob IDs for the substantive provider, knowledge-store, task-store, Game Vision, Android Companion, and test files checked. The later README and device-validation documentation on main intentionally contain newer deployment notes.
- Each closed PR received an explanatory comment linking to merge commit `12ff1a917b1d784575afdc95cee3ebf9f5e1be13`. Branches and commit history were not deleted.
- PR #59 remains open as the current documentation/handover PR; this branch now contains this reconciliation and backlog cleanup update. No application-code changes were made in this cleanup.
- The only immediate project blocker is still device-side deployment and acceptance. The latest Issue #1 comments still show no successful `project_status` response; the Bridge's active health_check is not a substitute for a current app/device status.

### Full integration backlog reconciliation — 2026-12-13

- Extended the superseded-PR check to PRs #27–#44. Every changed path in those PRs is included in PR #60's consolidated 47-file change set; checked blob IDs for the Python workflow, memory-store tests, research tests, Agent Core policy tests, chat-context service, and Brave provider match between `main` and the consolidated integration branch.
- Closed PRs #27–#58 with a per-PR explanation that their changes are represented by merged PR #60. This is administrative cleanup only: no source branch or commit history was deleted, and no code was reverted.
- Re-fetched the repository's open PR inventory after cleanup: PR #59 is now the only open pull request. It contains the maintained handover document and remains separate from application code.
- This reduces duplicate review surfaces and prevents accidental re-merging of long-stacked branches. The remaining work is no longer blocked by those old PRs; it is blocked by the unverified Termux deployment and device acceptance.

## 15. Bridge V3 preparation — 2026-12-26

- `main` at `d8615d110ef2b2a4acd013f090e5dfc196cc621a` contains `tests/test_bridge_v3_supervisor.py` from commits `7d21aaa` and `d8615d1`. The file has a `SyntaxError` at line 115 (`\\` line continuation) and imports supervisor modules that are not on `main`. This breaks the `main` Python check workflow and scheduled Bridge V3 runner.
- A hotfix draft branch removes the accidental broken test file from `main` so `main` CI can pass before the supervisor module lands.
- Open draft PRs #126 (partial sidecar bootstrap reporting), #127 (reject expiring static tokens), #128 (GitHub CLI refresh per request, foreground supervisor, managed start/stop), and #129 (owner-only `issue_comment` event gate) were reviewed. PR #113 is closed and superseded.
- An integration draft branch combines #126, #127, #128, and #129, resolves the workflow/test merge conflicts, extends the Bridge V3 candidate workflow paths and compile checks to cover all V3 modules and scripts, removes static bearer-token forwarding from bootstrap to the activator, adds a `termux-wake-lock` preflight to the managed starter, and updates the Bridge V3 documentation.
- `docs/BRIDGE_V3_AUTONOMOUS_WORK_CYCLE.md` now documents the preflight-only activator, the V3-only managed start/stop entry points, the foreground supervisor, the stop marker, and GitHub CLI keyring authentication. `docs/BRIDGE_V3_READY_FOR_ACTIVATION.md` records the activation checklist and evidence.
- Local verification on the integration branch: Python compile check passed, both managed shell scripts passed `bash -n`, Bridge V3 test suite passed 207 tests, and every other test module passed individually except `tests/test_pillow_cve_2026_137940.py`, which crashed locally because PyPI Pillow 13.0.0 lacks the pinned upstream fix commit `f1d7ae17...`; CI installs the pinned commit.
- Draft PR #132 removes the broken accidental `tests/test_bridge_v3_supervisor.py` from `main` with a clean single commit (1 file deletion). PR #130 is a duplicate draft whose branch history includes integration commits; it must be closed without merge. Draft PR #131 is the integration branch combining #126, #127, #128, #129, the follow-up auth/preflight/docs fixes, and the merge of PR #132 (conflict resolved by keeping the corrected supervisor test). Merge order: #132 first, then #131.
- PR #132 and PR #131 check sets passed on 2026-12-26. Latest verified integration head: `3d721c1` (runs `51908723176` Python check 3.12/3.13/3.14 and `51908723236` candidate checks 3.12/3.13); PR #132 head `b4ebf76` (runs `51909141365` Python check and `51909141277` candidate checks). Follow-up final review commit reruns CI after the PR #132 merge into the integration branch.
- Final review hardening: the `gh` token provider now builds a minimal allowlist environment (does not copy unrelated provider secrets such as `GROQ_API_KEY`/`BRAVE_SEARCH_API_KEY`) and strips `GH_TOKEN`, `GITHUB_TOKEN`, `GH_ENTERPRISE_TOKEN`, `GITHUB_ENTERPRISE_TOKEN`, and `GH_HOST`; the local Termux verification test runner strips those bearer variables from its child environment; the managed starter passes only non-secret runtime settings to `am`.
- Safe Termux helper scripts (`safe_update_bridge_v3_checkout.py`, `report_termux_checkout_diagnostics.py`, `verify_bridge_v3_termux_and_report.py`) were also migrated to fresh GitHub CLI keyring credentials; static bearer env/`.env` token loading was removed from those V3 helpers.
- Termux readiness audit added in `docs/BRIDGE_V3_TERMUX_READINESS_AUDIT.md` (Xiaomi Android 13). Verified from upstream sources: Termux `gh` 2.108.0 is available and `gh auth status --json hosts` requires gh >= 2.81; Termux `dbus` 1.16.6 and `gnome-keyring` 51.1 (x11 repo, built without PAM/systemd) are available but require manual start/unlock; `termux-wake-lock`/`termux-wake-unlock` come from `termux-tools`; `RUN_COMMAND` requires `allow-external-apps=true`; Xiaomi MIUI needs unrestricted battery, background autostart, notification, and recents lock. Managed start now requires both wake-lock helpers, verifies the keyring before submitting a task, and forwards allowlisted non-secret D-Bus/keyring/workspace settings through RUN_COMMAND arguments to the supervisor. Device-side keyring, wake lock, RUN_COMMAND, and MIUI background behavior remain unverified.
- No merge, deploy, Bridge V3 activation, device action, Bridge V2 change, launcher change, or credential change was performed. Termux keyring/D-Bus support, `termux-wake-lock`, and the managed start/stop path still need device verification after owner merge approval.

### Bridge V3 PR finalization and readiness — 2026-12-26

- Latest verified PR #131 head: `33a5ed27612469799c660709920877175c4b62e3`. CI runs `51916072133` (`Python check`, Python 3.12/3.13/3.14) and `51916072103` (`Bridge V3 candidate checks`, Python 3.12/3.13) completed SUCCESS. PR #131 remains OPEN draft, mergeable clean, 26 changed files.
- PR #132 head `b4ebf76f40b5763040d49d24901d1b27691332ac` is still OPEN draft and has CI SUCCESS. Its changed tree deletes only the accidental broken `tests/test_bridge_v3_supervisor.py` from `main`. PR #132 head is an ancestor of PR #131, so order `#132 -> #131` remains valid. PR #131 does not modify Bridge V2 or the V2 launcher.
- PR #130 remains OPEN draft and unmerged. Its tree (`e4c8af8d432ad89d61f6f8962677cc8e47a35b3b`) is identical to PR #132, while its history contains extra integration commits; close without merge after owner instruction.
- Added `docs/BRIDGE_V3_XIAOMI_ANDROID13_DEVICE_CHECKLIST.md`: staged, read-only-first Xiaomi Android 13 / Termux checklist with automatic Issue #112 reporting through the existing verified helper scripts and a manual-owner blocker table. No device command was executed.
- Ready-to-use PR #131 description (for owner or a session with GitHub PR write access) is kept in `docs/BRIDGE_V3_PR_131_DESCRIPTION.md` because this workspace has no GitHub API credential to edit PR metadata.
- No PR was merged or closed, no PR description was updated, no Bridge V3 activation occurred, and no device test was executed in this finalization step.

### Bridge V3 device readiness audit — 2026-12-26

- Audited `docs/BRIDGE_V3_XIAOMI_ANDROID13_DEVICE_CHECKLIST.md` and the scripts it uses without running any phone command, merge, activation, V2/launcher change, or authentication-store change.
- Found that V3 runtime state files created in the repo root (`bridge_v3_health.json`, `bridge_v3.log`, `bridge_v3_last_comment.txt`, ledger/spool and lock/tmp files, `.bridge-v3-monitor.lock`, `.bridge-v3-supervisor.lock`, `.bridge-v3-supervisor.stop`, `.bridge-health-*`) were not gitignored. That would make the Stage 6 preflight and safe updater fail `TRACKED_WORKTREE_NOT_CLEAN` after a managed run. Added ignore entries in `.gitignore`.
- Hardened read-only diagnostic: `scripts/report_termux_checkout_diagnostics.py` runs git with `GIT_OPTIONAL_LOCKS=0` and `GIT_TERMINAL_PROMPT=0`.
- Hardened reporting: `scripts/start_bridge_v3_managed.py`, `scripts/stop_bridge_v3_managed.py`, and `scripts/verify_bridge_v3_termux_and_report.py` use a no-redirect HTTP opener so `Authorization` is not forwarded on redirects; comment ID/body/author verification remains.
- Updated the device checklist: manual `gh auth status` uses `--no-refresh` to avoid rotating the stored token and forbids `--show-token`; check both accepted `termux.properties` paths and `am`; clarify that the verify reporter runs only `tests/test_bridge_v3_hardening.py`; add clear stop conditions for report-delivery failures, `TIMEOUT`, `REQUEST_FAILED`, and exit 1/3; add read-only lock and health snapshot checks after stop; note that background RUN_COMMAND stdout may not be visible in the shell.
- Tests run for this audit: targeted Bridge V3 script/checklist-relevant tests and syntax checks only. CI result for the audit commit is checked on PR #131 after push.
- No PR was merged or closed, no PR description was updated, no Bridge V3 activation occurred, and no device test was executed in this audit step.

### Bridge V3 final reporting and failure handling audit — 2026-12-26

- Audited every Issue #112 reporting path: `report_termux_checkout_diagnostics.py`, `start_bridge_v3_managed.py`, `stop_bridge_v3_managed.py`, `verify_bridge_v3_termux_and_report.py`, `safe_update_bridge_v3_checkout.py`, `bootstrap_bridge_v3_sidecar.py`, `activate_bridge_v3_sidecar.py`, and `report()` in `bridge_agent_v3_candidate.py`.
- Tightened comment verification to require HTTP 201, a positive integer comment ID, exact body match, and the owner login. Fixed cases that accepted HTTP 200, skipped status 201 checks, or accepted boolean IDs.
- Reporting failures now never print `PASS`: verify returns 3 with `RESULT=REPORT_FAILED`/`REPORT_DELIVERY=FAILED`, bootstrap and safe updater print `REPORT_FAILED` result lines and exit 1, start/stop print `ISSUE_112_REPORT=FAILED` and exit 1, and activator prints `ISSUE_112_REPORT=FAILED` also when GitHub auth is unavailable.
- Invalid JSON/UTF-8 responses map to fixed error codes so response snippets or credentials never reach stdout, stderr, logs, reports, or exception text. Mock tests assert the token is absent everywhere.
- Added `tests/test_bridge_v3_reporting_failures.py` covering network failure, HTTP error, redirect rejection, invalid response, non-201 status, boolean ID, and missing token/keyring for all reporting scripts. It also verifies V3 monitor report failure keeps `report_status=PENDING`, cursor unchanged, health `DEGRADED` (`NETWORK_ERROR`/`MONITOR_ERROR`), and retry delivers once without re-executing the task.
- No phone command, activation, merge, close, V2/launcher change, authentication-store change, or real credential use was performed.

### Bridge V3 final device readiness preparation — 2026-12-26

- Audited the Xiaomi Android 13 device checklist, preflight, managed start/stop, rollback, and every Termux Issue #112 reporting script against head `ba01ebf`.
- Made preflight and read-only checkout diagnostics truly read-only for the authentication store: `bridge_v3_github_auth.py` now supports `no_refresh=True` and passes `--no-refresh` to both `gh auth status` and `gh auth token`; `activate_bridge_v3_sidecar.py` and `report_termux_checkout_diagnostics.py` use it. An expired token now fails closed instead of refreshing the keyring during read-only checks.
- Fixed `bootstrap_bridge_v3_sidecar.py` to treat the preflight activator's expected exit 2 (`BRIDGE_V3_ACTIVATION=BLOCKED` / `REASON=V3_MANAGED_SUPERVISOR_REQUIRED`) as `RESULT=BLOCKED` with reason `SIDECAR_PREFLIGHT_PASSED_ACTIVATION_BLOCKED`, not as a failure or PASS. Other non-zero exits remain `SIDECAR_ACTIVATION_FAILED`.
- Updated the device checklist with 10 mandatory STOP conditions, an explicit safe V3 rollback section (managed stop only; never touch V2/launcher/auth store), `--no-refresh` preflight notes, and the non-Termux shell guard caveat.
- Verified managed start/stop and rollback paths do not touch Bridge V2 or its launcher; no `force-stop`, global Termux stop, reset/clean, or V2 launcher edit exists in the V3 path.
- Targeted tests PASS: 105 tests across the 7 affected test modules; `py_compile` PASS; `bash -n scripts/start_bridge_v3_managed.sh` PASS. CI for this commit is checked on PR #131 after push.
- No phone command, Bridge V3 activation, merge/close, V2/launcher change, authentication-store change, or real credential use was performed.
