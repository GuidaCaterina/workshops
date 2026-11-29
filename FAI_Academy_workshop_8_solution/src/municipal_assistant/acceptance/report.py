"""Save one execution in a new ``acceptance/results/<execution_id>/`` folder.

``configuration.json`` (endpoints and models, no secrets), ``results.json``
(every check, turn, grade and metric), ``report.md`` (gates, scenarios,
judge reasons, load and timings) and ``evidence/`` (per scenario: the judge
input, the event log entries, and a transcript in ``transcripts.md``).
Configured tokens and keys are redacted from every file.
"""

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..config import PROJECT_ROOT
from .judge import RUBRIC
from .runner import evidence

RESULTS_DIR = PROJECT_ROOT / "acceptance" / "results"
DIMENSIONS = ("correctness", "completeness", "citation_support")


def save_run(
    result: dict[str, Any], secrets: list[str], results_dir: Path = RESULTS_DIR
) -> Path:
    folder = results_dir / time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    folder.mkdir(parents=True)

    def write(name: str, text: str) -> None:
        for secret in secrets:
            text = text.replace(secret, "[redacted]")
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")

    def dump(data: Any) -> str:
        return json.dumps(data, ensure_ascii=False, indent=2, default=asdict) + "\n"

    write(
        "configuration.json",
        dump({**result["configuration"], "suite_version": result["suite_version"]}),
    )
    write("results.json", dump(result))
    write("report.md", report(result, folder.name))
    write(
        "evidence/transcripts.md", "\n".join(transcript(s) for s in result["scenarios"])
    )
    for s in result["scenarios"]:
        write(
            f"evidence/{s['id']}.json",
            dump({**evidence(s), "event_log": [t["event"] for t in s["turns"]]}),
        )
    return folder


def grades_line(grades: Any) -> str:
    if grades is None:
        return "not graded"
    return ", ".join(f"{d} {getattr(grades, d).level}" for d in DIMENSIONS)


def report(result: dict[str, Any], execution_id: str) -> str:
    m = result["metrics"]
    lines = [
        f"# Acceptance run {execution_id}",
        "",
        f"Release decision: **{result['release'].upper()}**. A failed gate, scenario or judge "
        "`fail` is a no-go and is never offset by the other results.",
        "",
        "| Gate | Condition | Result | Detail |",
        "| --- | --- | --- | --- |",
        *[
            f"| {g['name']} | {g['title']} | {'pass' if g['passed'] else '**FAIL**'} | {g['detail']} |"
            for g in result["gates"]
        ],
        "",
        "| Scenario | Title | Runner checks | Judge |",
        "| --- | --- | --- | --- |",
        *[
            f"| {s['id']} v{s['version']} | {s['title']} | {s['outcome']} | {grades_line(s['judge'])} |"
            for s in result["scenarios"]
        ],
        "",
        "## Failed checks, errors and disagreements",
        "",
    ]
    checks = [(s["id"], c) for s in result["scenarios"] for c in s["checks"]] + [
        ("suite", c) for c in result["suite_checks"]
    ]
    lines += [
        f"- {sid}: {c['name']} ({c['detail']})" for sid, c in checks if not c["passed"]
    ]
    lines += [f"- {e}" for e in m["errors"]]
    lines += [f"- Disagreement: {d}" for d in result["disagreements"]]
    lines += ["", "## Judge reasons", ""]
    for s in result["scenarios"]:
        if s["judge"]:
            lines += [
                f"- {s['id']} {d} `{getattr(s['judge'], d).level}`: {getattr(s['judge'], d).reason}"
                for d in DIMENSIONS
            ]
    lines += [
        "",
        "With seven scenarios the judge is an initial check, not a robust calibration.",
        "",
        "## Configuration (no secrets)",
        "",
        *[f"- {k}: `{v}`" for k, v in result["configuration"].items()],
        f"- suite version: `{result['suite_version']}`",
        "",
        "## Load, requests and timings",
        "",
        f"- PDFs {m['documents_uploaded']}, pages {m['pages_processed']}, chunks {m['chunks_indexed']}, "
        f"chat messages {m['chat_messages']}",
        f"- Model calls {m['model_calls']}, search embedding calls {m['search_embedding_calls']}, "
        f"judge calls {m['judge_calls']}",
        f"- Case service calls by the app: reads {m['app_case_service_reads']}, writes "
        f"{m['app_case_service_writes']}; reads by the runner {m['runner_case_service_reads']}",
        f"- Chat seconds: total {sum(m['chat_seconds']):.1f}, max {max(m['chat_seconds'], default=0)}",
        f"- Ingestion seconds: {m['ingestion_seconds']}",
        f"- Judge seconds: total {sum(m['judge_seconds']):.1f}",
        "",
        "## Rubric",
        "",
        "```text",
        RUBRIC.rstrip(),
        "```",
        "",
    ]
    return "\n".join(lines)


def transcript(scenario: dict[str, Any]) -> str:
    lines = [f"## {scenario['id']}: {scenario['title']} ({scenario['outcome']})", ""]
    for t in scenario["turns"]:
        lines += [
            f"Session `{t['session_id']}`, turn {t['turn']}, HTTP {t['status']}, {t['seconds']} s",
            "",
            f"**Staff:** {t['message']}",
            "",
            "**Assistant:**",
            "",
            *[f"> {line}" for line in t["reply"].splitlines()],
            "",
            f"Citations: `{json.dumps(t['citations'])}`",
            "",
        ]
    return "\n".join(lines)
