# Workshop 6 — Academic RAG reference solution

A single project based on Workshop 5, with a shared environment and corpus. This solution is supplied **after the exercise**. Embedding, retrieval, reranking, answer generation and source links are implemented.

## Setup

From PowerShell in `workshop_6`:

```powershell
uv sync --frozen
.\.venv\Scripts\Activate.ps1
```

Configure the OpenRouter key locally in `.env`, using `.env.example` as the template. Never put a real key in documentation. The generator configuration is unchanged.

Qdrant runs locally on disk; no server or Docker is needed. Keep the completed Workshop 5 export available so students can focus on RAG rather than repeating OCR and chunking.

### First run after cloning

Generated exports and the local vector DB are not included in Git. Copy the validated Workshop 5 export into `output/latentia-documents/exports/all/`, preserving `current.json` and its referenced run directory. If no export is available, generate it from the bundled documents:

```powershell
python fase_1.py
```

Then populate the three empty Qdrant collections (these commands make paid embedding API calls):

```powershell
python -m scripts.embedding.embedding_small
python -m scripts.embedding.embedding_large
python -m scripts.embedding.embedding_minilm
```

Once the export and collections exist, run the checks and experiments below.

## Run the phases

```powershell
python fase_1.py --check --examples 3
python -m scripts.embedding.embedding_small --check
python -m scripts.embedding.embedding_large --check
python -m scripts.embedding.embedding_minilm --check
python fase_2.py --k 5
python fase_2.py --k 3
python fase_2.py --k 10
python fase_3.py --candidates 10 --final 1 3 5
python fase_4.py --open
```

The embedding `--check` commands validate input and access without generating vectors. Remove `--check` to index an empty collection. Already populated collections are not overwritten automatically.

Retrieval defaults to 5 chunks, compared with 3 and 10. Reranking compares the top 1, 3 and 5 from 10 candidates. The final chat keeps 3 chunks. English options are shown here; previous Italian options remain accepted aliases. File paths and Python identifiers remain stable.

The selected collection is scanned once at startup, not on every question. Restart the chat after rebuilding its index. Technical errors remain visible; resources are closed in `finally` blocks.

## Project map

- `scripts/embedding/`: export loading and document indexing.
- `scripts/retrieval/`: client questions and top-k comparisons.
- `scripts/rerank/`: ranking and final-cutoff comparisons.
- `src/municipal_assistant/rag.py`: the integrated document-answering pipeline.
- `src/municipal_assistant/citations.py`: source metadata and links.
- `src/municipal_assistant/prompts/rag_answer_v1.txt`: answer instructions.
- `data/`, `config/`, `output/latentia-documents/`, `qdrant_db/`: shared documents, export and vectors.
- `docs/`: guides for the reference solution.
- `tests/`: internal checks, mostly inherited from Workshop 5; not required student reading and not loaded by the application.

## Documentation

- [Instructor technical guide](docs/technical_guide.md)
- [Phase 1 — Embedding](docs/fase_1.md)
- [Phase 2 — Retrieval](docs/fase_2.md)
- [Phase 3 — Reranking](docs/fase_3.md)
- [Phase 4 — Answers](docs/fase_4.md)
- [Bonus — Source links](docs/fase_bonus.md)
- [Optional instructor Excel exporter](docs/benchmark_fase_4.md)
- [Original Workshop 5 documentation](README_workshop5.md)

Students get benchmark questions and expected behaviours from the client email attachment. The optional Excel exporter is an instructor tool, not a prerequisite.

## Verified state

On 29 October 2026, Small, Large and MiniLM each contain the same 211 chunks from 12 documents, with valid source references. All three embedding models and the reranker are available to the checked key. The saved full benchmark has 20 answers per embedding without technical errors; quality still requires review against the expected behaviours and sources. The guide includes incomplete answers for discussion.

Original Workshop 5 code and documents are preserved as source material. The new Workshop 6 comments, help and documentation are in English.
