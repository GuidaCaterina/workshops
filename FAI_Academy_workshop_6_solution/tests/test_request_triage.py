"""Observability and CLI checks for staged triage."""

import json
from typing import cast

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from municipal_assistant import assistant, chat_cli
from municipal_assistant.client import AssistantError
from municipal_assistant.evaluation.interaction_eval import ScriptedClient


def extraction(category="certificates", details=None):
    return {
        "enquiry_kind": "specific",
        "evidence": "The resident described a request.",
        "details": details or {},
        "unavailable_details": [],
        "ambiguities": [],
        "fields": {},
        "urgency_level": "routine",
        "urgency_rationale": "No urgent signal.",
    }


@pytest.fixture(autouse=True)
def local_logs(monkeypatch, tmp_path):
    monkeypatch.setattr(assistant, "REQUEST_LOG_PATH", tmp_path / "requests.jsonl")
    monkeypatch.setattr(assistant, "DIAGNOSTICS_PATH", tmp_path / "full.jsonl")
    return tmp_path


def read_events(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_stage_events_include_versions_usage_and_validated_record(local_logs):
    result = assistant.answer_turn(
        "I need a birth certificate.", [], "c",
        api_client=ScriptedClient([
            "certificates", extraction(details={"certificate_type": "birth"}),
            "What would you like to do with the certificate?",
        ]),
    )
    events = read_events(local_logs / "requests.jsonl")
    attempts = [event for event in events if event["event"] == "model_attempt"]
    assert [event["stage"] for event in attempts] == ["classification", "extraction", "answer"]
    assert [event["prompt_version"] for event in attempts] == [
        "triage_classify_v1", "triage_extract_v1", "triage_answer_v1"
    ]
    assert all(event["valid"] for event in attempts)
    assert events[-1]["request"] == result["state"]["active_request"]
    assert events[-1]["attempt_count"] == 3
    assert read_events(local_logs / "full.jsonl")[1]["raw_output"]


def test_followup_logs_updated_field_without_classification(local_logs):
    first = assistant.answer_turn(
        "Birth certificate.", [], "c:1",
        api_client=ScriptedClient([
            "certificates", extraction(details={"certificate_type": "birth"}),
            "What would you like to do with the certificate?",
        ]),
    )
    second = assistant.answer_turn(
        "I want to request it.", [], "c:2", prior_state=first["state"],
        api_client=ScriptedClient([
            "continue", extraction(details={"requested_action": "request"}),
            "What is the full name of the person the certificate is for?",
        ]),
    )
    assert [a["stage"] for a in second["attempts"]] == ["routing", "extraction", "answer"]
    events = read_events(local_logs / "requests.jsonl")
    assert events[-1]["updated_fields"] == {"requested_action": "request"}


def test_extraction_validation_retry_and_answer_failure_are_atomic(local_logs):
    first = assistant.answer_turn(
        "Birth certificate.", [], "c:1",
        api_client=ScriptedClient([
            "certificates", extraction(details={"certificate_type": "birth"}),
            "What would you like to do with the certificate?",
        ]),
    )
    state = first["state"]
    history = [*first["messages"], {"role": "assistant", "content": first["answer"]}]
    client = ScriptedClient([
        "continue", "{", extraction(details={"requested_action": "request"}),
        "", "",
    ])
    with pytest.raises(AssistantError, match="answer output remained invalid"):
        assistant.answer_turn(
            "Request it.", history, "c:2", prior_state=state, api_client=client,
        )
    assert state == first["state"]
    assert len(history) == 2
    events = read_events(local_logs / "requests.jsonl")
    assert [event["stage"] for event in events if event["event"] == "model_attempt"][-5:] == [
        "routing", "extraction", "extraction", "answer", "answer"
    ]
    assert events[-1]["outcome"] == "error"
    assert "request" not in events[-1]


def test_cancellation_is_logged_without_active_request(local_logs):
    first = assistant.answer_turn(
        "Birth certificate.", [], "c:1",
        api_client=ScriptedClient([
            "certificates", extraction(details={"certificate_type": "birth"}),
            "What would you like to do with the certificate?",
        ]),
    )
    result = assistant.answer_turn(
        "Scrap it.", [], "c:2", prior_state=first["state"],
        api_client=ScriptedClient(["cancel", "I have dropped that request. What would you like help with next?"]),
    )
    assert result["state"]["active_request"] is None
    event = read_events(local_logs / "requests.jsonl")[-1]
    assert event["transition"] == "cancel"
    assert "request" not in event


def test_success_trace_has_request_record(local_logs, monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(assistant, "tracer", provider.get_tracer("test"))
    result = assistant.answer_turn(
        "Birth certificate.", [], "c",
        api_client=ScriptedClient([
            "certificates", extraction(details={"certificate_type": "birth"}),
            "What would you like to do with the certificate?",
        ]),
    )
    attributes = exporter.get_finished_spans()[0].attributes
    assert attributes is not None
    assert json.loads(cast(str, attributes["municipal.request_record"])) == result["state"]["active_request"]
    assert attributes["municipal.attempt_count"] == 3


def test_cli_keeps_state_after_failed_turn(monkeypatch):
    inputs = iter(["first", "failed", "third", "/exit"])
    seen = []

    def fake_answer(query, history, request_id, **kwargs):
        seen.append((kwargs["turn_number"], kwargs["prior_state"]))
        if query == "failed":
            raise AssistantError("connection_or_timeout", "offline")
        return {
            "state": {"last": query}, "messages": [], "answer": "OK",
            "usage": {}, "summary_usage": None, "estimated_tokens": 1,
            "removed_turns": 0,
        }

    monkeypatch.setattr("builtins.input", lambda prompt: next(inputs))
    monkeypatch.setattr(chat_cli, "answer_turn", fake_answer)
    assert chat_cli._interactive_chat([], "c", "trim") == 0
    assert seen == [(1, None), (2, {"last": "first"}), (2, {"last": "first"})]
