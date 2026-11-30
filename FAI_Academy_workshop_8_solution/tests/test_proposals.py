"""POST /chat: Proposal, Confirmation and Cancellation of a write.

Lightweight tests through the HTTP interface with the scripted model of
``test_chat.py`` and the real Dummy case service. As the phase 5 plan asks,
every write is checked by re-reading the service before the Proposal, while
it is pending and after ``confirm`` or ``cancel``, never from the reply.
"""

import json

import httpx
import pytest
from conftest import DUMMY_TOKEN
from test_chat import Call, Reply, ScriptedModel, read_events

INSPECTED = "HOU-DUMMY-001"
NOTE = "The Resident reports that the radiator is still cold."
TITLE = "Front gate does not close"
REPORT = "The Resident reports that the front gate of the building does not close."
ACKNOWLEDGED = Reply("I have prepared the Proposal.")


@pytest.fixture
def case_client(make_client, api):
    def make(model, **kwargs):
        return make_client(
            model,
            WORKSHOP_API_URL=str(api.base_url),
            WORKSHOP_API_TOKEN=DUMMY_TOKEN,
            **kwargs,
        )

    return make


def follow_up_model() -> ScriptedModel:
    return ScriptedModel(
        Call("propose_follow_up", case_reference=INSPECTED, note=NOTE),
        ACKNOWLEDGED,
    )


def follow_ups(api) -> list[dict]:
    return api.get(f"/cases/{INSPECTED}").json()["follow_ups"]


def test_a_confirmed_follow_up_is_saved_once_with_the_exact_note(
    case_client, api, tmp_path
):
    before = api.get(f"/cases/{INSPECTED}").json()

    with case_client(follow_up_model()) as client:
        pending = client.post(
            "/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"}
        ).json()
        proposal = pending["reply"]
        assert pending["proposal_pending"] is True
        assert follow_ups(api) == before["follow_ups"]  # Nothing while pending.
        confirmed = client.post("/chat", json={"message": "confirm"}).json()

    assert f"Case reference: {INSPECTED}" in proposal
    assert f"Note: {NOTE}" in proposal
    assert "confirm" in proposal and "cancel" in proposal
    after = api.get(f"/cases/{INSPECTED}").json()
    [new] = after["follow_ups"][len(before["follow_ups"]) :]
    assert new["note"] == NOTE
    assert after["status"] == before["status"]
    assert new["follow_up_id"] in confirmed["reply"]
    assert confirmed["proposal_pending"] is False
    events = read_events(tmp_path)
    [write] = events[-1]["writes"]
    assert write["request"] == f"POST /cases/{INSPECTED}/follow-ups"
    assert write["outcome"] == "saved"
    assert DUMMY_TOKEN not in (tmp_path / "data" / "events.jsonl").read_text()


def repair_report_model() -> ScriptedModel:
    return ScriptedModel(
        Call("propose_repair_report", title=TITLE, report=REPORT), ACKNOWLEDGED
    )


def references(api) -> set[str]:
    return {case["case_reference"] for case in api.get("/cases").json()}


def test_a_confirmed_repair_report_creates_one_case_with_the_exact_fields(
    case_client, api
):
    before = references(api)

    with case_client(repair_report_model()) as client:
        proposal = client.post(
            "/chat", json={"message": "Please record a new repair: the gate."}
        ).json()
        assert proposal["proposal_pending"] is True
        assert references(api) == before  # No write while pending.
        confirmed = client.post("/chat", json={"message": " Confirm "}).json()

    assert f"- Title: {TITLE}\n- Report: {REPORT}" in proposal["reply"]
    [new] = references(api) - before
    detail = api.get(f"/cases/{new}").json()
    assert (detail["title"], detail["report"]) == (TITLE, REPORT)
    assert new in confirmed["reply"]
    assert confirmed["citations"] == []
    assert confirmed["proposal_pending"] is False


def test_cancel_discards_the_proposal_and_saves_nothing(case_client, api, tmp_path):
    before = api.get("/cases").json()
    before_follow_ups = follow_ups(api)

    with case_client(follow_up_model()) as client:
        client.post("/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"})
        cancelled = client.post("/chat", json={"message": "cancel"}).json()
        again = client.post("/chat", json={"message": "confirm"}).json()

    assert "Nothing was saved" in cancelled["reply"]
    assert cancelled["proposal_pending"] is False
    assert "no pending Proposal" in again["reply"]
    assert again["proposal_pending"] is False
    assert api.get("/cases").json() == before
    assert follow_ups(api) == before_follow_ups
    assert [e.get("writes") for e in read_events(tmp_path)[1:]] == [[], []]


