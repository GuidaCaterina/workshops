"""Command-line entry point for the local Workshop 3 evaluation."""

import json
import sys

from ..client import AssistantError
from ..config import (
    ConfigurationError,
    validate_model_configuration,
)
from .runner import run_evaluation
from .scorers import extraction_fields_match, urgency_level_matches
from .task import LEGACY_EVAL_PROMPT_VERSION, run_task

EVALUATORS = {
    "information_extraction": {
        "fields_match": extraction_fields_match,
    },
    "urgency_assessment": {
        "level_match": urgency_level_matches,
    },
}


def main() -> int:
    """Run the golden set and print its complete JSON result."""
    try:
        validate_model_configuration()
        result = run_evaluation(
            task=run_task,
            evaluators=EVALUATORS,
            prompt_version=LEGACY_EVAL_PROMPT_VERSION,
        )
    except (ConfigurationError, AssistantError) as exc:
        family = getattr(exc, "family", "configuration")
        print(f"Error [{family}]: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1
