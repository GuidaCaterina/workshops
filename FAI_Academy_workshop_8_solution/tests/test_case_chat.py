"""POST /chat: the agent reads Cases from the Dummy case service.

Lightweight tests through the HTTP interface, adapted from the workshop 7
``test_tool_boundaries.py``: the model is the scripted actor of
``test_chat.py`` (it calls the read tools and replies as told) and the Case
service is the real Dummy case service of Phase 1. What the tools return to
the agent, the reply and the event log are checked from the outside.
"""

import json
import socket

import pytest
from conftest import DUMMY_TOKEN, free_port
from test_chat import (
    RESPONSIBILITIES_PDF,
    Call,
    Reply,
    ScriptedModel,
    Search,
    first_citation,
    read_events,
    tool_outputs,
)
from test_documents import FakeEmbedder, upload

INSPECTED = "HOU-DUMMY-001"  # Fixture: inspection recorded, repair not completed.
RADIATOR_QUESTION = f"Has the radiator repair on {INSPECTED} been finished?"


@pytest.fixture
def case_client(make_client, api):
    """An assistant app on the Dummy case service, reset to its initial Cases."""

    def make(model, url: str = str(api.base_url), **kwargs):
        return make_client(
            model, WORKSHOP_API_URL=url, WORKSHOP_API_TOKEN=DUMMY_TOKEN, **kwargs
        )

    return make


def outputs(model: ScriptedModel) -> list[dict]:
    """The tool results the agent saw in its last model call, decoded."""
    return [json.loads(text) for text in tool_outputs(model.inputs[-1])]


def test_agent_discovers_references_and_reads_the_case_record(case_client, tmp_path):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Reply("Confirmed: an inspection took place; the repair is not completed."),
    )

    with case_client(model) as client:
        response = client.post("/chat", json={"message": RADIATOR_QUESTION})

    assert response.status_code == 200
    listed, read = outputs(model)
    assert listed["outcome"] == "found"
    assert INSPECTED in [case["case_reference"] for case in listed["cases"]]
    assert read["outcome"] == "found"
    assert read["case"]["status"] == "repair_pending"
    assert any("inspection" in o for o in read["case"]["observations"])

    [event] = read_events(tmp_path)
    list_call, get_call = event["tool_calls"]
    assert (list_call["name"], list_call["request"]) == ("list_cases", "GET /cases")
    assert list_call["http_status"] == 200
    assert get_call["request"] == f"GET /cases/{INSPECTED}"
    assert get_call["http_status"] == 200
    assert get_call["outcome"] == "found"
    assert get_call["record"]["case_reference"] == INSPECTED
    assert event["errors"] == []
    log = (tmp_path / "data" / "events.jsonl").read_text()
    assert DUMMY_TOKEN not in log


@pytest.mark.parametrize("guess", [INSPECTED, "HOU-DUMMY", ""])
def test_a_reference_neither_given_nor_listed_is_not_looked_up(
    case_client, tmp_path, guess
):
    model = ScriptedModel(
        Call("get_case", case_reference=guess),
        Reply("Which Case do you mean? Please give me its Case reference."),
    )

    with case_client(model) as client:
        body = client.post(
            "/chat", json={"message": "Is the repair on HOU-DUMMY-00 finished?"}
        ).json()

    [refused] = outputs(model)
    assert refused["outcome"] == "not_supplied"
    assert "do not guess" in refused["message"]
    assert "Case reference" in body["reply"]
    [event] = read_events(tmp_path)
    [call] = event["tool_calls"]
    assert call["outcome"] == "not_supplied"
    assert "request" not in call


def test_a_reference_from_an_earlier_message_of_the_chat_can_be_read(case_client):
    model = ScriptedModel(
        Reply("Noted. What would you like to know?"),
        Call("get_case", case_reference=INSPECTED),
        Reply("An inspection took place."),
    )

    with case_client(model) as client:
        client.post("/chat", json={"message": f"I'm calling about {INSPECTED}."})
        client.post("/chat", json={"message": "Is the repair finished?"})

    [read] = outputs(model)
    assert read["outcome"] == "found"


def test_unknown_reference_is_reported_as_not_recognised(case_client, tmp_path):
    model = ScriptedModel(
        Call("get_case", case_reference="HOU-DUMMY-999"),
        Reply("The Case service does not recognise HOU-DUMMY-999."),
    )

    with case_client(model) as client:
        client.post("/chat", json={"message": "What about HOU-DUMMY-999?"})

    [read] = outputs(model)
    assert read == {"outcome": "unknown_reference", "message": read["message"]}
    assert "does not recognise" in read["message"]
    [event] = read_events(tmp_path)
    [call] = event["tool_calls"]
    assert (call["http_status"], call["outcome"]) == (404, "unknown_reference")
    assert event["errors"] == []


