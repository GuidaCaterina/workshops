import pytest
from municipal_assistant.citations import source_metadata, cite_answer


def test_source_links_every_page_and_preserves_origin(tmp_path):
    pdf = tmp_path / "data/latentia/documents/Test file.pdf"
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b"pdf")
    meta = source_metadata({"source_path": "data/latentia/documents/Test file.pdf",
                            "page_numbers": [2, 3], "source_url": "https://civic.latentia.example/test"}, tmp_path)
    assert meta["source_file"] == "Test file.pdf"
    assert meta["page_links"][1]["url"].endswith("Test%20file.pdf#page=3")
    assert meta["source_url"].endswith("/test")


def test_missing_pages_are_not_invented(tmp_path):
    with pytest.raises(ValueError):
        source_metadata({"source_path": "data/latentia/documents/Test.pdf"}, tmp_path)


def test_only_cited_evidence_is_listed():
    hits = [{"metadata": {"source_file": "A.pdf", "page_links": [{"page": 2, "url": "/artifacts/data/latentia/documents/A.pdf#page=2"}]}},
            {"metadata": {"source_file": "B.pdf", "page_links": [{"page": 4, "url": "/artifacts/data/latentia/documents/B.pdf#page=4"}]}}]
    answer, sources = cite_answer("Rule [2].", hits)
    assert "B.pdf" in answer and "A.pdf" not in answer
    assert sources[0]["number"] == 2


def test_invalid_reference_rejected():
    with pytest.raises(ValueError):
        cite_answer("Invented [9].", [])


def test_no_citations_do_not_list_retrieved_documents():
    answer, sources = cite_answer("No information.", [{"metadata": {}}])
    assert sources == []
    assert "No information." in answer


def test_rag_insufficient_answer_does_not_cite_irrelevant_sources(monkeypatch):
    from types import SimpleNamespace
    from municipal_assistant import rag
    monkeypatch.setattr(rag, "retrieve", lambda *a, **kw: [{"chunk_id": "a", "text": "unrelated", "metadata": {}}])
    monkeypatch.setattr(rag, "call_model", lambda *a, **kw: SimpleNamespace(output_text="NO_EVIDENCE: Not covered.", usage={}))
    result = rag.rag_turn("Question", [], "test", api_client=object())
    assert result["answer"] == "Not covered."
    assert result["rag"]["sources"] == []
    assert result["rag"]["status"] == "insufficient"


def test_rag_rejects_uncited_document_answer(monkeypatch):
    from types import SimpleNamespace
    from municipal_assistant import rag
    monkeypatch.setattr(rag, "retrieve", lambda *a, **kw: [{"chunk_id": "a", "text": "fact", "metadata": {}}])
    monkeypatch.setattr(rag, "call_model", lambda *a, **kw: SimpleNamespace(output_text="Uncited fact.", usage={}))
    with pytest.raises(ValueError):
        rag.rag_turn("Question", [], "test", api_client=object())
