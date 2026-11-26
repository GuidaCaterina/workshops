"""Top-k comparison (default 5): no reranking or answer generation.

Collections are not modified. Each run embeds the questions again (paid API calls),
not the documents.
"""
import argparse
import json
from pathlib import Path

MODELLI = {
    'Small': ('openai/text-embedding-3-small', 'embedding_small', 1536),
    'Large': ('openai/text-embedding-3-large', 'embedding_large', 3072),
    'MiniLM': ('sentence-transformers/all-minilm-l6-v2', 'embedding_minilm', 384),
}
ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output/retrieval"


def vettori_ordinati(data, count, dimensions):
    vectors = {item['index']: item['embedding'] for item in data}
    if len(data) != count or set(vectors) != set(range(count)):
        raise ValueError('Incomplete embedding response or duplicate indices.')
    if any(len(v) != dimensions for v in vectors.values()):
        raise ValueError('Embedding dimensions do not match the collection.')
    return [vectors[i] for i in range(count)]


def cell(value):
    return str(value).replace('|', '\\|').replace('\n', ' ')


def report_markdown(questions, results, states):
    """One table per question: text equality, ignoring whitespace only."""
    lines = ['# Retrieved passage comparison', '',
             'Yes/No: the same text appears/does not appear in the model results. '
             'N/A: retrieval unavailable. Rank and whitespace differences are ignored; '
             'semantic equivalence and answer correctness are not assessed.', '']
    names = list(MODELLI)
    for q in questions:
        texts, sources, found = {}, {}, {}
        for name in names:
            available = q['id'] in results.get(name, {})
            found[name] = set() if available else None
            for hit in results.get(name, {}).get(q['id'], []):
                key = ' '.join(hit['text'].split())
                texts.setdefault(key, key)
                meta = hit.get('metadata', {})
                source = str(meta.get('source_path') or meta.get('document_id') or 'Source unavailable')
                if meta.get('page_numbers'):
                    source += ' — p. ' + ', '.join(map(str, meta['page_numbers']))
                sources.setdefault(key, set()).add(source)
                found[name].add(key)
        lines += [f"## Question {q['id']} — {q['question']}", '',
                  '| Retrieved passage | Source | Small | Large | MiniLM |',
                  '| --- | --- | --- | --- | --- |']
        for key in texts:
            values = [('Yes' if key in found[name] else 'No') if found[name] is not None
                      else 'N/A: ' + cell(states.get(name, 'result unavailable')) for name in names]
            lines.append('| ' + cell(texts[key]) + ' | ' + cell('; '.join(sorted(sources[key])))
                         + ' | ' + ' | '.join(values) + ' |')
        if not texts:
            values = ['No results' if found[name] is not None else
                      'N/A: ' + cell(states.get(name, 'result unavailable')) for name in names]
            lines.append('| No passages retrieved | — | ' + ' | '.join(values) + ' |')
        lines.append('')
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT, help='workshop_6 project root')
    parser.add_argument('--output', type=Path, default=None)
    parser.add_argument('--k', type=int, default=5, help='Chunks to retrieve: default 5; also compare 3 and 10')
    parser.add_argument('--check', '--verifica', dest='verifica', action='store_true', help='Check collections without API calls')
    args = parser.parse_args()
    if args.k < 1:
        parser.error('--k must be positive')
    args.output = args.output or args.root / "output/retrieval"
    from dotenv import dotenv_values
    from openai import OpenAI
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance

    questions = json.loads(Path(__file__).with_name('domande_cliente.json').read_text(encoding='utf-8'))
    cfg = dotenv_values(args.root / '.env')
    if not args.verifica and not cfg.get('OPENAI_API_KEY'):
        parser.error('Set OPENAI_API_KEY in workshop_6/.env.')
    db_path = args.root / 'qdrant_db'
    if not db_path.is_dir():
        parser.error('Qdrant database missing. Complete the embedding phase first.')
    db = QdrantClient(path=str(db_path))
    states, ready, signatures = {}, {}, {}
    results = {}
    try:
        # A fair comparison requires the same texts, not just the same point count.
        for name, (model, collection, dimension) in MODELLI.items():
            if not db.collection_exists(collection):
                states[name] = 'NOT RUN: collection missing'
                continue
            config = db.get_collection(collection).config.params.vectors
            if config.size != dimension or config.distance != Distance.COSINE:
                raise ValueError(f'{name}: inconsistent vector configuration.')
            records, offset = [], None
            while True:
                page, offset = db.scroll(collection, limit=256, offset=offset, with_vectors=False)
                records.extend(page)
                if offset is None:
                    break
            if len(records) < args.k:
                states[name] = f'NOT RUN: collection has {len(records)} chunks (at least {args.k} required)'
                continue
            if any(p.payload.get('embedding_model') != model for p in records):
                raise ValueError(f'{name}: inconsistent payload model.')
            signature = {p.payload['chunk_id']: p.payload['text'] for p in records}
            if len(signature) != len(records):
                raise ValueError(f'{name}: duplicate chunk IDs.')
            signatures[name] = signature
            ready[name] = (model, collection, dimension)
            states[name] = f'READY: {len(records)} chunk'
        if signatures and any(s != next(iter(signatures.values())) for s in signatures.values()):
            raise ValueError('Collections contain different corpora: comparison stopped.')
        for name, state in states.items():
            print(f'{name}: {state}', flush=True)
        if args.verifica:
            return 0
        if not ready:
            raise ValueError('No usable collection.')
        with OpenAI(api_key=cfg['OPENAI_API_KEY'], base_url=cfg.get('OPENAI_BASE_URL') or
                    'https://openrouter.ai/api/v1', max_retries=2, timeout=60) as api:
            for name, (model, collection, dimension) in ready.items():
                print(f'{name}: embedding {len(questions)} questions...', flush=True)
                response = api.embeddings.create(model=model, input=[q['question'] for q in questions],
                                                 encoding_format='float')
                vectors = vettori_ordinati([x.model_dump() for x in response.data], len(questions), dimension)
                hits = {}
                for q, vector in zip(questions, vectors):
                    points = db.query_points(collection_name=collection, query=vector,
                                             limit=args.k, with_payload=True).points
                    hits[q['id']] = [{'chunk_id': p.payload['chunk_id'], 'text': p.payload['text'],
                                      'metadata': p.payload['metadata'], 'score': p.score} for p in points]
                results[name] = hits
                states[name] = f'COMPLETED: {len(questions)} questions, top {args.k}'
        args.output.mkdir(parents=True, exist_ok=True)
        report_path = args.output / f'confronto_top{args.k}.md'
        report_path.write_text(report_markdown(questions, results, states), encoding='utf-8')
        print(f'Report: {report_path}', flush=True)
        if len(results) < 3:
            print('CONFRONTO PARZIALE: consultare gli stati nel report. No results inventato.')
            return 2
        return 0
    finally:
        db.close()


if __name__ == '__main__':
    raise SystemExit(main())