def test_confirm_without_a_proposal_creates_nothing_and_calls_no_model(
    case_client, api
):
    before = api.get("/cases").json()

    with case_client(ScriptedModel()) as client:
        result = client.post("/chat", json={"message": "confirm"}).json()

    assert result["reply"] == "There is no pending Proposal to confirm, so nothing was saved."
    assert result["proposal_pending"] is False
    assert api.get("/cases").json() == before


def test_another_message_does_not_confirm_and_keeps_the_proposal_pending(
    case_client, api
):
    model = repair_report_model()
    model.steps += [Reply("Yes, that is what I prepared.")]
    before = references(api)

    with case_client(model) as client:
        client.post("/chat", json={"message": "Record the gate repair."})
        reply = client.post("/chat", json={"message": "yes, confirm it"}).json()[
            "reply"
        ]
        assert references(api) == before
        client.post("/chat", json={"message": "confirm"})

    assert "still pending" in reply
    assert len(references(api) - before) == 1


def test_a_proposal_belongs_only_to_its_chat(case_client, api):
    before = references(api)

    with case_client(repair_report_model()) as client:
        client.post("/chat", json={"message": "Record the gate repair."})
        cookie = client.cookies.get("session_id")
        client.cookies.clear()
        other = client.post("/chat", json={"message": "confirm"}).json()["reply"]
        client.cookies.clear()
        client.cookies.set("session_id", "a-session-the-app-never-issued")
        forged = client.post("/chat", json={"message": "cancel"}).json()["reply"]
        assert references(api) == before
        client.cookies.clear()
        client.cookies.set("session_id", cookie)
        client.post("/chat", json={"message": "confirm"})

    assert "no pending Proposal" in other
    assert "no pending Proposal" in forged
    assert len(references(api) - before) == 1


@pytest.mark.parametrize(
    "arguments,field",
    [
        ({"title": "x" * 121, "report": REPORT}, "title"),
        ({"title": TITLE, "report": "   "}, "report"),
    ],
)
def test_an_invalid_field_is_not_proposed(case_client, arguments, field):
    question = "The title is too long: could you give me a shorter one?"
    model = ScriptedModel(
        Call("propose_repair_report", **arguments),
        Reply(question),
    )

    with case_client(model) as client:
        reply = client.post("/chat", json={"message": "Record the gate."}).json()[
            "reply"
        ]
        confirmed = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    [invalid] = outputs(model)
    assert invalid["outcome"] == "invalid"
    assert invalid["errors"][0].startswith(field)
    assert reply == question
    assert "no pending Proposal" in confirmed


def test_a_follow_up_needs_a_reference_staff_gave(case_client, api):
    model = ScriptedModel(
        Call("propose_follow_up", case_reference="HOU-DUMMY-002", note=NOTE),
        Reply(WHICH),
    )

    with case_client(model) as client:
        reply = client.post(
            "/chat", json={"message": "Add a note that it is still cold."}
        ).json()["reply"]
        client.post("/chat", json={"message": "confirm"})

    [refused] = outputs(model)
    assert refused["outcome"] == "not_supplied"
    assert reply == WHICH
    assert len(api.get("/cases/HOU-DUMMY-002").json()["follow_ups"]) == 1


def test_a_new_proposal_replaces_the_pending_one_without_mixing(case_client, api):
    model = follow_up_model()
    model.steps += repair_report_model().steps
    before = references(api)
    before_follow_ups = follow_ups(api)

    with case_client(model) as client:
        initial = client.post(
            "/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"}
        ).json()
        assert initial["proposal_pending"] is True
        pending = client.post(
            "/chat", json={"message": "No, record a new repair instead."}
        ).json()
        client.post("/chat", json={"message": "confirm"})

    assert pending["reply"].startswith("This Proposal replaces the previous one")
    assert pending["proposal_pending"] is True
    assert f"- Title: {TITLE}" in pending["reply"]
    assert NOTE not in pending["reply"]
    assert follow_ups(api) == before_follow_ups
    [new] = references(api) - before
    assert api.get(f"/cases/{new}").json()["title"] == TITLE


WHICH = "Which Case do you mean? Please give me its Case reference."


def outputs(model: ScriptedModel) -> list[dict]:
    return [json.loads(text) for text in model.tool_outputs]


