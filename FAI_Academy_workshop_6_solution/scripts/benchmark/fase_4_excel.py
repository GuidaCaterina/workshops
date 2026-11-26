"""Runs the phase 4 pipeline; the instructor evaluates the answers."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parents[2]
NAMES = ('Small', 'Large', 'MiniLM')


def run_benchmark(questions, availability, answer_turn, progress=print):
    results = {}
    previous_model = os.environ.get('RAG_EMBEDDING')
    try:
        for name in NAMES:
            os.environ['RAG_EMBEDDING'] = name
            results[name] = {}
            prior17 = None  # A separate conversation for each model.
            unavailable = availability.get(name)
            progress(f'{name}: {unavailable or "starting benchmark"}')
            for index, q in enumerate(questions, 1):
                reason = unavailable
                if not reason and q['id'] == '18' and prior17 is None:
                    reason = 'Q18 not run: Q17 has no valid answer.'
                if reason:
                    results[name][q['id']] = {'status': 'not_run', 'answer': reason}
                    continue
                history, state = [], None
                query = q['question']
                if q['id'] == '18':
                    history = [*prior17['messages'], {'role': 'assistant', 'content': prior17['answer']}]
                    state = prior17['state']
                    query = query.removeprefix('After 17: ')
                started = time.perf_counter()
                result = answer_turn(query, history, f'benchmark-{name}-{q["id"]}', prior_state=state)
                if q['id'] == '17':
                    prior17 = result
                row = {'status': result.get('rag', {}).get('status', 'generated'),
                       'answer': result['answer']}
                row['seconds'] = round(time.perf_counter() - started, 2)
                results[name][q['id']] = row
                progress(f'  [{index}/{len(questions)}] Q{q["id"]}: {row["status"]} ({row["seconds"]:.1f}s)')
    finally:
        if previous_model is None:
            os.environ.pop('RAG_EMBEDDING', None)
        else:
            os.environ['RAG_EMBEDDING'] = previous_model
    return results


def check_models(k):
    from municipal_assistant.rag import validate_index
    from scripts.retrieval.fase_2 import MODELLI
    available = {}
    for name in NAMES:
        try:
            count = validate_index(ROOT / 'qdrant_db', *MODELLI[name])
            available[name] = None if count >= k else 'Not enough chunks for the requested candidates.'
        except ValueError as exc:
            available[name] = str(exc)
    return available


def excel_runtime():
    """Uses the Excel runtime already available on this computer."""
    base = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node'
    node = Path(os.environ.get('BENCHMARK_NODE', str(base / 'bin/node.exe')))
    modules = Path(os.environ.get('BENCHMARK_NODE_MODULES', str(base / 'node_modules')))
    if not node.is_file() or not (modules / '@oai/artifact-tool').is_dir():
        raise ValueError('Excel runtime unavailable: set BENCHMARK_NODE and BENCHMARK_NODE_MODULES. See docs/benchmark_fase_4.md.')
    return node, modules


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidates', '--candidati', dest='candidati', type=int, default=10)
    parser.add_argument('--final', '--finali', dest='finali', type=int, default=3)
    parser.add_argument('--question', '--domanda', dest='domanda', nargs='+', help='Optional question IDs; default all 20 questions')
    parser.add_argument('--output', type=Path, help='Output .xlsx file; default output/benchmark with a timestamp')
    parser.add_argument('--from-results', '--da-risultati', dest='da_risultati', type=Path, help='Rebuild Excel from previous JSON results without API calls')
    args = parser.parse_args(argv)
    if not 1 <= args.finali <= args.candidati:
        raise ValueError('Required: 1 <= final chunks <= candidates.')
    node, modules = excel_runtime()  # Check the exporter before making paid API calls.
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    output = (args.output or ROOT / f'output/benchmark/benchmark_fase_4_{stamp}.xlsx').resolve()
    if output.suffix.lower() != '.xlsx' or output.exists():
        raise ValueError('Choose a new .xlsx file to avoid overwriting existing evaluations.')
    if args.da_risultati:
        data = json.loads(args.da_risultati.read_text(encoding='utf-8'))
        checkpoint = args.da_risultati.resolve()
    else:
        os.environ.update(RAG_ENABLED='true', RAG_CANDIDATES=str(args.candidati), RAG_FINAL=str(args.finali))
        from municipal_assistant.assistant import answer_turn
        from municipal_assistant.config import MODEL_NAME
        from scripts.rerank.fase_3 import RERANKER
        questions = json.loads((ROOT / 'scripts/retrieval/domande_cliente.json').read_text(encoding='utf-8'))
        if args.domanda:
            wanted = {q.zfill(2) for q in args.domanda}
            if wanted - {q['id'] for q in questions}:
                raise ValueError('Unknown question ID.')
            if '18' in wanted:
                wanted.add('17')
            questions = [q for q in questions if q['id'] in wanted]
        print(f'Benchmark: {len(questions)} questions, 3 embedding models, k={args.candidati}, n={args.finali}.', flush=True)
        results = run_benchmark(questions, check_models(args.candidati), answer_turn,
                                progress=lambda text: print(text, flush=True))
        data = {'created': datetime.now().isoformat(timespec='seconds'), 'questions': questions,
                'results': results, 'k': args.candidati, 'n': args.finali,
                'generator': MODEL_NAME, 'reranker': RERANKER}
        checkpoint = ROOT / f'work/benchmark/risultati_{stamp}.json'
        checkpoint.parent.mkdir(parents=True, exist_ok=True)
        checkpoint.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    output.parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, 'BENCHMARK_NODE_MODULES': str(modules)}
    subprocess.run([str(node), str(Path(__file__).with_name('export_excel.mjs')),
                    str(checkpoint), str(output)], env=env, check=True)
    partial = any(r['status'] in ('error', 'not_run', 'errore', 'non_eseguito') for rows in data['results'].values() for r in rows.values())
    print(f'\nReport {"partial" if partial else "complete"}:\n{output}')
    print(f'Open with Excel:\nInvoke-Item "{output}"')
    return 2 if partial else 0
