# Bridge V2 Stage 68D — AI-GAMER read-only access

## Purpose

This candidate extends the existing GROK Bridge V2 monitor with three fixed,
read-only actions for the sibling local checkout `~/AI-GAMER-SUPER-AGENT-READONLY`.
It is a wrapper around the existing `bridge_agent_v2.py`; it does not create
a second polling loop or expose arbitrary shell commands.

## Actions

- `ai_gamer_preflight`: verifies the local checkout location, exact branch and
  commit, then reports a read-only preflight result.
- `ai_gamer_status`: reports branch, commit and count of tracked modifications.
- `ai_gamer_read_file`: reads only a hard-coded allowlist of source and plan
  files, with a 200 KB file limit and 8 KB response chunks.

All three actions require the local checkout to be exactly:
- Branch: `work/media-projection-session-generation-guard`
- Commit: `cbffe081aacd5d0a2c1bbb2695946e57a50be33e`

The path must be a direct child of the Termux HOME directory. File reads reject
symlinked path components, non-regular files and files above the size limit.
Git inspection is limited to fixed `rev-parse` and `status` calls, with
external fsmonitor disabled and inherited Git environment variables removed.

## Safety boundary

- No arbitrary shell or user-supplied command execution.
- No file writes in AI-GAMER.
- No checkout, fetch, pull, reset, clean, commit, push, merge or branch switch.
- No access to `.env`, keystores, signing secrets, user data or screenshots.
- No access to PR or GitHub Environment settings.
- Existing Bridge V2 polling, ledger, report delivery and instance lock are
  delegated to the original module.

## Deployment status

Candidate only. It has not been installed into Termux and has not been tested
against the local AI-GAMER checkout. Do not replace the active Bridge or modify
its boot launcher until the actual local startup mechanism and candidate
dependencies have been independently verified. The existing Bridge remains
the active production monitor.
