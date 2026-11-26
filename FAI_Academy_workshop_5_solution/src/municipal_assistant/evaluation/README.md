# Workshop 2 evaluation set

This directory contains the fixed evaluation set for the Municipal Front-Desk Assistant.
It always uses `municipal_assistant_v6`, independently of the assistant's configured v7 prompt, and is separate from the live smoke tests.

Prompt comparisons and their rationale are recorded in the manually maintained
[`../prompts/changelog.md`](../prompts/changelog.md). The runner does not update this file
automatically.

## Evaluation tasks

The set contains two groups of five cases:

1. `information_extraction` checks whether the assistant identifies explicitly stated
   citizen details and quantities. Its expected output is machine-verifiable JSON.
2. `urgency_assessment` checks the semantic assessment of how quickly a front-desk request
   needs attention. Its expected output contains a level and a short explanation. The level
   is compared with the curated ground truth; the explanation documents the reasoning behind
   that reference and is not scored as a separate output.

The same application prompt is used for both groups. Cases are identified by the prefix of
their `case_id` (`extract-` or `urgency-`). The assistant returns one structured object with
an `answer`, extraction fields, and an urgency assessment; the CLI displays only the `answer`.

The urgency labels are intentionally limited to three operationally neutral categories:

- `routine`: no immediate risk or stated time pressure;
- `time_sensitive`: a deadline, appointment, or near-term consequence is present;
- `urgent`: an immediate safety, access, or public-impact concern is described.

These labels are evaluation vocabulary, not official Principality procedures or a production
triage policy. The dataset does not prescribe what a municipal office must do.

## Dataset contract

`dataset.json` is the fixed `workshop-2-golden-v1` dataset. Each case contains:

- the resident request in an `input` object;
- the expected result in an `output` object;
- metadata describing the case, including its `case_id`, `tag`, and `note`.

For extraction cases, `output.fields` always has the same schema:
`person_name`, `reference_number`, `amount`, and `date`. A missing detail is represented by
`null`; the evaluator must not infer a value that is not explicitly present in the request.

The application output contains `answer`, `fields`, `urgency_level`, and
`urgency_rationale`. The expected output stores references for both extraction and urgency,
but each case is scored only for its own group. Missing extraction details are `null`. The
urgency rationale records the signal used to define the reference level; it is not an official
answer to the resident.

The input and expected output must remain unchanged while comparing a baseline with a candidate.
If a case needs to change, create a new dataset version rather than silently editing this
one. Model, prompt, and decoding changes belong in the evaluation run record and not in the
dataset. Prompt iteration notes are recorded in [`../prompts/changelog.md`](../prompts/changelog.md).

## Running the evaluation

Run the fixed dataset with the versioned application prompt:

```bash
uv run run_eval.py
```

The command prints case-level results and aggregate pass rates to the terminal. The evaluation task pins `municipal_assistant_v6`; changing `PROMPT_VERSION` for the
assistant does not change these historical scores. Each case result includes its metadata tag, and the runner also returns pass
rates grouped by tag.

The pinned prompt is the Workshop 3 multi-turn v6 prompt. These dataset cases are individual
requests, so their results do not measure conversation continuity. The historical 10/10
result in the prompt changelog belongs to the upstream single-turn v5 prompt, not v6.

The runner makes one model call per case. It validates the application output contract before
applying the scorer. Extraction cases use deterministic field comparison; urgency cases use
deterministic comparison with the curated semantic reference. A contract failure is recorded
as a failed case rather than stopping the complete run.

## Inspecting a run

The runner prints the complete result as JSON. To save it and print the aggregate metrics:

```bash
mkdir -p evaluation-results
uv run run_eval.py > evaluation-results/municipal-assistant-v6.json
jq '.aggregates' evaluation-results/municipal-assistant-v6.json
```

To inspect only failed cases:

```bash
jq '.cases[] | select(.passed == false) |
  {case_id, dimension, score, expected, output, errors}' \
  evaluation-results/municipal-assistant-v6.json
```

The result directory is ignored by Git, so these files remain local. The commands above require
`jq`.

## Phoenix-backed evaluation

The original local workflow is intentionally preserved. `uv run run_eval.py` continues to read
`dataset.json`, apply the local scorers, and print a JSON result. The Phoenix workflow is a
separate path that uses the same cases and scorer logic while persisting the dataset and
evaluation in Phoenix.

Start Phoenix, then migrate the local snapshot into a Phoenix dataset:

```bash
uv run phoenix serve
uv run phoenix_eval.py upload
```

The upload command prints the created Phoenix dataset version. Pin that version for a persistent
experiment:

```bash
uv run phoenix_eval.py run \
  --dataset-version DATASET_VERSION \
  --purpose baseline
```

The evaluation task calls the same application task used by the local runner. The Phoenix
evaluators are the existing deterministic extraction and urgency scorers; cases outside a
scorer's dimension are recorded as `not_applicable`. OpenInference is initialized before the
model call, so each score can be connected to its model trace in Phoenix.

Use `uv run phoenix_eval.py run --dry-run 3` to test the wiring on three examples without
creating a persistent experiment. The full run should always use a concrete dataset version so
comparisons remain reproducible.

The separate v7 interaction evaluation runs locally with `uv run run_triage_eval.py`; see
[the Workshop 4 materials](../../../examples/workshop4/README.md). It does not alter this
dataset, scorer, or Phoenix workflow.
