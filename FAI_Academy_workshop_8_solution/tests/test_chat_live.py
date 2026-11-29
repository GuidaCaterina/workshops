"""Smoke check of the Delivery Pack against the configured model and embeddings.

Like the workshop 5-6 live tests, it uses the real corpus PDF (here from the
workshop 6 data) on an empty index in a temporary ``DATA_DIR``.

Runs only with ``--run-live``: it calls the paid model and embedding APIs.
"""

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_chat import WATER_QUESTION

from municipal_assistant.app import create_app
from municipal_assistant.config import load_settings

SMOKE_PDF = (
    Path(__file__).resolve().parents[2]
    / "FAI_Academy_workshop_6_solution/data/latentia/documents"
    / "Public housing repairs - responsibilities - Latentia.pdf"
)


@pytest.mark.live
def test_smoke_check_from_empty_index_to_cited_answer(tmp_path):
    data = tmp_path / "data"
    settings = replace(load_settings(), data_dir=data, qdrant_path=data / "qdrant")

    with TestClient(create_app(settings)) as client:
        empty = client.post("/chat", json={"message": WATER_QUESTION})
        client.cookies.clear()
        uploaded = client.post(
            "/documents",
            files={"file": (SMOKE_PDF.name, SMOKE_PDF.read_bytes(), "application/pdf")},
        )
        document_id = uploaded.json()["document_id"]
        answer = client.post("/chat", json={"message": WATER_QUESTION})

    assert empty.status_code == 200
    assert empty.json()["citations"] == []
    assert uploaded.status_code == 201
    assert answer.status_code == 200
    body = answer.json()
    assert "Directorate" in body["reply"]
    assert {"document_id": document_id, "page": 1} in body["citations"]
