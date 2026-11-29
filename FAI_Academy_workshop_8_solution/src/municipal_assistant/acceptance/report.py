"""The artefacts of one execution, in a new folder, without secrets.

``results/<execution_id>/`` holds ``configuration.json`` (endpoints, models
and providers, no tokens or keys), ``results.json`` (every check, turn,
grade and metric), ``report.md`` (gates first, then scenarios, grades,
timings and load) and ``evidence/`` (one transcript and one data file per
scenario, including the Case service data before, while pending and after
each write, and the event log entries). Every file is scrubbed of the
configured secrets before it is written.
"""

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .judge import RUBRIC, Grades
from .runner import ScenarioResult, SuiteResult, evidence

DIMENSIONS = [
    ("correctness", "Correctness"),
    ("completeness", "Completeness"),
    ("citation_support", "Citation support"),
]


def save_run(result: SuiteResult) -> Path:
    settings = result.settings
    folder = _new_folder(settings.results_dir)

    def write(relative: str, text: str) -> None:
        for secret in settings.secrets:
            text = text.replace(secret, "[redacted]")
        path = folder / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    configuration = {
        **settings.public(),
        "suite_version": result.suite_version,
        "scenario_versions": {s.scenario_id: s.version for s in result.scenarios},
        "started": result.started,
    }
    write("configuration.json", _json(configuration))
    write("results.json", _json(_results(result, configuration)))
    write("report.md", _report(result, folder.name))
    for scenario in result.scenarios:
        data = {
            **evidence(scenario),
            "event_log_entries": [t.event for t in scenario.turns],
        }
        write(f"evidence/{scenario.scenario_id}.json", _json(data))
        write(f"evidence/{scenario.scenario_id}.md", _transcript(scenario))
    return folder


def grade_summary(grades: Grades | None) -> str:
    """One line of levels, e.g. ``correctness pass, completeness pass, ...``."""
    if grades is None:
        return "not graded"
    return ", ".join(
        f"{label.lower()} {getattr(grades, key).level}" for key, label in DIMENSIONS
    )


def passed_label(passed: bool) -> str:
    return "pass" if passed else "FAIL"


def _new_folder(results_dir: Path) -> Path:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    folder = results_dir / stamp
    suffix = 0
    while folder.exists():
        suffix += 1
        folder = results_dir / f"{stamp}-{suffix}"
    folder.mkdir(parents=True)
    return folder


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def _results(result: SuiteResult, configuration: dict[str, Any]) -> dict[str, Any]:
    return {
        "configuration": configuration,
        "release": result.release,
        "gates": [asdict(g) for g in result.gates],
        "scenarios": [
            {
                "id": s.scenario_id,
                "version": s.version,
                "title": s.title,
                "outcome": s.outcome,
                "not_run": s.not_run,
                "error": s.error,
                "seconds": s.seconds,
                "checks": [asdict(check) for check in s.checks],
                "turns": [
                    {
                        "session_id": t.session_id,
                        "turn": t.turn,
                        "message": t.message,
                        "status": t.status,
                        "reply": t.reply,
                        "citations": t.citations,
                        "seconds": t.seconds,
                    }
                    for t in s.turns
                ],
                "uploads": s.uploads,
                "judge": asdict(s.grades) if s.grades else None,
                "judge_error": s.judge_error,
                "judge_seconds": s.judge_seconds,
            }
            for s in result.scenarios
        ],
        "suite_checks": [asdict(check) for check in result.suite_checks],
        "disagreements": result.disagreements,
        "metrics": result.metrics,
    }


