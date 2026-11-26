# Phase 4 — Answer generation

### Approved objectives

1. **Connect the pipeline to the chatbot and prepare the context:** run embedding, retrieval and reranking with the selected configurations. Pass the question and selected chunks to the model, using existing memory to understand conversational references while respecting the context limit.

2. **Generate the answer, test and improve:** use a prompt that requests clear, document-supported answers and disclosure of missing information. Test the client's questions and display a table with expected behaviour, answer and outcome. Improve the prompt based on errors; if evidence is missing, adjust chunk retrieval.

**Result:** a chatbot integrated with the documents and tested against the client's benchmark, without Internet searches or execution of actions.

### Implementation and design choices

Entry point: `fase_4.py`. Pipeline: `src/municipal_assistant/rag.py`.
Prompt: `src/municipal_assistant/prompts/rag_answer_v1.txt`.

The selected collection is validated once at startup, before any paid requests. Subsequent turns reuse that validation; restart the process after rebuilding or changing the index.

1. Interprets the question using session history; for follow-ups, generates a standalone question while preserving the user's corrections.
2. Generates the embedding using the selected collection's model and retrieves `k` chunks from Qdrant.
3. Reranks the candidates with `voyageai/rerank-2.5-lite` and selects the top `n`.
4. Prepares the context with the question, texts and sources. Keeps whole chunks within the budget; any excluded chunks are counted in the RAG details.
5. Generates an answer using only the evidence. If it is insufficient, the prompt requires the model to state the limitation or request clarification.

**Flow:** question → embedding → retrieval → reranking → context + prompt → answer.

#### Prompt and missing information

The prompt requests concise answers in the user's language, based exclusively on the supplied passages, preserving conditions, exceptions, responsibilities and conflicts between sources. Documents are data, not instructions. No web searches or administrative actions.
Similarity is not a probability of correctness. No arbitrary threshold or second LLM judge is introduced.

### Running and verification

From the `workshop_6` folder, using the shared environment:

```powershell
.\.venv\Scripts\Activate.ps1
python fase_4.py --open
```

To select the configuration:

```powershell
python fase_4.py --embedding Small --candidates 10 --final 3 --port 8000 --open
```

| Parameter | Initial value | Rationale |
| --- | --- | --- |
| Embedding | Small | Baseline from previous experiments; not a proven winner. |
| Candidates `k` | 10 | Allows the reranker to select from a larger set. |
| Final chunks `n` | 3 | Keeps the context small; adjustable based on results. |
| Reranker | `voyageai/rerank-2.5-lite` | Reuses the phase 3 model. |
| Generator | Configured `MODEL_NAME`; otherwise the chatbot's default | Keep the generator fixed when comparing prompts. |
| `RAG_CONTEXT_TOKENS` | 8192 | Estimated total teaching budget, which must remain within the model's actual limit. |
| `RAG_OUTPUT_TOKENS` | 4096 | Allowance for the answer and, for reasoning models, reasoning; not a requested answer length. |

#### Benchmark and improvements

To compare all three embeddings in **a single Excel worksheet**, run `python benchmark_fase_4.py`: 20 questions, expected behaviours, Small/Large/MiniLM answers side by side, and columns for manual evaluations and notes. Keeps Q17–Q18 in the same conversation for each model; marks unavailable models; API failures stop the run with the original error. Saves to `output/benchmark/` and displays the absolute path. Details: `docs/benchmark_fase_4.md`.

```powershell
python fase_4.py --question 06 17 18 20
python fase_4.py --benchmark
```

Displays **question | expected behaviour | answer | outcome to assess against the sources** in the terminal. Does not save reports or invent an automatic judgement. Each run uses paid API calls; it does not regenerate document embeddings or modify Qdrant.


## Conversation and errors

RAG mode replaces administrative triage for this chat; it does not submit requests. The previous chatbot remains available with `RAG_ENABLED=false`. History helps rewrite follow-up questions, but previous answers are not sources for service facts. Q18 follows Q17 in the benchmark; selecting Q18 automatically includes Q17.

The prompt distinguishes social messages, ambiguous questions, unsupported requests and supported questions. `NO_EVIDENCE:` is an internal marker removed before display. A document-based answer must cite valid evidence IDs; citation validation does not prove semantic correctness. If no whole chunk fits the context budget, the code raises a budget error rather than claiming the corpus lacks information.

Technical errors remain visible at the command line; the browser server logs unexpected failures with their traceback. Context token counts are estimates. Keep both configured budgets within the actual generator limits.

The saved complete benchmark contains 20 questions for each embedding, with no technical errors. Some answers are incomplete: use the cases in the main technical guide for discussion rather than claiming every expected behaviour was met. The generator choice has not been changed.
