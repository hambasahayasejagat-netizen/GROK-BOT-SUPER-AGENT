# GROK BOT SUPER AGENT — V2 Foundation

This directory is an isolated V2 application foundation. The legacy application, local user data, Bridge runtime, and existing deployment are not modified by this scaffold.

## Design rules
- Keep V2 code under this directory until migration is explicitly approved.
- Bind the development server to loopback only.
- Read secrets from environment variables; never commit credentials or `.env`.
- Keep user data outside the source tree.
- Add features as independent modules: chat, memory, tasks, agent policy, and game vision.
- Do not execute arbitrary shell commands from the agent.

## Run locally
From this directory:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e ".[test]"
python -m grok_v2
```

The server listens on `127.0.0.1:5001` by default. Check `/health`.

## Test
```sh
python -m unittest discover -s tests -v
```

This is only the foundation. No legacy data is imported and no existing app is replaced.
