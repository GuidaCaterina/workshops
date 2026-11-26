# Workshop 3 — Multi-turn Municipal Front-Desk Assistant

Workshop 3 extends the evaluated Workshop 2 assistant with controlled multi-turn memory.
Each turn produces a resident-facing answer, extracted fields, and an urgency assessment,
while complete conversation turns are retained within a configurable token budget. Long
histories can be trimmed or summarized before the next model call.

The accepted Workshop 1 architecture remains the baseline: reusable code is in the
installable `src/municipal_assistant` package, root scripts are thin launchers, the OpenAI
client is created lazily, and tests do not require a running Phoenix process.

## Project structure

```text
.
├── main.py                         # Thin application launcher
├── run_eval.py                     # Thin local-evaluation launcher
├── phoenix_eval.py                 # Thin Phoenix-evaluation launcher
├── src/municipal_assistant/
│   ├── assistant.py                # Business orchestration
│   ├── assistant_output.py         # Structured-output contract
│   ├── cli.py                      # Application CLI
│   ├── client.py                   # Responses API boundary
│   ├── config.py                   # Environment configuration
│   ├── context.py                  # Token budgeting and history reduction
│   ├── conversation.py             # Saved-conversation loader
│   ├── diagnostics.py              # Optional JSONL diagnostics
│   ├── tracing.py                  # Phoenix/OpenTelemetry setup
│   ├── evaluation/
│   │   ├── dataset.json            # Versioned ten-case golden set
│   │   ├── task.py                 # Shared evaluation task
│   │   ├── scorers.py              # Deterministic scorers
│   │   ├── runner.py               # Local aggregation
│   │   ├── local_cli.py
│   │   └── phoenix_cli.py
│   └── prompts/
│       ├── municipal_assistant.txt # Workshop 1 baseline
│       ├── municipal_assistant_v2.txt
│       ├── municipal_assistant_v3.txt
│       ├── municipal_assistant_v4.txt
│       ├── municipal_assistant_v5.txt # Final Workshop 2 single-turn prompt
│       ├── municipal_assistant_v6.txt # Workshop 3 multi-turn prompt
│       └── changelog.md
├── examples/                       # Conversation and long-input fixtures
└── tests/
```

## Setup

You need Python 3.12, `uv`, and an OpenRouter API key. Install the locked environment:

```bash
uv sync --frozen
```

Create local configuration:

```bash
cp .env.example .env
```

Replace only the API-key placeholder. The default configuration is:

```dotenv
OPENAI_API_KEY=sk-or-replace-with-your-openrouter-key
OPENAI_BASE_URL=https://openrouter.ai/api/v1
MODEL_NAME=openai/gpt-5-mini
PROMPT_VERSION=municipal_assistant_v6
CONTEXT_WINDOW_TOKENS=4096
OUTPUT_BUFFER_TOKENS=400
DIAGNOSTICS_PATH=
PHOENIX_COLLECTOR_ENDPOINT=http://localhost:6006/v1/traces
PHOENIX_BASE_URL=http://localhost:6006
PHOENIX_PROJECT_NAME=municipal-front-desk
```

The `.env` file is ignored. Never put a real key in source code, documentation, tests,
screenshots, diagnostics, or commits.

## Run the assistant

Run without Phoenix export. A Phoenix server is not required, but the application still
calls OpenRouter, so a valid API key, endpoint, and network connection are required:

```bash
uv run main.py --no-tracing --request-id CASE-123 \
  "Where can I renew a resident parking permit?"
```

For tracing, start Phoenix in one terminal:

```bash
uv run phoenix serve
```

Then omit `--no-tracing`:

```bash
uv run main.py --request-id DEMO-001 \
  "How can I request a copy of a birth certificate?"
```

Open <http://localhost:6006> and inspect the `municipal-front-desk` project. The application
span records the request ID, prompt, outcome, urgency level, and extracted fields.

Run an interactive conversation by omitting the positional question:

```bash
uv run main.py --no-tracing --context-strategy trim
```

Use `--context-strategy summary` to summarize moderately oversized histories. A saved
conversation can be loaded before continuing the chat:

```bash
uv run main.py --no-tracing \
  --load-conversation examples/conversations.json \
  --conversation-id parking-permit-correction
```

Only complete user/assistant turns are retained. The current message and system prompt are
never removed; an oversized current message produces a `context_overflow` error.

## Structured output

The active prompt requires exactly four top-level JSON fields:

```json
{
  "answer": "Resident-facing response",
  "fields": {
    "person_name": null,
    "reference_number": null,
    "amount": null,
    "date": null
  },
  "urgency_level": "routine",
  "urgency_rationale": "Observable signal supporting the level"
}
```

