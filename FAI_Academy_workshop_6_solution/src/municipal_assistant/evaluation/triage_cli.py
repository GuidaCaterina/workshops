"""Command-line entry point for local v7 evaluation."""

import argparse
import json
import sys
from pathlib import Path

from ..client import AssistantError
from ..config import ConfigurationError
from .interaction_eval import evaluate


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate v7 request triage locally.")
    parser.add_argument("--live", action="store_true", help="call the configured model")
    parser.add_argument("--output", type=Path, help="write JSON here instead of stdout")
    args = parser.parse_args()
    try:
        report = evaluate(offline=not args.live)
        output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output is None:
            print(output, end="")
        else:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(output, encoding="utf-8")
    except (AssistantError, ConfigurationError, OSError, ValueError) as exc:
        print(f"Evaluation error: {exc}", file=sys.stderr)
        return 2
    return 0 if args.live or report["passed"] else 1
