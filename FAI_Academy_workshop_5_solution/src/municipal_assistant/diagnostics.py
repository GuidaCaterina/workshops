"""Opt-in, full-fidelity JSONL diagnostics for model calls."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .assistant_output import AssistantOutput
from .client import AssistantError, ModelCallResult


def validation_errors(exc: ValueError) -> list[dict[str, str]]:
    if isinstance(exc, json.JSONDecodeError):
        return [{"field": "$", "failure_type": "syntax", "code": "invalid_json"}]
    if isinstance(exc, ValidationError):
        return [
            {
                "field": ".".join(str(item) for item in error["loc"]) or "$",
                "failure_type": "cross_field"
                if error["type"] == "value_error"
                else "type",
                "code": error["type"],
            }
            for error in exc.errors(include_input=False, include_url=False)
        ]
    return [{"field": "$", "failure_type": "cross_field", "code": str(exc)}]


def _error_details(exc: AssistantError) -> dict[str, str]:
    """Return controlled error fields without serializing exception internals."""
    original = exc.original_error or exc
    return {
        "type": type(original).__name__,
        "family": exc.family,
        "message": str(original),
        "application_message": str(exc),
    }


def build_model_call_event(
    *,
    request_id: str,
    prompt_version: str,
    instructions: str,
    user_input: str,
    requested_model: str,
    phoenix_endpoint: str,
    phoenix_project: str,
    diagnostics_path: Path,
    started_at: datetime,
    latency_ms: float,
    result: ModelCallResult | None = None,
    structured_output: AssistantOutput | None = None,
    error: AssistantError | None = None,
    context_usage: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build one complete success or failure event."""
    return {
        "event": "model_call",
        "timestamp": started_at.astimezone(UTC).isoformat(),
        "request_id": request_id,
        "prompt_version": prompt_version,
        "configuration": {
            "model": requested_model,
            "prompt_version": prompt_version,
            "diagnostics_path": str(diagnostics_path),
            "phoenix_endpoint": phoenix_endpoint,
            "phoenix_project": phoenix_project,
        },
        "input_context": {
            "instructions": instructions,
            "user_input": user_input,
            "context_usage": context_usage,
        },
        "model": {
            "requested": requested_model,
            "resolved": result.resolved_model if result else None,
        },
        "response_id": result.response_id if result else None,
        "raw_response": result.raw_response if result else None,
        "usage": result.usage if result else None,
        "output_text": result.output_text if result else None,
        "structured_output": structured_output,
        "latency_ms": round(latency_ms, 3),
        "outcome": "success" if result is not None and error is None else "error",
        "error": _error_details(error) if error else None,
    }


def build_request_turn_event(
    *,
    identifiers: dict[str, Any],
    requested_model: str,
    schema_version: str,
    prompt_version: str,
    attempt_count: int,
    recovery_used: bool,
    latency_ms: float,
    answer_prompt_version: str | None = None,
    request: dict[str, Any] | None = None,
    updated_fields: dict[str, str] | None = None,
    usage: dict[str, Any] | None = None,
    error_family: str | None = None,
) -> dict[str, Any]:
    """Build a compact request event without prompts or raw model responses."""
    event = {
        "event": "request_turn",
        "timestamp": datetime.now(UTC).isoformat(),
        **identifiers,
        "requested_model": requested_model,
        "schema_version": schema_version,
        "prompt_version": prompt_version,
        "answer_prompt_version": answer_prompt_version,
        "attempt_count": attempt_count,
        "recovery_used": recovery_used,
        "latency_ms": round(latency_ms, 3),
        "usage": usage,
        "outcome": "error" if error_family else "success",
    }
    if error_family:
        event["error_family"] = error_family
    if request is not None:
        event.update(
            request=request,
            category=request["category"],
            initial_missing_fields=request["initial_missing_fields"],
            missing_fields=request["missing_fields"],
            updated_fields=updated_fields or {},
        )
    return event


def append_diagnostic(path: Path, event: dict[str, Any]) -> None:
    """Append one event, creating its parent directory when needed."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
    except (OSError, TypeError, ValueError) as exc:
        raise AssistantError(
            "local_logging",
            f"The local diagnostic event could not be written to {path}: {exc}",
            original_error=exc,
        ) from exc
