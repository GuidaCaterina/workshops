# Reference solution — municipal case investigator

This is a **fresh CLI application**, not an extension of Workshop 5.
It is reserved for instructors during the workshop and shared with students afterward
as learning material. Use it to study the implementation and compare its design choices
with your own approach.

## Setup

From this directory, with Python 3.12 and uv installed:

```bash
uv sync --frozen
cp .env.example .env
# In the new .env, set OPENAI_API_KEY and choose MODEL_NAME explicitly.
uv run --frozen main.py --check-api
uv run --frozen main.py --question "Check repair HOU-218: did yesterday's visit happen, and what should staff do next?"
uv run --frozen main.py --mode supervisor --question "Check HOU-218 and WST-310. What happened and what should staff do next?"
```

Do not overwrite an existing .env containing your credentials. Start the API in another
terminal (see ../server/README.md). Override its address with `--api-url` or
MUNICIPAL_API_URL. The development server used in the evaluations runs at
`http://127.0.0.1:8007`; the server launcher's default port is 8000.

**There is no default model.** Set MODEL_NAME or pass `--model MODEL_ID`.
The optional `--provider PROVIDER` overrides MODEL_PROVIDER; use `--provider ""`
for automatic OpenRouter provider routing. A model is not needed for `--check-api`.

This one-shot CLI accepts a complete employee request. After clarification, resubmit
it with the missing reference. Conversation persistence and a web interface are out
of scope. The client uses only HTTP: no server imports or direct fixture access.

## Architecture

- `municipal_tools.py`: five SDK tools, input prerequisites, shared budgets,
  request-scoped caching, scoped observations and append-per-event records.
- `investigator.py`: strict output contract, bounded recovery, single-agent baseline,
  coordinator with repair/waste specialists, and evidence checks.
- `main.py`: explicit model configuration, CLI, total deadline and result artifacts.

The supervisor's `investigate_service` calls a nested Runner and returns findings.
It is an **agent-as-tool**, not an SDK handoff. The coordinator owns the final answer.
Specialists receive both their delegated task and the original employee request, so
details cannot silently disappear during task summarisation.

Each requested service is investigated at most once per request; subsequent
delegations reuse its validated result. An overlapping duplicate does not start
another specialist. This concrete pilot policy expects all that service's references
in its first task; it is not a general conversation-routing framework.

For a supplied case reference, a specialist first performs one actual model/tool
turn to read the case, without a final-output schema. It then continues the same
history with automatic tool choice and strict structured output. **Both stages share
the original specialist turn cap.** This separates a required prerequisite from
later model-directed choices and avoids Mistral's rejection of forced tool choice
combined with json_schema. There is no model-response replay or silent API switch.

Shared case, notice and rule tools enforce each specialist's service. The original
request is context, not permission for a repair specialist to investigate waste or
vice versa. The coordinator is responsible for combining the services.

Before findings reach the coordinator, their IDs are checked against observations
actually supplied to that specialist. Sibling evidence cannot be borrowed, and an
unrelated sibling failure cannot corrupt the specialist's local status. The final
request-level check still sees all required failures.

Both architectures use the same municipal records and underlying tools. Extra
coordination is not assumed to improve quality.

## Model configuration

Python 3.12, OpenAI Agents SDK 0.23.1 and OpenAI 3.29.0 remain pinned. Inference uses
OpenRouter Responses, temperature 0 requested, reasoning disabled requested and
1,600 output tokens per call. Transport retries are disabled. Explicit provider pins
disable provider fallbacks and require parameter support; automatic routing leaves
provider selection to OpenRouter. The application never substitutes another model.

Supported environment variables:

- OPENAI_API_KEY: model-provider credential, never passed to municipal tools.
- OPENAI_BASE_URL: compatible model endpoint; defaults to OpenRouter.
- MODEL_NAME: explicitly selected model; no fallback value.
- MODEL_PROVIDER: optional provider pin; blank permits automatic routing.
- MUNICIPAL_API_URL: municipal server base URL.

The comparison runner explicitly tests `mistralai/ministral-8b-2512` with automatic
provider routing, and `google/gemma-4-26b-a4b-it` and `qwen/qwen3.6-35b-a3b` on
Darkbloom. Those are evaluation configurations, not application defaults. A compatible
API shape and advertised structured-output support do not guarantee correct responses.

## Bounds, caching and recovery

`--help` lists the controls:

| Control | Default |
| --- | --- |
| Outer agent turns | 8 |
| Specialist turns, including the first case lookup | 6 |
| Global model-call attempts, including format repair | 20 |
| Municipal tool attempts, including cache hits/rejections | 14 |
| Delegation attempts, including result reuse | 3 |
| Total awaited workflow deadline | 90 seconds |
| Each HTTP/model request timeout | 20 seconds |

These are demonstration settings, not calibrated service objectives. The total
deadline covers nested work, validation follow-up and final synthesis. Cancellation
is cooperative and does not prove the provider stopped or incurred no charge.

Within a request, identical municipal reads share one observation, including failed
reads. Concurrent duplicates are coalesced. This is valid because the workshop API
is an immutable snapshot; there is **no cross-request cache**. A further repeat after
one cache reuse in the same scope stops with `no_progress`. Rejected tool requests
also consume the tool-attempt budget. HTTP counts and tool-attempt counts are separate.

