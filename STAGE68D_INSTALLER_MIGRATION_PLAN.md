# Stage 68D Installer Migration Plan (Design Only)

Status: DESIGN ONLY — NOT AUTHORIZED FOR INSTALLATION

Base reviewed candidate:
- Stage 68D candidate commit: f5507d6df7ed60088cfa44f5a879a49be3731505
- Candidate path: bridge_agent_v2_stage68D_candidate.py
- Candidate blob: 8acdab08fdd8ab5fc55f077ffe68ae7e92add301

## Verified current installer behavior

At the reviewed repository snapshot, bridge_v2_install.py:
- Maps bridge_agent_v2_stage68C_candidate.py to bridge_agent_v2.py.
- Pins INSTALL_REF to daf163ddc6b3033ea2c417a0ba2b60e71e498faa.
- Does not map Stage 68D as the installed Bridge entrypoint.
- Performs consequential operations: backs up files and boot script, replaces installer payloads, may provision V2, compiles/imports modules, may stop an existing Bridge, starts a new Bridge, and updates the Termux boot launcher.
- On failure, attempts rollback and may restart the previously detected Bridge.

Therefore running the current installer is not a passive verification step and must not be used to activate Stage 68D during the current HOLD.

## Proposed future migration design

This plan proposes a separately reviewed installer candidate. It does not modify bridge_v2_install.py and does not authorize execution.

1. Immutable source pin
   - Select one reviewed commit SHA that contains Stage 68D and every required companion file.
   - Pin all installer payload retrievals to that exact SHA.
   - Before any installation, verify each Contents API response path, declared size, decoded size, and Git blob SHA.
   - Fail closed if any file is missing, has unexpected metadata, or does not match its pinned Git blob SHA.
   - Do not fetch from a branch name, default branch, tag that can move, or unpinned latest revision.

2. Explicit source mapping
   - Map bridge_agent_v2_stage68D_candidate.py to bridge_agent_v2.py only in the new installer candidate.
   - Keep the original Stage 68C source and its historical installer mapping intact.
   - Emit a preflight manifest showing source commit, source path, destination path, blob SHA, and file size.
   - Refuse to continue if Stage 68D is absent or if the selected commit resolves to an unexpected tree.

3. Companion-file consistency
   - Pin and verify bridge_update.py, bridge_approval.py, bridge_runtime_diagnostic.py, and bridge_task_ledger_stage68B_candidate.py from the same reviewed commit unless a documented compatibility review justifies otherwise.
   - Check that the candidate's imports, function signatures, and ledger schema match those exact companion versions.
   - Do not silently combine files from different commits.

4. Dry-run / read-only preflight
   - Add an explicit dry-run mode that performs no file writes, no process inspection requiring privileged access, no process termination, no subprocess startup, no package installation, and no launcher changes.
   - Report exactly which files would be replaced and which existing files/venvs would be preserved.
   - Dry-run must not read or print token values. Credential validation should be deferred to the separately authorized installation phase.

5. Installation safety gates
   - Require a separate explicit owner authorization before any installation.
   - Require a separate explicit authorization for stopping/restarting Bridge V2 and for modifying the Termux boot launcher.
   - Default to preserving an existing V2 tree and existing virtual environment.
   - Do not run V2 provisioning or runtime smoke checks unless separately authorized.
   - Do not perform integration tests as part of this migration without explicit authorization.
   - Keep all signing secrets and unrelated GitHub environments untouched.

6. Backup and rollback
   - Create a private, uniquely named backup directory.
   - Record hashes and modes of every target before modification.
   - Refuse symlinks, non-regular target files, unexpected ownership/permissions, or a changed pre-install hash.
   - Verify each installed file against its pinned source hash.
   - Roll back only files created or replaced by this invocation and verify restored hashes.
   - Do not automatically restart a previous Bridge or alter the launcher during rollback unless that action was separately authorized.

7. Runtime handoff
   - Installation and activation must be separate phases.
   - After installation, leave the Bridge stopped unless the owner separately authorizes activation.
   - Activation must verify the expected Stage 68D source hash before launch and confirm the instance lock is held.
   - Never claim Stage 68D is active based solely on a downloaded candidate or successful file copy.

## Acceptance criteria for a future implementation

- Stage 68D source and all companion files are pinned to one immutable, reviewed commit.
- The manifest and every downloaded file pass Git blob SHA and size checks.
- The source-to-destination mapping is explicit and Stage 68C remains preserved.
- Dry-run is demonstrably side-effect-free by static inspection and separately authorized tests.
- No process stop/start, provisioning, integration test, launcher write, or credential mutation occurs without distinct owner authorization.
- Installed file hashes are verified; rollback behavior is statically reviewed.
- The owner reviews the exact diff before any installation or activation.

## Current restrictions

- HOLD remains active.
- This document does not authorize installation, activation, testing, import, or runtime execution.
- Do not run bridge_v2_install.py.
- Do not stop or restart Bridge V2.
- Do not modify start-grok-bridge, .env, credentials, signing secrets, or GitHub environments.
- Do not merge or create/update any pull request.
- PR #110 and PR #3–#6 remain OPEN / DRAFT / UNMERGED.
- GESTURE_EXECUTION_ENABLED=false and AI_DECISION_ENGINE_READY=false remain unchanged.

## Current status

Design document only. No installer source changed. No tests, imports, integration tests, or runtime checks were run.
