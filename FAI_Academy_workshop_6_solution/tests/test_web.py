"""Offline HTTP checks of browser chat and its triage state round trips."""

import copy
import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest

from municipal_assistant import assistant
from municipal_assistant.evaluation.interaction_eval import (
    DATASET_PATH,
    ScriptedClient,
    staged_responses,
)
from municipal_assistant.frontend import web


@pytest.fixture
def chat(monkeypatch, tmp_path):
    monkeypatch.setattr(assistant, "REQUEST_LOG_PATH", tmp_path / "requests.jsonl")
    monkeypatch.setattr(assistant, "DIAGNOSTICS_PATH", None)
    responses = []

    def answer(*args, **kwargs):
        return assistant.answer_turn(
            *args, **kwargs, api_client=ScriptedClient(responses)
        )

    monkeypatch.setattr(web, "answer_turn", answer)
    with ThreadingHTTPServer(("127.0.0.1", 0), web.ChatHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(body=None, *, path="/api/chat", method="POST", headers=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            data = json.dumps(body) if body is not None else None
            connection.request(
                method, path, data, headers or {"Content-Type": "application/json"}
            )
            response = connection.getresponse()
            raw = response.read()
            value = (
                json.loads(raw)
                if (response.getheader("Content-Type") or "").startswith(
                    "application/json"
                )
                else raw
            )
            connection.close()
            return response.status, value

        yield request, responses
        server.shutdown()
        thread.join()


def proposed(category="certificates", details=None, **changes):
    item = copy.deepcopy(
        json.loads(DATASET_PATH.read_text())["cases"][0]["turns"][0]["mock_responses"][
            0
        ]
    )
    item.update(category=category, details=details or {}, **changes)
    return item


def send(chat, message, previous=None, proposal=None, scripted=None):
    request, responses = chat
    state = previous["state"] if previous else None
    if scripted is None:
        assert proposal is not None
        responses[:] = staged_responses(proposal, state)
    else:
        responses[:] = scripted
    return request(
        {
            "message": message,
            "messages": previous["messages"] if previous else [],
            "state": state,
        }
    )


def test_multiturn_replacement_cancellation_and_independent_chats(chat):
    status, first = send(
        chat,
        "Birth certificate for Ada.",
        proposal=proposed(
            details={"certificate_type": "birth", "person_concerned": "Ada Lovelace"}
        ),
    )
    assert status == 200
    assert len(first["messages"]) == 2
    assert first["messages"][-1]["content"] == first["answer"]
    status, second = send(
        chat, "Request it.", first, proposed(details={"requested_action": "request"})
    )
    assert status == 200
    assert len(second["messages"]) == 4
    assert second["state"]["turn_number"] == 2
    assert (
        second["state"]["active_request"]["details"]["person_concerned"]
        == "Ada Lovelace"
    )
    status, replaced = send(
        chat,
        "Actually, a parking permit.",
        second,
        proposed("parking", {"requested_action": "apply"}, transition="new"),
    )
    assert status == 200
    assert replaced["state"]["active_request"]["category"] == "parking"
    assert replaced["state"]["request_number"] == 2
    status, canceled = send(
        chat,
        "Cancel that.",
        replaced,
        scripted=[
            "cancel",
            "I have dropped that request. What would you like help with next?",
        ],
    )
    assert status == 200
    assert canceled["state"]["active_request"] is None
    status, independent = send(
        chat,
        "Birth certificate.",
        proposal=proposed(details={"certificate_type": "birth"}),
    )
    assert status == 200
    assert independent["state"]["conversation_id"] != first["state"]["conversation_id"]
    assert independent["state"]["turn_number"] == 1


def test_failed_turn_can_retry_same_accepted_state(chat):
    _, first = send(
        chat,
        "Birth certificate.",
        proposal=proposed(details={"certificate_type": "birth"}),
    )
    snapshot = copy.deepcopy(first)
    status, failed = send(chat, "Request it.", first, scripted=["continue", "{", "{"])
    assert status == 502
    assert failed["family"] == "malformed_response"
    assert first == snapshot
    status, retried = send(
        chat, "Request it.", first, proposed(details={"requested_action": "request"})
    )
    assert status == 200
    assert retried["state"]["turn_number"] == 2


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": 42, "messages": [], "state": None},
        {"message": " ", "messages": [], "state": None},
        {
            "message": "Hi",
            "messages": [{"role": "user", "content": "Hi"}],
            "state": None,
        },
        {
            "message": "Hi",
            "messages": [
                {"role": "assistant", "content": "Hi"},
                {"role": "user", "content": "Hi"},
            ],
            "state": None,
        },
        {"message": "Hi", "messages": [], "state": {"schema_version": "bad"}},
        {"message": "Hi", "messages": [], "state": None, "attachment": "file"},
    ],
)
def test_invalid_requests(chat, body):
    assert chat[0](body)[0] == 400


def test_assets_limits_and_origin(chat):
    request, _ = chat
    for path in web.ASSETS:
        status, content = request(path=path, method="GET")
        assert status == 200 and content
    for path in ("/.env", "/../../.env", "/web.py"):
        assert request(path=path, method="GET")[0] == 404
    assert request({}, path="/upload")[0] == 404
    assert request({}, headers={"Content-Type": "text/plain"})[0] == 415
    assert request(
        {},
        headers={
            "Content-Type": "application/json",
            "Content-Length": str(web.MAX_BODY + 1),
        },
    )[0] == 413
    assert (
        request(
            {},
            headers={
                "Content-Type": "application/json",
                "Origin": "https://example.com",
            },
        )[0]
        == 403
    )
    assert request(path="/", method="GET", headers={"Host": "example.com"})[0] == 403


def test_unexpected_errors_do_not_expose_tracebacks(chat, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("private failure details")

    monkeypatch.setattr(web, "answer_turn", fail)
    status, error = chat[0]({"message": "Hello", "messages": [], "state": None})
    assert status == 500
    assert "private" not in error["error"]