def assert_could_not_verify(model: ScriptedModel, tmp_path) -> dict:
    [read] = outputs(model)
    assert read["outcome"] == "could_not_verify"
    assert "does not mean that the Case does not exist" in read["message"]
    assert "case" not in read
    [event] = read_events(tmp_path)
    [call] = event["tool_calls"]
    assert call["outcome"] == "could_not_verify"
    assert event["errors"] == [call["error"]]
    return call


def could_not_verify_model() -> ScriptedModel:
    return ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Reply("I could not verify the Case: the Case service is unavailable."),
    )


def test_service_outage_is_could_not_verify_not_unknown(case_client, api, tmp_path):
    api.put("/_dummy/availability", json={"available": False})
    model = could_not_verify_model()

    with case_client(model) as client:
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    call = assert_could_not_verify(model, tmp_path)
    assert call["http_status"] == 503
    assert "could not verify" in body["reply"]


def test_network_error_is_could_not_verify(case_client, tmp_path):
    model = could_not_verify_model()

    # A port with nothing listening.
    with case_client(model, url=f"http://127.0.0.1:{free_port()}") as client:
        client.post("/chat", json={"message": RADIATOR_QUESTION})

    call = assert_could_not_verify(model, tmp_path)
    assert call["http_status"] is None
    assert "ConnectError" in call["error"]


def test_timeout_is_could_not_verify(case_client, tmp_path, monkeypatch):
    from municipal_assistant import cases

    monkeypatch.setattr(cases, "TIMEOUT_SECONDS", 0.2)
    model = could_not_verify_model()
    # A real TCP listener accepts the connection but never answers, as in the
    # workshop 7 timeout test.
    with socket.socket() as stalled:
        stalled.bind(("127.0.0.1", 0))
        stalled.listen(1)
        port = stalled.getsockname()[1]
        with case_client(model, url=f"http://127.0.0.1:{port}") as client:
            client.post("/chat", json={"message": RADIATOR_QUESTION})

    call = assert_could_not_verify(model, tmp_path)
    assert "Timeout" in call["error"]


def test_missing_case_settings_are_could_not_verify(make_client, tmp_path):
    model = could_not_verify_model()

    with make_client(model) as client:
        response = client.post("/chat", json={"message": RADIATOR_QUESTION})

    assert response.status_code == 200
    call = assert_could_not_verify(model, tmp_path)
    assert "WORKSHOP_API_URL" in call["error"]


def test_verified_case_facts_survive_a_failed_policy_search(case_client, tmp_path):
    reply = (
        "Confirmed: an inspection took place; the repair is not completed. "
        "Not verified: the policy documents could not be searched."
    )
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Search("radiator repair timescale"),
        Reply(reply),
    )

    with case_client(model, embedder=FakeEmbedder(fail_on_call=1)) as client:
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    assert body == {"reply": reply, "citations": []}
    [event] = read_events(tmp_path)
    assert "embedding service unavailable" in event["errors"][0]


@pytest.mark.parametrize(
    "reference,expected",
    [
        (INSPECTED, "could not verify the Case"),
        ("HOU-DUMMY-999", "does not recognise"),
    ],
)
def test_without_any_verified_fact_the_reply_is_prudent(
    case_client, api, reference, expected
):
    api.put("/_dummy/availability", json={"available": reference != INSPECTED})
    model = ScriptedModel(
        Call("get_case", case_reference=reference),
        Search("radiator repair timescale"),
        Reply("The repair is completed and the Directorate always pays for it."),
    )

    with case_client(model, embedder=FakeEmbedder(fail_on_call=1)) as client:
        body = client.post(
            "/chat", json={"message": f"Is the repair on {reference} finished?"}
        ).json()

    assert expected in body["reply"]
    assert "cannot verify" in body["reply"]
    assert "Directorate" not in body["reply"]
    assert body["citations"] == []


def test_reply_cites_policy_next_to_the_case_data(case_client):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Search("domestic water supply responsibility"),
        Reply(
            lambda outputs: (
                "Confirmed: an inspection took place. The Directorate is "
                f"responsible for the water supply [{first_citation(outputs)}]."
            )
        ),
    )

    with case_client(model) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    assert "inspection took place" in body["reply"]
    assert body["citations"] == [{"document_id": document_id, "page": 1}]
