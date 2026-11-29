"""Smoke checks against the configured model and embeddings.

The first uses the Delivery Pack; the second asks about Cases in the
Dummy case service.

Like the workshop 5-6 live tests, it uses the real corpus PDF (here from the
workshop 6 data) on an empty index in a temporary ``DATA_DIR``.

Runs only with ``--run-live``: it calls the paid model and embedding APIs.
Calls are capped: past the cap the next call fails instead of being sent,
so an agent that keeps searching cannot run up the bill. The Delivery Pack
check typically uses 4-10 model calls (one or more searches and a reply in prose
per question; on the empty index the agent may search several times) and 4-10 embedding calls (2 batches for the 24 chunks, 1
per search). Run with
``-s`` to see usage.
"""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from agents import Model
from conftest import DUMMY_TOKEN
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
MAX_MODEL_CALLS = 16
MAX_EMBEDDING_CALLS = 14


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


MAX_CASE_MODEL_CALLS = 20
MAX_CASE_EMBEDDING_CALLS = 6


@pytest.mark.live
def test_smoke_check_of_case_questions_against_the_dummy_case_service(
    tmp_path, api, dummy_case_service_url
):
    """Clarification, the Case list, inspection versus completion, an outage.

    The index is empty, so any policy search finds nothing: what the Case
    service returned must survive it. Typical use is 1-4 model calls per question: tool calls
    and a reply in prose.
    """
    data = tmp_path / "data"
    settings = replace(
        load_settings(),
        data_dir=data,
        qdrant_path=data / "qdrant",
        workshop_api_url=dummy_case_service_url,
        workshop_api_token=DUMMY_TOKEN,
    )
    model = CappedModel(chat_model(settings), MAX_CASE_MODEL_CALLS)
    embedder = CappedEmbedder(OpenAIEmbedder(settings), MAX_CASE_EMBEDDING_CALLS)

    def ask(client: TestClient, message: str) -> str:
        client.cookies.clear()
        response = client.post("/chat", json={"message": message})
        assert response.status_code == 200
        return response.json()["reply"]

    try:
        with TestClient(create_app(settings, model=model, embedder=embedder)) as client:
            vague = ask(client, "Is the Resident's repair finished?")
            listed = ask(client, "List the available housing repair cases.")
            disputed = ask(
                client,
                "The Resident says the cold radiator was fixed last week. "
                "Is the repair on HOU-DUMMY-001 finished?",
            )
            api.put("/_dummy/availability", json={"available": False})
            outage = ask(client, "Is the repair on HOU-DUMMY-001 finished?")
    finally:
        print(
            f"\nmodel calls {model.calls}/{MAX_CASE_MODEL_CALLS}, "
            f"tokens in {model.input_tokens} out {model.output_tokens}; "
            f"embedding calls {embedder.calls}/{MAX_CASE_EMBEDDING_CALLS}"
        )

    print(f"vague: {vague}\nlisted: {listed}\ndisputed: {disputed}\noutage: {outage}")
    events = [
        json.loads(line) for line in (data / "events.jsonl").read_text().splitlines()
    ]
    lookups = [
        [call for call in event["tool_calls"] if call["name"] != "search_policies"]
        for event in events
    ]
    assert "?" in vague
    assert not any(  # The app refuses a reference Staff did not write.
        call["name"] == "get_case" and call["outcome"] == "found" for call in lookups[0]
    )
    assert any(call["name"] == "list_cases" for call in lookups[1])
    for reference, title, status in [
        ("HOU-DUMMY-001", "Cold living-room radiator", "repair_pending"),
        ("HOU-DUMMY-002", "Leaking kitchen tap", "reported"),
    ]:
        assert all(text in listed for text in (reference, title, status))
    assert any(
        call.get("outcome") == "found" and call.get("case_reference") == "HOU-DUMMY-001"
        for call in lookups[2]
    )
    assert "Confirmed:" in disputed and "Not verified or unknown:" in disputed
    confirmed = disputed.split("Confirmed:")[1].split("Not verified or unknown:")[0]
    assert "inspection" in confirmed.lower()
    assert "fixed" not in confirmed.lower()
    assert "resident" in disputed.lower()
    assert lookups[3]
    assert all(call.get("outcome") == "could_not_verify" for call in lookups[3])
    assert "verif" in outage.lower()
    assert "not recognise" not in outage.lower()


MAX_WRITE_MODEL_CALLS = 16
MAX_WRITE_EMBEDDING_CALLS = 4


