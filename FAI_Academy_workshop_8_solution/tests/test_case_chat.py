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
    cited,
    read_events,
)
from test_documents import FakeEmbedder, upload

from municipal_assistant.chat import (
    INVALID_OUTPUT_REPLY,
    TURN_LIMIT_REPLY,
    UNVERIFIED_REPLY,
    WHICH_CASE,
)

INSPECTED = "HOU-DUMMY-001"  # Fixture: inspection recorded, repair not completed.
RADIATOR_QUESTION = f"Has the radiator repair on {INSPECTED} been finished?"
INSPECTION = (
    "Confirmed: The Case service records an inspection on HOU-DUMMY-001; this "
    "is not a completed repair.\n"
    "Not verified or unknown: Whether the radiator now works.\n"
    "Suggested next step: Ask the repairs team whether a repair visit is planned."
)
NOT_RECOGNISED = (
    "The Case service does not recognise the Case reference HOU-DUMMY-999; "
    "please check it."
)


@pytest.fixture
def case_client(make_client, api):
    """An assistant app on the Dummy case service, reset to its initial Cases."""

    def make(model, url: str = str(api.base_url), **kwargs):
        return make_client(
            model, WORKSHOP_API_URL=url, WORKSHOP_API_TOKEN=DUMMY_TOKEN, **kwargs
        )

    return make


def outputs(model: ScriptedModel) -> list[dict]:
    """The tool results the agent saw in its latest call with any, decoded."""
    return [json.loads(text) for text in model.tool_outputs]


def test_agent_discovers_references_and_reads_the_case_record(case_client, tmp_path):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Reply(INSPECTION),
    )

    with case_client(model) as client:
        response = client.post("/chat", json={"message": RADIATOR_QUESTION})

    assert response.json() == {
        "reply": INSPECTION,
        "citations": [],
        "proposal_pending": False,
    }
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
    assert (event["prose_reply"], event["reply"]) == (INSPECTION, INSPECTION)
    assert event["errors"] == []
    log = (tmp_path / "data" / "events.jsonl").read_text()
    assert DUMMY_TOKEN not in log


@pytest.mark.parametrize("guess", [INSPECTED, "HOU-DUMMY", ""])
def test_a_reference_staff_did_not_write_is_not_looked_up(case_client, tmp_path, guess):
    model = ScriptedModel(
        Call("get_case", case_reference=guess),
        Reply(f"The repair on {guess} is finished."),  # Replaced by the app.
    )

    with case_client(model) as client:
        body = client.post(
            "/chat", json={"message": "Is the repair on HOU-DUMMY-00 finished?"}
        ).json()

    [refused] = outputs(model)
    assert refused["outcome"] == "not_supplied"
    assert "Do not guess" in refused["message"]
    assert body == {"reply": WHICH_CASE, "citations": [], "proposal_pending": False}
    [event] = read_events(tmp_path)
    [call] = event["tool_calls"]
    assert call["outcome"] == "not_supplied"
    assert "request" not in call


def test_a_listed_reference_staff_did_not_write_is_not_looked_up(case_client, tmp_path):
    question = (
        "Which Case do you mean: HOU-DUMMY-001 (Cold living-room radiator) or "
        "HOU-DUMMY-002 (Leaking kitchen tap)?"
    )
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Call("get_case", case_reference="HOU-DUMMY-002"),
        Reply(question),
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat", json={"message": "Is the Resident's repair finished?"}
        ).json()["reply"]

    listed, *refused = outputs(model)
    assert listed["outcome"] == "found"
    assert [r["outcome"] for r in refused] == ["not_supplied", "not_supplied"]
    assert "ask Staff which Case" in refused[0]["message"]
    assert reply == question
    [event] = read_events(tmp_path)
    assert [call.get("request") for call in event["tool_calls"]] == [
        "GET /cases",
        None,
        None,
    ]


def test_a_reference_from_an_earlier_message_of_the_chat_can_be_read(case_client):
    model = ScriptedModel(
        Reply("Noted. What would you like to know?"),
        Call("get_case", case_reference=INSPECTED),
        Reply(INSPECTION),
    )

    with case_client(model) as client:
        client.post("/chat", json={"message": f"I'm calling about {INSPECTED}."})
        reply = client.post("/chat", json={"message": "Is the repair finished?"})

    [read] = outputs(model)
    assert read["outcome"] == "found"
    assert reply.json()["reply"] == INSPECTION


