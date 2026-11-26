# Phase 4 — Optional instructor Excel benchmark

Students import questions and expected behaviours from the attachment to the client’s email into their own comparison tool. This exporter is an instructor aid, not a workshop prerequisite.

From `workshop_6`, with the virtual environment active:

```powershell
python benchmark_fase_4.py
python benchmark_fase_4.py --question 06 17 18 20 --candidates 10 --final 3
```

Runs the same pipeline for Small, Large and MiniLM, keeping the generator and reranker fixed. The default is 20 questions, 10 candidates and 3 final chunks. Each embedding has its own conversation; Q18 follows Q17. Expected behaviours are not sent to the models.

The workbook has one sheet with questions, expectations, three answers, evaluation dropdowns and notes. `generated` means an answer was produced, not that it was correct. Missing models are labelled explicitly; technical API errors stop the run with the original exception. The previous RAG model setting is restored even if a call fails.

Files are saved in `output/benchmark/` with a timestamp. Existing evaluations are never overwritten. Raw results from completed runs are kept in `work/benchmark/` so the Excel file can be rebuilt without API calls:

```powershell
python benchmark_fase_4.py --from-results "work/benchmark/risultati_TIMESTAMP.json"
```

The exporter uses Node and `@oai/artifact-tool` from this computer’s Codex runtime. On another computer, set `BENCHMARK_NODE` and `BENCHMARK_NODE_MODULES` to an available compatible runtime. This dependency is checked before paid model calls. It is not installed by `uv sync`.

Exit codes: 0 for a complete report, 2 for a report with unavailable models or failed historical results. Unhandled technical failures exit with a traceback. Document embeddings and Qdrant are not modified.
