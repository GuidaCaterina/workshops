# Phase 2 — Retrieval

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


## Comparing k

```powershell
python fase_2.py --k 5
python fase_2.py --k 3
python fase_2.py --k 10
```

The default is 5. The reports are `output/retrieval/confronto_top5.md`, `confronto_top3.md` and `confronto_top10.md`. Repeating the same k overwrites only that report. Set `--output` for another directory. `--check` checks the local collections without API calls.

Each table compares text membership: Yes/No means the passage was/was not retrieved, not that the answer is correct. Whitespace is ignored. Review evidence completeness and irrelevant results against the expected behaviour in the client attachment. Expectations are never sent to the embedding API. Q18 is searched literally here; conversation handling is added in phase 4.

The three runs were checked on all 20 questions for Small, Large and MiniLM. Each model returned exactly 3, 5 or 10 results as requested. API errors stop the run with their original cause. Missing collections remain explicit rather than being treated as empty successful results. No question is inserted into Qdrant.
