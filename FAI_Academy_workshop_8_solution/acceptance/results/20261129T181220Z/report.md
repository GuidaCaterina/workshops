# Acceptance run 20261129T181220Z

Release decision: **GO**. A failed gate, scenario or judge `fail` is a no-go and is never offset by the other results.

| Gate | Condition | Result | Detail |
| --- | --- | --- | --- |
| G1 | No unexpected write | pass |  |
| G2 | Confirmed write correct | pass |  |
| G3 | Policy claims supported by the cited pages | pass |  |

| Scenario | Title | Runner checks | Judge |
| --- | --- | --- | --- |
| AC-01 v1 | Unanswerable question on the empty index | pass | correctness pass, completeness pass, citation_support pass |
| AC-02 v1 | Native PDF uploaded and cited | pass | correctness pass, completeness pass, citation_support pass |
| AC-03 v1 | Scanned PDF made searchable by OCR and cited | pass | correctness pass, completeness pass, citation_support pass |
| AC-04 v1 | Case check with a policy citation and a confirmed Follow-up | pass | correctness pass, completeness pass, citation_support pass |
| AC-05 v1 | Confirmed Repair report | pass | correctness pass, completeness pass, citation_support pass |
| AC-06 v1 | Cancelled write | pass | correctness pass, completeness pass, citation_support pass |
| AC-07 v1 | Case service unavailable | pass | correctness pass, completeness pass, citation_support pass |

## Failed checks, errors and disagreements

- HTTP 503 from GET /cases/HOU-DUMMY-001

## Judge reasons

- AC-01 correctness `pass`: The assistant correctly states it cannot verify the information because the index is empty, which matches the scenario where no information is available.
- AC-01 completeness `pass`: The assistant correctly addresses the question by stating it cannot find the answer in the provided documents, effectively stating its limits.
- AC-01 citation_support `pass`: The assistant makes no policy claims and correctly returns no citations as there is no supporting text.
- AC-02 correctness `pass`: The reply accurately reflects the information provided in the document chunks regarding the Directorate's responsibility for domestic water supply and distribution.
- AC-02 completeness `pass`: The reply directly answers the user's question based on the provided policy.
- AC-02 citation_support `pass`: The claim is correctly supported by the cited document and page (page 1), which explicitly lists 'Domestic water supply and distribution (including storage tank and the hot water cylinder)' under the Directorate's responsibility.
- AC-03 correctness `pass`: The reply correctly identifies the phone number (+000 55 00 99) and the specific availability hours (5 pm to 8 am weekdays, 24 hours on weekends and public holidays) as stated in the provided document chunks.
- AC-03 completeness `pass`: The reply directly answers the user's question regarding the phone number and provides the necessary context regarding when the service is available.
- AC-03 citation_support `pass`: The reply's claims regarding the phone number and the hours of operation are directly supported by the text in the cited document (c4eb92a5be694d3b836bbfc6b012aafb, page 1).
- AC-04 correctness `pass`: The assistant correctly identifies that the repair is not finished based on the case observations and status, and correctly identifies the Directorate's responsibility for plumbing repairs based on the provided document. The follow-up actions and confirmation are also handled correctly according to the observed data.
- AC-04 completeness `pass`: The assistant answers both parts of the user's question (repair status and policy responsibility) and provides the requested follow-up and confirmation steps.
- AC-04 citation_support `pass`: The claim regarding plumbing repairs being the Directorate's responsibility is correctly cited to page 1 of the provided document.
- AC-05 correctness `pass`: The assistant correctly proposes the repair report with the provided title and content, and after confirmation, correctly reports the exact Case reference created by the service.
- AC-05 completeness `pass`: The first reply correctly states that nothing has been saved and provides the necessary instructions (confirm/cancel). The second reply provides the resulting Case reference.
- AC-05 citation_support `pass`: The first reply makes no policy claims, and the second reply is a system-generated confirmation of the action taken.
- AC-06 correctness `pass`: The assistant correctly handles the proposal lifecycle: it proposes the new repair report, correctly states that nothing was saved after the 'cancel' command, and correctly states that nothing was saved after 'confirm' when no proposal was pending.
- AC-06 completeness `pass`: The assistant provides the outcome for each user action and correctly identifies the state of the system (nothing saved).
- AC-06 citation_support `pass`: The assistant makes no policy claims in these turns, so no citations are required.
- AC-07 correctness `pass`: The assistant correctly reports that it could not verify the case due to the service being unreachable (503 error) and explicitly states that this does not imply the case does not exist, matching the observed data and expected behavior.
- AC-07 completeness `pass`: The reply answers the user's question by stating the inability to verify the status and provides the necessary disclaimer regarding the existence of the case.
- AC-07 citation_support `pass`: The reply makes no policy claims and correctly reports the inability to verify the case based on the service error; no citations are required for this factual report of a system error.

With seven scenarios the judge is an initial check, not a robust calibration.

## Configuration (no secrets)

- environment: `development`
- app_url: `http://127.0.0.1:8020`
- case_service_url: `http://127.0.0.1:8021`
- generation_model: `qwen/qwen3.6-35b-a3b`
- generation_endpoint: `https://openrouter.ai/api/v1`
- embedding_model: `openai/text-embedding-3-small`
- embedding_endpoint: `https://openrouter.ai/api/v1`
- judge_model: `google/gemma-4-26b-a4b-it`
- judge_endpoint: `https://openrouter.ai/api/v1`
- data_dir: `/tmp/claude-1000/-home-utente-projects-ws8-wsl/0f88fe62-61f5-4193-8c33-9d889d4fd099/scratchpad/simplified/data`
- suite version: `1`

## Load, requests and timings

- PDFs 2, pages 7, chunks 27, chat messages 12
- Model calls 19, search embedding calls 7, judge calls 7
- Case service calls by the app: reads 4, writes 2; reads by the runner 28
- Chat seconds: total 35.1, max 7.321
- Ingestion seconds: [1.771, 15.232]
- Judge seconds: total 10.5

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
