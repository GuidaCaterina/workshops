"""POST /chat: the agent answers from Policy documents with verified Citations.

Lightweight tests through the HTTP interface, as in workshops 4-6: the model
is a scripted actor (like the ``ScriptedClient``) that calls tools and
replies as told, embeddings are the fake vectors of the document tests, and
PDFs are generated here.
"""

import json
from collections.abc import Callable
from typing import Any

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


def investigation(
    outcome: str = "answered",
    message: str = "",
    confirmed: list[dict] | None = None,
    resident_reports: list[str] | None = None,
    not_verified: list[str] | None = None,
    next_steps: list[str] | None = None,
) -> str:
    """The agent's final output: an ``Investigation`` as JSON text."""
    return json.dumps(
        {
            "outcome": outcome,
            "message": message,
            "confirmed": confirmed or [],
            "resident_reports": resident_reports or [],
            "not_verified": not_verified or [],
            "next_steps": next_steps or [],
        }
    )


def policy(text: str, *citations: int) -> dict:
    """A confirmed Fact from the policy passages with these citation numbers."""
    return {
        "source": "policy",
        "text": text,
        "case_reference": None,
        "citations": list(citations),
    }


def case(text: str, case_reference: str | None) -> dict:
    """A confirmed Fact from the Case service about this Case."""
    return {
        "source": "case_service",
        "text": text,
        "case_reference": case_reference,
        "citations": [],
    }


class Reply:
    """Script step: final text exactly as given (a reply in prose, or any output)."""

    def __init__(self, text: str):
        self.render: Callable[[list[str]], str] = lambda outputs: text


class Answer(Reply):
    """Script step: the formatter's ``Investigation``; may depend on tool outputs."""

    def __init__(self, fields: dict[str, Any] | Callable[[list[str]], dict[str, Any]]):
        def render(outputs: list[str]) -> str:
            values = fields if isinstance(fields, dict) else fields(outputs)
            return investigation(**values)

        self.render = render


PROSE = Reply("A reply in prose for the formatter.")


class ScriptedModel(Model):
    """Plays the given steps in order and records what the agent sent it.

    ``tool_outputs`` keeps the tool results of the latest call that had any,
    so the formatter's step, after the agent's prose reply, can depend on them.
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
    unsupported = "The Directorate is always responsible for the water supply."
    model = ScriptedModel(
        Search("domestic water supply responsibility"),
        PROSE,
        Answer({"confirmed": [policy(unsupported, 1)]}),
    )

    with make_client(model) as client:
        response = client.post("/chat", json={"message": WATER_QUESTION})

    assert response.status_code == 200
    body = response.json()
    assert body["citations"] == []
    assert "cannot verify" in body["reply"]
    assert "No passages" in model.tool_outputs[0]


def test_a_greeting_without_search_is_answered_as_written(make_client):
    model = ScriptedModel(Reply("Hello, how can I help?"))

    with make_client(model) as client:
        response = client.post("/chat", json={"message": "Hi"})

    assert response.json() == {"reply": "Hello, how can I help?", "citations": []}


def first_citation(outputs: list[str]) -> int:
    return json.loads(outputs[-1])[0]["citation"]


def test_answer_cites_the_uploaded_document_and_page_from_chunk_metadata(make_client):
    model = ScriptedModel(
        Search("domestic water supply responsibility directorate home"),
        PROSE,
        Answer(
            lambda outputs: {
                "confirmed": [
                    policy(
                        "The Directorate is responsible for the domestic water supply.",
                        first_citation(outputs),
                    )
                ]
            }
        ),
    )

    with make_client(model) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        response = client.post("/chat", json={"message": WATER_QUESTION})

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"reply", "citations"}
    assert "Directorate" in body["reply"]
    assert "[" not in body["reply"]
    assert body["citations"] == [{"document_id": document_id, "page": 1}]


def test_citation_to_a_chunk_not_returned_is_discarded(make_client):
    model = ScriptedModel(
        Search("domestic water supply responsibility"),
        PROSE,
        Answer({"confirmed": [policy("The Directorate is responsible for it.", 9)]}),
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
        PROSE,
        Answer(
            lambda outputs: {
                "confirmed": [
                    policy("The Directorate is responsible.", first_citation(outputs))
                ]
            }
        ),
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
        PROSE,
        Answer(
            lambda outputs: {
                "confirmed": [
                    policy("The Directorate is responsible.", first_citation(outputs))
                ]
            }
        ),
        Search("hot water cylinder"),
        PROSE,
        Answer({"confirmed": [policy("It is covered.", 42)]}),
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
        PROSE,
        Answer(
            lambda outputs: {
                "confirmed": [
                    policy(
                        "Under the rules revised in [2024], the Directorate is "
                        "responsible.",
                        first_citation(outputs),
                    )
                ]
            }
        ),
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
        PROSE,
        Answer({"confirmed": [policy("The Directorate is responsible.", 1)]}),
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
