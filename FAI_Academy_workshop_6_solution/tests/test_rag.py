from types import SimpleNamespace
import pytest
from municipal_assistant import rag


def test_no_evidence_does_not_call_generator(monkeypatch):
    monkeypatch.setattr(rag, "retrieve", lambda *a, **kw: [])
    monkeypatch.setattr(rag, "call_model", lambda *a, **kw: pytest.fail("no generation needed"))
    result = rag.rag_turn("Parking permit?", [], "test", api_client=object())
    assert result["rag"]["status"] == "insufficient"
    assert "documents" in result["answer"]


def test_context_budget_keeps_whole_chunks():
    hits = [{"chunk_id": "a", "text": "word " * 10000, "metadata": {}},
            {"chunk_id": "b", "text": "Short useful passage", "metadata": {}}]
    budget = rag.estimate_input_tokens(rag.PROMPT, [{"role": "user", "content": "Question?"}], rag.MODEL_NAME) + 256
    messages, selected = rag.pack_context("Question?", hits, budget)
    assert [h["chunk_id"] for h in selected] == ["b"]
    assert "Short useful passage" in messages[0]["content"]


def test_history_rewrites_query_and_answer_uses_only_evidence(monkeypatch):
    seen = []
    def call(instructions, messages, **kw):
        seen.append((instructions, messages))
        return SimpleNamespace(output_text="Tenant kitchen light" if len(seen)==1 else "Document answer [1]", usage={})
    monkeypatch.setattr(rag, "call_model", call)
    queries = []
    def retrieve(query, **kw):
        queries.append(query)
        return [{"chunk_id": "a", "text": "Tenant replaces bulb", "metadata": {"source_file": "A.pdf", "page_links": [{"page": 1, "url": "/artifacts/data/latentia/documents/A.pdf#page=1"}]}}]
    monkeypatch.setattr(rag, "retrieve", retrieve)
    history = [{"role":"user", "content":"I own a flat"}, {"role":"assistant", "content":"Previous answer"}]
    result = rag.rag_turn("Correction: I rent. What about light?", history, "t", api_client=object())
    assert queries == ["Tenant kitchen light"]
    assert "Tenant replaces bulb" in seen[1][1][0]["content"]
    assert "Previous answer" not in seen[1][1][0]["content"]
    assert result["answer"].startswith("Document answer [1]")
    assert "A.pdf" in result["answer"]
    assert len(history) == 2


def test_technical_failure_is_not_no_information(monkeypatch):
    def fail(*a, **kw):
        raise RuntimeError("private provider details")
    monkeypatch.setattr(rag, "retrieve", fail)
    with pytest.raises(RuntimeError, match="private provider details"):
        rag.rag_turn("Question", [], "t", api_client=object())


def test_chat_entry_uses_rag_mode(monkeypatch):
    from municipal_assistant import assistant
    monkeypatch.setenv("RAG_ENABLED", "true")
    monkeypatch.setattr(rag, "retrieve", lambda *a, **kw: [])
    result = assistant.answer_turn("Parking?", [], "t", api_client=object())
    assert result["rag"]["status"] == "insufficient"
    assert result["state"]["turn_number"] == 1


def test_retrieval_preserves_rerank_source_mapping(tmp_path, monkeypatch):
    from qdrant_client import QdrantClient, models
    from typing import Any
    monkeypatch.setattr(rag, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(rag, "MODELLI", {"Small": ("test-model", "test", 2)})
    monkeypatch.setenv("RAG_CANDIDATES", "2")
    monkeypatch.setenv("RAG_FINAL", "1")
    db = QdrantClient(path=str(tmp_path / "qdrant_db"))
    db.create_collection("test", vectors_config=models.VectorParams(size=2, distance=models.Distance.COSINE))
    db.upsert("test", points=[models.PointStruct(id=i, vector=v, payload={
        "chunk_id": str(i), "text": t, "metadata": {"document_id": t}, "embedding_model": "test-model"})
        for i,v,t in [(1,[1.,0.],"first"),(2,[0.,1.],"second")]])
    db.close()
    def embedding(**kw):
        assert kw["model"] == "test-model"
        return SimpleNamespace(data=[SimpleNamespace(model_dump=lambda: {"index":0,"embedding":[1.,0.]})])
    def post(path, *, cast_to, body):
        assert cast_to == dict[str, Any]
        assert body["documents"] == ["first", "second"]
        return {"model":rag.RERANKER,"results":[{"index":1,"relevance_score":.9},{"index":0,"relevance_score":.1}]}
    api = SimpleNamespace(embeddings=SimpleNamespace(create=embedding), post=post)
    validations = []
    original_validate = rag.verifica_collezione
    def tracked_validation(*args):
        validations.append(True)
        return original_validate(*args)
    monkeypatch.setattr(rag, "verifica_collezione", tracked_validation)
    hits = rag.retrieve("question", api_client=api)
    rag.retrieve("second question", api_client=api)
    assert len(validations) == 1
    assert hits[0]["chunk_id"] == "2"
    assert hits[0]["metadata"]["document_id"] == "second"
