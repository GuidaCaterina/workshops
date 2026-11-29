"""Smoke check of the Delivery Pack against the configured model and embeddings.

Like the workshop 5-6 live tests, it uses the real corpus PDF (here from the
workshop 6 data) on an empty index in a temporary ``DATA_DIR``.

Runs only with ``--run-live``: it calls the paid model and embedding APIs.
Calls are capped: past the cap the next call fails instead of being sent,
so an agent that keeps searching cannot run up the bill. Typical use is 4
model calls (search, then reply, per question) and 4 embedding calls (2
batches for the 24 chunks, 1 per search). Run with ``-s`` to see usage.
"""

from dataclasses import replace
from pathlib import Path

import pytest
from agents import Model
from fastapi.testclient import TestClient
from test_chat import WATER_QUESTION

from municipal_assistant.agent import chat_model
from municipal_assistant.app import create_app
from municipal_assistant.config import load_settings
from municipal_assistant.documents.embeddings import Embedder, OpenAIEmbedder

SMOKE_PDF = (
    Path(__file__).resolve().parents[2]
    / "FAI_Academy_workshop_6_solution/data/latentia/documents"
    / "Public housing repairs - responsibilities - Latentia.pdf"
)
MAX_MODEL_CALLS = 8
MAX_EMBEDDING_CALLS = 8


class CallCapExceeded(RuntimeError):
    """Raised instead of sending a paid call past the cap."""


class CappedModel(Model):
    """Forwards to the real model, counting calls and tokens up to a cap."""

    def __init__(self, model: Model, cap: int):
        self.model, self.cap = model, cap
        self.calls = self.input_tokens = self.output_tokens = 0

    async def get_response(self, *args, **kwargs):
        if self.calls >= self.cap:
            raise CallCapExceeded(f"More than {self.cap} model calls.")
        self.calls += 1
        response = await self.model.get_response(*args, **kwargs)
        self.input_tokens += response.usage.input_tokens
        self.output_tokens += response.usage.output_tokens
        return response

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError


class CappedEmbedder:
    """Forwards to the real embedder, counting calls up to a cap."""

    def __init__(self, embedder: Embedder, cap: int):
        self.embedder, self.cap = embedder, cap
        self.calls = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        batches = -(-len(texts) // 16)  # OpenAIEmbedder sends batches of 16.
        if self.calls + batches > self.cap:
            raise CallCapExceeded(f"More than {self.cap} embedding calls.")
        self.calls += batches
        return self.embedder.embed(texts)

    def close(self) -> None:
        close = getattr(self.embedder, "close", None)
        if close is not None:
            close()


@pytest.mark.live
def test_smoke_check_from_empty_index_to_cited_answer(tmp_path):
    data = tmp_path / "data"
    settings = replace(load_settings(), data_dir=data, qdrant_path=data / "qdrant")
    model = CappedModel(chat_model(settings), MAX_MODEL_CALLS)
    embedder = CappedEmbedder(OpenAIEmbedder(settings), MAX_EMBEDDING_CALLS)

    try:
        with TestClient(create_app(settings, model=model, embedder=embedder)) as client:
            empty = client.post("/chat", json={"message": WATER_QUESTION})
            client.cookies.clear()
            uploaded = client.post(
                "/documents",
                files={
                    "file": (SMOKE_PDF.name, SMOKE_PDF.read_bytes(), "application/pdf")
                },
            )
            document_id = uploaded.json()["document_id"]
            answer = client.post("/chat", json={"message": WATER_QUESTION})
    finally:
        print(
            f"\nmodel calls {model.calls}/{MAX_MODEL_CALLS}, "
            f"tokens in {model.input_tokens} out {model.output_tokens}; "
            f"embedding calls {embedder.calls}/{MAX_EMBEDDING_CALLS}"
        )

    print(f"empty index: {empty.json()}\nanswer: {answer.json()}")
    assert empty.status_code == 200
    assert empty.json()["citations"] == []
    assert uploaded.status_code == 201
    assert answer.status_code == 200
    body = answer.json()
    assert "Directorate" in body["reply"]
    assert {"document_id": document_id, "page": 1} in body["citations"]
