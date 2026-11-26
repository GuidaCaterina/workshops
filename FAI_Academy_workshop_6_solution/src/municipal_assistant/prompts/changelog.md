# Prompt changelog

This file records the prompt versions used by the Municipal Front-Desk Assistant.
The fixed evaluation set is `workshop-2-golden-v1`, containing five extraction cases and five
urgency cases. Results below are observed runs with `gpt-5-mini` and default parameters; model
output is non-deterministic.

## `municipal_assistant.txt` — Workshop 1 baseline

- Prompt: `municipal_assistant.txt`
- Model: not recorded
- Test set: not applicable to the Workshop 2 evaluation
- Result: not recorded
- Change: original front-desk assistant prompt, retained as the Workshop 1 baseline

## v2-based prompt progression

The progression begins with the manually edited `municipal_assistant_v2.txt`. The application
version names `municipal_assistant_v3.txt` through `municipal_assistant_v5.txt` contain the
three staged iterations.

### `municipal_assistant_v2.txt` — Working baseline

- Prompt: `municipal_assistant_v2.txt`
- Evaluation: 5/10
- Mean extraction: 1/5; mean urgency: 4/5; no contract failures
- Change: retained concise extraction guidance and a default-routine urgency instruction

### `municipal_assistant_v3.txt` — Iteration 1: independent extraction checks

- Prompt: `municipal_assistant_v3.txt`
- Evaluation: 7/10
- Extraction: 1/5; urgency: 5/5; no contract failures
- Change: check each extraction field independently, use `null` for absent details, and return
  amounts as JSON numbers with decimal commas converted to decimal points

### `municipal_assistant_v4.txt` — Iteration 2: date extraction

- Prompt: `municipal_assistant_v4.txt`
- Evaluation: 9/10
- Extraction: 5/5; urgency: 4/5; no contract failures
- Change: preserve complete date expressions, including relative dates, ambiguous dates, and
  associated times; do not normalize or interpret them. Urgency wording remains at baseline
  specificity to isolate the extraction improvement.

### `municipal_assistant_v5.txt` — Iteration 3: urgency signals

- Prompt: `municipal_assistant_v5.txt`
- Evaluation: 10/10
- Extraction: 5/5 and urgency: 5/5; no contract failures
- Change: retains iteration 2 extraction guidance and adds observable urgency criteria for
  immediate safety, access, or public-impact concerns and for explicit deadlines, appointments,
  and near-term travel constraints

The earlier v3/v4/v5 prompt contents and their scores have been superseded by this v2-based
progression. The results above apply to the replacement contents listed here.

## Workshop 3 conversation prompt

### `municipal_assistant_v6.txt` — Multi-turn extension

- Prompt: `municipal_assistant_v6.txt`
- Model: not evaluated live for this version
- Test set: `workshop-2-golden-v1` is available for single-request regression checks
- Result: not measured; the v5 result above does not apply to v6
- Change: extends the original Workshop 3 multi-turn prompt with conversation history,
  later corrections, and explicit behavior when older turns have been removed; retains
  the four-field JSON output contract
- Rationale: keep the upstream single-turn v5 intact while making the Workshop 3
  conversation prompt the default

## `municipal_assistant_v7.txt` — Unified Workshop 4 request turn

- Prompt: `municipal_assistant_v7.txt`
- Status: active in the triage CLI; one model call proposes the answer and request extraction
- Change: extends v6 conversation guidance with category, transition, detail delta, and ambiguity handling
- Output contract: v6 answer and general fields plus the request extraction fields; the application validates the record and computes missing fields, status, and next action
- The older four-field evaluation pipeline continues to use its configured prompt independently

## Staged Workshop 4 triage

- Prompts: `triage_route_v1`, `triage_classify_v1`, `triage_extract_v1`, and `triage_answer_v1`
- Status: active in the triage CLI; v7 remains as the historical single-call prompt
- Route an active request before classification, skip classification for known-category follow-ups, and extract against only the selected category's schema
- Merge changed values into accepted state; omitted keys preserve prior values and explicit null clears them. Cancellation leaves no active request while retaining the request counter
- Clarified that certificate `person_concerned` must contain an explicitly stated full name; pronouns and relationships such as "myself" leave the field null
- Require complaint `location` to identify an explicitly stated place; generic descriptions such as "in the street next to people" leave it omitted, including for emergencies
- Require an exact calendar day, month, and year for triage date fields; vague dates remain missing and trigger clarification when required
- Offline scripted evaluation replays the existing 20 scenarios through the separate stages; it does not measure live model accuracy
