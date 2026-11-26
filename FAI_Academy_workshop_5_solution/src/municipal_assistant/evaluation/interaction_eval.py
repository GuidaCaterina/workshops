"""Local evaluation of v7 request triage and malformed model responses."""

import copy
import json
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

from ..assistant import (
    TRIAGE_PROMPT_VERSION,
    answer_turn,
)
from ..client import AssistantError
from ..config import validate_model_configuration
from ..triage import SCHEMA_VERSION, canonical_detail_value

DATASET_PATH = Path(__file__).with_name("workshop4.json")
MALFORMED_PATH = Path(__file__).resolve().parents[3] / "examples/malformed_outputs.json"
EXPECTED_FIELDS = (
    "category",
    "enquiry_kind",
    "details",
    "missing_fields",
    "next_action",
    "status",
    "ambiguities",
    "unavailable_details",
    "fields",
    "urgency_level",
)


def record_checks(
    actual: dict[str, Any], expected: dict[str, Any]
) -> tuple[dict[str, bool], dict[str, bool], dict[str, bool], dict[str, bool]]:
    """Keep exact comparisons and report safe alias and list-order equivalents."""
    strict = {field: actual[field] == expected[field] for field in EXPECTED_FIELDS}
    actual_details = actual["details"]
    expected_details = expected["details"]
    detail_names = sorted(set(actual_details) | set(expected_details))
    detail_checks = {
        name: name in actual_details
        and name in expected_details
        and actual_details[name] == expected_details[name]
        for name in detail_names
    }
    canonical_detail_checks = {
        name: name in actual_details
        and name in expected_details
        and canonical_detail_value(expected["category"], name, actual_details[name])
        == canonical_detail_value(expected["category"], name, expected_details[name])
        for name in detail_names
    }
    canonical = dict(strict)
    canonical["details"] = all(canonical_detail_checks.values())
    for field in ("ambiguities", "unavailable_details"):
        canonical[field] = set(actual[field]) == set(expected[field])
    return strict, detail_checks, canonical, canonical_detail_checks


class ScriptedClient:
    """Replay fixed model responses through the same client boundary as live calls."""

    def __init__(self, responses: list[Any]):
        self.responses = self
        self._values = iter(responses)
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any):
        self.calls.append(kwargs)
        value = next(self._values)
        output_text = value if isinstance(value, str) else json.dumps(value)

        class Response:
            model = "scripted"

            def __init__(self, output_text: str, call_count: int):
                self.output_text = output_text
                self.id = f"scripted-{call_count}"
                self.usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}

            def model_dump(self, mode: str = "json") -> dict[str, Any]:
                return {"id": self.id, "output_text": self.output_text}

        return Response(output_text, len(self.calls))


def staged_responses(proposal: dict[str, Any], state: dict[str, Any] | None) -> list[Any]:
    """Translate historical single-call fixtures into independent stage outputs."""
    active = (
        state.get("active_request", state if "category" in state else None)
        if state else None
    )
    transition = proposal["transition"] if active else "new"
    responses: list[Any] = []
    if active:
        responses.append(transition)
    if transition in {"cancel", "clarify"}:
        responses.append("Which request would you like us to handle first?" if transition == "clarify" else "I have dropped that request. What would you like help with next?")
        return responses
    if transition == "new" or active is None or active["category"] == "unknown":
        responses.append(proposal["category"])
    extraction = {
        key: value for key, value in proposal.items()
        if key not in {"transition", "category", "answer"}
    }
    extraction["details"] = dict(proposal["details"])
    responses.append(extraction)
    responses.append(
        "Could you clarify this request?"
        if proposal["answer"] and not proposal["answer"].endswith("?")
        else proposal["answer"]
    )
    return responses


