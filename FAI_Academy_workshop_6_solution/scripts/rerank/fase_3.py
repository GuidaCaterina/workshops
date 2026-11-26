"""Compares retrieval and reranking on client questions without generating answers.

Expected behaviours help assess results; they are not sent to the APIs.
The database is not modified. The Markdown report is saved in output/rerank.
"""
import argparse
import json
import math
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from openai import OpenAI
from qdrant_client import QdrantClient, models

from scripts.retrieval.fase_2 import MODELLI, ROOT, cell, vettori_ordinati

RERANKER = 'voyageai/rerank-2.5-lite'
# Teaching defaults, also configurable from the command line.
EMBEDDING = 'Small'
CANDIDATI = [10]
FINALI = [1, 3, 5]


def parametri(candidati, finali):
    ks, ns = sorted(set(candidati)), sorted(set(finali))
    if not ks or not ns or min(ks + ns) < 1 or max(ns) > min(ks):
        raise ValueError('Use positive values and final counts <= the smallest candidate count.')
    return ks, ns


def associa_risultati(candidati, response):
    """The API index identifies the input text, not its new rank."""
    rows = response.get('results', [])
    indices = [row.get('index') for row in rows]
    if any(type(i) is not int for i in indices) or sorted(indices) != list(range(len(candidati))):
        raise ValueError('The reranker must return each candidate exactly once.')
    scores = [row.get('relevance_score') for row in rows]
    if any(type(s) not in (float, int) or not math.isfinite(s) for s in scores):
        raise ValueError('Invalid reranker scores.')
    if scores != sorted(scores, reverse=True):
        raise ValueError('Reranker results are not sorted.')
    return [{**candidati[i], 'rerank_score': score}
            for i, score in zip(indices, scores)]


def tabella_esperimenti(candidates, experiments, finali):
    """Phase 2 text comparison, with top-n membership and rank."""
    columns = [(f'Before n={n}', candidates, n) for n in finali]
    columns += [(f"After k={e['k']}, n={n}", e['ranked'], n)
                for e in experiments for n in finali]
    texts, sources = {}, {}
    for hit in candidates:
        key = ' '.join(hit['text'].split())
        texts.setdefault(key, key)
        meta = hit.get('metadata', {})
        source = str(meta.get('source_path') or meta.get('document_id') or 'Source unavailable')
        if meta.get('page_numbers'):
            source += ' — p. ' + ', '.join(map(str, meta['page_numbers']))
        sources.setdefault(key, set()).add(source)
    ranks = []
    for _, rows, _ in columns:
        positions = {}
        for pos, hit in enumerate(rows, 1):
            positions.setdefault(' '.join(hit['text'].split()), pos)
        ranks.append(positions)
    lines = ['| Retrieved passage | Source | ' + ' | '.join(c[0] for c in columns) + ' |',
             '| --- | --- | ' + ' | '.join('---' for _ in columns) + ' |']
    for key in texts:
        values = []
        for (_, _, n), positions in zip(columns, ranks):
            pos = positions.get(key)
            values.append(f"{'Yes' if pos <= n else 'No'} (pos. {pos})" if pos else '— (outside candidates)')
        lines.append('| ' + cell(key) + ' | ' + cell('; '.join(sorted(sources[key])))
                     + ' | ' + ' | '.join(values) + ' |')
    return '\n'.join(lines)


def tabella_confronto(prima, dopo, n):
    return tabella_esperimenti(prima, [{'k': len(prima), 'ranked': dopo}], [n])


def report_domanda(q, candidates, experiments, finali):
    return (f"## Question {q['id']} — {q['question']}\n\n"
            + tabella_esperimenti(candidates, experiments, finali) + '\n')