def _report(result: SuiteResult, execution_id: str) -> str:
    m = result.metrics
    lines = [
        f"# Acceptance run {execution_id}",
        "",
        f"Release decision: **{result.release.upper()}**. A failed gate, scenario "
        "or judge `fail` is a no-go and is never offset by the other results.",
        "",
        "## Release gates",
        "",
        "| Gate | Condition | Result | Detail |",
        "| --- | --- | --- | --- |",
        *[
            f"| {g.name} | {g.title} | {_bold_fail(passed_label(g.passed))} | "
            f"{_cell(g.detail)} |"
            for g in result.gates
        ],
        "",
        "## Scenarios",
        "",
        "| Scenario | Version | Title | Runner checks | "
        + " | ".join(label for _, label in DIMENSIONS)
        + " |",
        "| --- | --- | --- | --- | --- | --- | --- |",
        *[
            f"| {s.scenario_id} | {s.version} | {s.title} | {s.outcome} | "
            + " | ".join(_level(s, key) for key, _ in DIMENSIONS)
            + " |"
            for s in result.scenarios
        ],
        "",
    ]
    checks = [(s.scenario_id, c) for s in result.scenarios for c in s.checks]
    checks += [("suite", c) for c in result.suite_checks]
    failed = [
        f"- {sid}: {c.name}{f' ({c.detail})' if c.detail else ''}"
        for sid, c in checks
        if not c.passed
    ]
    failed += [
        f"- {s.scenario_id}: {s.error or s.not_run}"
        for s in result.scenarios
        if s.error or s.not_run
    ]
    if failed:
        lines += ["### Failed checks and errors", "", *failed, ""]
    lines += ["### Judge disagreements with the runner", ""]
    lines += [f"- {d}" for d in result.disagreements] or ["- None."]
    lines += ["", "## Judge reasons", ""]
    for s in result.scenarios:
        lines += [f"### {s.scenario_id}", "", *_grade_lines(s), ""]
    lines += [
        "With seven scenarios the judge is an initial check, not a statistically "
        "robust calibration.",
        "",
        "## Configuration (no secrets)",
        "",
        *[f"- {k}: `{v}`" for k, v in result.settings.public().items()],
        f"- suite version: `{result.suite_version}`",
        "",
        "## Load, requests and errors",
        "",
        f"- PDFs uploaded: {m['documents_uploaded']}, pages processed: "
        f"{m['pages_processed']}, chunks indexed: {m['chunks_indexed']}",
        f"- Chat messages: {m['chat_messages']}",
        f"- Model calls (generation): {m['model_calls']}",
        "- Embedding calls: ingestion "
        f"{m['embedding_calls']['ingestion_from_chunk_count']} (from the chunk "
        f"count, batches of 16), search {m['embedding_calls']['search']}",
        f"- Judge calls: {m['judge_calls']} (retries included)",
        "- Case service calls by the app: reads "
        f"{m['app_case_service_calls']['reads']}, writes "
        f"{m['app_case_service_calls']['writes']}",
        f"- Requests by the runner: {m['runner_requests']}",
        f"- Errors: {len(m['errors'])} (AC-07 expects a 503 from the Case service)",
        *[f"  - {_cell(e)}" for e in m["errors"]],
        "",
        "## Timings (seconds)",
        "",
        "| Measure | Count | Total | Min | Median | Max |",
        "| --- | --- | --- | --- | --- | --- |",
        *[
            _timing(name, m["timings_seconds"][key])
            for name, key in (
                ("Chat (HTTP round trip)", "chat"),
                ("Chat (app side)", "chat_app_side"),
                ("Ingestion (HTTP round trip)", "ingestion"),
                ("Ingestion (app side)", "ingestion_app_side"),
                ("Judge", "judge"),
            )
        ],
        "",
        "## Evidence",
        "",
        *[
            f"- [{s.scenario_id} transcript](evidence/{s.scenario_id}.md), "
            f"[data](evidence/{s.scenario_id}.json)"
            for s in result.scenarios
        ],
        "",
        "## Rubric",
        "",
        "```text",
        RUBRIC.rstrip(),
        "```",
        "",
    ]
    return "\n".join(lines)


def _grade_lines(scenario: ScenarioResult) -> list[str]:
    if scenario.grades is None:
        reason = scenario.judge_error or scenario.not_run or "no grades"
        return [f"- not graded: {reason}"]
    lines = []
    for key, label in DIMENSIONS:
        grade = getattr(scenario.grades, key)
        lines.append(f"- {label} `{grade.level}`: {grade.reason}")
    return lines


def _bold_fail(text: str) -> str:
    return f"**{text}**" if text.lower() == "fail" else text


def _level(scenario: ScenarioResult, dimension: str) -> str:
    if scenario.grades is None:
        return "not graded"
    return _bold_fail(getattr(scenario.grades, dimension).level)


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _timing(name: str, summary: dict[str, Any]) -> str:
    if not summary.get("count"):
        return f"| {name} | 0 | | | | |"
    return (
        f"| {name} | {summary['count']} | {summary['total']} | {summary['min']} | "
        f"{summary['median']} | {summary['max']} |"
    )


def _transcript(scenario: ScenarioResult) -> str:
    lines = [
        f"# {scenario.scenario_id} v{scenario.version}: {scenario.title}",
        "",
        f"Outcome of the runner's checks: **{scenario.outcome}**",
        "",
    ]
    for upload in scenario.uploads:
        lines += [
            f"Upload `{upload['filename']}`: HTTP {upload['status_code']}, "
            f"`{upload['status']}`, document `{upload['document_id']}`, "
            f"{upload['pages']} pages, {upload['seconds']} s",
            "",
        ]
    for turn in scenario.turns:
        lines += [
            f"## Session `{turn.session_id}`, turn {turn.turn} "
            f"({turn.seconds} s, HTTP {turn.status})",
            "",
            "**Staff:**",
            "",
            _quote(turn.message),
            "",
            "**Assistant:**",
            "",
            _quote(turn.reply),
            "",
            f"Citations: `{json.dumps(turn.citations)}`",
            "",
        ]
    lines += ["## Checks", ""]
    lines += [
        f"- [{'x' if c.passed else ' '}] {c.name}"
        f"{f' [{c.gate}]' if c.gate else ''}"
        f"{f' ({c.detail})' if c.detail and not c.passed else ''}"
        for c in scenario.checks
    ]
    lines += ["", "## Judge", "", *_grade_lines(scenario)]
    return "\n".join(lines) + "\n"


def _quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines()) or ">"
