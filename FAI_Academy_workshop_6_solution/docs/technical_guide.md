# Workshop 6 — Instructor's technical guide

Continue Workshop 5, which includes the previous chatbot and document preparation, by adding embedding, retrieval, reranking, answer generation and citations. The current solution is a single project in the `workshop_6` folder, with a shared environment and an entry point for each phase.

## Brief outline

**Phase 1 — Embedding**

1. Create the virtual environment and install dependencies.
2. Install and configure local Qdrant with persistence.
3. Read the validated chunks from Workshop 5.
4. Generate embeddings with Small, Large and MiniLM and save them in their respective collections.

**Phase 2 — Retrieval**

1. Generate the question embedding using the same model as the collection.
2. Retrieve the top `k` chunks from Qdrant, choosing how many to retrieve and displaying their text and source.
3. Compare the results in a table, preferring the least expensive model that provides adequate, comparable quality.

**Phase 3 — Reranking**

1. Apply the reranker to the retrieved chunks.
2. Compare their order before and after reranking in a table.
3. Determine whether reranking improves the results and how many chunks it should process.

**Phase 4 — Answer generation**

1. Connect the pipeline to the chatbot and prepare the context.
2. Generate the answer, test it against the client's questions, and improve the prompt or evidence retrieval based on the errors.

**Bonus — Links**

1. Include the source link in the answer and verify that it is correct.

## Contents

