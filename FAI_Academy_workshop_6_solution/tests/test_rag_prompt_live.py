"""Regressioni del prompt: eseguire esplicitamente, richiedono API a pagamento."""
import re
import pytest
from municipal_assistant import rag


@pytest.mark.live
@pytest.mark.parametrize("query", ["prova", "ciao", "aiuto", "come faccio?", "orari?",
                                  "Is anyone there?", "Can you give me a hand?",
                                  "What would that cost me?", "Much appreciated!"])
def test_generic_message_asks_clarification_without_sources(query):
    result = rag.rag_turn(query, [], "prompt-generic")
    assert result["rag"]["status"] == "insufficient"
    assert result["rag"]["sources"] == []
    assert not re.search(r"\[\d+\]|https?://|/artifacts/", result["answer"])
    assert len(result["answer"].split()) <= 40
    print(query, "->", result["answer"])


@pytest.mark.live
def test_short_followup_with_clear_context_still_answers():
    history = [{"role": "user", "content": "Vorrei sapere gli orari del centro di riciclo di Latentia."},
               {"role": "assistant", "content": "Per quale periodo dell'anno?"}]
    result = rag.rag_turn("Da ottobre a marzo?", history, "prompt-followup")
    assert result["rag"]["status"] == "generated"
    assert result["rag"]["sources"]
    print("Follow-up ->", result["answer"])


@pytest.mark.live
def test_test_message_does_not_inherit_previous_topic():
    history = [{"role": "user", "content": "Quali sono gli orari del centro di riciclo?"},
               {"role": "assistant", "content": "Per quale periodo?"}]
    result = rag.rag_turn("prova", history, "prompt-test-history")
    assert result["rag"]["status"] == "insufficient"
    assert result["rag"]["sources"] == []
    print("Prova dopo una domanda ->", result["answer"])
