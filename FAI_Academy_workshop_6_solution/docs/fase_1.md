# Phase 1 — Embedding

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


## Verified state

On 29 October 2026, all three collections contain the same 211 chunks from 12 documents, with valid source references. All three embedding models are allowed for the checked project key. Input lengths fit the provider-advertised limits; no silent truncation is performed by this script. The full saved answer benchmark includes MiniLM.

API failures stop the script with the original error. Previously inserted batches remain on disk; a populated collection is not overwritten automatically. Keep the completed export available for students so OCR and chunking do not consume the workshop time.
