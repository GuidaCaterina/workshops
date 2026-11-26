"""Phoenix and OpenTelemetry setup for the municipal assistant."""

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
