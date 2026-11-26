"""Live test for the configured OpenRouter model boundary."""

from municipal_assistant.client import call_model


def test_model_connection() -> None:
    """The configured OpenRouter model returns non-empty text."""
    result = call_model(
        instructions="Respond with one short word.",
        user_input="Confirm that the connection works.",
    )

    assert result.output_text