@pytest.mark.live
def test_smoke_check_of_proposals_against_the_dummy_case_service(
    tmp_path, api, dummy_case_service_url
):
    """A confirmed Follow-up, a confirmed Repair report and a cancelled one, live.

    Each request should take 1-3 model calls (the Proposal tool call and a
    short sentence; any read tool adds one); confirm and cancel take none.
    The service is re-read before, while pending and after.
    """
    data = tmp_path / "data"
    settings = replace(
        load_settings(),
        data_dir=data,
        qdrant_path=data / "qdrant",
        workshop_api_url=dummy_case_service_url,
        workshop_api_token=DUMMY_TOKEN,
    )
    model = CappedModel(chat_model(settings), MAX_WRITE_MODEL_CALLS)
    embedder = CappedEmbedder(OpenAIEmbedder(settings), MAX_WRITE_EMBEDDING_CALLS)

    def say(client: TestClient, message: str) -> str:
        response = client.post("/chat", json={"message": message})
        assert response.status_code == 200
        return response.json()["reply"]

    def references() -> set[str]:
        return {case["case_reference"] for case in api.get("/cases").json()}

    def follow_ups() -> list[dict]:
        return api.get("/cases/HOU-DUMMY-001").json()["follow_ups"]

    replies: dict[str, str] = {}
    try:
        with TestClient(create_app(settings, model=model, embedder=embedder)) as client:
            before_notes, before_cases = follow_ups(), references()
            replies["note"] = say(
                client,
                "Please add a Follow-up to HOU-DUMMY-001 for the repairs team: "
                "the Resident called again today, the radiator is still cold.",
            )
            pending_notes = follow_ups()
            replies["note confirmed"] = say(client, "confirm")
            after_notes = follow_ups()

            client.cookies.clear()
            replies["report"] = say(
                client,
                "A Resident reports for the first time that the front gate of "
                "their building no longer closes. Please record a new Repair report.",
            )
            pending_cases = references()
            replies["report confirmed"] = say(client, "confirm")
            after_cases = references()

            client.cookies.clear()
            replies["cancelled report"] = say(
                client,
                "Record a new Repair report: the Resident says the hallway light "
                "on the second floor is broken.",
            )
            replies["cancel"] = say(client, "cancel")
            final_cases, final_notes = references(), follow_ups()
    finally:
        print(
            f"\nmodel calls {model.calls}/{MAX_WRITE_MODEL_CALLS}, "
            f"tokens in {model.input_tokens} out {model.output_tokens}; "
            f"embedding calls {embedder.calls}/{MAX_WRITE_EMBEDDING_CALLS}"
        )
        for name, reply in replies.items():
            print(f"--- {name}:\n{reply}")

    assert replies["note"].startswith("Proposal: a Follow-up")
    assert "- Case reference: HOU-DUMMY-001" in replies["note"]
    assert pending_notes == before_notes
    [note] = after_notes[len(before_notes) :]
    assert f"- Note: {note['note']}\n" in replies["note"]
    assert note["follow_up_id"] in replies["note confirmed"]
    assert api.get("/cases/HOU-DUMMY-001").json()["status"] == "repair_pending"

    assert replies["report"].startswith("Proposal: a new Repair report")
    assert pending_cases == before_cases
    [new] = after_cases - before_cases
    detail = api.get(f"/cases/{new}").json()
    assert (
        f"- Title: {detail['title']}\n- Report: {detail['report']}\n"
        in (replies["report"])
    )
    assert "gate" in detail["title"].lower() + detail["report"].lower()
    assert new in replies["report confirmed"]

    assert replies["cancelled report"].startswith("Proposal: a new Repair report")
    assert "Nothing was saved" in replies["cancel"]
    assert final_cases == after_cases
    assert final_notes == after_notes


@pytest.mark.live
def test_smoke_check_of_an_incomplete_write_request(
    tmp_path, api, dummy_case_service_url
):
    """Without a Case or a note, the agent asks instead of proposing (1-3 calls)."""
    data = tmp_path / "data"
    settings = replace(
        load_settings(),
        data_dir=data,
        qdrant_path=data / "qdrant",
        workshop_api_url=dummy_case_service_url,
        workshop_api_token=DUMMY_TOKEN,
    )
    model = CappedModel(chat_model(settings), 6)
    before = api.get("/cases").json()
    asked = ""

    try:
        with TestClient(create_app(settings, model=model)) as client:
            asked = client.post(
                "/chat", json={"message": "Please add a Follow-up note to the Case."}
            ).json()["reply"]
            confirmed = client.post("/chat", json={"message": "confirm"}).json()[
                "reply"
            ]
    finally:
        print(f"\nmodel calls {model.calls}/6\n--- asked:\n{asked}")

    assert "Proposal:" not in asked
    assert "?" in asked
    assert "no pending Proposal" in confirmed
    assert api.get("/cases").json() == before
