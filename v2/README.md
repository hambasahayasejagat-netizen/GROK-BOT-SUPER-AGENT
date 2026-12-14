# GROK BOT SUPER AGENT — V2

V2 is being built as an isolated application under `v2/`. The legacy application, local user data, Bridge runtime, and existing deployment remain untouched.

## Current modules
- **Dashboard:** responsive, chat-first interface with navigation placeholders for Memory, Tasks, Agent Core, and Game Vision.
- **Chat API:** validates JSON input and message length. It returns an explicit `503 provider_not_configured` until a V2 model provider is implemented and configured. It does not pretend to generate AI responses.
- **Health/status:** `/health` and `/api/status` report service and module readiness.
- **Data safety:** chat messages are not persisted; no legacy memory or credentials are imported.

## Design and safety rules
- Keep V2 code under this directory until migration is explicitly approved.
- Bind the development server to loopback only.
- Read V2 secrets from dedicated environment variables; never commit credentials or `.env`.
- Keep user data outside the source tree.
- Do not execute arbitrary shell commands from the agent.
- A module is not considered active until its implementation and tests pass.

## Run locally
From this directory:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e ".[test]"
python -m grok_v2
```

The server listens on `127.0.0.1:5001` by default. Open `/` for the dashboard and `/health` for the health check.

## Test
```sh
python -m unittest discover -s tests -v
```

This is still a development branch. No legacy data is imported and no existing app is replaced.
