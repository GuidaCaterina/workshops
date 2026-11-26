"""Live smoke tests for the municipal assistant's critical path."""

import json
from pathlib import Path

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from municipal_assistant.assistant import answer_question
from municipal_assistant.config import OPENAI_API_KEY

SMOKE_INPUTS: list[str] = json.loads(
    (Path(__file__).parent / "smoke_inputs.json").read_text(encoding="utf-8")
)

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not OPENAI_API_KEY,
        reason="live test requires OPENAI_API_KEY",
    ),
]


@pytest.mark.parametrize("query", SMOKE_INPUTS)
def test_live_municipal_question_returns_non_empty_text(query: str) -> None:
    """The live application returns usable answer text for every fixed input."""
    answer = answer_question(query)

    assert answer


def test_answer_question_emits_application_span(
    span_exporter: InMemorySpanExporter,
) -> None:
    """The application creates its documented parent span."""
    span_exporter.clear()
    answer_question("How do I report a missed rubbish collection?")

    span_names = [span.name for span in span_exporter.get_finished_spans()]
    assert "municipal_front_desk.request" in span_names
