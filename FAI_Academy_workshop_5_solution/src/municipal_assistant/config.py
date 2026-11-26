"""Environment-based settings for the municipal assistant."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


class ConfigurationError(ValueError):
    """Raised when a required setting is missing or invalid."""


OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME", os.getenv("OPENAI_MODEL", "openai/gpt-5-mini"))
PROMPT_VERSION = os.getenv(
    "PROMPT_VERSION", os.getenv("PROMPT_NAME", "municipal_assistant_v7")
)
ROUTING_PROMPT = os.getenv("ROUTING_PROMPT", "triage_route_v1")
CLASSIFICATION_PROMPT = os.getenv("CLASSIFICATION_PROMPT", "triage_classify_v1")
EXTRACTION_PROMPT = os.getenv("EXTRACTION_PROMPT", "triage_extract_v1")
ANSWER_PROMPT = os.getenv("ANSWER_PROMPT", "triage_answer_v1")
CONTEXT_WINDOW_TOKENS = int(os.getenv("CONTEXT_WINDOW_TOKENS", "4096"))
OUTPUT_BUFFER_TOKENS = int(os.getenv("OUTPUT_BUFFER_TOKENS", "400"))
PHOENIX_COLLECTOR_ENDPOINT = os.getenv(
    "PHOENIX_COLLECTOR_ENDPOINT",
    os.getenv("PHOENIX_ENDPOINT", "http://localhost:6006/v1/traces"),
)
PHOENIX_BASE_URL = os.getenv("PHOENIX_BASE_URL", "http://localhost:6006")
PHOENIX_PROJECT_NAME = os.getenv(
    "PHOENIX_PROJECT_NAME",
    os.getenv("PHOENIX_PROJECT", "municipal-front-desk"),
)


def validate_model_configuration() -> None:
    """Require the OpenRouter credentials and endpoint before client creation."""
    if not OPENAI_API_KEY:
        raise ConfigurationError(
            "OPENAI_API_KEY is missing. Copy .env.example to .env and add "
            "your OpenRouter key."
        )
    if not OPENAI_BASE_URL:
        raise ConfigurationError(
            "OPENAI_BASE_URL is missing. Set it to https://openrouter.ai/api/v1 "
            "in .env."
        )


def _diagnostics_path() -> Path | None:
    """Resolve the optional local diagnostic path from the project root."""
    value = os.getenv("DIAGNOSTICS_PATH", "").strip()
    if not value:
        return None

    path = Path(value)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path


DIAGNOSTICS_PATH = _diagnostics_path()
REQUEST_LOG_PATH = PROJECT_ROOT / "diagnostics" / "requests.jsonl"
