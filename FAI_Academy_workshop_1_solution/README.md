# Workshop 1 — Municipal Front-Desk Assistant

This workshop builds the smallest runnable LLM application: one municipal
question goes in and one text response comes out. It calls an OpenRouter-hosted
model through the OpenAI-compatible Responses API, records model-call telemetry
in Phoenix, and can optionally write full-fidelity JSONL diagnostics locally.

The project applies the application skeleton from Lecture 2. Reusable code lives
in the installable `src/municipal_assistant` package. The root `main.py` is only
a launcher.

## Project structure

```text
.
├── main.py
├── src/municipal_assistant/
│   ├── assistant.py                 # Business orchestration
│   ├── cli.py                       # CLI parsing and startup
│   ├── client.py                    # Responses API boundary
│   ├── config.py                    # Environment configuration
│   ├── diagnostics.py               # Optional local JSONL diagnostics
│   ├── tracing.py                   # Phoenix/OpenTelemetry setup
│   └── prompts/
│       ├── loader.py
│       └── municipal_assistant.txt
├── tests/
│   ├── conftest.py                  # In-memory tracing for tests
│   ├── smoke_inputs.json
│   ├── test_connection.py
│   └── test_smoke.py
├── .env.example
├── pyproject.toml
└── uv.lock
```

`assistant.py` coordinates prompt loading, the model call, diagnostics, and the
application span. `cli.py` handles terminal input and tracing startup. This keeps
business orchestration out of the root launcher and keeps imports free of model
calls and tracing configuration.

## Setup

You need Python 3.12, `uv`, and an OpenRouter API key from the Academy workspace.
Create the environment from the committed lockfile:

```bash
uv sync --frozen
```

Copy the safe configuration template:

```bash
cp .env.example .env
```

Maintain all local configuration in the copied `.env` file. At minimum, replace
the API-key placeholder with your own OpenRouter key. Review the other values and
change them there when you need a different model, prompt version, diagnostics
path, or Phoenix project. Do not put local configuration or real credentials in
`.env.example`.

The initial `.env` should contain:

```dotenv
OPENAI_API_KEY=sk-or-your-key-here
OPENAI_BASE_URL=https://openrouter.ai/api/v1
MODEL_NAME=openai/gpt-5-mini
PROMPT_VERSION=municipal-assistant-v1
DIAGNOSTICS_PATH=
PHOENIX_COLLECTOR_ENDPOINT=http://localhost:6006/v1/traces
PHOENIX_PROJECT_NAME=municipal-front-desk
```

The variable names start with `OPENAI_` because the OpenAI-compatible client
reads them automatically. Requests are sent to OpenRouter because
`OPENAI_BASE_URL` points to `https://openrouter.ai/api/v1`.

The `.env` file is ignored by Git. Never put a real key in source code, tests,
documentation, screenshots, logs, or commits.

## Run the assistant

Run one request without trace export:

```bash
uv run main.py --no-tracing \
  --request-id CASE-123 \
  "Where can I renew a resident parking permit?"
```

The program prints the model's text response. It reports authentication,
rate-limit, connection/timeout, malformed-request, malformed-response, and local
logging failures with readable error families.

## Inspect a live Phoenix trace

Start Phoenix in one terminal:

```bash
uv run phoenix serve
```

Run the normal launcher in another terminal:

```bash
uv run main.py --request-id DEMO-001 \
  "How can I request a copy of a birth certificate?"
```

Open <http://localhost:6006>, select the `municipal-front-desk` project, and
inspect the `municipal_front_desk.request` trace. OpenInference captures the full
model request, raw response, resolved model, token usage, and latency. Use
`--no-tracing` only when trace export is not needed.

## Optional local JSONL diagnostics

Phoenix is the primary observability path. For full local diagnostic events, set
this value in `.env`:

```dotenv
DIAGNOSTICS_PATH=diagnostics/model_calls.jsonl
```

Then run the application and find a request by its identifier:

```bash
rg 'CASE-123' diagnostics/model_calls.jsonl
```

Leave `DIAGNOSTICS_PATH` empty to disable this local file. Diagnostic events do
**not** record the API key. They do contain the complete instructions, resident
input, raw model response, usage, output, and controlled exception details.
Treat the file as sensitive and never share or commit it. The default
`diagnostics/` directory is ignored by Git.

## Smoke tests

The tests make live, potentially billable OpenRouter calls. They require a valid
key and network connection:

```bash
uv run pytest tests/ -v
```

The suite contains a focused connection test, ten fixed municipal questions,
and an application-span check. It verifies liveness and output presence, not
factual answer quality.

The automated tests use an in-memory OpenTelemetry exporter. Phoenix does not
need to be running, and the tests do not verify network delivery to its
collector. Use the separate live tracing procedure above for that boundary.

## Project checks

```bash
uv run ruff format --check .
uv run ruff check .
uv run ty check
```

## Configuration reference

| Variable | Required | Default | Purpose |
|---|---:|---|---|
| `OPENAI_API_KEY` | yes | none | OpenRouter credential; never recorded in diagnostics |
| `OPENAI_BASE_URL` | yes | `https://openrouter.ai/api/v1` in the template | OpenRouter API endpoint |
| `MODEL_NAME` | no | `openai/gpt-5-mini` | OpenRouter model identifier |
| `PROMPT_VERSION` | no | `municipal-assistant-v1` | Prompt identifier in telemetry and diagnostics |
| `DIAGNOSTICS_PATH` | no | disabled | Optional full-fidelity local JSONL path |
| `PHOENIX_COLLECTOR_ENDPOINT` | no | `http://localhost:6006/v1/traces` | Phoenix trace endpoint |
| `PHOENIX_PROJECT_NAME` | no | `municipal-front-desk` | Phoenix project name |

## Troubleshooting

- `Error [configuration]`: add your OpenRouter key to `.env`.
- `Error [authentication]`: replace an invalid, expired, or revoked OpenRouter key.
- `Error [rate_limit]`: wait, check the Academy workspace allowance, and retry.
- `Error [connection_or_timeout]`: check access to `openrouter.ai:443` and your proxy, DNS, or firewall settings.
- `Error [malformed_request]`: verify `MODEL_NAME` and compare `.env` with `.env.example`.
- `Error [local_logging]`: check the configured path and directory permissions.
- `ModuleNotFoundError`: run `uv sync --frozen` and use `uv run` commands.
- Python version error: use Python 3.12 and recreate the environment with `uv sync --frozen`.
