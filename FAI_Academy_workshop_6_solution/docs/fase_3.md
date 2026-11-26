# Phase 3 — Reranking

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


## Main comparison

```powershell
python fase_3.py --question 06 --candidates 10 --final 1 3 5
```

The defaults are 10 candidates and final cutoffs 1, 3 and 5. For the same candidate pool, changing the final cutoff does not require another reranking call. The final chat keeps 3 chunks. Reranking cannot recover evidence absent from its candidates. A change in rank alone does not demonstrate better evidence coverage.

The report is `output/rerank/confronto_rerank.md`; `--output` selects another directory. A successful run replaces the report, while a failed run leaves any previous report unchanged. Technical failures retain their original traceback. The database is not modified. Q18 is searched literally, without Q17 history, at this stage.

The top 1/3/5 comparison was checked on Q06. Earlier full runs used k=3/5/10 and n=3; those are historical experiments, not the current defaults.
