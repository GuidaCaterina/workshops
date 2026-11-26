"""Business orchestration, conversation memory, and request triage."""

import json
import os
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from opentelemetry import trace

from . import context
from .client import AssistantError, call_model
from .config import (
    ANSWER_PROMPT,
    CLASSIFICATION_PROMPT,
    CONTEXT_WINDOW_TOKENS,
    DIAGNOSTICS_PATH,
    EXTRACTION_PROMPT,
    MODEL_NAME,
    OUTPUT_BUFFER_TOKENS,
    REQUEST_LOG_PATH,
    ROUTING_PROMPT,
    ConfigurationError,
    validate_model_configuration,
)
from .diagnostics import append_diagnostic, build_request_turn_event, validation_errors
from .prompts.loader import CLASSIFICATION_LABELS, stage_instructions
from .tracing import get_tracer, trace_model_attempt, trace_request_record
from .triage import (
    SCHEMA_VERSION,
    Category,
    ConversationState,
    Extraction,
    RequestRecord,
    category_extraction_model,
    clarify_active,
    deterministic_answer,
    state_from_input,
    update_record,
)

MAX_INPUT_TOKENS = CONTEXT_WINDOW_TOKENS - OUTPUT_BUFFER_TOKENS
TRIAGE_PROMPT_VERSION = "triage_pipeline_v1"
tracer = get_tracer(__name__)


def parse_json(raw: str) -> Any:
    # Python's JSON parser otherwise accepts NaN/Infinity, which JSON forbids.
    def invalid_constant(value: str) -> None:
        raise json.JSONDecodeError("Non-finite JSON number", raw, 0)

    return json.loads(raw, parse_constant=invalid_constant)


class TurnCalls:
    """One corrective retry per independently validated model stage."""

    def __init__(self, identifiers: dict[str, Any], api_client: Any, log_path: Path):
        self.identifiers = identifiers
        self.api_client = api_client
        self.log_path = log_path
        self.attempts: list[dict[str, Any]] = []
        self.retried = False
        self.retried_stages: set[str] = set()

    def run(
        self,
        stage: str,
        instructions: str,
        messages: list[dict[str, str]],
        validate: Callable[[str], Any],
        prompt_version: str,
    ) -> Any:
        original_messages = list(messages)
        corrected = False
        while True:
            started = time.perf_counter()
            event = {
                "event": "model_attempt",
                **self.identifiers,
                "stage": stage,
                "attempt": len(self.attempts) + 1,
                "stage_attempt": int(corrected) + 1,
                "schema_version": SCHEMA_VERSION,
                "prompt_version": prompt_version,
                "requested_model": MODEL_NAME,
                "timestamp": datetime.now(UTC).isoformat(),
                "valid": False,
                "correction": corrected,
                "errors": [],
            }
            result = None
            invalid = None
            failure = None
            output = None
            try:
                # Do not trim correction context: original evidence must be retained.
                event["estimated_input_tokens"] = context.estimate_input_tokens(
                    instructions, messages, MODEL_NAME
                )
                if event["estimated_input_tokens"] > MAX_INPUT_TOKENS:
                    raise AssistantError(
                        "context_overflow",
                        "The call exceeds the context budget; shorten the conversation or current message.",
                    )
                result = call_model(
                    instructions, messages, api_client=self.api_client, allow_empty=True
                )
                output = validate(result.output_text)
                event["valid"] = True
                if stage in {"routing", "classification"}:
                    event["decision"] = output
                if isinstance(output, RequestRecord):
                    self.identifiers["active_request_id"] = output.active_request_id
                    event["active_request_id"] = output.active_request_id
            except ValueError as exc:
                invalid = exc
                event["errors"] = validation_errors(exc)
            except AssistantError as exc:
                failure = exc
                event["error_family"] = exc.family
            event.update(
                latency_ms=round((time.perf_counter() - started) * 1000, 3),
                usage=result.usage if result else None,
                resolved_model=result.resolved_model if result else None,
                response_id=result.response_id if result else None,
            )
            self.attempts.append(event)
            append_diagnostic(self.log_path, event)
            structured = (
                output.model_dump() if hasattr(output, "model_dump") else output
            )
            trace_model_attempt(
                event, result.output_text if result else None, structured
            )
            if DIAGNOSTICS_PATH is not None:
                append_diagnostic(
                    DIAGNOSTICS_PATH,
                    {
                        **event,
                        "instructions": instructions,
                        "messages": messages,
                        "raw_output": result.output_text if result else None,
                        "raw_response": result.raw_response if result else None,
                        "structured_output": structured,
                    },
                )
            if failure is not None:
                raise failure
            if invalid is None:
                return output
            if corrected:
                raise AssistantError(
                    "malformed_response",
                    f"{stage} output remained invalid after one corrective call.",
                )
            self.retried = True
            self.retried_stages.add(stage)
            corrected = True
            # Include useful validator messages in the correction, but not in compact logs.
            feedback = str(invalid)[:1600]
            messages = [
                *original_messages,
                {"role": "assistant", "content": result.output_text if result else ""},
                {
                    "role": "user",
                    "content": (
                        "Correct your output using the original evidence. "
                    )
                    + "Do not invent missing facts. Validation errors: "
                    + feedback,
                },
            ]

    def summary_call(self, instructions: str, user_input: str, api_client: Any = None):
        # The existing context reducer expects ModelCallResult metadata.
        from .client import ModelCallResult

        def nonempty(raw: str) -> str:
            if not raw.strip():
                raise ValueError("Summary must not be empty")
            return raw

        text = self.run(
            "summary",
            instructions,
            [{"role": "user", "content": user_input}],
            nonempty,
            "history_summary_v1",
        )
        return ModelCallResult(text, MODEL_NAME, None, None, self.attempts[-1]["usage"])