@pytest.fixture
def stalled_write(monkeypatch, api):
    """Every POST times out on the way back; ``arrives`` and ``then`` set the story.

    ``arrives``: the request reached the service before the timeout.
    ``then``: run after it, e.g. take the service down before the re-read.
    """
    sent: list[str] = []
    original = httpx.AsyncClient.post

    def stall(arrives: bool, then=lambda: None):
        async def post(self, url, *args, **kwargs):
            sent.append(str(url))
            if arrives:
                await original(self, url, *args, **kwargs)
            then()
            raise httpx.ReadTimeout("timed out")

        monkeypatch.setattr(httpx.AsyncClient, "post", post)
        return sent

    return stall


def test_a_timeout_after_saving_is_reported_saved_from_a_re_read(
    case_client, api, stalled_write
):
    sent = stalled_write(arrives=True)
    before = references(api)

    with case_client(repair_report_model()) as client:
        client.post("/chat", json={"message": "Record the gate repair."})
        reply = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    [new] = references(api) - before
    assert sent == ["/cases"]
    assert "not repeated" in reply
    assert f"saved the Repair report: the new Case is {new}" in reply


def test_a_timeout_without_saving_is_reported_not_saved_from_a_re_read(
    case_client, api, stalled_write
):
    sent = stalled_write(arrives=False)
    before = follow_ups(api)

    with case_client(follow_up_model()) as client:
        client.post("/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"})
        reply = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    assert sent == [f"/cases/{INSPECTED}/follow-ups"]
    assert follow_ups(api) == before
    assert "shows that the Follow-up on the Case HOU-DUMMY-001 was not saved" in reply


def test_a_timeout_that_cannot_be_checked_is_reported_uncertain(
    case_client, api, stalled_write, tmp_path
):
    outage = lambda: api.put("/_dummy/availability", json={"available": False})  # noqa: E731
    sent = stalled_write(arrives=True, then=outage)

    with case_client(follow_up_model()) as client:
        client.post("/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"})
        reply = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    assert len(sent) == 1
    assert "could not verify whether" in reply
    assert "may or may not" in reply
    assert "Saved" not in reply and "was not saved" not in reply
    [write] = read_events(tmp_path)[-1]["writes"]
    assert write["outcome"] == "no_response"


def test_a_refused_write_is_reported_not_saved(case_client, api):
    with case_client(follow_up_model()) as client:
        client.post("/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"})
        api.put("/_dummy/availability", json={"available": False})
        reply = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    assert reply.startswith("Not saved:")
    assert "HTTP 503" in reply


def test_a_server_error_is_checked_by_re_reading_not_reported_unsaved(
    case_client, api, monkeypatch
):
    original = httpx.AsyncClient.post

    async def saved_then_500(self, url, *args, **kwargs):
        await original(self, url, *args, **kwargs)
        return httpx.Response(500, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.AsyncClient, "post", saved_then_500)
    before = follow_ups(api)

    with case_client(follow_up_model()) as client:
        client.post("/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"})
        reply = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    [new] = follow_ups(api)[len(before) :]
    assert f"the Follow-up ID is {new['follow_up_id']}" in reply
    assert "Not saved" not in reply


def test_a_write_that_never_reached_the_service_stays_pending(
    case_client, api, monkeypatch
):
    async def unreachable(self, url, *args, **kwargs):
        raise httpx.ConnectError("connection refused")

    before = follow_ups(api)
    with case_client(follow_up_model()) as client:
        client.post("/chat", json={"message": f"Add a note to {INSPECTED}: {NOTE}"})
        with monkeypatch.context() as patch:
            patch.setattr(httpx.AsyncClient, "post", unreachable)
            first = client.post("/chat", json={"message": "confirm"}).json()["reply"]
        second = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    assert first.startswith("Not saved:") and "still pending" in first
    [new] = follow_ups(api)[len(before) :]
    assert new["note"] == NOTE
    assert new["follow_up_id"] in second


def test_a_proposal_corrected_by_an_invalid_one_is_not_shown(case_client):
    question = "The title is too long: could you give me a shorter one?"
    model = ScriptedModel(
        Call("propose_repair_report", title=TITLE, report=REPORT),
        Call("propose_repair_report", title="x" * 121, report=REPORT),
        Reply(question),
    )

    with case_client(model) as client:
        reply = client.post("/chat", json={"message": "Record the gate."}).json()[
            "reply"
        ]
        confirmed = client.post("/chat", json={"message": "confirm"}).json()["reply"]

    assert reply == question
    assert "no pending Proposal" in confirmed
