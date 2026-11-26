"""Command-line interface for the Municipal Front-Desk Assistant."""

import argparse
import sys

from .assistant import answer_question
from .client import AssistantError
from .config import ConfigurationError
from .tracing import setup_tracing


def main() -> int:
    """Parse one municipal question, run the application, and print its answer."""
    parser = argparse.ArgumentParser(
        description="Ask one question of the Municipal Front-Desk Assistant."
    )
    parser.add_argument("query", nargs="+", help="municipal service-desk question")
    parser.add_argument("--request-id", help="identifier included in diagnostics")
    parser.add_argument(
        "--no-tracing",
        action="store_true",
        help="do not export Phoenix traces",
    )
    args = parser.parse_args()

    try:
        if not args.no_tracing:
            setup_tracing()
        answer = answer_question(" ".join(args.query), args.request_id)
    except (ConfigurationError, AssistantError) as exc:
        family = getattr(exc, "family", "configuration")
        print(f"Error [{family}]: {exc}", file=sys.stderr)
        return 2

    print(answer)
    return 0