def _choice(raw: str, choices: set[str]) -> str:
    value = raw.strip()
    if value not in choices:
        raise ValueError(f"Expected exactly one of {sorted(choices)}")
    return value


def _answer(raw: str, action: str) -> str:
    value = raw.strip()
    if not value or len(value) > 3000:
        raise ValueError("Answer must contain 1 to 3000 characters")
    if action in {"ask", "clarify"} and not value.endswith("?"):
        raise ValueError("A follow-up must end with one question")
    return value


def model_turn(
    query: str,
    history: list[dict[str, str]],
    request_id: str,
    *,
    prior_state: ConversationState | RequestRecord | dict[str, Any] | None = None,
    conversation_id: str | None = None,
    turn_number: int | None = None,
    context_strategy: str = "trim",
    api_client: Any = None,
    request_log_path: Path | None = None,
) -> dict[str, Any]:
    """Run routed stages and return a commit proposal without changing inputs."""
    if isinstance(prior_state, dict):
        prior_conversation = prior_state.get("conversation_id")
    else:
        prior_conversation = getattr(prior_state, "conversation_id", None)
    conversation_id = conversation_id or prior_conversation or request_id
    state = state_from_input(prior_state, conversation_id)
    turn_number = turn_number if turn_number is not None else (
        state.turn_number + 1 if prior_state is not None else len(history) // 2 + 1
    )
    if state.conversation_id != conversation_id or turn_number <= state.turn_number:
        raise ConfigurationError("Prior state belongs to another conversation or a later turn.")
    if len(history) % 2:
        raise ConfigurationError("Conversation history must contain complete turns.")
    if prior_state is None and history and turn_number <= len(history) // 2:
        raise ConfigurationError("The turn number must follow the loaded history.")
    identifiers = {
        "conversation_id": conversation_id,
        "turn_number": turn_number,
        "request_id": request_id,
        "turn_id": str(uuid.uuid4()),
        "active_request_id": state.active_request.active_request_id if state.active_request else None,
    }
    calls = TurnCalls(identifiers, api_client, request_log_path or REQUEST_LOG_PATH)
    started = time.perf_counter()
    span = trace.get_current_span()
    span.set_attribute("municipal.conversation_id", conversation_id)
    span.set_attribute("municipal.turn_number", turn_number)
    span.set_attribute("municipal.turn_id", identifiers["turn_id"])
    estimated = 0
    removed = 0
    summary_usage = None
    prepared_history = history

    def run_stage(
        stage: str,
        payload: dict[str, Any],
        validate: Callable[[str], Any],
        *,
        category: Category | None = None,
        use_history: bool = True,
    ) -> Any:
        nonlocal estimated, removed, summary_usage, prepared_history
        instructions = stage_instructions(stage, category=category)
        messages, estimate, dropped, summary = context.prepare_context(
            instructions,
            history if use_history else [],
            json.dumps(payload, ensure_ascii=False),
            MAX_INPUT_TOKENS,
            MODEL_NAME,
            context_strategy,
            api_client,
            summary_model_call=calls.summary_call,
        )
        estimated = max(estimated, estimate)
        removed = max(removed, dropped)
        if summary is not None:
            summary_usage = summary
        if use_history:
            prepared_history = messages[:-1]
        version = {
            "routing": ROUTING_PROMPT,
            "classification": CLASSIFICATION_PROMPT,
            "extraction": EXTRACTION_PROMPT,
            "answer": ANSWER_PROMPT,
        }[stage]
        return calls.run(stage, instructions, messages, validate, version)

    def extract(
        category: Category,
        message: str,
        prior: RequestRecord | None,
        transition: Literal["continue", "new"],
        number: int,
        record_turn: int,
        *,
        use_history: bool = True,
    ) -> RequestRecord:
        stage_model = category_extraction_model(category)

        def validate(raw: str) -> RequestRecord:
            extracted = stage_model.model_validate(parse_json(raw)).model_dump(
                exclude_unset=True
            )
            proposal = Extraction.model_validate({
                **extracted,
                "category": category,
                "transition": transition,
            })
            return update_record(
                proposal, prior, conversation_id, record_turn,
                previous_request_number=number,
            )

        return run_stage(
            "extraction",
            {
                "current_message": message,
                "accepted_request": prior.model_dump() if prior else None,
            },
            validate,
            category=category,
            use_history=use_history,
        )

    try:
        if prior_state is None and history:
            resident_history = [m["content"] for m in history if m["role"] == "user"]
            history_text = "\n".join(resident_history)
            historical = run_stage(
                "routing",
                {"task": "Determine whether the final resident request was canceled without replacement.",
                 "resident_history": resident_history},
                lambda raw: _choice(raw, {"new", "cancel"}),
                use_history=False,
            )
            if historical == "new":
                old_category = run_stage(
                    "classification",
                    {"task": "Classify only the final active request in this history.",
                     "current_message": history_text},
                    lambda raw: _choice(raw, set(Category.__args__)),
                    use_history=False,
                )
                old_record = extract(
                    old_category, history_text, None, "new", 0,
                    turn_number - 1, use_history=False,
                )
                state = ConversationState(
                    conversation_id=conversation_id,
                    turn_number=turn_number - 1,
                    request_number=old_record.request_number,
                    active_request=old_record,
                )

        prior = state.active_request
        transition = "new"
        if prior is not None:
            transition = run_stage(
                "routing",
                {"current_message": query, "accepted_request": prior.model_dump(),
                 "last_assistant_message": history[-1]["content"] if history else None},
                lambda raw: _choice(raw, {"continue", "new", "cancel", "clarify"}),
            )

        record: RequestRecord | None = None
        if transition == "cancel":
            action = "cancel"
        elif transition == "clarify":
            record = clarify_active(prior, turn_number)
            action = "clarify"
        else:
            if transition == "new" or prior is None or prior.category == "unknown":
                category = run_stage(
                    "classification",
                    {"current_message": query},
                    lambda raw: _choice(raw, set(CLASSIFICATION_LABELS)),
                    use_history=False,
                )
            else:
                category = prior.category
            if category == "multiple":
                transition = "clarify"
                record = clarify_active(prior, turn_number)
                action = "clarify"
            else:
                record = extract(
                    category, query, prior if transition == "continue" else None,
                    transition, state.request_number, turn_number,
                    use_history=transition == "continue",
                )
                action = record.next_action

        answer = run_stage(
            "answer",
            {"current_message": query, "action": action,
             "request": record.model_dump() if record else None,
             "target_question": deterministic_answer(record) if record else None},
            lambda raw: _answer(raw, action),
            use_history=False,
        )
        if record is not None and record.next_action in {"emergency", "handoff"}:
            answer = deterministic_answer(record) or answer
        if record is None:
            state = ConversationState(
                conversation_id=conversation_id, turn_number=turn_number,
                request_number=state.request_number, active_request=None,
            )
        else:
            assert record is not None
            state = ConversationState(
                conversation_id=conversation_id, turn_number=turn_number,
                request_number=record.request_number, active_request=record,
            )
        updated_fields = (
            {name: value for name, value in record.details.items()
             if value is not None and value != prior.details.get(name)}
            if record is not None and prior is not None
            and record.active_request_id == prior.active_request_id else {}
        )
        output = {
            "answer": answer,
            "fields": record.fields.model_dump() if record else None,
            "urgency_level": record.urgency_level if record else None,
            "urgency_rationale": record.urgency_rationale if record else None,
            "request": record.model_dump() if record else None,
        }
        usage = {
            key: sum(attempt["usage"].get(key, 0) for attempt in calls.attempts
                     if isinstance(attempt.get("usage"), dict))
            for key in ("input_tokens", "output_tokens", "total_tokens")
        }
        event = build_request_turn_event(
            identifiers=identifiers, requested_model=MODEL_NAME,
            schema_version=SCHEMA_VERSION, prompt_version=TRIAGE_PROMPT_VERSION,
            answer_prompt_version=ANSWER_PROMPT,
            request=record.model_dump() if record else None,
            updated_fields=updated_fields, attempt_count=len(calls.attempts),
            recovery_used=calls.retried,
            latency_ms=(time.perf_counter() - started) * 1000, usage=usage,
        )
        event["transition"] = transition
        append_diagnostic(calls.log_path, event)
    except AssistantError as exc:
        if exc.family != "local_logging":
            append_diagnostic(
                calls.log_path,
                build_request_turn_event(
                    identifiers=identifiers, requested_model=MODEL_NAME,
                    schema_version=SCHEMA_VERSION, prompt_version=TRIAGE_PROMPT_VERSION,
                    attempt_count=len(calls.attempts), recovery_used=calls.retried,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    error_family=exc.family,
                ),
            )
        raise
    if record is not None:
        span.set_attribute("municipal.urgency_level", record.urgency_level)
        span.set_attribute("municipal.extracted_fields", json.dumps(record.fields.model_dump(), ensure_ascii=False))
        trace_request_record(span, record, updated_fields)
    span.set_attribute("municipal.estimated_input_tokens", estimated)
    span.set_attribute("municipal.removed_turns", removed)
    span.set_attribute("municipal.attempt_count", len(calls.attempts))
    span.set_attribute("municipal.recovery_used", calls.retried)
    return {
        "answer": answer,
        "raw_output": json.dumps(output, ensure_ascii=False),
        "structured_output": output,
        "state": state.model_dump(),
        "messages": [*prepared_history, {"role": "user", "content": query}],
        "estimated_tokens": estimated,
        "removed_turns": removed,
        "usage": usage,
        "summary_usage": summary_usage,
        "attempts": calls.attempts,
        "recovery_used": calls.retried,
        "latency_ms": event["latency_ms"],
    }


