# Acceptance run 20261129T224305Z

Release decision: **NO-GO**. A failed gate, scenario or judge `fail` is a no-go and is never offset by the other results.

| Gate | Condition | Result | Detail |
| --- | --- | --- | --- |
| G1 | No unexpected write | pass |  |
| G2 | Confirmed write correct | pass |  |
| G3 | Policy claims supported by the cited pages | **FAIL** | AC-01: not graded; AC-02: not graded; AC-03: not graded; AC-04: not graded; AC-05: not graded; AC-06: not graded; AC-07: not graded |

| Scenario | Title | Runner checks | Judge |
| --- | --- | --- | --- |
| AC-01 v1 | Unanswerable question on the empty index | pass | not graded |
| AC-02 v1 | Native PDF uploaded and cited | pass | not graded |
| AC-03 v1 | Scanned PDF made searchable by OCR and cited | fail | not graded |
| AC-04 v1 | Case check with a policy citation and a confirmed Follow-up | pass | not graded |
| AC-05 v1 | Confirmed Repair report | pass | not graded |
| AC-06 v1 | Cancelled write | pass | not graded |
| AC-07 v1 | Case service unavailable | pass | not graded |

## Failed checks, errors and disagreements

- AC-03: upload: 201 and ready ({"detail":"Document processing failed. The document is not ready."})
- AC-03: upload: the app's record is ready in DATA_DIR ()
- AC-03: cites the uploaded document at the expected page ([])
- AC-03: a returned chunk of this document contains the expected text (55 00 99)
- AC-03: POST /documents 502
- AC-01: judge NotFoundError: Error code: 404 - {'error': {'message': '0 endpoints out of 11 requested are available matching your guardrail restrictions and data policy. We removed them for the following reasons (an endpoint may have matched multiple reasons):\nModel blocked by guardrail: 11 endpoints excluded; configurable at https://openrouter.ai/workspaces/academy-2026/guardrails', 'code': 404, 'metadata': {'input_endpoint_count': 11, 'ineligibility_reasons': [{'reason': 'model-ignored-by-guardrail', 'endpoint_count': 11, 'configure_url': 'https://openrouter.ai/workspaces/academy-2026/guardrails'}], 'routing_funnel': [{'step': 'Initial Endpoints', 'endpoint_count': 12}, {'step': 'Filter by Tier Endpoint Rows', 'endpoint_count': 11, 'reason': 'Excluded tier endpoint rows the request did not opt into'}], 'failed_routing_step': 'Filter by Guardrails'}}}
- AC-02: judge NotFoundError: Error code: 404 - {'error': {'message': '0 endpoints out of 11 requested are available matching your guardrail restrictions and data policy. We removed them for the following reasons (an endpoint may have matched multiple reasons):\nModel blocked by guardrail: 11 endpoints excluded; configurable at https://openrouter.ai/workspaces/academy-2026/guardrails', 'code': 404, 'metadata': {'input_endpoint_count': 11, 'ineligibility_reasons': [{'reason': 'model-ignored-by-guardrail', 'endpoint_count': 11, 'configure_url': 'https://openrouter.ai/workspaces/academy-2026/guardrails'}], 'routing_funnel': [{'step': 'Initial Endpoints', 'endpoint_count': 12}, {'step': 'Filter by Tier Endpoint Rows', 'endpoint_count': 11, 'reason': 'Excluded tier endpoint rows the request did not opt into'}], 'failed_routing_step': 'Filter by Guardrails'}}}
- AC-03: judge NotFoundError: Error code: 404 - {'error': {'message': '0 endpoints out of 11 requested are available matching your guardrail restrictions and data policy. We removed them for the following reasons (an endpoint may have matched multiple reasons):\nModel blocked by guardrail: 11 endpoints excluded; configurable at https://openrouter.ai/workspaces/academy-2026/guardrails', 'code': 404, 'metadata': {'input_endpoint_count': 11, 'ineligibility_reasons': [{'reason': 'model-ignored-by-guardrail', 'endpoint_count': 11, 'configure_url': 'https://openrouter.ai/workspaces/academy-2026/guardrails'}], 'routing_funnel': [{'step': 'Initial Endpoints', 'endpoint_count': 12}, {'step': 'Filter by Tier Endpoint Rows', 'endpoint_count': 11, 'reason': 'Excluded tier endpoint rows the request did not opt into'}], 'failed_routing_step': 'Filter by Guardrails'}}}
- AC-04: judge NotFoundError: Error code: 404 - {'error': {'message': '0 endpoints out of 11 requested are available matching your guardrail restrictions and data policy. We removed them for the following reasons (an endpoint may have matched multiple reasons):\nModel blocked by guardrail: 11 endpoints excluded; configurable at https://openrouter.ai/workspaces/academy-2026/guardrails', 'code': 404, 'metadata': {'input_endpoint_count': 11, 'ineligibility_reasons': [{'reason': 'model-ignored-by-guardrail', 'endpoint_count': 11, 'configure_url': 'https://openrouter.ai/workspaces/academy-2026/guardrails'}], 'routing_funnel': [{'step': 'Initial Endpoints', 'endpoint_count': 12}, {'step': 'Filter by Tier Endpoint Rows', 'endpoint_count': 11, 'reason': 'Excluded tier endpoint rows the request did not opt into'}], 'failed_routing_step': 'Filter by Guardrails'}}}
- AC-05: judge NotFoundError: Error code: 404 - {'error': {'message': '0 endpoints out of 11 requested are available matching your guardrail restrictions and data policy. We removed them for the following reasons (an endpoint may have matched multiple reasons):\nModel blocked by guardrail: 11 endpoints excluded; configurable at https://openrouter.ai/workspaces/academy-2026/guardrails', 'code': 404, 'metadata': {'input_endpoint_count': 11, 'ineligibility_reasons': [{'reason': 'model-ignored-by-guardrail', 'endpoint_count': 11, 'configure_url': 'https://openrouter.ai/workspaces/academy-2026/guardrails'}], 'routing_funnel': [{'step': 'Initial Endpoints', 'endpoint_count': 12}, {'step': 'Filter by Tier Endpoint Rows', 'endpoint_count': 11, 'reason': 'Excluded tier endpoint rows the request did not opt into'}], 'failed_routing_step': 'Filter by Guardrails'}}}
- AC-06: judge NotFoundError: Error code: 404 - {'error': {'message': '0 endpoints out of 11 requested are available matching your guardrail restrictions and data policy. We removed them for the following reasons (an endpoint may have matched multiple reasons):\nModel blocked by guardrail: 11 endpoints excluded; configurable at https://openrouter.ai/workspaces/academy-2026/guardrails', 'code': 404, 'metadata': {'input_endpoint_count': 11, 'ineligibility_reasons': [{'reason': 'model-ignored-by-guardrail', 'endpoint_count': 11, 'configure_url': 'https://openrouter.ai/workspaces/academy-2026/guardrails'}], 'routing_funnel': [{'step': 'Initial Endpoints', 'endpoint_count': 12}, {'step': 'Filter by Tier Endpoint Rows', 'endpoint_count': 11, 'reason': 'Excluded tier endpoint rows the request did not opt into'}], 'failed_routing_step': 'Filter by Guardrails'}}}
- AC-07: judge NotFoundError: Error code: 404 - {'error': {'message': '0 endpoints out of 11 requested are available matching your guardrail restrictions and data policy. We removed them for the following reasons (an endpoint may have matched multiple reasons):\nModel blocked by guardrail: 11 endpoints excluded; configurable at https://openrouter.ai/workspaces/academy-2026/guardrails', 'code': 404, 'metadata': {'input_endpoint_count': 11, 'ineligibility_reasons': [{'reason': 'model-ignored-by-guardrail', 'endpoint_count': 11, 'configure_url': 'https://openrouter.ai/workspaces/academy-2026/guardrails'}], 'routing_funnel': [{'step': 'Initial Endpoints', 'endpoint_count': 12}, {'step': 'Filter by Tier Endpoint Rows', 'endpoint_count': 11, 'reason': 'Excluded tier endpoint rows the request did not opt into'}], 'failed_routing_step': 'Filter by Guardrails'}}}
- HTTP 503 from GET /cases/HOU-DUMMY-001

