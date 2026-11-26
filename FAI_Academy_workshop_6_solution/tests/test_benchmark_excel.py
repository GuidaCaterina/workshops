from scripts.benchmark.fase_4_excel import run_benchmark


def questions():
    return [dict(id='17', question='First question', expected='First expected'),
            dict(id='18', question='After 17: Correction', expected='Second expected')]


def test_models_have_separate_history_and_unavailable_model_is_reported():
    calls = []

    def answer(query, history, request_id, prior_state=None):
        import os
        model = os.environ['RAG_EMBEDDING']
        calls.append((model, query, history, prior_state))
        return dict(answer=f'{model} answer', messages=[{'role': 'user', 'content': query}],
                    state={'model': model}, rag={'status': 'generated'})

    results = run_benchmark(questions(), {'Small': None, 'Large': None, 'MiniLM': 'Collezione vuota'},
                            answer, progress=lambda _: None)
    assert len(calls) == 4
    for name in ['Small', 'Large']:
        first, second = [c for c in calls if c[0] == name]
        assert first[2] == []
        assert second[1] == 'Correction'
        assert second[2][-1]['content'] == f'{name} answer'
        assert second[3] == {'model': name}
    assert results['MiniLM']['18']['status'] == 'not_run'


def test_technical_failure_remains_visible_and_model_setting_is_restored(monkeypatch):
    import os
    import pytest
    monkeypatch.setenv('RAG_EMBEDDING', 'Large')
    def answer(*args, **kwargs):
        raise RuntimeError('provider failure')
    with pytest.raises(RuntimeError, match='provider failure'):
        run_benchmark(questions(), {'Small': None}, answer, progress=lambda _: None)
    assert os.environ['RAG_EMBEDDING'] == 'Large'
