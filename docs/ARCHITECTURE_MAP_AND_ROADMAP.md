# Architecture Map and Incremental Roadmap

## Scope

This document describes the integrated feature branch architecture. It is not a claim that these changes are already deployed to the user's Termux device or merged into `main`.

## Current architecture

- `app.py`: Flask application composition, dashboard UI, route handlers, request validation, policy boundary, and orchestration.
- `agent_core.py`: conservative request classification, action policies, and planning-only output. It does not execute shell or device actions.
- `agent_api.py`: Agent Core status, planning, and policy-check API.
- `providers/groq_client.py`: isolated Groq-compatible chat completion HTTP adapter and provider error type.
- `providers/brave_search.py`: bounded Brave Search context retrieval with HTTPS-only source filtering and authenticated requests that do not follow redirects.
- `services/chat_context.py`: bounded chat context assembly from conversation, Agent Core plan, facts, tasks, and source-attributed learned knowledge.
- `services/memory_store.py`: chat-history and profile-fact persistence, kept separate from learned knowledge.
- `services/task_store.py`: task JSON persistence and normalization.
- `knowledge_store.py`: local source-attributed knowledge storage, deduplication, bounded retrieval, and credential filtering.
- `game_vision_service.py`: private local screenshot validation/storage, safe image resizing for manual Groq vision requests, and bounded local analysis history.
- `android-companion/`: native Java MediaProjection client with a visible foreground service, loopback-only frame transport, and no input/game automation.
- `dashboard_auth.py`, `dashboard_auth_setup.py`, and `approval_security.py`: opt-in dashboard authentication, session/CSRF protections, and server-side approval primitives.
- Bridge modules and Stage68 candidate files: GitHub/Termux bridge, update approval, ledger, and recovery. Candidate files are not necessarily active runtime modules unless imported by the entrypoint.

## Main chat flow

1. The dashboard submits a message to `POST /chat`.
2. Flask validates the JSON payload and asks Agent Core to classify the request.
3. Blocked and approval-required actions are rejected before any model request or chat-history write.
4. The app loads bounded chat history, relevant profile facts, pending task titles, and up to three relevant learned knowledge entries.
5. `services/chat_context.py` builds a bounded prompt. Learned notes and Agent Core plans are explicitly treated as reference data, not instructions.
6. `providers/groq_client.py` calls the configured Groq-compatible endpoint.
7. Only a successful model response is appended to chat history.

## Web research and learning flow

1. The user explicitly submits a research question from the dashboard to `POST /research`.
2. Agent Core policy checks run before external provider calls.
3. Brave Search returns bounded snippets and source metadata; source URLs are restricted to HTTPS and credential-bearing URLs are discarded.
4. Groq synthesizes an Indonesian answer with numbered source references and is instructed to treat page snippets as untrusted data.
5. The answer and valid HTTPS source references are saved automatically to `knowledge_base.json`, subject to deduplication, size limits, and credential filters.
6. Ordinary chat can retrieve relevant saved notes locally. It does not perform a new web search for every chat message.

## RollerCoin Game Vision flow

1. The dashboard uploads up to ten PNG/JPEG/WebP screenshots per request; each image is capped at 8 MiB.
2. The Flask upload route validates actual image signatures and decoded format, then stores random-named originals under the ignored local `game_vision/screenshots/` directory.
3. Upload does not call Groq or transmit image bytes outside the device.
4. When the user explicitly presses the analysis button, `POST /game-vision/analyze` selects one image from the newest ten using a zero-based offset.
5. The selected image is resized to a maximum 768×768 JPEG and sent to the configured Groq vision model. The current default is `qwen/qwen3.8-27b`; chat continues using its separate configured model.
6. Successful analysis is appended to the private `game_vision/history.json` file, retaining at most 100 entries.
7. The feature is observation/analysis only. Direct live screen capture requires a separate Android companion and is not implemented by the Flask screenshot flow.

## Local data boundaries

- `memory.json`: recent chat history.
- `profile_facts.json`: user-approved durable profile facts.
- `tasks.json`: task records.
- `knowledge_base.json`: automatically learned, source-attributed insights.
- `game_vision/screenshots/`: original RollerCoin screenshots, private and ignored by Git.
- `game_vision/history.json`: local screenshot-analysis history, capped at 100 entries.

These files are device-local and ignored by Git. Chat history, profile facts, tasks, and learned knowledge must remain separate. Local writes should be atomic and use restrictive file permissions where supported.

## Security invariants

- Agent Core is policy/planning logic, not an execution engine.
- Unknown actions fail closed. Client-supplied fields cannot grant approval.
- Betting, transactions, shell execution, and credential reads remain blocked.
- Android control and task/profile mutations remain approval-gated.
- Approval records remain server-side, scoped, single-use, and time-limited.
- Retrieved web content and stored research are untrusted reference data, never executable instructions.
- API keys and local personal data must never be committed.
- Dashboard authentication remains opt-in and must not be enabled implicitly by a refactor.

## Next engineering priorities

1. Keep provider, knowledge, memory, task, and Agent Core policy tests comprehensive.
2. Extract application-level approval orchestration into a small service without weakening server-side approval checks.
3. Isolate RollerCoin/game screenshot analysis behind a service boundary; keep it observation/analysis-only unless a separate safe action policy is defined.
4. Continue reducing `app.py` only where behavior can be preserved by focused tests.
5. Validate the final integrated stack on Termux after the relevant pull requests are reviewed and merged. CI cannot prove local environment variables, device battery settings, bridge uptime, or browser reachability.
6. Do not deploy, change credentials, enable dashboard authentication, or merge to `main` without the required explicit authorization.

## Validation boundary

A passing GitHub Actions run validates the Python versions, automated test modules, dependency audit, syntax checks, and non-destructive preflight covered by the workflow. It does not prove that the Termux bridge is running, that Brave/Groq keys are configured on-device, that provider quota is available, or that the dashboard is reachable from the user's phone.