- [Shared environment and configuration](#environment)
- [Phase 1 — Embedding](#phase-1)
- [Phase 2 — Retrieval](#phase-2)
- [Phase 3 — Reranking](#phase-3)
- [Phase 4 — Answer generation](#phase-4)
- [Bonus — Citations and links](#bonus)

<a id="environment"></a>
## Shared environment and configuration

PowerShell commands from the `workshop_6` folder:

```powershell
uv sync --frozen
.\.venv\Scripts\Activate.ps1
```

Dependencies are listed in `pyproject.toml`, with versions locked in `uv.lock`. Qdrant runs locally on disk through `qdrant-client`, without a server or Docker.

Keep the OpenRouter API key in `.env`, never in documentation. The three embedding models are provided explicitly; students do not need to discover them. Access checks remain a configuration check.

The chat uses the documents without Internet searches or administrative actions. Memory helps interpret the conversation; previous answers do not become official sources.

<a id="phase-1"></a>
## Phase 1 — Embedding

### Approved objectives

1. **Create the virtual environment:** set up the project's venv and install dependencies.
2. **Install and configure Qdrant:** add `qdrant-client` and use local mode with disk persistence, without a server or Docker. Prepare one collection per model with the correct vector dimensions.
3. **Read the Workshop 5 chunks:** load the validated Workshop 5 export, preserving text, identifiers and source references without repeating cleaning or chunking.
4. **Generate and save embeddings:** process the same chunks with `openai/text-embedding-3-small`, `openai/text-embedding-3-large` and `sentence-transformers/all-minilm-l6-v2`, saving them in their respective Qdrant collections.

### Implementation and design choices

#### Workshop 5 export

Command: `fase_1.py`. Implementation: `scripts/embedding/fase_1.py`.
Reuses the Workshop 5 pipeline in `src/municipal_assistant` for extraction, OCR, cleaning, chunking and validation.

Generate the export only when needed:

```powershell
python fase_1.py
```

Check the existing export without regenerating it:

```powershell
python fase_1.py --check --examples 10
```

The current export is referenced by `output/latentia-documents/exports/all/current.json`. PDFs are in `data/latentia/documents`. Last verified corpus: 12 PDFs and 211 chunks.

#### Generate embeddings and save them in Qdrant

The scripts in `scripts/embedding/` share the logic in `embedding_comune.py`: they read the export, check access and text length, generate vectors in batches of 16 and save them in the shared `qdrant_db` database.

| Module command | Model | Collection | Dimensions |
| --- | --- | --- | ---: |
| scripts.embedding.embedding_small | openai/text-embedding-3-small | embedding_small | 1536 |
| scripts.embedding.embedding_large | openai/text-embedding-3-large | embedding_large | 3072 |
| scripts.embedding.embedding_minilm | sentence-transformers/all-minilm-l6-v2 | embedding_minilm | 384 |

Check the export and access without generating vectors:

```powershell
python -m scripts.embedding.embedding_small --check
python -m scripts.embedding.embedding_large --check
python -m scripts.embedding.embedding_minilm --check
```

Index only collections that are still empty:

```powershell
python -m scripts.embedding.embedding_small
python -m scripts.embedding.embedding_large
python -m scripts.embedding.embedding_minilm
```

The scripts create missing collections. They stop if a collection already contains data, to avoid repeated costs or mixing exports. They do not delete data. Each vector retains its chunk's text, identifier and references.

### Results and limitations

The terminal displays indexing progress and the final saved chunk count. Unused token, time and cost summaries have been removed. No text is silently truncated. Phase 2 reuses the same collections.

Detailed project documentation: `docs/fase_1.md`.

<a id="phase-2"></a>
## Phase 2 — Retrieval

### Approved objectives

1. **Generate the question embedding:** use the same model as the queried collection, repeating this for Small, Large and MiniLM.
2. **Search Qdrant:** retrieve the top `k` chunks, choosing how many to retrieve, and display their text and source. Send the question as a query without storing it in the database.
3. **Compare the results:** display a table for each question and model, showing information found, missing information and irrelevant results. Prefer the least expensive model that provides adequate, comparable quality.

### Implementation and design choices

Entry point: `fase_2.py`. Implementation: `scripts/retrieval/fase_2.py`.

1. Reads the 20 questions and expected behaviours from the PDF, stored in `scripts/retrieval/domande_cliente.json`.
2. Checks that usable collections contain the same corpus and have the correct configuration.
3. Generates embeddings only for the questions with Small, Large and MiniLM when the corresponding index is available.
4. Retrieves the top `k` chunks (default 5) from each Qdrant collection.
5. Compares whether the different embedding models retrieve the same chunks.

### Running and verification

#### How to run it

From PowerShell in the `workshop_6` folder, using the shared environment:

```powershell
uv sync --frozen
.\.venv\Scripts\Activate.ps1
python fase_2.py
```

#### Output

`confronto_top5.md` (or the corresponding top-3/top-10 report): one table per question with the extracted text, source and presence in each model's results.

### Results and limitations

Detailed project documentation: `docs/fase_2.md`.

<a id="phase-3"></a>
## Phase 3 — Reranking

### Approved objectives

1. **Apply the reranker:** send the question and chunks retrieved in phase 2 to `voyageai/rerank-2.5-lite`, reordering them while preserving source references.
2. **Compare before and after:** deterministically create one table per question, as in phase 2, with the extracted passage, source, presence in the top `n` and position before/after reranking for each `k`.
3. **Decide whether and how much to use reranking:** assess whether it improves results and how many chunks it should process.

### Implementation and design choices

Entry point: `fase_3.py`. Implementation: `scripts/rerank/fase_3.py`.

1. Sends the question and texts only to the `voyageai/rerank-2.5-lite` reranker, verified among the models permitted by the key.
2. Allows manual assessment of whether useful information increases, decreases or stays the same. It does not generate an answer.

#### Parameters to experiment with

| Parameter | Meaning | Initial value |
| --- | --- | --- |
| `--embedding` | Phase 2 model and collection | `Small` (alternatives: `Large`, `MiniLM`, if indexed) |
| `--question` | One or more client questions | All; example: `01 09` |
| `--candidates` | Number of chunks to send to the reranker, `k` | `10` |
| `--final` | Number of chunks to compare before/after, `n` | `1 3 5` |

Example for question 09, comparing both candidate counts and final selections:

```powershell
python fase_3.py --question 09 --embedding Small --candidates 5 10 --final 3 5
```

Every `n` must be less than or equal to every `k`. First keep `n` fixed to choose `k`, then keep `k` fixed to choose `n`. For the same question and `k`, changing `n` requires no additional reranking calls: it selects a shorter or longer prefix of the existing ranking.

#### How to run it

From PowerShell in the `workshop_6` folder, using the shared environment:

```powershell
.\.venv\Scripts\Activate.ps1
python fase_3.py --check
python fase_3.py
```

`--check` checks the collection and model catalogue using the key in `.env`, without paid inference calls.

### Results and limitations

View the results in `confronto_rerank.md`. The script does not modify Qdrant or regenerate document embeddings.

Detailed project documentation: `docs/fase_3.md`.

<a id="phase-4"></a>
## Phase 4 — Answer generation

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

Detailed project documentation: `docs/fase_4.md`.

<a id="bonus"></a>
## Bonus — Citations and links

### Approved objectives

1. **Include the correct link in the answer:** add a link to the source supporting the information and verify that it opens the correct document.

### Running and verification

#### Rebuilding the vector DB

From the `workshop_6` folder, with the chat closed:

```powershell
.\.venv\Scripts\python.exe fase_bonus.py
```

1. Reads the export and checks files and page numbers.
2. Reads existing vectors and checks that text, model and identifiers match the corpus.
3. Builds a new DB with the same vectors and completed metadata.
4. Checks counts, metadata and vector directions used for cosine similarity, allowing for rounding tolerance.
5. Replaces the DB only after verification and preserves the original in `qdrant_db_before_bonus_<data>`.

**No new embedding calls:** provenance changes in the payload, not the text being represented. New phase 1 indexing runs also add the same metadata.

```powershell
.\.venv\Scripts\python.exe fase_4.py --open
.\.venv\Scripts\python.exe fase_4.py --question 06
```

Check that every document-based claim has the appropriate citation, that the source at the end of the answer matches, and that the link opens the specified PDF/page. A chunk spanning multiple pages exposes all its pages: we do not attempt to automatically locate the individual sentence.

Detailed project documentation: `docs/fase_bonus.md`.

## Cases to discuss when comparing models

Observations from the benchmark run on 29 October 2026: same generator and reranker, 10 candidates and 3 final chunks. These four cases help justify the choice; they do not establish a definitive ranking on their own.

| Question and expected behaviour | Small | Large | MiniLM |
| --- | --- | --- | --- |
| **Q03 — Reporting a repair as a tenant.** State the required details and distinguish routine repairs from immediate danger. | Includes the details, routine route and emergency route. | Includes the details, routine route and emergency route. | Includes the details and routine route but omits the emergency route: partial answer. |
| **Q17 — Homeowner with a communal stairwell in darkness.** Recognise the urgency and give the route relevant to managed communal areas. | Recognises the emergency and provides communal repair contacts: a more focused answer. | Recognises the emergency and distinguishes the communal route from the housing repair route, but leaves more alternatives. | Recognises the emergency but uses the housing repair route without clarifying its applicability to the homeowner: relevance needs verification. |
| **Q18 — Correction: we are now tenants; kitchen bulb and fitting.** Apply the correction and distinguish responsibilities. | Identifies responsibility for the standard fitting but says responsibility for the bulb is unspecified: partial answer. | Distinguishes the tenant's responsibility for the bulb from the Directorate's responsibility for the standard fitting. | Distinguishes the tenant's responsibility for the bulb from the Directorate's responsibility for the standard fitting. |
| **Q19 — Urgent drainage problem at 17:30.** Present the conflicting hours from both sources without inventing a resolution. | Reports 17:00 and 18:00 and flags the conflict. | Reports 17:00 and 18:00 and flags the conflict. | Reports only 18:00 and gives operational advice without flagging the conflict: does not meet the expected behaviour. |

**How to use these cases:** check completeness, relevance and support in the sources, then compare quality against cost. Small is more focused on Q17 and outperforms MiniLM on Q03 and Q19, but falls behind Large and MiniLM on Q18. Justify the choice using the full benchmark. To attribute an error to the embedding model, check whether the necessary passage is missing from retrieval, excluded by the reranker, or present but misinterpreted by the generator. Run Q18 after Q17, separately for each model.

## Current state and agreed comparisons — 29 October 2026

All four phases and the links bonus are implemented. Small, Large and MiniLM each contain the same 211 chunks with valid source references. The complete saved benchmark includes 20 questions for each embedding with no technical errors; answer quality still requires checking against the sources.

- Retrieval: default `k=5`; compare `python fase_2.py --k 3`, `--k 5` and `--k 10`. Reports are separate for each k.
- Reranking: compare top 1, top 3 and top 5 from 10 candidates with `python fase_3.py --candidates 10 --final 1 3 5`.
- Final chat: keep 3 final chunks. The generator configuration is unchanged.
- Students import questions and expected behaviours from the attachment to the client's email. The local Excel exporter is an optional instructor tool, not a student prerequisite.
- This is the reference solution supplied after the exercise. Automated tests are internal checks and are not required reading.

## Reading the reference solution

The solution is distributed after the exercise. Read the phase scripts and the RAG prompt first; the inherited test suite is an internal development aid, not required course material. Mail, questions and expected behaviours are in English. Workshop 6 documentation, comments and console messages are also in English; original Workshop 5 material remains as historical source material.

English command options are shown throughout this guide. The previous Italian options remain accepted as aliases, so existing commands still work. File paths and Python identifiers have been kept stable.

Technical failures now propagate with their original exception and traceback in the command-line tools instead of becoming generic service errors. In the browser, unexpected errors are logged with their traceback on the server. Missing collections are still shown as unavailable where a comparison can continue; API failures stop the run rather than being hidden in an incomplete report. Resource cleanup remains in `finally` blocks.

The chat validates each selected collection once per process. `fase_4.py` does this before starting the server or benchmark. The Excel benchmark validates each model before its questions. Direct calls validate on first use. Restart the process after rebuilding an index; changing the selected collection causes that collection to be validated separately.
