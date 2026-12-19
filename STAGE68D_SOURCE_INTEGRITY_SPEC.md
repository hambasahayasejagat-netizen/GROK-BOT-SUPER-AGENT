# Stage 68D Source Integrity and Preflight Specification

Status: DESIGN ONLY — NOT AUTHORIZED FOR IMPLEMENTATION EXECUTION OR INSTALLATION

## 1. Immutable source snapshot

The reviewed Stage 68D source snapshot is:

- Repository: hambasahayasejagat-netizen/GROK-BOT-SUPER-AGENT
- Commit: f5507d6df7ed60088cfa44f5a879a49be3731505
- Branch used for review: work/stage68d-config-isolation
- Installer migration plan is maintained separately; it is not the payload source pin.

Every payload must be fetched from this exact commit SHA. A branch, tag, default-branch name, or moving ref is not an acceptable substitute.

## 2. Required Bridge payload manifest

The initial migration scope is limited to these five payloads:

| Source path | Destination path | Expected Git blob SHA-1 |
|---|---|---|
| bridge_agent_v2_stage68D_candidate.py | bridge_agent_v2.py | 8acdab08fdd8ab5fc55f077ffe68ae7e92add301 |
| bridge_task_ledger_stage68B_candidate.py | bridge_task_ledger_stage68B_candidate.py | 0144cdf17fda2afca3c8b47745ae00a2027ee561 |
| bridge_update.py | bridge_update.py | dda3aff9e7eea8acb652035a84fb86744100433d |
| bridge_approval.py | bridge_approval.py | deab599a2fc660826057844d84c4bd8b8cf0a98b |
| bridge_runtime_diagnostic.py | bridge_runtime_diagnostic.py | 259fa8b4eaabed7b7790e9094b7c1e58a5691c5e |

These values are the expected source identities recorded during the static review. Before implementation, independently re-read the commit tree and verify every path-to-blob association. If any association differs, stop and revise this specification rather than silently accepting the new value.

The following are explicitly out of scope for this first migration:
- bridge_v2_provision.py
- V2 source tree and V2 virtual environment
- package installation or dependency upgrades
- launcher files
- .env, tokens, signing credentials, and GitHub environment settings

## 3. Required response validation

For each Contents API response, validate all of the following before decoding or writing any target:

1. HTTP success and expected API response type.
2. Response path equals the exact requested source path.
3. Response encoding is exactly `base64`.
4. Content is a string and strict Base64 decoding succeeds (`validate=True`, after removing only documented API whitespace).
5. Declared response size is an integer, non-negative, and equals decoded byte length.
6. Decoded byte length is within the configured per-file limit.
7. Git blob SHA-1 is recomputed as:
   `SHA1(b"blob " + ascii(len(data)) + b"\\0" + data)`
8. Recomputed SHA equals both the API response SHA and the pinned manifest SHA.
9. The complete payload set is validated before any backup directory or target file is created.

Any missing field, unexpected type, mismatch, oversized payload, decoding error, timeout, or API error must abort the entire preflight. No partial installation is allowed.

Do not rely on a substring check such as searching for `runtime_preflight` as a substitute for content identity verification.

## 4. Manifest output

The preflight manifest should contain, for each payload:

- source commit SHA
- source path
- destination path
- expected Git blob SHA
- API-reported Git blob SHA
- recomputed Git blob SHA
- declared byte size
- decoded byte size
- validation result

It may also report the selected migration profile and the fact that provisioning, process operations, tests, and launcher changes are disabled.

The manifest must never contain:
- GitHub token or Authorization header
- .env contents
- signing secret names paired with values
- private key material
- unrelated environment variables

A manifest with any failed or missing payload must have overall status BLOCKED and must not proceed.

## 5. Dry-run phase contract

Dry-run is a separate code path, not merely an installation mode with the final write loop skipped.

It must return before:
- reading environment variables or .env
- reading or validating GITHUB_TOKEN
- inspecting /proc or process command lines
- invoking Git or any other subprocess
- making network requests
- creating backup directories or files
- importing project modules
- compiling source or executing Python
- stopping or starting any process
- provisioning V2 or creating a virtual environment
- installing packages
- changing files, permissions, or launcher contents