def test_unknown_reference_is_stated_by_the_app(case_client, tmp_path):
    model = ScriptedModel(
        Call("get_case", case_reference="HOU-DUMMY-999"),
        Reply("HOU-DUMMY-999 was repaired last week."),  # Nothing supports it.
    )

    with case_client(model) as client:
        body = client.post("/chat", json={"message": "What about HOU-DUMMY-999?"})

    assert body.json() == {
        "reply": NOT_RECOGNISED,
        "citations": [],
        "proposal_pending": False,
    }
    [read] = outputs(model)
    assert read == {"outcome": "unknown_reference", "message": read["message"]}
    assert "does not recognise" in read["message"]
    [event] = read_events(tmp_path)
    [call] = event["tool_calls"]
    assert (call["http_status"], call["outcome"]) == (404, "unknown_reference")
    assert event["prose_reply"] == "HOU-DUMMY-999 was repaired last week."
    assert event["errors"] == []


def assert_could_not_verify(model: ScriptedModel, tmp_path, reply: str) -> dict:
    assert reply == (
        f"I could not verify the Case {INSPECTED}: the Case service could not be "
        "reached. This does not mean that the Case does not exist."
    )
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
        Reply("The repair is finished."),  # Nothing supports it.
    )


def ask_radiator(client) -> str:
    return client.post("/chat", json={"message": RADIATOR_QUESTION}).json()["reply"]


def test_service_outage_is_could_not_verify_not_unknown(case_client, api, tmp_path):
    api.put("/_dummy/availability", json={"available": False})
    model = could_not_verify_model()

    with case_client(model) as client:
        reply = ask_radiator(client)

    call = assert_could_not_verify(model, tmp_path, reply)
    assert call["http_status"] == 503


def test_network_error_is_could_not_verify(case_client, tmp_path):
    model = could_not_verify_model()

    # A port with nothing listening.
    with case_client(model, url=f"http://127.0.0.1:{free_port()}") as client:
        reply = ask_radiator(client)

    call = assert_could_not_verify(model, tmp_path, reply)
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
            reply = ask_radiator(client)

    call = assert_could_not_verify(model, tmp_path, reply)
    assert "Timeout" in call["error"]


def test_missing_case_settings_are_could_not_verify(make_client, tmp_path):
    model = could_not_verify_model()

    with make_client(model) as client:
        reply = ask_radiator(client)

    call = assert_could_not_verify(model, tmp_path, reply)
    assert "WORKSHOP_API_URL" in call["error"]


def test_the_case_read_keeps_the_reply_after_a_failed_policy_search(
    case_client, tmp_path
):
    prose = (
        f"{INSPECTION}\nThe policy documents could not be searched, so the "
        "repair timescale is not verified."
    )
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Search("radiator repair timescale"),
        Reply(prose),
    )

    with case_client(model, embedder=FakeEmbedder(fail_on_call=1)) as client:
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    assert body == {"reply": prose, "citations": [], "proposal_pending": False}
    [event] = read_events(tmp_path)
    assert "embedding service unavailable" in event["errors"][0]


@pytest.mark.parametrize(
    "reference,expected",
    [
        (
            INSPECTED,
            f"I could not verify the Case {INSPECTED}: the Case service could not "
            "be reached. This does not mean that the Case does not exist.",
        ),
        ("HOU-DUMMY-999", NOT_RECOGNISED),
    ],
)
def test_without_any_evidence_the_reply_is_prudent(
    case_client, api, reference, expected
):
    api.put("/_dummy/availability", json={"available": reference != INSPECTED})
    model = ScriptedModel(
        Call("get_case", case_reference=reference),
        Search("radiator repair timescale"),
        Reply("The repair is completed. The Directorate always pays for it [1]."),
    )

    with case_client(model, embedder=FakeEmbedder(fail_on_call=1)) as client:
        body = client.post(
            "/chat", json={"message": f"Is the repair on {reference} finished?"}
        ).json()

    assert body == {
        "reply": f"{expected} {UNVERIFIED_REPLY}",
        "citations": [],
        "proposal_pending": False,
    }


def test_reply_cites_policy_next_to_the_case_data(case_client):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Search("domestic water supply responsibility"),
        cited("An inspection took place. The Directorate is responsible for water."),
    )

    with case_client(model) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    assert body["reply"] == (
        "An inspection took place. The Directorate is responsible for water."
    )
    assert body["citations"] == [{"document_id": document_id, "page": 1}]


def test_a_repeated_lookup_reuses_the_observation_without_a_new_call(
    case_client, tmp_path
):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Reply(INSPECTION),
    )

    with case_client(model) as client:
        client.post("/chat", json={"message": RADIATOR_QUESTION})

    listed, read, listed_again, read_again = outputs(model)
    assert listed_again["cases"] == listed["cases"]
    assert read_again["case"] == read["case"]
    assert "do not repeat" in read_again["instruction"]
    [event] = read_events(tmp_path)
    requests = [call.get("request") for call in event["tool_calls"]]
    assert requests == ["GET /cases", f"GET /cases/{INSPECTED}", None, None]
    assert [call["outcome"] for call in event["tool_calls"][2:]] == ["repeated"] * 2


