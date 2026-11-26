"""OpenAI-compatible Responses API boundary for the municipal assistant."""

from dataclasses import dataclass
from typing import Any, cast

from openai import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    OpenAI,
    RateLimitError,
)

from .config import MODEL_NAME, validate_model_configuration

_default_client_instance: OpenAI | None = None
JSON_MODE_INSTRUCTION = "Return a valid json object."


def uses_json_mode(instructions: str) -> bool:
    """Whether the prompt requires a JSON object response."""
    return "json object" in instructions.lower()


@dataclass(frozen=True)
class ModelCallResult:
    """Text and SDK metadata returned by one successful model call."""

    output_text: str
    resolved_model: str | None
    response_id: str | None
    raw_response: Any
    usage: Any


class AssistantError(RuntimeError):
    """A typed, user-readable model-call or diagnostics failure."""

    def __init__(
        self,
        family: str,
        message: str,
        *,
        original_error: Exception | None = None,
    ) -> None:
        super().__init__(message)
        self.family = family
        self.original_error = original_error


def _default_client() -> OpenAI:
    """Create the default client on first use and reuse it for later calls."""
    global _default_client_instance

    validate_model_configuration()
    if _default_client_instance is None:
        _default_client_instance = OpenAI()
    return _default_client_instance


def error_message(exc: Exception) -> tuple[str, str]:
    """Translate expected OpenAI SDK errors into readable messages."""
    if isinstance(exc, AuthenticationError):
        return "authentication", "Authentication failed. Check your OpenRouter API key."
    if isinstance(exc, RateLimitError):
        return "rate_limit", "The API rate or quota limit was reached. Wait and retry."
    if isinstance(exc, (APITimeoutError, APIConnectionError)):
        return (
            "connection_or_timeout",
            "OpenRouter could not be reached. Check network, proxy, DNS, and firewall settings.",
        )
    if isinstance(exc, BadRequestError):
        return "malformed_request", f"OpenRouter rejected the request: {exc}"
    if isinstance(exc, APIError):
        return "api_error", f"The model API request failed: {exc}"
    return "unexpected", f"Unexpected model-call failure: {exc}"


def _model_dump(value: Any) -> Any:
    """Convert SDK models into JSON-compatible diagnostic data."""
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def _request_options(
    instructions: str,
    user_input: str | list[dict[str, str]],
) -> dict[str, Any]:
    """Add JSON mode only when the prompt requests a JSON object."""
    if not uses_json_mode(instructions):
        return {"input": cast(Any, user_input)}

    messages = (
        [{"role": "user", "content": user_input}]
        if isinstance(user_input, str)
        else list(user_input)
    )
    return {
        "input": cast(
            Any,
            [
                {"role": "developer", "content": JSON_MODE_INSTRUCTION},
                *messages,
            ],
        ),
        "text": {"format": {"type": "json_object"}},
    }


def call_model(
    instructions: str,
    user_input: str | list[dict[str, str]],
    api_client: Any = None,
    *,
    allow_empty: bool = False,
    max_output_tokens: int | None = None,
) -> ModelCallResult:
    """Send one request and return its text with diagnostic metadata."""
    selected_client = api_client if api_client is not None else _default_client()

    try:
        response = selected_client.responses.create(
            model=MODEL_NAME,
            instructions=instructions,
            **_request_options(instructions, user_input),
            **({"max_output_tokens": max_output_tokens} if max_output_tokens else {}),
        )
    except AssistantError:
        raise
    except Exception as exc:
        family, message = error_message(exc)
        raise AssistantError(
            family,
            message,
            original_error=exc,
        ) from exc

    if max_output_tokens and getattr(response, "status", None) == "incomplete":
        raise AssistantError("incomplete_response", "Incomplete response: increase the output budget (RAG_OUTPUT_TOKENS in phase 4) and check the context.")
    answer = response.output_text.strip()
    if not answer:
        raw = _model_dump(response)
        if isinstance(raw, dict) and any(
            content.get("type") == "refusal"
            for item in raw.get("output", [])
            if isinstance(item, dict)
            for content in item.get("content", [])
            if isinstance(content, dict)
        ):
            raise AssistantError("refusal", "The model refused the request.")
        if not allow_empty:
            raise AssistantError(
                "malformed_response",
                "The API response contained no usable text. Inspect the Phoenix trace.",
            )

    return ModelCallResult(
        output_text=answer,
        resolved_model=getattr(response, "model", None),
        response_id=getattr(response, "id", None),
        raw_response=_model_dump(response),
        usage=_model_dump(getattr(response, "usage", None)),
    )