Case IDs must be supplied in the employee request; the actual formats are HOU-<digits>
and WST-<digits>. Dependent repair/collection lookups require the case observation,
unless the employee explicitly supplied the collection address ID and date.
These checks prevent speculation and missing prerequisites, not unauthorised access
to real municipal data. This server contains synthetic data and has no authentication.

Output handling:
1. All runs use the strict output schema. Specialists and the coordinator also receive
   explicit JSON instructions. The single-agent discovery loop uses the policy prompt
   without an up-front JSON directive: a real Qwen probe showed that the directive
   encouraged it to simulate lookups instead of invoking tools. Its output remains
   subject to the same strict validator and bounded formatting recovery.
2. The SDK validator accepts ordinary JSON or exactly one enclosing JSON code fence.
   Surrounding prose, truncated JSON and invalid schemas remain errors.
3. A final-output failure may receive **one tool-free formatting call**, using the same
   model and actual observations, only if a turn remains. Tool-call failures are not
   reformatted. A second formatting failure stops incomplete.
4. An answer citing unknown/unsuccessful sources—or an unqueried supplied reference—
   may receive **one evidence-validation follow-up**. It continues the existing history
   and asks the model to use actual tools or withdraw unsupported claims. It does not
   manufacture observations or repeat indefinitely if the model still refuses tools.
5. Before staff recommendations, a tool-bearing agent may receive **one guidance
   follow-up** to read missing service rules. It needs remaining turns and does not
   retry a failed guidance lookup.

None of these recovery steps resets turn, tool, model-call or elapsed-time budgets.
Budget/no-progress reasons are recorded before the SDK can wrap their exceptions.
Provider 429 responses remain explicit `rate_limit` failures, not hidden retries.

## Evidence guard and limits

Each entry in `facts` has a kind:

- `record`: every citation must refer to an executed HTTP 200 / status=ok lookup.
- `lookup_status`: IDs must refer to actual observations. The application replaces
  the model's text with request/status metadata, so this tag cannot launder a
  municipal assertion such as “the collection was cancelled”.

Invalid entries are rejected without erasing independent facts whose provenance
checks passed. Rejected drafts receive a safe summary/recommendation and an incomplete
outcome. Required failed lookups prevent answered; lookup-status entries alone do
not establish a municipal outcome. Specialist scope checks also reject a claimed
missing case when that specialist never queried the supplied reference.

As a conservative pilot policy, staff recommendations for investigated cases require
successful guidance lookups for those services. If the model still omits guidance,
the release check withholds its recommendations. Merely reading guidance does **not**
prove the recommendation follows it.

The guard does not prove semantic support, validate every free-text summary, or detect
every omitted task. Notices are supplementary for outcome investigations, but their
availability becomes required when notices themselves are the user's main question;
that task-level distinction still needs evaluation. An incomplete model draft is never
silently upgraded to answered.

## Inspect a run

A request creates `runs/<timestamp>-<id>/`, or a new directory supplied through
`--output-dir`. Existing directories are rejected to preserve evidence.

- `events.jsonl`: model starts, visible final output/tool requests, returned usage,
  HTTP results, rejected/cached requests, specialist drafts and validated results,
  format repair, evidence/guidance follow-up, errors and termination.
- `result.json`: answer, explicit model/provider, execution status, HTTP calls versus
  tool attempts, delegation/repair counts, returned usage and safe error details.

Visible assistant output is retained for diagnosis; private reasoning channels and
credential headers are not recorded. These artifacts contain synthetic requests and
records: do not enter real resident data or secrets. Provider account metadata is not
retained in error summaries. Default SDK hosted tracing is disabled.

Events are appended as they complete and survive later exceptions; this is not
crash-proof storage. Missing response usage is not zero cost. Currency cost is
explicitly unknown; token counts do not establish dollars spent.

Exit codes: 0 for an answer/clarification/scope response; 1 for incomplete/failed work;
2 for configuration/connection errors; 130 for interruption. Zero is not proof of truth.

## Validation and comparisons

```bash
uv run pytest -q -m "not live"
uv run ruff format --check .
uv run ruff check .
uv run ty check
```

Credential-free checks use a real local HTTP server, genuine SDK tools/output
contracts and deliberately authored policy inputs. They test caching, concurrency,
prerequisites, bounds, scoped evidence and release checks, not model decisions.

After configuring credentials, opt into paid real-model checks:

```bash
LIVE_MODEL_TESTS=1 uv run pytest -q -m live
```

PowerShell: `$env:LIVE_MODEL_TESTS="1"; uv run pytest -q -m live`.
The general workflow checks use your explicit MODEL_NAME; targeted regression checks
identify their model configurations directly. No test substitutes model responses.

To repeat the full three-model comparison against a running API:

```bash
uv run --frozen compare_models.py --api-url http://127.0.0.1:8007 --output-dir ../runs/new-comparison
```

Use a new output directory. Questions and expectations remain fixed; failures are
retained. Read the [stabilisation report](../evaluation/stabilisation.md) and the earlier
[post-guard baseline](../evaluation/openrouter-post-guard.md). Automatic process/outcome
checks are not comprehensive answer-quality scores; review complete claims and advice.