Therefore the dry-run can validate only static, already available manifest inputs and report intended actions. Network-backed source verification belongs to a separately authorized read-only source-audit phase, not the no-I/O dry-run.

## 6. Pre-install target snapshot

Before a separately authorized installation, record for every destination:
- whether the target is absent or present
- file type
- SHA-256 of existing bytes
- Git blob SHA-1 of existing bytes where useful
- permission mode
- owner and group identifiers
- size
- device and inode identity

Reject symlinks, non-regular files, unexpected ownership or permissions, and targets that change between snapshot and replacement.

Immediately before replacement, re-open the target without following symlinks and compare its identity and expected pre-install state with the recorded snapshot. Abort on any difference.

## 7. Write and rollback contract

A future installer must:
- stage and validate all payloads before replacing any destination
- use exclusive temporary-file creation and atomic replacement
- verify each installed file against the pinned Git blob SHA and expected byte size
- record exactly which destinations this invocation changed
- roll back only a destination whose current content still matches this invocation's installed hash
- verify restored bytes, hash, mode, and file type
- never delete or overwrite a target that changed independently after installation began
- leave Bridge stopped and leave the boot launcher unchanged

Rollback must not restart a prior Bridge. Process restart is a separate owner-approved operation.

## 8. Explicit phase separation

The future workflow has distinct authorization boundaries:

A. Static design review — allowed under current scope.

B. Read-only source audit — fetches pinned public source and verifies manifest; no local target writes, process inspection, token reads, or imports.

C. Dry-run — local no-I/O presentation of a previously verified manifest; no mutation or execution.

D. Installation — requires a separate explicit owner authorization and a reviewed exact diff.

E. Activation — requires a separate explicit owner authorization; not included in installation.

F. Runtime checks, integration tests, V2 provisioning, dependency installation, and launcher migration — each requires separate explicit authorization.

No phase implies authorization for the next phase.

## 9. Current status and restrictions

- This specification is documentation only.
- No installer implementation was changed.
- No source payload was installed.
- No tests, imports, compile checks, integration tests, or runtime checks were run.
- No process was inspected, stopped, or started.
- No launcher, .env, token, signing secret, or GitHub environment was changed.
- HOLD remains active.
- PR #110 and PR #3–#6 remain OPEN / DRAFT / UNMERGED.
- No pull request was created, updated, or merged.
- GESTURE_EXECUTION_ENABLED=false and AI_DECISION_ENGINE_READY=false remain unchanged.


## 10. Read-only Git tree verification result

The manifest path-to-blob associations were independently checked against the recursive Git tree for the pinned commit.

- Commit: `f5507d6df7ed60088cfa44f5a879a49be3731505`
- Root tree SHA: `5ea599b9a6b71b0f306a8c748ac80cb3e0eacc2e`
- Recursive tree response: `truncated=false`
- All five required paths were present as Git blobs.
- Every returned blob SHA exactly matched the manifest.

Verified entries:

| Source path | Blob SHA-1 | Size (bytes) |
|---|---|---:|
| bridge_agent_v2_stage68D_candidate.py | 8acdab08fdd8ab5fc55f077ffe68ae7e92add301 | 36,900 |
| bridge_task_ledger_stage68B_candidate.py | 0144cdf17fda2afca3c8b47745ae00a2027ee561 | 15,925 |
| bridge_update.py | dda3aff9e7eea8acb652035a84fb86744100433d | 9,179 |
| bridge_approval.py | deab599a2fc660826057844d84c4bd8b8cf0a98b | 6,964 |
| bridge_runtime_diagnostic.py | 259fa8b4eaabed7b7790e9094b7c1e58a5691c5e | 7,978 |

Result: `PINNED_TREE_PATH_SHA_SIZE_MATCH: PASS (5/5)`.

Scope qualification:
- This verifies the Git tree metadata and path-to-blob identity at the pinned commit.
- It does not execute the future installer's Contents API decoder or prove that local Termux files have these bytes.
- It does not establish deployment or activation provenance.
- No local files, running processes, credentials, launcher, or GitHub environment were accessed or changed.
- No tests, imports, compilation, integration tests, or runtime checks were performed.