def verifica_collezione(db, model, collection, dimension, maximum):
    if not db.collection_exists(collection):
        raise ValueError('Collection missing: complete phase 1 for this model.')
    config = db.get_collection(collection).config.params.vectors
    if config.size != dimension or config.distance != models.Distance.COSINE:
        raise ValueError('Collection dimensions or distance do not match.')
    records, offset = [], None
    while True:
        page, offset = db.scroll(collection, limit=256, offset=offset, with_vectors=False)
        records.extend(page)
        if offset is None:
            break
    if len(records) < maximum:
        raise ValueError('The collection has fewer chunks than the requested maximum.')
    ids = []
    for record in records:
        payload = record.payload or {}
        if payload.get('embedding_model') != model or not payload.get('text', '').strip():
            raise ValueError('Incomplete payload or unexpected embedding model.')
        ids.append(payload['chunk_id'])
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate chunks in the collection.')
    return len(records)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--embedding', choices=list(MODELLI), default=EMBEDDING)
    parser.add_argument('--candidates', '--candidati', dest='candidati', type=int, nargs='+', default=CANDIDATI, help='Candidate counts k to compare')
    parser.add_argument('--final', '--finali', dest='finali', type=int, nargs='+', default=FINALI, help='Final counts n, not greater than any k')
    parser.add_argument('--question', '--domanda', dest='domanda', nargs='+', help='Question IDs, e.g. 01 09; default all')
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, help='Markdown report directory (default: output/rerank)')
    parser.add_argument('--check', '--verifica', dest='verifica', action='store_true', help='Check database and access without inference')
    args = parser.parse_args(argv)
    args.output = (args.output or args.root / "output/rerank").resolve()
    db = None
    try:
        ks, ns = parametri(args.candidati, args.finali)
        questions = json.loads((ROOT / 'scripts/retrieval/domande_cliente.json').read_text(encoding='utf-8'))
        if args.domanda:
            wanted = {v.zfill(2) for v in args.domanda}
            if wanted - {q['id'] for q in questions}:
                raise ValueError('Question ID is not in the benchmark.')
            questions = [q for q in questions if q['id'] in wanted]
        cfg = dotenv_values(args.root / '.env')
        key = cfg.get('OPENAI_API_KEY')
        if not key:
            raise ValueError('Set OPENAI_API_KEY in the project .env.')
        if not (args.root / 'qdrant_db').is_dir():
            raise ValueError('Database missing: run phase 1 first.')
        db = QdrantClient(path=str(args.root / 'qdrant_db'))
        model, collection, dimension = MODELLI[args.embedding]
        count = verifica_collezione(db, model, collection, dimension, max(ks))
        with OpenAI(api_key=key, base_url=cfg.get('OPENAI_BASE_URL') or
                    'https://openrouter.ai/api/v1', max_retries=2, timeout=60) as api:
            catalog = api.get('/models/user', cast_to=dict[str, Any], options={'params': {'output_modalities': 'rerank'}})
            if RERANKER not in {m['id'] for m in catalog['data']}:
                raise ValueError(f'{RERANKER} is not allowed for this key.')
            print(f'{args.embedding}: {count} chunks. Allowed reranker: {RERANKER}.', flush=True)
            if args.verifica:
                print('Check complete without paid embedding or reranking calls.')
                return 0
            header = ['# Passages before and after reranking', '',
                      f'Embedding: {model}. Reranker: {RERANKER}.', '',
                      'Yes/No: passage present/absent in the top n; pos. is its rank. '
                      'Outside candidates: passage not sent to the reranker for that k. '
                      'Text comparison ignores whitespace only; it does not assess correctness or semantic improvement.', '']
            reports = ['\n'.join(header)]
            print(f'Questions: {len(questions)} | Candidates: {ks} | Final: {ns}', flush=True)
            for index, q in enumerate(questions, 1):
                print(f"[{index}/{len(questions)}] Processing question {q['id']}...", flush=True)
                response = api.embeddings.create(model=model, input=[q['question']], encoding_format='float')
                vector = vettori_ordinati([x.model_dump() for x in response.data], 1, dimension)[0]
                points = db.query_points(collection_name=collection, query=vector,
                                         limit=max(ks), with_payload=True).points
                if len(points) != max(ks):
                    raise ValueError('Incomplete retrieval: comparison stopped.')
                candidates = [{'chunk_id': p.payload['chunk_id'], 'text': p.payload['text'],
                               'metadata': p.payload['metadata'], 'score': p.score} for p in points]
                experiments = []
                for k in ks:
                    response_rerank = api.post('/rerank', cast_to=dict[str, Any], body={
                        'model': RERANKER, 'query': q['question'],
                        'documents': [h['text'] for h in candidates[:k]], 'top_n': k})
                    if response_rerank.get('model') not in (RERANKER, RERANKER.split('/')[-1]):
                        raise ValueError('The service returned an unexpected reranking model.')
                    experiments.append({'k': k, 'ranked': associa_risultati(candidates[:k], response_rerank)})
                report = report_domanda(q, candidates, experiments, ns)
                reports.append(report)
                print(f"  Completed: {len(experiments)} reranking comparisons.", flush=True)
            args.output.mkdir(parents=True, exist_ok=True)
            report_path = args.output / 'confronto_rerank.md'
            report_path.write_text('\n\n'.join(reports)+'\n', encoding='utf-8')
            print(f"\nCompleted: {len(questions)} questions. Markdown report:\n{report_path}")
            print(f'\nOpen in VS Code:\ncode "{report_path}"')
            return 0
    finally:
        if db is not None:
            db.close()


if __name__ == '__main__':
    raise SystemExit(main())