The client requests JSON object mode from the OpenAI-compatible API, and the application
validates this contract before returning `answer`. Invalid JSON, extra or missing fields,
invalid field types, and unsupported urgency levels become a readable `malformed_response`
error.

`PROMPT_VERSION` selects an immutable prompt file. The history and measured prompt iterations
are in [`src/municipal_assistant/prompts/changelog.md`](src/municipal_assistant/prompts/changelog.md).
Version v5 preserves the final Workshop 2 prompt; the default v6 uses conversation history,
including later corrections. The published 10/10 evaluation result applies only to v5.

## Local evaluation

The fixed `workshop-2-golden-v1` dataset has five information-extraction cases and five
urgency-assessment cases. Run all ten model calls with:

```bash
uv run run_eval.py
```

The command prints case results, contract failures, dimension aggregates, and tag aggregates
as JSON. Save and inspect a result with:

```bash
mkdir -p evaluation-results
uv run run_eval.py > evaluation-results/municipal-assistant-v6.json
jq '.aggregates' evaluation-results/municipal-assistant-v6.json
```

The extraction scorer compares explicitly stated names, references, amounts, and dates. The
urgency scorer compares `routine`, `time_sensitive`, or `urgent` with a curated reference.
The resident-facing answer and urgency rationale are retained but are not quality-scored.

See [`src/municipal_assistant/evaluation/README.md`](src/municipal_assistant/evaluation/README.md)
for the dataset contract and interpretation limits.

## Phoenix evaluations

Upload the local snapshot as a versioned Phoenix dataset:

```bash
uv run phoenix_eval.py upload
```

Use the printed version ID for a persistent experiment:

```bash
uv run phoenix_eval.py run \
  --dataset-version DATASET_VERSION \
  --purpose baseline
```

Test the wiring without persisting an experiment:

```bash
uv run phoenix_eval.py run --dry-run 3
```

The local and Phoenix paths use the same task and deterministic scorer functions. Persistent
experiments require a pinned dataset version so later comparisons remain reproducible.

## Optional local diagnostics

Set this in `.env`:

```dotenv
DIAGNOSTICS_PATH=diagnostics/model_calls.jsonl
```

Each event includes the prompt, resident input, raw response, validated structured output,
usage, model metadata, and controlled error fields. It never includes the API key, but the
file still contains sensitive resident and model data. Do not share or commit it.

## Tests and checks

Offline unit tests cover output validation, deterministic scorers, task contract failures,
aggregation, and multi-turn context handling. The connection and smoke tests make 12 live,
potentially billable OpenRouter calls and are skipped by default. Run them only with
`uv run pytest --run-live` after explicitly choosing to use the API. They use an in-memory
trace exporter; Phoenix does not need to run.

```bash
uv run pytest -v
uv run ruff format --check .
uv run ruff check .
uv run ty check
```

## Configuration

| Variable | Required | Default | Purpose |
|---|---:|---|---|
| `OPENAI_API_KEY` | yes | none | OpenRouter credential |
| `OPENAI_BASE_URL` | yes | template value | OpenRouter API endpoint |
| `MODEL_NAME` | no | `openai/gpt-5-mini` | OpenRouter model identifier |
| `PROMPT_VERSION` | no | `municipal_assistant_v6` | Versioned prompt resource and file stem |
| `CONTEXT_WINDOW_TOKENS` | no | `4096` | Total model context budget |
| `OUTPUT_BUFFER_TOKENS` | no | `400` | Tokens reserved for the response |
| `DIAGNOSTICS_PATH` | no | disabled | Optional JSONL output path |
| `PHOENIX_COLLECTOR_ENDPOINT` | no | `http://localhost:6006/v1/traces` | Trace collector |
| `PHOENIX_BASE_URL` | no | `http://localhost:6006` | Dataset and experiment API |
| `PHOENIX_PROJECT_NAME` | no | `municipal-front-desk` | Trace project |

## Troubleshooting

- `Error [configuration]`: copy `.env.example` to `.env` and add the key.
- `Error [authentication]`: replace an invalid, expired, or revoked key.
- `Error [rate_limit]`: wait and verify the OpenRouter allowance.
- `Error [connection_or_timeout]`: check network, proxy, DNS, and firewall settings.
- `Error [malformed_request]`: verify `MODEL_NAME` and the endpoint.
- `Error [malformed_response]`: inspect the raw response in Phoenix or enabled diagnostics.
- `Error [local_logging]`: check the diagnostics path and directory permissions.