def answer_turn(
    query: str,
    history: list[dict[str, str]],
    request_id: str,
    *,
    prior_state: ConversationState | RequestRecord | dict[str, Any] | None = None,
    conversation_id: str | None = None,
    turn_number: int | None = None,
    context_strategy: str = "trim",
    api_client: Any = None,
    request_log_path: Path | None = None,
) -> dict[str, Any]:
    """Validate and trace one proposed request turn without mutating its inputs."""
    query = query.strip()
    if not query:
        raise ConfigurationError("The resident's question must not be empty.")
    if MAX_INPUT_TOKENS <= 0:
        raise ConfigurationError(
            "The context window must exceed the output reservation."
        )
    if api_client is None:
        validate_model_configuration()

    with tracer.start_as_current_span("municipal_front_desk.request") as span:
        span.set_attribute("municipal.request_id", request_id)
        span.set_attribute("municipal.prompt_version", TRIAGE_PROMPT_VERSION)
        span.set_attribute("municipal.context_strategy", context_strategy)
        span.set_attribute("municipal.schema_version", SCHEMA_VERSION)
        try:
            runner = model_turn
            if os.getenv("RAG_ENABLED", "false").lower() == "true":
                from .rag import rag_turn
                runner = rag_turn
            result = runner(
                query,
                history,
                request_id,
                prior_state=prior_state,
                conversation_id=conversation_id,
                turn_number=turn_number,
                context_strategy=context_strategy,
                api_client=api_client,
                request_log_path=request_log_path,
            )
        except AssistantError as exc:
            span.set_attribute("municipal.outcome", "error")
            span.set_attribute("municipal.error_family", exc.family)
            raise
        span.set_attribute("municipal.outcome", "success")
        return result


def answer_question(
    query: str,
    request_id: str | None = None,
    api_client: Any = None,
) -> str:
    """Run the single-turn staged path and return its answer as text."""
    return answer_turn(
        query,
        [],
        request_id or str(uuid.uuid4()),
        api_client=api_client,
    )["answer"]
