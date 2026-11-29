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
    PROSE,
    RESPONSIBILITIES_PDF,
    Answer,
    Call,
    Reply,
    ScriptedModel,
    Search,
    case,
    first_citation,
    policy,
    read_events,
)
from test_documents import FakeEmbedder, upload

from municipal_assistant.investigation import INVALID_OUTPUT_NOTE, UNVERIFIED_POLICY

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
    """The tool results the agent saw in its latest call with any, decoded."""
    return [json.loads(text) for text in model.tool_outputs]


def test_agent_discovers_references_and_reads_the_case_record(case_client, tmp_path):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        PROSE,
        Answer({"confirmed": [case("An inspection took place.", INSPECTED)]}),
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
def test_a_reference_staff_did_not_write_is_not_looked_up(
    case_client, tmp_path, guess
):
    model = ScriptedModel(
        Call("get_case", case_reference=guess),
        Reply("Which Case do you mean? Please give me its Case reference."),
        Answer(
            {
                "outcome": "needs_clarification",
                "message": "Which Case do you mean? Please give me its Case reference.",
            }
        ),
    )

    with case_client(model) as client:
        body = client.post(
            "/chat", json={"message": "Is the repair on HOU-DUMMY-00 finished?"}
        ).json()

    [refused] = outputs(model)
    assert refused["outcome"] == "not_supplied"
    assert "Do not guess" in refused["message"]
    assert "Case reference" in body["reply"]
    [event] = read_events(tmp_path)
    [call] = event["tool_calls"]
    assert call["outcome"] == "not_supplied"
    assert "request" not in call


def test_a_listed_reference_staff_did_not_write_is_not_looked_up(
    case_client, tmp_path
):
    question = (
        "Which Case do you mean: HOU-DUMMY-001 (Cold living-room radiator) or "
        "HOU-DUMMY-002 (Leaking kitchen tap)?"
    )
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Call("get_case", case_reference="HOU-DUMMY-002"),
        Reply(question),
        Answer({"outcome": "needs_clarification", "message": question}),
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
        PROSE,
        Answer({"confirmed": [case("An inspection took place.", INSPECTED)]}),
    )

    with case_client(model) as client:
        client.post("/chat", json={"message": f"I'm calling about {INSPECTED}."})
        client.post("/chat", json={"message": "Is the repair finished?"})

    [read] = outputs(model)
    assert read["outcome"] == "found"


def test_unknown_reference_is_reported_as_not_recognised(case_client, tmp_path):
    model = ScriptedModel(
        Call("get_case", case_reference="HOU-DUMMY-999"),
        PROSE,
        Answer(
            {
                "outcome": "incomplete",
                "not_verified": ["The Case service does not recognise HOU-DUMMY-999."],
            }
        ),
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
        PROSE,
        Answer(
            {
                "outcome": "incomplete",
                "not_verified": ["I could not verify the Case: the service is down."],
            }
        ),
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
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Search("radiator repair timescale"),
        PROSE,
        Answer(
            {
                "confirmed": [
                    case("An inspection took place.", INSPECTED),
                    policy("Radiator repairs take ten days.", 1),
                ],
                "not_verified": ["The policy documents could not be searched."],
            }
        ),
    )

    with case_client(model, embedder=FakeEmbedder(fail_on_call=1)) as client:
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    assert body == {
        "reply": (
            "Confirmed:\n"
            "- An inspection took place. "
            "(Case service: HOU-DUMMY-001, status repair_pending)\n\n"
            "Not verified or unknown:\n"
            "- The policy documents could not be searched.\n"
            f"- {UNVERIFIED_POLICY}\n\n"
            "Suggested next step:\n"
            "- None."
        ),
        "citations": [],
    }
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
        PROSE,
        Answer(
            {
                "confirmed": [
                    case("The repair is completed.", reference),
                    policy("The Directorate always pays for it.", 1),
                ]
            }
        ),
    )

    with case_client(model, embedder=FakeEmbedder(fail_on_call=1)) as client:
        body = client.post(
            "/chat", json={"message": f"Is the repair on {reference} finished?"}
        ).json()

    assert expected in body["reply"]
    assert "cannot verify" in body["reply"]
    assert "Directorate" not in body["reply"]
    assert "completed" not in body["reply"]
    assert body["citations"] == []


