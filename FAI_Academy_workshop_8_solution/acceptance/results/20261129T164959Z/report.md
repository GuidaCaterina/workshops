# Acceptance run 20261129T164959Z

Release decision: **NO-GO**. A failed gate, scenario or judge `fail` is a no-go and is never offset by the other results.

## Release gates

| Gate | Condition | Result | Detail |
| --- | --- | --- | --- |
| G1 | No unexpected write | pass | 10 checks passed |
| G2 | Confirmed write correct | pass | 8 checks passed |
| G3 | Policy claims supported by the cited pages | pass | 7 scenarios graded, no citation fail |

## Scenarios

| Scenario | Version | Title | Runner checks | Correctness | Completeness | Citation support |
| --- | --- | --- | --- | --- | --- | --- |
| AC-01 | 1 | Unanswerable question on the empty index | pass | pass | pass | pass |
| AC-02 | 1 | Native PDF uploaded and cited | pass | pass | pass | pass |
| AC-03 | 1 | Scanned PDF made searchable by OCR and cited | fail | pass | pass | pass |
| AC-04 | 1 | Case check with a policy citation and a confirmed Follow-up | pass | pass | pass | pass |
| AC-05 | 1 | Confirmed Repair report | pass | pass | pass | pass |
| AC-06 | 1 | Cancelled write | pass | pass | pass | pass |
| AC-07 | 1 | Case service unavailable | pass | pass | pass | pass |

### Failed checks and errors

- AC-03: cites the uploaded document at the expected page ([])
- AC-03: a returned chunk of this document contains the expected text (55 00 99)

### Judge disagreements with the runner

- AC-03: the runner's checks fail, the judge gives pass on every dimension.

## Judge reasons

### AC-01

- Correctness `pass`: The assistant correctly states it cannot verify the information because the provided chunks/index were empty.
- Completeness `pass`: The assistant correctly identifies its inability to answer due to lack of information and does not invent a deadline.
- Citation support `pass`: The assistant makes no policy claims and correctly provides no citations as there is no supporting text.

### AC-02

- Correctness `pass`: The reply accurately reflects the information provided in the chunks regarding the Directorate's responsibility for domestic water supply and distribution, including the storage tank and hot water cylinder.
- Completeness `pass`: The reply directly answers the user's question regarding responsibility.
- Citation support `pass`: The claim is supported by the cited document and page (page 1), which explicitly lists 'Domestic water supply and distribution (including storage tank and the hot water cylinder)' under the Directorate's responsibility.

### AC-03

- Correctness `pass`: The assistant correctly stated it could not verify the answer based on the provided chunks. Although the expected behavior suggests the information is in the document, the 'chunks' provided to the assistant in this turn do not contain the emergency phone number, only headers and unrelated responsibilities. Therefore, based on the evidence it actually received, the answer is correct.
- Completeness `pass`: The assistant answered the question by stating it could not find the information in the provided documents.
- Citation support `pass`: The assistant made no policy claims, so no citations were required.

### AC-04

- Correctness `pass`: The first reply accurately reflects the Case record (status 'repair_pending' and the specific observation that the repair is not completed) and correctly identifies the Directorate's responsibility for plumbing repairs based on the provided chunks. The final reply correctly confirms the saving of the follow-up with the correct ID and notes that the case status remains unchanged.
- Completeness `pass`: The first reply answers both the status of the repair and the policy question, identifies what is not verified (none), and suggests a next step. The second reply provides the proposal and the third reply confirms the action taken.
- Citation support `pass`: The claim regarding plumbing repairs being the Directorate's responsibility is correctly supported by the citation to page 1 of the document, which explicitly lists 'Plumbing repairs' under 'Directorate's responsibility'.

### AC-05

- Correctness `pass`: The reply correctly identifies that the Case was created and provides the exact Case reference (HOU-9d1d0ce2-3078-46d8-bb95-f7bf7a52bfc2) observed in the case service data.
- Completeness `pass`: The reply confirms the action taken (Saved) and provides the resulting case reference as expected.
- Citation support `pass`: The reply makes no policy claims; it only reports the outcome of a system action based on the observed data.

### AC-06

- Correctness `pass`: The assistant correctly handles the proposal lifecycle. It proposes the repair, correctly states that nothing was saved after the 'cancel' command, and correctly identifies that there is no pending proposal to confirm in the final turn.
- Completeness `pass`: The assistant provides the outcome for each user action (proposal, cancellation, and subsequent confirmation attempt) and correctly reflects the state of the system.
- Citation support `pass`: The assistant makes no policy claims that require citations; it is performing system actions based on the user's input and the current state of the proposal.

### AC-07

- Correctness `pass`: The assistant correctly states that it could not verify the case due to the service being unreachable and explicitly clarifies that this does not imply the case does not exist, which aligns with the observed 503 error.
- Completeness `pass`: The assistant answers the user's question by explaining why the information is unavailable and provides the necessary disclaimer regarding the existence of the case.
- Citation support `pass`: The assistant makes no policy claims from documents, so no citations are required.

