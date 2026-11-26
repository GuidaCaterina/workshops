"""Shared in-memory tracing setup for the test suite."""

import pytest
from openinference.instrumentation.openai import OpenAIInstrumentor
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)


def pytest_addoption(parser: pytest.Parser) -> None:
    """Require an explicit flag before running billable model calls."""
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="run live model tests that may incur OpenRouter charges",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Skip live tests unless the caller explicitly opts in."""
    if config.getoption("--run-live"):
        return
    skip_live = pytest.mark.skip(reason="live model calls require --run-live")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip_live)


@pytest.fixture(scope="session", autouse=True)
def span_exporter() -> InMemorySpanExporter:
    """Capture spans synchronously without requiring a Phoenix process."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    OpenAIInstrumentor().instrument(tracer_provider=provider)
    return exporter
