"""POST /chat: the agent answers from Policy documents with verified Citations.

Lightweight tests through the HTTP interface, as in workshops 4-6: the model
is a scripted actor (like the ``ScriptedClient``) that calls tools and
replies as told, embeddings are the fake vectors of the document tests, and
PDFs are generated here.
"""

import json
from collections.abc import Callable

import pytest
from agents import Model, ModelResponse, Usage
from fastapi.testclient import TestClient
from openai.types.responses import (
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseOutputText,
)
from test_documents import FakeEmbedder, FakeOcr, native_pdf, upload

from municipal_assistant import sessions
from municipal_assistant.app import create_app
from municipal_assistant.chat import UNVERIFIED_REPLY
from municipal_assistant.config import Settings
from municipal_assistant.documents.chunking import count_tokens

WATER_QUESTION = (
    "Who is responsible for the domestic water supply in a directorate home?"
)

RESPONSIBILITIES_PDF = native_pdf(
    (
        "Public housing repairs - responsibilities",
        "Directorate's responsibility: domestic water supply and distribution, "
        "including the storage tank and the hot water cylinder.",
    ),
)


class Call:
    """Script step: call the named tool with these arguments."""

    def __init__(self, name: str, **arguments: str):
        self.name = name
        self.arguments = arguments


class Search(Call):
    """Script step: call ``search_policies`` with this query."""

    def __init__(self, query: str):
        super().__init__("search_policies", query=query)


class Reply:
    """Script step: final text as given, or built from the latest tool outputs."""

    def __init__(self, text: str | Callable[[list[str]], str]):
        if isinstance(text, str):
            self.render: Callable[[list[str]], str] = lambda outputs: text
        else:
            self.render = text


class ScriptedModel(Model):
    """Plays the given steps in order and records what the agent sent it.

    ``tool_outputs`` keeps the tool results of the latest call that had any,
    so a reply can cite the passages returned.
    """

    def __init__(self, *steps: Call | Reply):
        self.steps = list(steps)
        self.inputs: list[list[dict]] = []
        self.tool_outputs: list[str] = []

    async def get_response(self, system_instructions, input, *args, **kwargs):
        items = (
            [{"role": "user", "content": input}] if isinstance(input, str) else input
        )
        self.inputs.append([dict(item) for item in items])
        self.tool_outputs = tool_outputs(items) or self.tool_outputs
        step = self.steps.pop(0)
        n = len(self.inputs)
        if isinstance(step, Call):
            output = ResponseFunctionToolCall(
                type="function_call",
                id=f"fc_{n}",
                call_id=f"call_{n}",
                name=step.name,
                arguments=json.dumps(step.arguments),
            )
        else:
            text = step.render(self.tool_outputs)
            output = ResponseOutputMessage(
                type="message",
                id=f"msg_{n}",
                role="assistant",
                status="completed",
                content=[
                    ResponseOutputText(type="output_text", text=text, annotations=[])
                ],
            )
        return ModelResponse(output=[output], usage=Usage(), response_id=None)

    def stream_response(self, *args, **kwargs):
        raise NotImplementedError


def tool_outputs(items) -> list[str]:
    return [
        str(item["output"])
        for item in items
        if isinstance(item, dict) and item.get("type") == "function_call_output"
    ]


def staff_messages(items) -> list[str]:
    return [
        item["content"]
        for item in items
        if item.get("role") == "user" and isinstance(item.get("content"), str)
    ]


def test_empty_index_gives_a_prudent_reply_without_citations(make_client):
    model = ScriptedModel(
        Search("domestic water supply responsibility"),
        Reply("The Directorate is always responsible for the water supply [1]."),
    )

    with make_client(model) as client:
        response = client.post("/chat", json={"message": WATER_QUESTION})

    assert response.status_code == 200
    body = response.json()
    assert body["citations"] == []
    assert body["reply"] == UNVERIFIED_REPLY
    assert "No passages" in model.tool_outputs[0]


def test_a_greeting_without_search_is_answered_as_written(make_client):
    model = ScriptedModel(Reply("Hello, how can I help?"))

    with make_client(model) as client:
        response = client.post("/chat", json={"message": "Hi"})

    assert response.json() == {
        "reply": "Hello, how can I help?",
        "citations": [],
        "proposal_pending": False,
    }


def first_citation(outputs: list[str]) -> int:
    return json.loads(outputs[-1])[0]["citation"]


def cited(sentence: str) -> Reply:
    """A reply that cites the first passage of the latest search."""
    return Reply(lambda outputs: f"{sentence[:-1]} [{first_citation(outputs)}].")


def test_answer_cites_the_uploaded_document_and_page_from_chunk_metadata(make_client):
    model = ScriptedModel(
        Search("domestic water supply responsibility directorate home"),
        Reply(
            lambda outputs: (
                "The Directorate is responsible for the domestic water "
                f"supply [{first_citation(outputs)}]."
            )
        ),
    )

    with make_client(model) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        response = client.post("/chat", json={"message": WATER_QUESTION})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"reply", "citations", "proposal_pending"}
    assert body["proposal_pending"] is False
    assert "Directorate" in body["reply"]
    assert "[" not in body["reply"]
    assert body["citations"] == [{"document_id": document_id, "page": 1}]