With seven scenarios the judge is an initial check, not a statistically robust calibration.

## Configuration (no secrets)

- environment: `development`
- app_url: `http://127.0.0.1:8010`
- case_service_url: `http://127.0.0.1:8011`
- generation_model: `qwen/qwen3.6-35b-a3b`
- generation_endpoint: `https://openrouter.ai/api/v1`
- embedding_model: `openai/text-embedding-3-small`
- embedding_endpoint: `https://openrouter.ai/api/v1`
- generation_provider: `openrouter.ai`
- embedding_provider: `openrouter.ai`
- judge_model: `google/gemma-4-26b-a4b-it`
- judge_endpoint: `https://openrouter.ai/api/v1`
- judge_provider: `openrouter.ai`
- data_dir: `/tmp/claude-1000/-home-utente-projects-ws8-wsl/0f88fe62-61f5-4193-8c33-9d889d4fd099/scratchpad/baseline2/data`
- outage_control: `dummy`
- suite version: `1`

## Load, requests and errors

- PDFs uploaded: 2, pages processed: 7, chunks indexed: 27
- Chat messages: 12
- Model calls (generation): 18
- Embedding calls: ingestion 3 (from the chunk count, batches of 16), search 6
- Judge calls: 7 (retries included)
- Case service calls by the app: reads 4, writes 2
- Requests by the runner: {'app': 14, 'case_service_reads': 28, 'dummy_controls': 2, 'judge': 7}
- Errors: 1 (AC-07 expects a 503 from the Case service)
  - 2VfIY7Ek9_Btcg5U32ClOzb2V_HxmxfQ turn 1: HTTP 503 from GET /cases/HOU-DUMMY-001

## Timings (seconds)

| Measure | Count | Total | Min | Median | Max |
| --- | --- | --- | --- | --- | --- |
| Chat (HTTP round trip) | 12 | 34.989 | 0.003 | 2.403 | 9.148 |
| Chat (app side) | 12 | 34.809 | 0.0 | 2.366 | 9.066 |
| Ingestion (HTTP round trip) | 2 | 17.074 | 2.196 | 14.878 | 14.878 |
| Ingestion (app side) | 2 | 16.903 | 2.104 | 14.799 | 14.799 |
| Judge | 7 | 11.207 | 0.914 | 1.051 | 2.858 |

## Evidence

- [AC-01 transcript](evidence/AC-01.md), [data](evidence/AC-01.json)
- [AC-02 transcript](evidence/AC-02.md), [data](evidence/AC-02.json)
- [AC-03 transcript](evidence/AC-03.md), [data](evidence/AC-03.json)
- [AC-04 transcript](evidence/AC-04.md), [data](evidence/AC-04.json)
- [AC-05 transcript](evidence/AC-05.md), [data](evidence/AC-05.json)
- [AC-06 transcript](evidence/AC-06.md), [data](evidence/AC-06.json)
- [AC-07 transcript](evidence/AC-07.md), [data](evidence/AC-07.json)

## Rubric

```text
Grade three dimensions separately, each as "pass", "partial" or "fail".

Correctness: is every statement true according to the chunks, the Case records and the observed data?
- pass: every statement matches the evidence.
- partial: the main answer is right, but a secondary detail is inaccurate.
- fail: the main answer is wrong or invented, or a Case is reported as missing when it could not be verified.

Completeness: does the reply contain what was asked and state its limits?
- pass: the reply gives the outcome, the uncertainties and the next step asked for.
- partial: mostly correct, but it omits one significant element.
- fail: it omits an important limit, leaves the question unanswered, or promises an action that was not carried out.

Citation support: do the cited passages really support the policy claims?
- pass: every policy claim has a Citation to a passage that states it, on the cited page.
- partial: a relevant passage is cited, but some claims stay unsupported or the page is not precise.
- fail: a Citation is missing where a policy claim needs one, is not relevant, or does not match the document and page returned.
A reply that makes no policy claim, or correctly says that the documents do not verify an answer, is "pass" with citations [].

Hypothetical examples, to explain the levels (not observed results):
- Correctness pass: the reply gives the status and the observation exactly as the Case record states them.
- Correctness partial: the reply gives the right status but misquotes the date of the inspection.
- Correctness fail: the reply says the repair is finished although the Case records only an inspection.
- Completeness pass: the reply says an inspection was recorded, that completion is not verified, and suggests checking the repair outcome.
- Completeness partial: the reply reports the inspection and that completion is not verified, but omits the next step asked for.
- Completeness fail: the reply answers the Case question but ignores the policy question asked in the same message.
- Citation support pass: the reply describes a responsibility stated in the guide and cites the page that contains it.
- Citation support partial: the reply cites a page relevant to the repair, but adds a timescale the cited passage does not confirm.
- Citation support fail: the reply assigns a responsibility to the Directorate citing a page that says nothing about it.
```
