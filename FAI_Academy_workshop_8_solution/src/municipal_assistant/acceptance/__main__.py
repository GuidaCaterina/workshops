"""``uv run acceptance``: the one command that runs the seven acceptance scenarios.

Start the app (and, in development, the Dummy case service) first, with an
empty ``DATA_DIR`` and ``QDRANT_PATH``, on the same machine and with the
same ``.env``. Exit code 0 only on GO: every scenario passes, every gate holds and the
judge gives no ``fail``.
"""

import argparse
from dataclasses import replace
from pathlib import Path

import httpx

from .judge import OpenAIJudge
from .report import grade_summary, passed_label, save_run
from .runner import RunnerSettings, run_suite
from .suite import SUITE_PATH, load_suite

UPLOAD_TIMEOUT = 900  # OCR and embeddings of a PDF, synchronously.
CHAT_TIMEOUT = 300


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app-url", help="overrides ACCEPTANCE_APP_URL")
    parser.add_argument(
        "--cases", default=str(SUITE_PATH), help="versioned scenario file"
    )
    args = parser.parse_args()

    settings = RunnerSettings.from_env()
    if args.app_url:
        settings = replace(settings, app_url=args.app_url)
    suite = load_suite(Path(args.cases))
    judge = OpenAIJudge(
        settings.judge_base_url, settings.judge_model, settings.judge_api_key
    )
    print(
        f"Acceptance suite v{suite.version} against {settings.app_url} ({settings.environment})"
    )
    try:
        with (
            httpx.Client(
                base_url=settings.app_url,
                timeout=httpx.Timeout(CHAT_TIMEOUT, read=UPLOAD_TIMEOUT),
            ) as app,
            httpx.Client(
                base_url=settings.case_service_url,
                headers={"Authorization": f"Bearer {settings.case_service_token}"},
                timeout=10,
            ) as case_service,
        ):
            app.get("/health").raise_for_status()
            result = run_suite(suite, settings, app, case_service, judge)
    finally:
        judge.close()
    folder = save_run(result)

    for scenario in result.scenarios:
        grades = (
            grade_summary(scenario.grades)
            if scenario.grades
            else f"not graded ({scenario.judge_error or scenario.not_run})"
        )
        print(
            f"  {scenario.scenario_id} v{scenario.version} {scenario.outcome:8} "
            f"{grades}  {scenario.title}"
        )
    for gate in result.gates:
        print(f"  {gate.name} {passed_label(gate.passed)}: {gate.detail}")
    print(f"Release decision: {result.release.upper()}. Results in {folder}")
    raise SystemExit(0 if result.release == "go" else 1)


if __name__ == "__main__":
    main()