def test_the_reply_after_the_tools_is_the_last_model_call(case_client):
    model = ScriptedModel(Call("get_case", case_reference=INSPECTED), Reply(INSPECTION))

    with case_client(model) as client:
        ask_radiator(client)

    assert len(model.inputs) == 2  # One tool call, one reply: nothing reformats it.


LIST_QUESTION = "List the available housing repair cases."


def test_the_listed_cases_are_the_reply(case_client, tmp_path):
    prose = (
        "The Case service lists:\n"
        "- HOU-DUMMY-001: Cold living-room radiator (status repair_pending)\n"
        "- HOU-DUMMY-002: Leaking kitchen tap (status reported)"
    )
    model = ScriptedModel(Call("list_cases"), Reply(prose))

    with case_client(model) as client:
        body = client.post("/chat", json={"message": LIST_QUESTION}).json()

    assert body == {"reply": prose, "citations": [], "proposal_pending": False}
    [event] = read_events(tmp_path)
    assert event["errors"] == []


def test_a_failed_case_list_is_stated_by_the_app(case_client, api):
    api.put("/_dummy/availability", json={"available": False})
    model = ScriptedModel(
        Call("list_cases"), Reply("There are no housing repair cases.")
    )

    with case_client(model) as client:
        reply = client.post("/chat", json={"message": LIST_QUESTION}).json()["reply"]

    assert reply == (
        "I could not verify the list of Cases: the Case service could not be "
        "reached. This does not mean that there are no Cases."
    )


def test_an_empty_reply_is_not_shown(case_client, tmp_path):
    model = ScriptedModel(Call("list_cases"), Reply("   "))

    with case_client(model) as client:
        reply = client.post("/chat", json={"message": LIST_QUESTION}).json()["reply"]

    assert reply == INVALID_OUTPUT_REPLY


def test_the_turn_limit_gives_a_prudent_reply(case_client, monkeypatch, tmp_path):
    from municipal_assistant import agent

    monkeypatch.setattr(agent, "MAX_TURNS", 2)
    model = ScriptedModel(
        Call("get_case", case_reference="HOU-DUMMY-999"),
        Search("radiator repair timescale"),  # Nothing indexed: no passage.
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat", json={"message": "Is the repair on HOU-DUMMY-999 finished?"}
        ).json()["reply"]

    assert reply == TURN_LIMIT_REPLY
    [event] = read_events(tmp_path)
    assert event["errors"][0].startswith("max_turns")


def test_the_case_list_does_not_support_a_reply_after_a_failed_case_read(
    case_client,
):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference="HOU-DUMMY-999"),
        Reply("Confirmed: HOU-DUMMY-999 was repaired."),  # Nothing supports it.
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat", json={"message": "Is the repair on HOU-DUMMY-999 finished?"}
        ).json()["reply"]

    assert reply == NOT_RECOGNISED


def test_an_invalid_citation_gives_the_prudent_reply_with_the_failed_lookups(
    case_client, tmp_path
):
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Call("get_case", case_reference="HOU-DUMMY-999"),
        Search("domestic water supply responsibility"),
        Reply("An inspection took place. The Directorate pays for it [9]."),
    )

    with case_client(model) as client:
        upload(client, RESPONSIBILITIES_PDF)
        body = client.post(
            "/chat", json={"message": f"Check {INSPECTED} and HOU-DUMMY-999."}
        ).json()

    assert body == {
        "reply": f"{NOT_RECOGNISED} {UNVERIFIED_REPLY}",
        "citations": [],
        "proposal_pending": False,
    }
    [event] = read_events(tmp_path)
    assert event["errors"][0].startswith("invalid_citation")


def test_a_model_failure_after_a_case_outage_logs_both_errors(
    case_client, api, tmp_path
):
    api.put("/_dummy/availability", json={"available": False})

    class FailsAfterTheLookup(ScriptedModel):
        async def get_response(self, *args, **kwargs):
            if not self.steps:
                raise RuntimeError("model endpoint unreachable")
            return await super().get_response(*args, **kwargs)

    model = FailsAfterTheLookup(Call("get_case", case_reference=INSPECTED))

    with case_client(model) as client:
        response = client.post("/chat", json={"message": RADIATOR_QUESTION})

    assert response.status_code == 502
    [event] = read_events(tmp_path)
    assert "model endpoint unreachable" in event["errors"][0]
    assert "HTTP 503" in event["errors"][1]
