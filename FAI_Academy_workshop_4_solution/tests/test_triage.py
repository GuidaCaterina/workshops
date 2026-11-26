"""Offline checks of the staged request lifecycle."""

import copy
import json

import pytest

from municipal_assistant.assistant import answer_turn
from municipal_assistant.client import AssistantError
from municipal_assistant.evaluation.interaction_eval import (
    DATASET_PATH,
    MALFORMED_PATH,
    ScriptedClient,
    _malformed_checks,
    evaluate,
    staged_responses,
)
from municipal_assistant.triage import (
    ConversationState,
    Extraction,
    category_extraction_model,
    detail_names,
)

DATASET = json.loads(DATASET_PATH.read_text())


def proposal(category="certificates", details=None, **changes):
    item = copy.deepcopy(DATASET["cases"][0]["turns"][0]["mock_responses"][0])
    item.update(category=category, details=details or {})
    item.update(changes)
    return item


def run(message, item, state=None, *, request_id="c:1", responses=None, history=None):
    client = ScriptedClient(responses if responses is not None else staged_responses(item, state))
    result = answer_turn(message, history or [], request_id, prior_state=state, api_client=client)
    return result, client


def active(result):
    return result["state"]["active_request"]


def test_twenty_scripted_scenarios(tmp_path):
    report = evaluate(offline=True, report_log=tmp_path / "events.jsonl")
    assert report["passed"]
    assert report["scenario_count"] == 20
    assert report["turn_count"] == 52
    assert report["metrics"]["category_accuracy"] == 1
    checks = report["malformed_checks"]
    assert len(checks) == 8
    for check in checks:
        assert check["stage"] == (
            "classification" if check["id"] == "invalid-category" else "extraction"
        )
        for run in check["runs"].values():
            assert run["expected_error_caught"]
            assert run["stage_order_valid"]
            assert run["inputs_preserved"]
            assert all(error["field"] not in {"transition", "category", "answer"}
                       for error in run["errors"])


def test_malformed_suite_requires_the_intended_error(tmp_path):
    fixture = json.loads(MALFORMED_PATH.read_text())["cases"][0]
    fixture["expected_error"] = {"field": "details", "code": "missing"}
    valid = DATASET["cases"][0]["turns"][0]["mock_responses"][0]
    check = _malformed_checks([fixture], valid, tmp_path / "events.jsonl")[0]
    assert check["failure_types"] == ["syntax"]
    assert not check["passed"]
    assert not check["runs"]["recovery"]["expected_error_caught"]
    assert not check["runs"]["failure"]["expected_error_caught"]


def test_extraction_schema_is_category_specific():
    schema = category_extraction_model("parking").model_json_schema()
    name = schema["properties"]["details"]["$ref"].split("/")[-1]
    assert set(schema["$defs"][name]["properties"]) == set(detail_names("parking"))
    assert "certificate_type" not in schema["$defs"][name]["properties"]


def test_initial_and_followup_stage_order_and_correction():
    first_item = proposal(details={"certificate_type": "birth", "person_concerned": "Ada Lovelace"})
    first, _ = run("Birth certificate for Ada Lovelace.", first_item)
    assert [x["stage"] for x in first["attempts"]] == ["classification", "extraction", "answer"]
    correction = proposal(details={"person_concerned": "Ada Byron"})
    second, _ = run("Correction: Ada Byron.", correction, first["state"], request_id="c:2")
    assert [x["stage"] for x in second["attempts"]] == ["routing", "extraction", "answer"]
    assert active(second)["details"]["person_concerned"] == "Ada Byron"
    assert active(second)["details"]["certificate_type"] == "birth"
    assert active(second)["active_request_id"] == active(first)["active_request_id"]
    assert active(second)["initial_missing_fields"] == active(first)["initial_missing_fields"]


def test_explicit_null_reopens_and_later_value_completes_request():
    full = proposal(details={"certificate_type": "birth", "requested_action": "request", "person_concerned": "Ada Lovelace"})
    first, _ = run("Birth certificate for Ada Lovelace.", full)
    second, _ = run("Remove that name.", proposal(details={"person_concerned": None}), first["state"], request_id="c:2")
    assert active(second)["missing_fields"] == ["person_concerned"]
    assert active(second)["next_action"] == "ask"
    third, _ = run("The full name is Ada Byron.", proposal(details={"person_concerned": "Ada Byron"}), second["state"], request_id="c:3")
    assert active(third)["next_action"] == "answer"
    assert active(third)["details"]["person_concerned"] == "Ada Byron"


def test_unavailable_detail_can_be_supplied_later():
    first, _ = run("Register my move to 12 River Lane.", proposal("residence", {"requested_action": "register move", "affected_address": "12 River Lane"}))
    second, _ = run("I cannot provide the effective date.", proposal("residence", unavailable_details=["effective_date"]), first["state"], request_id="c:2")
    assert active(second)["next_action"] == "handoff"
    third, _ = run("It takes effect on 12 October 2026.", proposal("residence", {"effective_date": "12 October 2026"}), second["state"], request_id="c:3")
    assert active(third)["unavailable_details"] == []
    assert active(third)["next_action"] == "answer"


