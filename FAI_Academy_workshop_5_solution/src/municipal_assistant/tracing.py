"""Phoenix and OpenTelemetry setup for the municipal assistant."""

import json
from typing import Any

from opentelemetry import trace

from .config import PHOENIX_COLLECTOR_ENDPOINT, PHOENIX_PROJECT_NAME


def setup_tracing() -> None:
    """Configure Phoenix export and instrument the OpenAI client."""
    from openinference.instrumentation.openai import OpenAIInstrumentor
    from phoenix.otel import register

    tracer_provider = register(
        project_name=PHOENIX_PROJECT_NAME,
        endpoint=PHOENIX_COLLECTOR_ENDPOINT,
    )
    OpenAIInstrumentor().instrument(tracer_provider=tracer_provider)


def get_tracer(name: str) -> trace.Tracer:
    """Return a tracer for manual application spans."""
    return trace.get_tracer(name)


def trace_model_attempt(
    event: dict[str, Any],
    raw_output: str | None = None,
    structured_output: Any = None,
) -> None:
    """Attach each attempt, including invalid output, to the request span."""
    attributes = {
        "municipal.stage": event["stage"],
        "municipal.attempt": event["attempt"],
        "municipal.valid": event["valid"],
        "municipal.errors": json.dumps(event["errors"], ensure_ascii=False),
    }
    if raw_output is not None:
        attributes["municipal.model_output"] = raw_output
    if structured_output is not None:
        value = (
            structured_output.model_dump()
            if hasattr(structured_output, "model_dump")
            else structured_output
        )
        attributes["municipal.structured_output"] = json.dumps(
            value, ensure_ascii=False, default=str
        )
    if "error_family" in event:
        attributes["municipal.error_family"] = event["error_family"]
    trace.get_current_span().add_event("municipal.model_attempt", attributes)


def trace_request_record(
    span: trace.Span, record: Any, updated_fields: dict[str, str]
) -> None:
    """Attach the accepted request and its turn-level changes."""
    span.set_attribute("municipal.category", record.category)
    span.set_attribute(
        "municipal.initial_missing_fields", list(record.initial_missing_fields)
    )
    span.set_attribute("municipal.missing_fields", list(record.missing_fields))
    span.set_attribute(
        "municipal.updated_fields", json.dumps(updated_fields, ensure_ascii=False)
    )
    span.set_attribute("municipal.request_record", record.model_dump_json())