def log_report(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize compact attempt and request-turn events."""
    attempts = [event for event in events if event["event"] == "model_attempt"]
    turns = [event for event in events if event["event"] == "request_turn"]
    successful = [event for event in turns if event["outcome"] == "success"]
    accepted = [event for event in successful if event.get("request") is not None]
    latest = {
        event["request"]["active_request_id"]: event["request"] for event in accepted
    }
    missing = Counter()
    for event in accepted:
        missing.update(
            f"{event['request']['category']}.{field}"
            for field in event["request"]["missing_fields"]
        )
    failures = Counter()
    fields = Counter()
    for attempt in attempts:
        for error in attempt.get("errors", []):
            fields[error["field"]] += 1
        failures.update({error["failure_type"] for error in attempt.get("errors", [])})
    first = {}
    for attempt in attempts:
        if attempt["stage"] != "summary":
            first.setdefault((attempt["turn_id"], attempt["stage"]), attempt)
    syntax_checked = [
        attempt for attempt in first.values() if "error_family" not in attempt
    ]
    successful_ids = {event["turn_id"] for event in successful}
    recovery_attempted = sum(event.get("recovery_used", False) for event in turns)
    recovered = sum(event.get("recovery_used", False) for event in successful)
    return {
        "attempt_count": len(attempts),
        "turn_count": len(turns),
        "request_count": len(latest),
        "category_frequencies": dict(
            Counter(record["category"] for record in latest.values())
        ),
        "missing_field_turn_counts": dict(missing),
        "clarification_turns": sum(
            event["request"]["next_action"] == "ask" for event in accepted
        ),
        "first_attempt_cases": len(syntax_checked),
        "first_attempt_validity": (
            sum(a["valid"] for a in syntax_checked) / len(syntax_checked)
            if syntax_checked
            else None
        ),
        "final_validity": len(successful_ids) / len(turns) if turns else None,
        "recovery_frequency": recovery_attempted / len(turns) if turns else None,
        "recovered_turns": recovered,
        "recovery_success_rate": recovered / recovery_attempted
        if recovery_attempted
        else None,
        "failure_types": dict(failures),
        "failures_by_field": dict(fields),
        "api_failures": dict(
            Counter(a["error_family"] for a in attempts if "error_family" in a)
        ),
        "latency_ms_total": round(sum(turn["latency_ms"] for turn in turns), 3),
        "usage": {
            key: sum((turn.get("usage") or {}).get(key, 0) for turn in turns)
            for key in ("input_tokens", "output_tokens", "total_tokens")
        },
    }


def _read_events(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _malformed_checks(
    fixtures: list[dict[str, Any]], valid_response: dict[str, Any], log_path: Path
) -> list[dict[str, Any]]:
    """Replay stage-specific defects and verify recovery and input atomicity."""
    # Stage ownership belongs here, rather than in the supervisor's examples.
    stage_overrides = {"invalid-category": "classification"}
    initial = answer_turn(
        "Request a birth certificate for myself.", [], "malformed-setup",
        api_client=ScriptedClient(staged_responses(valid_response, None)),
        request_log_path=log_path,
    )
    state = initial["state"]
    history = [
        *initial["messages"],
        {"role": "assistant", "content": initial["answer"]},
    ]
    proposal = {**valid_response, "transition": "new"}
    valid_stages = staged_responses(proposal, state)
    stages = ["routing", "classification", "extraction", "answer"]
    message = "A separate request: request a birth certificate for myself."
    reference = answer_turn(
        message, history, "malformed-reference", prior_state=state,
        api_client=ScriptedClient(valid_stages), request_log_path=log_path,
    )
    checks = []
    for fixture in fixtures:
        stage = stage_overrides.get(fixture["id"], "extraction")
        index = stages.index(stage)
        prefix = valid_stages[:index]
        expected_error = fixture["expected_error"]
        runs = {}
        for variant in ("recovery", "failure"):
            run_state, run_history = copy.deepcopy((state, history))
            before = copy.deepcopy((run_state, run_history))
            responses = [*prefix, fixture["raw"]]
            responses += (
                valid_stages[index:]
                if variant == "recovery" else [fixture["raw"]]
            )
            request_id = f"malformed-{fixture['id']}:{variant}"
            result = None
            error_family = None
            try:
                result = answer_turn(
                    message, run_history, request_id, prior_state=run_state,
                    api_client=ScriptedClient(responses), request_log_path=log_path,
                )
            except AssistantError as exc:
                error_family = exc.family
            attempts = [
                event for event in _read_events(log_path)
                if event["event"] == "model_attempt"
                and event["request_id"] == request_id
            ]
            expected_stages = (
                [*stages[:index], stage, *stages[index:]]
                if variant == "recovery" else [*stages[:index], stage, stage]
            )
            invalid = [attempt for attempt in attempts if not attempt["valid"]]
            errors = [error for attempt in invalid for error in attempt["errors"]]
            caught = len(invalid) == (1 if variant == "recovery" else 2) and all(
                attempt["stage"] == stage and any(
                    all(error.get(key) == value for key, value in expected_error.items())
                    and error["failure_type"] == fixture["failure_type"]
                    for error in attempt["errors"]
                )
                for attempt in invalid
            )
            stage_order = [a["stage"] for a in attempts] == expected_stages
            completed = result is not None and result["recovery_used"] and all(
                result["state"]["active_request"][field]
                == reference["state"]["active_request"][field]
                for field in EXPECTED_FIELDS
            ) and result["answer"] == reference["answer"]
            runs[variant] = {
                "expected_error_caught": caught,
                "stage_order_valid": stage_order,
                "inputs_preserved": (run_state, run_history) == before,
                "errors": errors,
                "completed_with_expected_result": completed,
                "error_family": error_family,
                "passed": caught and stage_order
                and (run_state, run_history) == before
                and (completed if variant == "recovery" else error_family == "malformed_response"),
            }
        checks.append({
            "id": fixture["id"],
            "stage": stage,
            "expected_failure_type": fixture["failure_type"],
            "expected_error": expected_error,
            "failure_types": sorted({
                error["failure_type"] for error in runs["recovery"]["errors"]
            }),
            "recovered_after_correction": runs["recovery"]["passed"],
            "rejected_after_second_invalid": runs["failure"]["passed"],
            "runs": runs,
            "passed": all(run["passed"] for run in runs.values()),
        })
    return checks


def evaluate(
    *,
    offline: bool = True,
    report_log: Path | None = None,
    dataset_path: Path = DATASET_PATH,
    malformed_path: Path = MALFORMED_PATH,
) -> dict[str, Any]:
    """Evaluate each resident turn and the separate malformed-output fixtures."""
    if not offline:
        validate_model_configuration()
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    malformed = json.loads(malformed_path.read_text(encoding="utf-8"))["cases"]
    with tempfile.TemporaryDirectory() as directory:
        log_path = report_log or Path(directory) / "interactions.jsonl"
        malformed_log = Path(directory) / "malformed.jsonl"
        cases: list[dict[str, Any]] = []
        for scenario in dataset["cases"]:
            history: list[dict[str, str]] = []
            state = None
            for number, turn in enumerate(scenario["turns"], start=1):
                client = ScriptedClient(
                    staged_responses(turn["mock_responses"][0], state)
                ) if offline else None
                try:
                    result = answer_turn(
                        turn["message"],
                        history,
                        f"{scenario['id']}:{number}",
                        prior_state=state,
                        conversation_id=scenario["id"],
                        turn_number=number,
                        api_client=client,
                        request_log_path=log_path,
                    )
                except (AssistantError, ValueError) as exc:
                    if (
                        isinstance(exc, AssistantError)
                        and exc.family != "malformed_response"
                    ):
                        raise
                    cases.append(
                        {
                            "case_id": scenario["id"],
                            "turn": number,
                            "expected": turn["expected"],
                            "checks": {},
                            "detail_checks": {},
                            "canonical_checks": {},
                            "canonical_detail_checks": {},
                            "passed": False,
                            "canonical_passed": False,
                            "error_family": getattr(exc, "family", "validation"),
                            "error": str(exc),
                        }
                    )
                    continue
                expected = turn["expected"]
                checks, detail_checks, canonical_checks, canonical_detail_checks = (
                    record_checks(result["state"]["active_request"], expected)
                )
                cases.append(
                    {
                        "case_id": scenario["id"],
                        "turn": number,
                        "expected": expected,
                        "actual": {
                            field: result["state"]["active_request"][field] for field in EXPECTED_FIELDS
                        },
                        "checks": checks,
                        "detail_checks": detail_checks,
                        "canonical_checks": canonical_checks,
                        "canonical_detail_checks": canonical_detail_checks,
                        "passed": all(checks.values()),
                        "canonical_passed": all(canonical_checks.values()),
                        "answer": result["answer"],
                    }
                )
                history = [
                    *result["messages"],
                    {"role": "assistant", "content": result["answer"]},
                ]
                state = result["state"]
        events = _read_events(log_path)
        metrics = log_report(events)
        for field in EXPECTED_FIELDS:
            for prefix, key in (("", "checks"), ("canonical_", "canonical_checks")):
                metrics[f"{prefix}{field}_accuracy"] = (
                    sum(case[key].get(field, False) for case in cases) / len(cases)
                    if cases
                    else None
                )
        metrics["strict_record_accuracy"] = (
            sum(case["passed"] for case in cases) / len(cases) if cases else None
        )
        metrics["canonical_record_accuracy"] = (
            sum(case["canonical_passed"] for case in cases) / len(cases)
            if cases
            else None
        )
        valid_response = dataset["cases"][0]["turns"][0]["mock_responses"][0]
        malformed_checks = _malformed_checks(malformed, valid_response, malformed_log)
    passed = all(case["passed"] for case in cases) and all(
        case["passed"] for case in malformed_checks
    )
    return {
        "dataset_id": dataset["dataset_id"],
        "dataset_version": dataset["version"],
        "schema_version": SCHEMA_VERSION,
        "prompt_version": TRIAGE_PROMPT_VERSION,
        "mode": "offline_scripted_contract_check"
        if offline
        else "live_model_evaluation",
        "limitations": (
            "Scripted outputs test orchestration, not model accuracy."
            if offline
            else "Live model quality may vary between runs."
        ),
        "scenario_count": len(dataset["cases"]),
        "turn_count": sum(len(case["turns"]) for case in dataset["cases"]),
        "metrics": metrics,
        "malformed_checks": malformed_checks,
        "passed": passed,
        "canonical_passed": all(case["canonical_passed"] for case in cases)
        and all(case["passed"] for case in malformed_checks),
        "cases": cases,
    }
