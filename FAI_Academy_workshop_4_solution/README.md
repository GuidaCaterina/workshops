# Workshop 4 — Municipal Front-Desk Assistant

The CLI routes each turn, classifies new requests, extracts details with a category-specific schema, and drafts a response or follow-up question. It keeps one validated active request in versioned conversation state. General information questions do not require personal case details. The category definitions are fictional intake conventions, not official municipal requirements.

Conversation history is still bounded by the existing trim or summary strategy. The Workshop 2 local and Phoenix evaluation commands retain their existing pipeline.

## Project layout

- `main.py` starts the one-shot or interactive CLI.
- `src/municipal_assistant/frontend/` contains the browser chat server, static assets, and design reference.
- `src/municipal_assistant/triage.py` defines categories, required arguments, and the validated request record.
- `src/municipal_assistant/assistant.py` orchestrates routing, classification, extraction, answering, and per-stage diagnostics.
- `src/municipal_assistant/context.py` retains the existing token budgeting and history reduction.
- `src/municipal_assistant/diagnostics.py` writes compact request events and optional full diagnostics.
- `src/municipal_assistant/tracing.py` adds model attempts and request state to Phoenix traces.
- `run_eval.py` and `phoenix_eval.py` run the historical v6 evaluation.
- `run_triage_eval.py` runs the local staged interaction and malformed-output evaluation.

## Setup

Use Python 3.12 and `uv`, then install the locked dependencies:

```bash
uv sync --frozen
cp .env.example .env
```

Replace the API-key placeholder in `.env`. The default settings are:

```dotenv
OPENAI_API_KEY=sk-or-replace-with-your-openrouter-key
OPENAI_BASE_URL=https://openrouter.ai/api/v1
MODEL_NAME=openai/gpt-5-mini
PROMPT_VERSION=municipal_assistant_v7
ROUTING_PROMPT=triage_route_v1
CLASSIFICATION_PROMPT=triage_classify_v1
EXTRACTION_PROMPT=triage_extract_v1
ANSWER_PROMPT=triage_answer_v1
CONTEXT_WINDOW_TOKENS=4096
OUTPUT_BUFFER_TOKENS=400
DIAGNOSTICS_PATH=
PHOENIX_COLLECTOR_ENDPOINT=http://localhost:6006/v1/traces
PHOENIX_BASE_URL=http://localhost:6006
PHOENIX_PROJECT_NAME=municipal-front-desk
```

The local and Phoenix historical evaluations always use `municipal_assistant_v6`. The triage CLI selects its four prompts through `ROUTING_PROMPT`, `CLASSIFICATION_PROMPT`, `EXTRACTION_PROMPT`, and `ANSWER_PROMPT`, using the defaults shown above. Set these to prompt file names without the `.txt` extension. `PROMPT_VERSION` remains for the historical prompt setting. The `.env` file and runtime `diagnostics/` directory are ignored by Git.

## Run the assistant

A one-shot request prints either a follow-up question or an answer:

```bash
uv run main.py --no-tracing --request-id CASE-123 "I need a birth certificate."
```

Start an interactive conversation by omitting the request text:

```bash
uv run main.py --no-tracing --context-strategy trim
```

For example, the assistant can ask what the resident wants to do with a birth certificate, then the full name of the person the certificate is for. "Myself" or a relationship alone leaves that detail missing. A follow-up can correct an accepted detail without reclassification; in the extraction delta, an omitted key preserves its value and an explicit JSON null clears it. A new request discards the previous request, even if unfinished, and starts a new record and list of missing details. When a message presents multiple request categories with the same priority, the assistant asks which to handle first; choosing a new request then discards the old one. Canceling clears the active request while keeping its request number; a later request starts fresh. A failed turn does not replace accepted state.

Use `--context-strategy summary` to summarize moderately oversized histories. To continue a saved Workshop 3 conversation, use:

```bash
uv run main.py --no-tracing \
  --load-conversation examples/conversations.json \
  --conversation-id parking-permit-correction
```

Saved conversations contain messages, not a request record. The assistant reconstructs the active request before handling the next message. For these conversations, the recorded initial gaps reflect that reconstruction. An oversized current message produces a `context_overflow` error.

The CLI calls the configured model endpoint, so it needs a valid API key and network access even with `--no-tracing`.

## Browser chat

Start the simple localhost frontend:

```bash
uv run python -m municipal_assistant.frontend
```

Open <http://localhost:8000> in your browser. The page uses the same staged
multiturn triage pipeline as the CLI, with the existing `.env` model settings.
Enter sends a message; Shift+Enter adds a newline. Attachments are not supported.
History and validated request state stay in page memory, so refreshing starts
a new chat and separate tabs have independent conversations. A failed turn
preserves accepted state and restores your message for retry.

The server binds only to `127.0.0.1`. Use `--port 8080` to select another port.
Phoenix export is off by default; use `--tracing` to enable it. Request diagnostics
continue to use the existing logging settings. The frontend uses plain HTML,
CSS, and JavaScript with no build step or additional dependencies.