def test_reply_cites_policy_next_to_the_case_data(case_client):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Search("domestic water supply responsibility"),
        PROSE,
        Answer(
            lambda outputs: {
                "confirmed": [
                    case("An inspection took place.", INSPECTED),
                    policy(
                        "The Directorate is responsible for the water supply.",
                        first_citation(outputs),
                    ),
                ]
            }
        ),
    )

    with case_client(model) as client:
        document_id = upload(client, RESPONSIBILITIES_PDF).json()["document_id"]
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    assert "inspection took place" in body["reply"]
    assert body["citations"] == [{"document_id": document_id, "page": 1}]


def test_a_fact_about_a_case_not_read_in_the_turn_is_left_out(case_client, tmp_path):
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        PROSE,
        Answer(
            {
                "confirmed": [
                    case("An inspection took place.", INSPECTED),
                    case("The kitchen tap was repaired.", "HOU-DUMMY-002"),
                ]
            }
        ),
    )

    with case_client(model) as client:
        reply = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()[
            "reply"
        ]

    assert "An inspection took place." in reply
    assert "kitchen tap" not in reply
    assert "was left out" in reply
    [event] = read_events(tmp_path)
    assert event["errors"] == [
        "unsupported_fact: case fact about a Case not read: HOU-DUMMY-002"
    ]
    assert len(event["investigation"]["confirmed"]) == 2


def test_resident_reports_stay_apart_from_what_the_case_records(case_client):
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        PROSE,
        Answer(
            {
                "confirmed": [
                    case(
                        "An inspection took place; no completion is recorded.",
                        INSPECTED,
                    )
                ],
                "resident_reports": ["the radiator was fixed last week"],
                "not_verified": ["Whether the radiator now works."],
                "next_steps": [
                    "Ask the repairs team whether a repair visit took place."
                ],
            }
        ),
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat",
            json={"message": f"The Resident says {INSPECTED} was fixed. Is it?"},
        ).json()["reply"]

    confirmed, not_verified, next_step = reply.split("\n\n")
    assert confirmed == (
        "Confirmed:\n"
        "- An inspection took place; no completion is recorded. "
        "(Case service: HOU-DUMMY-001, status repair_pending)"
    )
    assert not_verified == (
        "Not verified or unknown:\n"
        "- The Resident reports: the radiator was fixed last week\n"
        "- Whether the radiator now works."
    )
    assert next_step == (
        "Suggested next step:\n"
        "- Ask the repairs team whether a repair visit took place."
    )


def test_a_clarification_shows_only_the_question(case_client):
    model = ScriptedModel(
        Call("list_cases"),
        PROSE,
        Answer(
            {
                "outcome": "needs_clarification",
                "message": "Which Case do you mean: HOU-DUMMY-001 or HOU-DUMMY-002?",
                "confirmed": [case("The radiator is awaiting repair.", INSPECTED)],
            }
        ),
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat", json={"message": "Is the Resident's repair finished?"}
        ).json()["reply"]

    assert reply == "Which Case do you mean: HOU-DUMMY-001 or HOU-DUMMY-002?"


def test_a_final_output_that_is_not_an_investigation_is_not_shown(
    case_client, tmp_path
):
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        PROSE,
        Reply("The repair is done."),  # The formatter's output is not JSON.
    )

    with case_client(model) as client:
        response = client.post("/chat", json={"message": RADIATOR_QUESTION})

    assert response.status_code == 200
    assert response.json() == {
        "reply": (
            "Confirmed:\n"
            "- Cold living-room radiator "
            "(Case service: HOU-DUMMY-001, status repair_pending)\n\n"
            "Not verified or unknown:\n"
            f"- {INVALID_OUTPUT_NOTE}\n\n"
            "Suggested next step:\n"
            "- None."
        ),
        "citations": [],
    }
    [event] = read_events(tmp_path)
    assert event["errors"][0].startswith("invalid_output")
    assert event["investigation"] is None


