import pytest

from scripts.rerank.fase_3 import associa_risultati, tabella_confronto, parametri


def candidati():
    return [dict(chunk_id=x, text=f'Testo {x}', metadata={'document_id': x},
                 score=0.9-i/10) for i, x in enumerate(['a', 'b', 'c'])]


def test_api_indices_preserve_identity_and_original_scores():
    before = candidati()
    after = associa_risultati(before, {'results': [
        {'index': 2, 'relevance_score': .9},
        {'index': 0, 'relevance_score': .6},
        {'index': 1, 'relevance_score': .1}]})
    assert [h['chunk_id'] for h in after] == ['c', 'a', 'b']
    assert after[0]['score'] == before[2]['score']
    assert after[0]['text'] == 'Testo c'
    assert 'rerank_score' not in before[2]
    table = tabella_confronto(before, after, 2)
    assert '| Retrieved passage | Source |' in table
    assert 'Testo c' in table and 'No (pos. 3)' in table and 'Yes (pos. 1)' in table
    assert 'Miglioramento automatico' not in table


@pytest.mark.parametrize('rows', [
    [{'index': 0, 'relevance_score': .9}]*3,
    [{'index': 0, 'relevance_score': .9}],
    [{'index': i, 'relevance_score': float('nan')} for i in range(3)],
    [{'index': i, 'relevance_score': i} for i in range(3)],
])
def test_invalid_or_incomplete_rerank_is_rejected(rows):
    with pytest.raises(ValueError):
        associa_risultati(candidati(), {'results': rows})


def test_unfair_cutoffs_rejected():
    with pytest.raises(ValueError):
        parametri([3, 5], [5])
    with pytest.raises(ValueError):
        parametri([0], [1])
    assert parametri([10, 5, 5], [3]) == ([5, 10], [3])


@pytest.mark.parametrize("custom_output", [False, True])
def test_complete_flow_uses_same_key_and_keeps_database_unchanged(tmp_path, monkeypatch, capsys, custom_output):
    import httpx
    from openai import OpenAI
    from qdrant_client import QdrantClient, models
    from scripts.rerank import fase_3

    (tmp_path / '.env').write_text('OPENAI_API_KEY=test-key\n', encoding='utf-8')
    vector = [1.0] + [0.0]*1535
    db = QdrantClient(path=str(tmp_path / 'qdrant_db'))
    try:
        db.create_collection('embedding_small', vectors_config=models.VectorParams(
            size=1536, distance=models.Distance.COSINE))
        db.upsert('embedding_small', [models.PointStruct(id=i, vector=vector, payload={
            **h, 'embedding_model': fase_3.MODELLI['Small'][0]}) for i, h in enumerate(candidati())])

    finally:
        db.close()

    calls = []
    def handle(request):
        import json
        assert request.headers['Authorization'] == 'Bearer test-key'
        calls.append(request.url.path)
        if request.url.path.endswith('/models/user'):
            assert request.url.params['output_modalities'] == 'rerank'
            data = {'data': [{'id': fase_3.RERANKER}]}
        elif request.url.path.endswith('/embeddings'):
            body = json.loads(request.content)
            assert body['model'] == fase_3.MODELLI['Small'][0]
            data = {'data': [{'index': 0, 'embedding': vector, 'object': 'embedding'}],
                    'model': body['model'], 'usage': {'prompt_tokens': 10, 'total_tokens': 10}}
        else:
            body = json.loads(request.content)
            assert body['top_n'] == 3 and len(body['documents']) == 3
            assert 'expected' not in body
            data = {'model': fase_3.RERANKER, 'results': [
                {'index': i, 'relevance_score': score} for i, score in [(2,.9),(0,.5),(1,.1)]]}
        return httpx.Response(200, json=data)

    monkeypatch.setattr(fase_3, 'OpenAI', lambda **kw: OpenAI(
        **kw, http_client=httpx.Client(transport=httpx.MockTransport(handle))))
    out = tmp_path / 'report' if custom_output else tmp_path / 'output/rerank'
    args = ['--root', str(tmp_path), '--domanda', '01', '--candidati', '3', '--finali', '2']
    if custom_output:
        args += ['--output', str(out)]
    assert fase_3.main(args) == 0
    console = capsys.readouterr().out
    assert '| Retrieved passage |' not in console
    assert 'Testo a' not in console
    assert '[1/1]' in console
    assert str((out / 'confronto_rerank.md').resolve()) in console
    assert 'code "' in console
    assert len(calls) == 3
    assert '| Retrieved passage | Source |' in (out / 'confronto_rerank.md').read_text(encoding='utf-8')
    assert not (out / 'confronto_rerank.json').exists()
    db = QdrantClient(path=str(tmp_path / 'qdrant_db'))
    try:
        assert db.count('embedding_small', exact=True).count == 3

    finally:
        db.close()


def test_report_one_table_per_question_for_all_experiments():
    from scripts.rerank.fase_3 import report_domanda
    before = candidati()
    after = [before[2], before[0], before[1]]
    report = report_domanda({"id": "01", "question": "Question?", "expected": "Expected"},
                            before, [{"k": 3, "ranked": after}], [1, 2])
    assert report.count('| Retrieved passage |') == 1
    assert report.count('Testo a') == 1
    assert 'Before n=1' in report and 'After k=3, n=2' in report
    assert 'Valutazione da svolgere' not in report