def test_citation_to_a_chunk_not_returned_is_discarded(make_client):
    model = ScriptedModel(
        Search("domestic water supply responsibility"),
        Reply("The Directorate is responsible for it [9]."),
    )

    with make_client(model) as client:
        upload(client, RESPONSIBILITIES_PDF)
        response = client.post("/chat", json={"message": WATER_QUESTION})

    assert response.status_code == 200
    body = response.json()
    assert body["citations"] == []
    assert "cannot verify" in body["reply"]
    assert "Directorate is responsible" not in body["reply"]


def test_same_cookie_continues_the_chat_and_no_cookie_starts_a_new_one(make_client):
    model = ScriptedModel(
        Reply("Hello, how can I help?"),
        Reply("You asked about repairs."),
        Reply("Hello again."),
    )

    with make_client(model) as client:
        first = client.post("/chat", json={"message": "Hi, I have a repairs question"})
        client.post("/chat", json={"message": "What did I ask?"})
        client.cookies.clear()
        client.post("/chat", json={"message": "Hi"})

    assert first.cookies.get("session_id")
    continued, fresh = model.inputs[1], model.inputs[2]
    assert staff_messages(continued) == [
        "Hi, I have a repairs question",
        "What did I ask?",
    ]
    assert any(
        item.get("role") == "assistant"
        and "Hello, how can I help?" in str(item["content"])
        for item in continued
    )
    assert staff_messages(fresh) == ["Hi"]
    assert len(fresh) == 1


def test_previous_turn_passages_are_not_carried_into_the_history(make_client):
    model = ScriptedModel(
        Search("domestic water supply"),
        cited("The Directorate is responsible."),
        Reply("Earlier passages cannot be cited [1]."),
    )

    with make_client(model) as client:
        upload(client, RESPONSIBILITIES_PDF)
        client.post("/chat", json={"message": WATER_QUESTION})
        second = client.post("/chat", json={"message": "And the hot water cylinder?"})

    assert tool_outputs(model.inputs[-1]) == []
    assert second.json()["citations"] == []


def read_events(tmp_path) -> list[dict]:
    lines = (tmp_path / "data" / "events.jsonl").read_text().splitlines()
    return [json.loads(line) for line in lines]


def test_event_log_records_each_turn_with_its_chunks_and_no_secrets(
    make_client, tmp_path
):
    model = ScriptedModel(
        Search("domestic water supply responsibility"),
        cited("The Directorate is responsible."),
        Search("hot water cylinder"),
        Reply("It is covered [42]."),
    )
    secrets = {
        "OPENAI_API_KEY": "sk-test-secret",
        "WORKSHOP_API_TOKEN": "team-token-secret",
    }

    with make_client(model, **secrets) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        client.post("/chat", json={"message": WATER_QUESTION})
        client.post("/chat", json={"message": "And the hot water cylinder?"})
        session_id = client.cookies["session_id"]

    first, second = read_events(tmp_path)
    assert (first["session_id"], first["turn"]) == (session_id, 1)
    assert (second["session_id"], second["turn"]) == (session_id, 2)
    [call] = first["tool_calls"]
    assert call["name"] == "search_policies"
    chunk = call["chunks"][0]
    assert chunk["document_id"] == document_id
    assert chunk["pages"] == [1]
    assert "domestic water supply" in chunk["text"]
    assert first["citations"] == [{"document_id": document_id, "page": 1}]
    assert first["errors"] == []
    assert second["citations"] == []
    assert second["errors"]
    assert first["duration_ms"] >= 0
    log = (tmp_path / "data" / "events.jsonl").read_text()
    assert not any(secret in log for secret in secrets.values())


class FailingModel(ScriptedModel):
    async def get_response(self, *args, **kwargs):
        raise RuntimeError("model endpoint unreachable")


def test_model_failure_is_reported_and_logged(make_client, tmp_path):
    with make_client(FailingModel()) as client:
        response = client.post("/chat", json={"message": WATER_QUESTION})

    assert response.status_code == 502
    assert set(response.json()) == {"detail"}
    [event] = read_events(tmp_path)
    assert event["turn"] == 1
    assert "model endpoint unreachable" in event["errors"][0]


def test_missing_model_settings_are_named(tmp_path):
    settings = Settings.from_env({"DATA_DIR": str(tmp_path / "data")})
    app = create_app(settings, ocr_engine=FakeOcr(), embedder=FakeEmbedder())

    with TestClient(app) as client:
        response = client.post("/chat", json={"message": WATER_QUESTION})

    assert response.status_code == 503
    assert "MODEL_NAME" in response.json()["detail"]


def test_bracketed_years_are_not_taken_for_citations(make_client):
    model = ScriptedModel(
        Search("domestic water supply responsibility"),
        cited("Under the rules revised in [2024], the Directorate is responsible."),
    )

    with make_client(model) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        body = client.post("/chat", json={"message": WATER_QUESTION}).json()

    assert body["citations"] == [{"document_id": document_id, "page": 1}]
    assert "[2024]" in body["reply"]