@pytest.mark.parametrize(
    "value",
    ["next month", "dal prossimo mese", "Tuesday at 10", "3 April", "03/04/2026", "31 February 2026"],
)
def test_extraction_rejects_dates_without_an_exact_calendar_day(value):
    item = proposal("residence", {"effective_date": value})
    item.pop("answer")
    item["fields"]["date"] = value
    with pytest.raises(ValueError, match="exact calendar day"):
        Extraction.model_validate(item)


@pytest.mark.parametrize("value", ["12 October 2026", "October 12, 2026", "12 ottobre 2026", "2026-10-12"])
def test_extraction_accepts_exact_calendar_dates(value):
    item = proposal("residence", {"effective_date": value})
    item.pop("answer")
    item["fields"]["date"] = value
    assert Extraction.model_validate(item).details["effective_date"] == value


def test_general_date_field_also_rejects_vague_dates():
    item = proposal("residence")
    item.pop("answer")
    item["fields"]["date"] = "next month"
    with pytest.raises(ValueError, match="fields.date requires an exact calendar day"):
        Extraction.model_validate(item)


def test_vague_correction_reopens_an_accepted_date():
    exact = "12 October 2026"
    first_item = proposal(
        "residence",
        {"requested_action": "register move", "affected_address": "12 River Lane", "effective_date": exact},
    )
    first_item["fields"]["date"] = exact
    first, _ = run(f"Register my move to 12 River Lane on {exact}.", first_item)
    correction = proposal("residence", details={"effective_date": None}, fields={"date": None})
    second, _ = run("Correction: it is next month, but I do not know the day.", correction, first["state"], request_id="c:2")
    assert active(second)["details"]["effective_date"] is None
    assert active(second)["fields"]["date"] is None
    assert active(second)["missing_fields"] == ["effective_date"]
    assert active(second)["next_action"] == "ask"


@pytest.mark.parametrize("complete", [False, True])
def test_cancellation_discards_partial_or_complete_request(complete):
    details = {"certificate_type": "birth"}
    if complete:
        details.update(requested_action="request", person_concerned="Ada Lovelace")
    first, _ = run("Birth certificate.", proposal(details=details))
    canceled, _ = run("Scrap that.", None, first["state"], request_id="c:2", responses=["cancel", "I have dropped that request. What would you like help with next?"])
    assert canceled["state"]["active_request"] is None
    assert canceled["state"]["request_number"] == 1
    next_turn, _ = run("My waste fee is wrong.", proposal("fees", {"service": "waste collection"}), canceled["state"], request_id="c:3")
    assert [x["stage"] for x in next_turn["attempts"]] == ["classification", "extraction", "answer"]
    assert active(next_turn)["request_number"] == 2
    assert active(next_turn)["details"]["service"] == "waste collection"


def test_same_category_new_request_and_unknown_resolution():
    first, _ = run("Birth certificate.", proposal(details={"certificate_type": "birth"}))
    second, _ = run("A separate marriage certificate request.", proposal(details={"certificate_type": "marriage"}, transition="new"), first["state"], request_id="c:2")
    assert active(second)["request_number"] == 2
    assert active(second)["details"]["requested_action"] is None
    unknown, _ = run("Help with paperwork.", proposal("unknown"), request_id="u:1")
    resolved, _ = run("It is a birth certificate.", proposal(details={"certificate_type": "birth"}), unknown["state"], request_id="u:2")
    assert [x["stage"] for x in resolved["attempts"]] == ["routing", "classification", "extraction", "answer"]
    assert active(resolved)["request_number"] == 1


def test_new_request_discards_unfinished_request_and_its_details():
    first, _ = run(
        "I need a birth certificate for Ada Lovelace.",
        proposal(details={"certificate_type": "birth", "person_concerned": "Ada Lovelace"}),
    )
    assert active(first)["next_action"] == "ask"

    second, _ = run(
        "Actually, I need a parking permit for the town centre.",
        proposal("parking", {"requested_action": "apply", "parking_area": "town centre"}, transition="new"),
        first["state"], request_id="c:2",
    )
    assert active(second)["request_number"] == 2
    assert active(second)["category"] == "parking"
    assert active(second)["details"] == {
        "requested_action": "apply",
        "parking_area": "town centre",
        "vehicle_registration": None,
        "existing_reference": None,
        "expiry_date": None,
    }

    third, _ = run(
        "The registration is AB123CD.",
        proposal("parking", {"vehicle_registration": "AB123CD"}),
        second["state"], request_id="c:3",
    )
    assert active(third)["request_number"] == 2
    assert active(third)["details"]["vehicle_registration"] == "AB123CD"
    assert "Ada Lovelace" not in str(active(third))


