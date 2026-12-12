# Architecture Map and Incremental Roadmap

## Purpose

This document records the architecture observed on `main` and defines a low-risk sequence for future feature work. It is a map and proposal, not a claim that the proposed modules already exist.

## Current architecture

- `app.py`: Flask application composition, dashboard HTML/JavaScript, HTTP routes, Groq chat request, JSON-backed memory/facts/tasks, and approval route orchestration. This is currently the largest application module.
- `agent_core.py`: request classification, action policy decisions, and planning-only output. It does not execute device actions.
- `agent_api.py`: Flask blueprint exposing Agent Core status, plan, and action-check endpoints.
- `dashboard_auth.py` and `dashboard_auth_setup.py`: opt-in dashboard authentication, session/CSRF protections, and local credential provisioning.
- `approval_security.py`: server-side approval primitive/store.
- `bridge_approval.py`, `bridge_local_approve.py`, `bridge_update.py`, and Stage68 candidate modules: GitHub/Termux bridge approval, ledger, update, and recovery functionality. Candidate filenames should not be treated as active runtime modules unless the entrypoint imports them.
- Local JSON files: `memory.json`, `profile_facts.json`, and `tasks.json`; these are device data and should remain outside version control.
- `tests/`: unit and Flask integration tests. GitHub Actions runs syntax checks, dependency audit, feature tests, and a non-destructive Termux preflight.

## Main request/data flow

1. Browser sends requests to Flask routes in `app.py` or the registered `agent_api` blueprint.
2. For chat, `app.py` validates the request and asks Agent Core to classify it.
3. Blocked or approval-required actions are rejected before the Groq request and before chat history is appended.
4. Allowed chat requests combine recent conversation, relevant saved facts, and pending task context, then call the Groq-compatible chat endpoint.
5. Memory, facts, tasks, and approvals are persisted locally; authentication and approval controls guard sensitive dashboard mutations when enabled.

## Architectural constraints to preserve

- Keep `main` stable; develop on short-lived feature branches and use pull requests.
- Keep Agent Core as policy/planning logic, not a shell or device-execution engine.
- Do not let client-provided fields grant approval. Approval must remain server-side, single-use, scoped, and time-limited.
- Never commit API keys, dashboard credentials, personal memory, task data, approval stores, or device backups.
- Preserve the existing Flask routes and response contracts during refactors unless a separately tested migration is planned.
- Keep tests for security boundaries and add regression tests before moving behavior between modules.
- Do not activate dashboard authentication or change Termux runtime configuration as a side effect of code refactoring.

## Incremental target structure

The following is a proposed destination, to be introduced gradually only when tests cover the behavior:

- `services/chat_service.py`: orchestration of chat context, provider request, and response validation.
- `services/memory_service.py`: memory/facts loading, selection, and persistence.
- `services/task_service.py`: task validation and lifecycle operations.
- `services/approval_service.py`: application-level approval workflows built on the existing security primitive.
- `providers/groq_client.py`: isolated HTTP client, timeout/error mapping, and provider response parsing.
- `routes/`: optional later extraction of Flask route groups after service boundaries stabilize.

Avoid introducing a database, queue, async framework, or broad dependency-injection framework until a concrete feature requires it. The current local JSON persistence may remain for the Termux-first deployment while file locking, atomic writes, and backup/recovery behavior are assessed.

## Recommended delivery sequence

1. Add focused tests around current chat/provider behavior and storage edge cases.
2. Extract the Groq HTTP call and response validation into a provider client without changing the route contract.
3. Extract chat context/orchestration into a chat service.
4. Extract memory and task operations behind small service interfaces, preserving JSON storage.
5. Add new features through those services; keep policy checks and approval enforcement at the server boundary.
6. Consider persistent database migration only when concurrency, query, or data-integrity requirements justify it.
7. Validate on Termux after CI passes; CI cannot prove the local device runtime is healthy.

## Known validation boundary

A passing GitHub Actions run validates the tested Python environments and automated checks. It does not prove that the user's Termux bridge is running, local environment variables are configured, Groq credentials/quota are valid, or the dashboard is reachable on the device.