def test_a_repeated_lookup_reuses_the_observation_without_a_new_call(
    case_client, tmp_path
):
    model = ScriptedModel(
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        Call("list_cases"),
        Call("get_case", case_reference=INSPECTED),
        PROSE,
        Answer({"confirmed": [case("An inspection took place.", INSPECTED)]}),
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


def test_the_formatter_gets_the_prose_reply_and_the_turn_observations(
    case_client, tmp_path
):
    prose = "An inspection took place on HOU-DUMMY-001; the repair is pending."
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Reply(prose),
        Answer({"confirmed": [case("An inspection took place.", INSPECTED)]}),
    )

    with case_client(model) as client:
        client.post("/chat", json={"message": RADIATOR_QUESTION})

    [formatter_input] = model.inputs[-1]
    assert json.loads(formatter_input["content"]) == {
        "staff_message": RADIATOR_QUESTION,
        "prose_reply": prose,
        "cases_read": {INSPECTED: "repair_pending"},
        "passage_numbers": [],
    }
    [event] = read_events(tmp_path)
    assert event["prose_reply"] == prose


def test_a_turn_without_tools_needs_no_formatter(case_client):
    model = ScriptedModel(Reply("Hello, how can I help?"))

    with case_client(model) as client:
        body = client.post("/chat", json={"message": "Hi"}).json()

    assert body["reply"] == "Hello, how can I help?"
    assert len(model.inputs) == 1


def test_listing_the_cases_does_not_confirm_a_fact_about_one(case_client, tmp_path):
    model = ScriptedModel(
        Call("list_cases"),
        PROSE,
        Answer({"confirmed": [case("An inspection was recorded.", INSPECTED)]}),
    )

    with case_client(model) as client:
        reply = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()[
            "reply"
        ]

    assert "inspection" not in reply
    assert "was left out" in reply


def test_citation_markers_outside_policy_facts_are_not_citations(case_client):
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Search("domestic water supply responsibility"),
        PROSE,
        Answer(
            {
                "confirmed": [case("An inspection took place [1].", INSPECTED)],
                "not_verified": ["Whether the tank is covered [1]."],
                "next_steps": ["Read the policy [1]."],
            }
        ),
    )

    with case_client(model) as client:
        upload(client, RESPONSIBILITIES_PDF)
        body = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()

    assert body["citations"] == []
    assert "[1]" not in body["reply"]
    assert "An inspection took place. (Case service" in body["reply"]


def test_failed_lookups_are_always_stated_by_the_app(case_client):
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Call("get_case", case_reference="HOU-DUMMY-999"),
        PROSE,
        Answer({"confirmed": [case("An inspection took place.", INSPECTED)]}),
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat",
            json={"message": f"Check {INSPECTED} and HOU-DUMMY-999, please."},
        ).json()["reply"]

    assert "The Case service does not recognise the Case reference HOU-DUMMY-999." in (
        reply
    )
    assert "An inspection took place." in reply


def test_case_records_read_survive_the_turn_limit(case_client, monkeypatch):
    from municipal_assistant import agent

    monkeypatch.setattr(agent, "MAX_TURNS", 2)
    model = ScriptedModel(
        Call("get_case", case_reference=INSPECTED),
        Search("radiator repair timescale"),
    )

    with case_client(model) as client:
        reply = client.post("/chat", json={"message": RADIATOR_QUESTION}).json()[
            "reply"
        ]

    assert "(Case service: HOU-DUMMY-001, status repair_pending)" in reply
    assert "turn limit" in reply


def test_a_clarification_still_states_the_failed_lookups(case_client):
    model = ScriptedModel(
        Call("get_case", case_reference="HOU-DUMMY-999"),
        PROSE,
        Answer(
            {
                "outcome": "needs_clarification",
                "message": "Could you please check the reference?",
            }
        ),
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat", json={"message": "What about HOU-DUMMY-999?"}
        ).json()["reply"]

    assert reply == (
        "The Case service does not recognise the Case reference HOU-DUMMY-999. "
        "Could you please check the reference?"
    )