def test_clarify_preserves_request_without_extraction():
    first, _ = run("Birth certificate.", proposal(details={"certificate_type": "birth"}))
    second, _ = run("Also parking; which first?", None, first["state"], request_id="c:2", responses=["clarify", "Which request would you like us to handle first?"])
    assert [x["stage"] for x in second["attempts"]] == ["routing", "answer"]
    assert active(second)["details"] == active(first)["details"]
    assert active(second)["ambiguities"] == ["request"]

    chosen, _ = run(
        "Parking first; I need a permit.",
        proposal("parking", {"requested_action": "apply"}, transition="new"),
        second["state"], request_id="c:3",
    )
    assert active(chosen)["category"] == "parking"
    assert active(chosen)["request_number"] == 2
    assert active(chosen)["details"]["requested_action"] == "apply"
    assert "certificate_type" not in active(chosen)["details"]


def test_first_message_with_equal_priority_categories_asks_which_to_handle():
    first, _ = run(
        "I need a birth certificate and a parking permit. Which should we do first?",
        None,
        responses=["multiple", "Which request would you like to handle first?"],
    )
    assert [x["stage"] for x in first["attempts"]] == ["classification", "answer"]
    assert first["state"]["active_request"] is None
    assert first["state"]["request_number"] == 0

    chosen, _ = run(
        "Parking first; I need a permit.",
        proposal("parking", {"requested_action": "apply"}, transition="new"),
        first["state"], request_id="c:2",
    )
    assert active(chosen)["category"] == "parking"
    assert active(chosen)["request_number"] == 1


def test_legacy_record_input_and_failure_atomicity():
    first, _ = run("Birth certificate.", proposal(details={"certificate_type": "birth"}))
    second, _ = run("Request it.", proposal(details={"requested_action": "request"}), active(first), request_id="c:2")
    assert active(second)["details"]["requested_action"] == "request"
    state = copy.deepcopy(second["state"])
    history = [*second["messages"], {"role": "assistant", "content": second["answer"]}]
    before = copy.deepcopy((state, history))
    with pytest.raises(AssistantError, match="corrective call"):
        run("Correction.", None, state, request_id="c:3", history=history, responses=["continue", "{", "{"])
    assert (state, history) == before
    assert ConversationState.model_validate(state).active_request is not None


def test_independent_stage_retries():
    item = proposal(details={"certificate_type": "birth"})
    valid = staged_responses(item, None)
    result, _ = run("Birth certificate.", item, responses=[
        "wrong", "certificates", "{", valid[1], "", "What would you like to do with the certificate?"
    ])
    assert [x["stage"] for x in result["attempts"]] == [
        "classification", "classification", "extraction", "extraction", "answer", "answer"
    ]
    assert result["recovery_used"]


def test_loaded_history_reconstructs_active_request_before_current_followup():
    old = proposal(details={"certificate_type": "birth"})
    current = proposal(details={"requested_action": "request"})
    old_extraction = staged_responses(old, None)[1]
    current_extraction = staged_responses(current, {"active_request": {"category": "certificates"}})[1]
    history = [
        {"role": "user", "content": "I need a birth certificate."},
        {"role": "assistant", "content": "What would you like to do with it?"},
    ]
    result, _ = run(
        "I want to request it.", None, request_id="loaded",
        history=history, responses=[
            "new", "certificates", old_extraction, "continue", current_extraction,
            "What is the full name of the person the certificate is for?",
        ],
    )
    assert [x["stage"] for x in result["attempts"]] == [
        "routing", "classification", "extraction", "routing", "extraction", "answer"
    ]
    assert active(result)["details"]["certificate_type"] == "birth"
    assert active(result)["details"]["requested_action"] == "request"


def test_canceled_state_does_not_reconstruct_from_history():
    first, _ = run("Birth certificate.", proposal(details={"certificate_type": "birth"}))
    canceled, _ = run(
        "Scrap it.", None, first["state"], request_id="c:2",
        responses=["cancel", "I have dropped that request. What would you like help with next?"],
    )
    history = [
        {"role": "user", "content": "Birth certificate."},
        {"role": "assistant", "content": first["answer"]},
        {"role": "user", "content": "Scrap it."},
        {"role": "assistant", "content": canceled["answer"]},
    ]
    next_turn, client = run(
        "My waste fee is wrong.", proposal("fees", {"service": "waste collection"}),
        canceled["state"], request_id="c:3", history=history,
    )
    assert [x["stage"] for x in next_turn["attempts"]] == [
        "classification", "extraction", "answer"
    ]
    assert active(next_turn)["category"] == "fees"
    assert len(client.calls[0]["input"]) == 1
    assert "Birth certificate" not in client.calls[0]["input"][0]["content"]
