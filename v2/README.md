# GROK BOT SUPER AGENT — V2

V2 is being built as an isolated application under `v2/`. The legacy application, local user data, Bridge runtime, and existing deployment remain untouched.

## Current modules
- **Dashboard:** responsive, chat-first interface with working Chat, Memory, Tasks, and planning-only Agent Core areas plus Game Vision screenshot intake.
- **Chat:** supports the Groq OpenAI-compatible chat-completions endpoint. It activates only with dedicated V2 provider settings.
- **Memory:** opt-in local JSON store with list, add, and delete APIs. It starts empty, does not import legacy memory, and stores data by default at `~/.grok-bot-super-agent-v2/memory.json`, outside the source tree.
- **Tasks:** local JSON task list with create, list, update-status, and delete operations. It stores data at `~/.grok-bot-super-agent-v2/tasks.json`, separate from legacy tasks.
- **Agent Core:** deterministic request classification and plan generation. It is planning-only; execution is disabled and no shell/tool actions are run.
- **Game Vision:** bounded local screenshot intake for PNG/JPEG/WebP. Pillow decodes and verifies image contents, checks the decoded format, and rejects dimensions above 12,000 pixels per side or 40 million total pixels. It stores up to 10 files, each at most 8 MB, under `~/.grok-bot-super-agent-v2/screenshots/`. The Analyze action is available only when a separate `GROK_V2_GROQ_VISION_MODEL` is configured with a vision-capable Groq model. It sends the selected screenshot to the Groq API for description; it never controls the game or executes actions.
- **Health/status:** `/health` and `/api/status` report service and module readiness.

## Configure Groq securely on Termux

The setup helper prompts for the API key with hidden input. It stores V2-only settings outside the repository at `~/.config/grok-bot-super-agent-v2/provider.json`, with directory mode `0700` and file mode `0600`. The key is not printed, placed in shell history, committed to GitHub, or read from the legacy `.env`.

From the repository root:

```sh
bash v2/scripts/configure_provider_termux.sh
```

The helper asks for:
- Groq API key (hidden input; required for chat and vision)
- Chat model (defaults to `openai/gpt-oss-20b`)
- Optional vision-capable model (leave blank to keep screenshot analysis disabled)

Restart V2 after configuration. The application reads the private settings at startup. Explicit `GROK_V2_*` environment variables take precedence over the local config file. If the file is missing, malformed, or has group/other permissions, it is ignored and Chat remains disabled.

To use environment variables instead, set:
- `GROK_V2_CHAT_PROVIDER=groq`
- `GROK_V2_GROQ_API_KEY=<your Groq API key>`
- Optional: `GROK_V2_GROQ_MODEL=openai/gpt-oss-20b`
- Optional, only for screenshot analysis: `GROK_V2_GROQ_VISION_MODEL=<vision-capable Groq model>`

No API key is bundled with this project.

## Memory interface and API
The dashboard includes an opt-in form to save a note, list saved notes, and delete an individual note. Deletion asks for confirmation in the browser.

- `GET /api/memory` lists saved entries.
- `POST /api/memory` saves `{"content":"..."}`.
- `DELETE /api/memory/<id>` removes one entry.
- Mutating requests require a matching same-origin `Origin` header.
- Each entry is limited to 2,000 characters; storage is capped at 500 entries.
- Memory is local to V2 and is not synchronized with the legacy app.

## Tasks API
- `GET /api/tasks` lists tasks.
- `POST /api/tasks` creates a task with `title`, optional `description`, `priority` (`low`, `medium`, `high`), and optional ISO `due_date`.
- `PATCH /api/tasks/<id>` updates allowed task fields, including status (`pending` or `completed`).
- `DELETE /api/tasks/<id>` removes one task.
- Mutating requests require a matching same-origin `Origin` header; capacity is 500 tasks.

## Agent Core API
- `GET /api/agent/status` reports the planning-only mode and disabled execution.
- `POST /api/agent/plan` accepts `{"request":"..."}` (1–1,000 characters) and returns a classified plan with review steps.
- Plans are proposals only. No task, memory, game, shell, or external action is executed.

## Game Vision API
- `GET /api/game-vision/screenshots` lists saved screenshot metadata.
- `POST /api/game-vision/screenshots` accepts multipart field `screenshot`.
- `DELETE /api/game-vision/screenshots/<id>` deletes one saved screenshot.
- `POST /api/game-vision/analyze/<id>` sends one stored screenshot to the configured vision model and returns descriptive text; without a vision model it returns `503`.
- Upload and delete require a matching same-origin `Origin` header. The server validates decoded image contents and enforces format, dimensions, file-count, and byte-size limits.
- Analysis requires a separate vision model setting and sends the image to Groq. No game interaction is performed.

## Safety rules
- Keep V2 code under this directory until migration is explicitly approved.
- Bind the development server to loopback only.
- Keep secrets outside the repository; never commit credentials or `.env`.
- Keep user data outside the source tree.
- Do not execute arbitrary shell commands from the agent.
- A module is not considered active until its implementation and tests pass.

## Run on Termux
From the repository root:

```sh
bash v2/scripts/run_termux.sh
```

The script checks for Python 3.11+, creates `v2/.venv` if needed, installs V2 only into that virtual environment, and starts the server on `127.0.0.1:5001`. It does not read the legacy `.env`, modify the legacy app, or import legacy data. Stop the foreground server with Ctrl-C.

## Run locally
From this directory:

```sh
python -m venv .venv
. .venv/bin/activate
pip install -e ".[test]"
python -m grok_v2
```

The server listens on `127.0.0.1:5001` by default.

## Test
```sh
python -m unittest discover -s tests -v
```

This is still a development branch. No legacy data is imported and no existing app is replaced.
