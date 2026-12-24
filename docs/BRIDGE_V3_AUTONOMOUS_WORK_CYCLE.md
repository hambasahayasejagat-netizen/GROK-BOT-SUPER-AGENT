# Bridge V3 Autonomous Work Cycle

## Purpose

Bridge V3 is the controller and durable command inbox. It must not execute repository-controlled build or test code inside the Termux process. A named task is dispatched to a short-lived GitHub-hosted runner, and the result is returned to Issue #112 for ChatGPT to inspect.

## Command contract

An owner-authored GROK-CMD comment on Issue #112 may request:

```json
{
  "id": "unique-task-id",
  "action": "isolated_task",
  "task": "python_tests",
  "ref": "work/bridge-v3-isolated-runner",
  "target_sha": "40-character-lowercase-commit-sha"
}
```

Only these task names are accepted:

- python_syntax
- python_tests
- gradle_test
- gradle_debug_assemble

No arbitrary command, shell string, working directory, package installation, signing, publishing, deployment, PR merge, or device gesture is accepted.

The V3 monitor supplies the source comment ID from its own authenticated polling record; callers cannot substitute it. The dispatcher validates the task ID, branch ref, full target commit SHA, and source comment ID. GitHub must accept the workflow dispatch with HTTP 204 before V3 records the dispatch as accepted.

## Isolated worker

The workflow:

1. Accepts workflow-dispatch events only.
2. Requires the configured repository owner as the dispatch actor.
3. Accepts branch refs only and checks that the target SHA is an ancestor of that branch.
4. Checks out the exact SHA on a GitHub-hosted ephemeral VM with checkout credentials not persisted.
5. Runs only the fixed task selected by the allowlist, with a bounded job timeout.
6. Does not expose the GitHub reporting token to the task execution step.
7. Posts task ID, source comment ID, target SHA, exit code, run URL, and a bounded output tail to Issue #112.
8. Fails the workflow when the task fails or the report cannot be verified.

The worker token is scoped to repository contents read and issue comments write. No repository write, package, deployment, or id-token permission is granted.

## End-to-end acceptance criteria

The autonomous cycle is complete only after all of the following are demonstrated:

- ChatGPT submits a command comment without the user copying a Termux command.
- The running V3 monitor polls and accepts the owner command automatically.
- V3 creates one durable ledger record and dispatches the exact task to the isolated worker.
- The workflow starts on the intended branch and checks out the exact SHA.
- The worker completes or fails the task and posts a verified report to Issue #112.
- ChatGPT retrieves the report, interprets the result, and can submit the next bounded task without user copy/paste.
- Duplicate command delivery does not run the same task twice.
- A failed dispatch, missing Actions permission, unavailable workflow, timeout, or missing report remains visible and fail-closed.

## Activation prerequisites and current hold

- The worker workflow must exist on the repository default branch before GitHub accepts workflow dispatch. This draft is based on PR #113's candidate branch, so it is not dispatchable until the required owner-approved integration reaches the default branch.
- The Termux bridge credential must have Actions:write in addition to the existing Issue #112 read/write needs. This permission has not been verified from the running Termux credential.
- The updated V3 controller must be deployed side-by-side with its own process lock, cursor, ledger, health file, and logs. Bridge V2 and its launcher must remain untouched.
- A bounded runtime test must prove the full dispatch/report cycle against one exact SHA before this capability is called operational.

Until those prerequisites and runtime criteria pass, status is IMPLEMENTED AS A DRAFT / NOT ACTIVATED / NOT END-TO-END VERIFIED. Local Termux task execution remains unconditionally disabled.

### Verification checkpoint — 2026-12-24

- A read-only lookup of `.github/workflows/bridge-v3-task-runner.yml` on the repository default branch (`main`) returned HTTP 404. The file is present on the PR #114 head branch only. GitHub therefore cannot dispatch this workflow yet; the dispatcher correctly treats this as a failed dispatch, not a completed task.
- Two owner-authored `health_check` probes were posted to Issue #112 (comment IDs `8020785253` and `8020825281`). A subsequent comments read showed no V3 response to either probe. This establishes that the current poller is not responding to these probes; it does not establish why.
- PR #114 CI passed on head `3e89b0a7ec5ed23c2b16bcef092abe7e48542660` for Python 3.12, 3.13, and 3.14. This is candidate-code CI only and does not override the missing default-branch workflow or missing live poller response.
- No merge, deployment, Termux command, process restart, Bridge V2 change, or launcher change was performed. The runtime recovery step remains owner-approval gated.