Run its offline HTTP checks with `uv run pytest -q tests/test_web.py`.

## Request record and follow-ups

The categories in `triage.py` are certificates, residence, parking, fees, appointments, and complaints, plus `other` and `unknown`. Classification returns one category label. Extraction receives only that category's detail schema. The application validates the delta and computes missing required arguments. Unknown or ambiguous requests prompt clarification, and unavailable required details lead to a handoff response.

The returned `state` is a `conversation-v1` object with `conversation_id`, `turn_number`, `request_number`, and `active_request`. The active record includes `category`, `details`, `missing_fields`, `initial_missing_fields`, `status`, `next_action`, urgency, and identifiers. `initial_missing_fields` captures gaps when the active request begins and stays available as follow-ups fill `missing_fields`. A new request resets it. `updated_fields` in each turn event contains category arguments supplied or corrected on that follow-up. Existing request-record dictionaries remain accepted as `prior_state`.

Malformed model output receives one corrective attempt per stage. If it remains invalid, the turn fails without committing new state. The answer prompt does not claim that any application, booking, payment, or official cancellation has been completed. The application keeps deterministic handoff and emergency responses.

## Logs and Phoenix tracing

Every model attempt and completed turn is appended to `diagnostics/requests.jsonl`. The compact turn event contains the validated request record, category, initial and current missing fields, updated fields, outcome, timing, and token usage. It omits raw prompts and model responses.

Set `DIAGNOSTICS_PATH` in `.env` to enable an additional full JSONL diagnostic file:

```dotenv
DIAGNOSTICS_PATH=diagnostics/model_calls.jsonl
```

Full diagnostics contain prompts, input messages, raw model responses, validated output, usage, and validation errors. These files can contain resident information; do not share or commit them.

To inspect traces, start Phoenix in one terminal, then run the CLI without `--no-tracing` in another:

```bash
uv run phoenix serve
uv run main.py --request-id DEMO-001 "I need a birth certificate."
```

Open <http://localhost:6006> and inspect the `municipal-front-desk` project. The request span has the inferred category, complete validated record, initial and current missing fields, and updated fields. Model-attempt events include raw model output and validation results, including invalid attempts.

## Existing evaluation pipeline

`run_eval.py` and `phoenix_eval.py` still evaluate the older four-field output contract: `answer`, `fields`, `urgency_level`, and `urgency_rationale`. They do not use the CLI request record. The fixed `workshop-2-golden-v1` dataset has ten cases:

```bash
uv run run_eval.py
uv run phoenix_eval.py upload
uv run phoenix_eval.py run --dry-run 3
```

For a persistent Phoenix experiment, use the dataset version printed by upload:

```bash
uv run phoenix_eval.py run --dataset-version DATASET_VERSION --purpose baseline
```

See [the evaluation README](src/municipal_assistant/evaluation/README.md) for the dataset contract and interpretation limits.

## Local staged evaluation

The separate Workshop 4 evaluation replays 20 scenarios and 52 resident turns. Date fields require a stated calendar day, month, and year; vague dates remain missing. It reports both an exact record comparison and a canonical comparison for known category-value aliases and unordered ambiguity/unavailability lists. Per-detail checks show which value differs. Action, status, missing fields, and other business decisions stay strict. Answer text is reported without exact-match scoring, and eight invalid response examples are tested separately through the current pipeline. The harness sends invalid category labels to classification and malformed structured responses to extraction; the fixtures do not carry stage labels. Each example must trigger its expected validation error, recover after one correction with the same business result as a valid turn, and fail after two invalid responses without changing history or prior state. These scripted checks test validation and recovery, not model failure rates. Offline replay uses fixed model responses and needs no API key:

```bash
uv run run_triage_eval.py --output examples/workshop4/offline_report.json
```

Use `uv run run_triage_eval.py --live --output evaluation-results/triage-live.json` to call the configured model. Live runs report per-turn mismatches without a score threshold; configuration and execution failures return an error. The staged report stays local and does not use Phoenix. See [the Workshop 4 materials](examples/workshop4/README.md) for fixture details.

## Checks

The focused offline triage, state, logging, and tracing checks run with:

```bash
uv run pytest -q tests/test_request_triage.py
uv run ruff check src/municipal_assistant/{triage,assistant,diagnostics,tracing,cli,config,client}.py tests/test_request_triage.py
uv run ty check src/municipal_assistant tests/test_request_triage.py
```

The broader test suite includes live tests that are skipped by default. The focused checks do not need a Phoenix server.

## Troubleshooting

- `Error [configuration]`: add the API key and endpoint to `.env`.
- `Error [authentication]`: check the OpenRouter key.
- `Error [connection_or_timeout]`: check network access to the model endpoint.
- `Error [malformed_response]`: inspect the attempt in Phoenix or full diagnostics.
- `Error [context_overflow]`: shorten the current message or conversation.
- `Error [local_logging]`: check write access to `diagnostics/`.