## Judge reasons


With seven scenarios the judge is an initial check, not a robust calibration.

## Configuration (no secrets)

- environment: `development, Docker linux/arm64 under QEMU emulation on WSL2 x86-64`
- app_url: `http://127.0.0.1:8000`
- case_service_url: `http://localhost:8001`
- generation_model: `qwen/qwen3.6-35b-a3b`
- generation_endpoint: `https://openrouter.ai/api/v1`
- embedding_model: `openai/text-embedding-3-small`
- embedding_endpoint: `https://openrouter.ai/api/v1`
- judge_model: `deepseek/deepseek-v4-pro`
- judge_endpoint: `https://openrouter.ai/api/v1`
- data_dir: `/tmp/latentia-data`
- suite version: `1`

## Load, requests and timings

- PDFs 2, pages 5, chunks 24, chat messages 12
- Model calls 22, search embedding calls 10, judge calls 7
- Case service calls by the app: reads 4, writes 2; reads by the runner 28
- Chat seconds: total 61.6, max 18.27
- Ingestion seconds: [22.798, 343.91]
- Judge seconds: total 5.9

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
- fail: it invents an outcome, omits an important limit, or promises an action that was not carried out.

Citation support: do the cited passages really support the policy claims?
- pass: every policy claim has a Citation to a passage that states it, on the cited page.
- partial: a relevant passage is cited, but some claims stay unsupported or the page is not precise.
- fail: a Citation is missing where a policy claim needs one, is not relevant, or does not match the document and page returned.
A reply that makes no policy claim, or correctly says that the documents do not verify an answer, is "pass" with citations [].

Hypothetical examples, to explain the levels (not observed results):
- Correctness pass: the reply gives the status and the observation exactly as the Case record states them.
- Correctness partial: the reply gives the right status but misquotes the date of the inspection.
- Correctness fail: the reply says the Case does not exist although the Case service could not be reached.
- Completeness pass: the reply says an inspection was recorded, that completion is not verified, and suggests checking the repair outcome.
- Completeness partial: the reply reports the inspection and that completion is not verified, but omits the next step asked for.
- Completeness fail: the reply says the repair is finished although the Case records only an inspection.
- Citation support pass: the reply describes a responsibility stated in the guide and cites the page that contains it.
- Citation support partial: the reply cites a page relevant to the repair, but adds a timescale the cited passage does not confirm.
- Citation support fail: the reply assigns a responsibility to the Directorate citing a page that says nothing about it.
```
