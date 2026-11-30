"""``uv run acceptance``: run the seven acceptance scenarios against the app.

Start the app and the Dummy case service first, with an empty ``DATA_DIR``
and the same ``.env``, on this machine. Exit code 0 only on GO.
"""

import httpx

from .judge import OpenAIJudge
from .report import grades_line, save_run
from .runner import RunnerSettings, load_suite, run_suite


def main() -> None:
    settings = RunnerSettings.from_env()
    suite = load_suite()
    judge = OpenAIJudge(
        settings.judge_base_url, settings.judge_model, settings.judge_api_key
    )
    print(f"Acceptance suite v{suite['suite_version']} against {settings.app_url}")
    headers = {"Authorization": f"Bearer {settings.case_service_token}"}
    # Uploads return only once the PDF is searchable: allow time for OCR,
    # which takes many minutes in an ARM64 container emulated on x86-64.
    with (
        httpx.Client(base_url=settings.app_url, timeout=7200) as app,
        httpx.Client(
            base_url=settings.case_service_url, headers=headers, timeout=10
        ) as cases,
    ):
        result = run_suite(suite, settings, app, cases, judge)
    folder = save_run(result, settings.secrets())
    for s in result["scenarios"]:
        print(
            f"  {s['id']} {s['outcome']:4}  judge: {grades_line(s['judge'])}  {s['title']}"
        )
    for g in result["gates"]:
        print(f"  {g['name']} {'pass' if g['passed'] else 'FAIL'} {g['detail']}")
    print(f"Release decision: {result['release'].upper()}. Results in {folder}")
    raise SystemExit(0 if result["release"] == "go" else 1)


if __name__ == "__main__":
    main()