def test_search_failure_is_logged_as_a_turn_error(tmp_path):
    settings = Settings.from_env({"DATA_DIR": str(tmp_path / "data")})
    model = ScriptedModel(
        Search("domestic water supply"),
        Reply("The Directorate is responsible [1]."),
    )
    app = create_app(
        settings,
        ocr_engine=FakeOcr(),
        embedder=FakeEmbedder(fail_on_call=1),
        model=model,
    )

    with TestClient(app) as client:
        body = client.post("/chat", json={"message": WATER_QUESTION}).json()

    assert body["citations"] == []
    assert "cannot verify" in body["reply"]
    [event] = read_events(tmp_path)
    assert "embedding service unavailable" in event["errors"][0]


def test_history_budget_counts_four_tokens_of_overhead_per_message(
    make_client, monkeypatch
):
    question, answer = "Who repairs boilers?", "The repairs team does."
    text_only = count_tokens(question) + count_tokens(answer)
    # The text alone fits; with 4 tokens per message (8 for the pair) it does not.
    monkeypatch.setattr(sessions, "HISTORY_TOKEN_BUDGET", text_only + 7)
    model = ScriptedModel(Reply(answer), Reply("Anything else?"))

    with make_client(model) as client:
        client.post("/chat", json={"message": question})
        client.post("/chat", json={"message": "Thanks"})

    assert model.inputs[1] == [{"role": "user", "content": "Thanks"}]


def test_trimming_reduces_what_the_agent_sees_but_keeps_the_saved_history(
    make_client, monkeypatch
):
    monkeypatch.setattr(sessions, "HISTORY_TOKEN_BUDGET", 20)
    model = ScriptedModel(*(Reply(f"Reply {n}.") for n in range(1, 5)))

    with make_client(model) as client:
        for n in range(1, 4):
            client.post("/chat", json={"message": f"Question {n}"})
        monkeypatch.setattr(sessions, "HISTORY_TOKEN_BUDGET", 6000)
        client.post("/chat", json={"message": "Question 4"})

    assert staff_messages(model.inputs[2]) == ["Question 2", "Question 3"]
    assert staff_messages(model.inputs[3]) == [
        "Question 1",
        "Question 2",
        "Question 3",
        "Question 4",
    ]


def test_ranges_after_two_searches_become_verified_page_citations(
    make_client, tmp_path
):
    model = ScriptedModel(
        Search("repair responsibilities"),
        Search("water supply"),
        Reply("The policy supports these statements [1-5, 7-8]."),
    )
    with make_client(model) as client:
        for n in range(5):
            upload(
                client,
                native_pdf((f"Policy {n}", f"Directorate repair responsibility {n}.")),
            )
        body = client.post("/chat", json={"message": WATER_QUESTION}).json()

    [event] = read_events(tmp_path)
    searches = event["tool_calls"]
    assert [len(call["chunks"]) for call in searches] == [5, 5]
    passages = [chunk for call in searches for chunk in call["chunks"]]
    expected = []
    for number in [1, 2, 3, 4, 5, 7, 8]:
        chunk = passages[number - 1]
        citation = {"document_id": chunk["document_id"], "page": chunk["pages"][0]}
        if citation not in expected:
            expected.append(citation)
    assert body == {
        "reply": "The policy supports these statements.",
        "citations": expected,
        "proposal_pending": False,
    }
    assert event["errors"] == []


@pytest.mark.parametrize(
    "marker",
    [
        "[1]",
        "[1, 2]",
        "[1-2]",
        "[1-2, 2]",
        "[ 1 - 2 , 1 ]",
    ],
)
def test_supported_citation_formats_preserve_text_labels_and_years(make_client, marker):
    model = ScriptedModel(
        Search("water"),
        Search("water"),
        Reply(
            f"Policy [2024] supports the answer {marker}. Case facts [Case service]."
        ),
    )
    with make_client(model) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        body = client.post("/chat", json={"message": WATER_QUESTION}).json()
    assert body == {
        "reply": "Policy [2024] supports the answer. Case facts [Case service].",
        "citations": [{"document_id": document_id, "page": 1}],
        "proposal_pending": False,
    }


@pytest.mark.parametrize(
    "marker",
    [
        "[2-1]",
        "[1-3]",
        "[0]",
        "[100]",
        "[1-1000000]",
        "[1-]",
        "[1,,2]",
        "[1;2]",
        "[-1]",
        "[1–2]",
    ],
)
def test_bad_numeric_citations_are_logged_and_no_partial_answer_is_released(
    make_client,
    tmp_path,
    marker,
):
    model = ScriptedModel(
        Search("water"),
        Search("water"),
        Reply(f"Claim that must not be released [1]. Another claim {marker}."),
    )
    with make_client(model) as client:
        upload(client, RESPONSIBILITIES_PDF)
        body = client.post("/chat", json={"message": WATER_QUESTION}).json()
    assert body["citations"] == []
    assert "Claim that must not be released" not in body["reply"]
    [event] = read_events(tmp_path)
    assert any(error.startswith("invalid_citation:") for error in event["errors"])
