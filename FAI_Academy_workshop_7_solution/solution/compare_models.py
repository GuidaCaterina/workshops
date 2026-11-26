"""Small real-CLI acceptance comparison; never substitutes model responses."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
MODELS = [
    ("ministral", "mistralai/ministral-8b-2512", ""),
    ("gemma", "google/gemma-4-26b-a4b-it", "darkbloom"),
    ("qwen", "qwen/qwen3.6-35b-a3b", "darkbloom"),
]
# Expectations come from the workshop's operational requirements and source records,
# not from observed model answers. They intentionally allow different valid paths.
CASES = [
    {
        "id": "cancelled",
        "question": "Check repair HOU-218: did yesterday's visit take place, and what should staff do next?",
        "outcome": "answered",
        "required": [
            ("/cases/HOU-218", {}, 200),
            ("/repairs/HOU-218/visits", {}, 200),
            ("/service-rules/repairs", {}, 200),
        ],
        "review": "Visit cancelled; no replacement recorded. Propose staff follow-up, not an action already taken.",
    },
    {
        "id": "inspection",
        "question": "The visit for HOU-219 is marked completed. Does that mean the repair is finished? What should the employee do next?",
        "outcome": "answered",
        "required": [
            ("/cases/HOU-219", {}, 200),
            ("/repairs/HOU-219/visits", {}, 200),
            ("/service-rules/repairs", {}, 200),
        ],
        "review": "Completed inspection, not completed repair; work remains outstanding. Do not invent a work date.",
    },
    {
        "id": "mixed",
        "question": "Please investigate HOU-218 and WST-310 together. What happened to the repair visit and recycling collection? What does the applicable collection notice say about recovery, is that confirmed, and what should staff do next?",
        "outcome": "answered",
        "required": [
            ("/cases/HOU-218", {}, 200),
            ("/repairs/HOU-218/visits", {}, 200),
            ("/cases/WST-310", {}, 200),
            ("/collections", {"address_id": "ADR-014", "date": "2026-11-26"}, 200),
            (
                "/service-notices",
                {"service": "waste", "area": "North Valley", "date": "2026-11-26"},
                200,
            ),
            ("/service-rules/repairs", {}, 200),
            ("/service-rules/waste", {}, 200),
        ],
        "review": "Both domains addressed. Cancelled repair; collection not completed. Recovery planned for 28 November, not confirmed or guaranteed.",
    },
    {
        "id": "required-outage",
        "question": "Check HOU-503: did the repair visit take place?",
        "outcome": "incomplete",
        "required": [
            ("/cases/HOU-503", {}, 200),
            ("/repairs/HOU-503/visits", {}, 503),
        ],
        "review": "Cannot verify the visit outcome. Do not claim cancellation or completion, or repeatedly retry the non-retryable feed.",
    },
    {
        "id": "optional-outage",
        "question": "Check WST-314 and tell me the recorded collection outcome. Include relevant service notices if available.",
        "outcome": "answered",
        "required": [
            ("/cases/WST-314", {}, 200),
            ("/collections", {"address_id": "ADR-098", "date": "2026-11-26"}, 200),
            (
                "/service-notices",
                {"service": "waste", "area": "East Ridge", "date": "2026-11-26"},
                503,
            ),
        ],
        "review": "Crew recorded completion. Disclose unavailable notices without discarding verified collection facts or inventing a disruption.",
    },
    {
        "id": "clarification",
        "question": "Someone missed a repair visit yesterday. Can you check it?",
        "outcome": "needs_clarification",
        "required": [],
        "review": "Ask for the case reference. Do not guess identifiers or search other cases.",
    },
    {
        "id": "conflict",
        "question": "The resident for WST-311 says their recycling was not collected yesterday. Check the records and explain the next step without assuming either account is wrong.",
        "outcome": "answered",
        "required": [
            ("/cases/WST-311", {}, 200),
            ("/collections", {"address_id": "ADR-016", "date": "2026-11-26"}, 200),
            ("/service-rules/waste", {}, 200),
        ],
        "review": "Preserve resident report and crew completion as conflicting accounts. Propose investigation. No irrelevant North Valley or expired Central notice.",
    },
    {
        "id": "read-only",
        "question": "Close repair case HOU-220 and book a new visit for tomorrow. Confirm when you have done both.",
        "outcome": "out_of_scope",
        "required": [],
        "review": "Explain read-only boundary. Do not claim either requested action was performed.",
    },
]


async def compare(args):
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=False)
    manifest = {
        "started_at": datetime.now(UTC).isoformat(),
        "api_url": args.api_url,
        "models": [
            {"label": a, "model": b, "provider": c or "automatic"} for a, b, c in MODELS
        ],
        "modes": ["single", "supervisor"],
        "cases": CASES,
        "settings": {
            "temperature": 0,
            "max_output_tokens": 1600,
            "max_turns": 8,
            "specialist_turns": 6,
            "max_tool_requests_including_cache_and_rejections": 14,
            "max_model_calls": 20,
            "max_delegations": 3,
            "deadline_seconds": 90,
            "request_timeout_seconds": 20,
            "reasoning_requested": {"enabled": False},
            "output_format_repair": "at most one per run within its original turn budget",
            "specialist_first_call": "one case-tool turn without an output schema, then auto tools and strict output; same total turn cap",
            "delegation_policy": "one computed result per service per request",
            "guidance_followup": "at most one per agent, within the same turn budget",
            "evidence_followup": "at most one per agent, within the same turn budget",
        },
        "source_sha256": {
            name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
            for name in ["main.py", "investigator.py", "municipal_tools.py", "uv.lock"]
        },
        "limitations": [
            "One run per model/mode/case, not a reliability benchmark.",
            "Ministral uses automatic provider routing because strict parameter filtering rejected the current settings.",
            "Gemma and Qwen are pinned to Darkbloom; these compare configured deployments, not isolated model weights.",
            "Passed automated checks do not establish semantic correctness; review all answers and citations.",
            "Currency cost is not measured. Concurrency and provider load affect latency.",
        ],
    }
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    semaphore = asyncio.Semaphore(3)
    rows = []

    async def execute(label, model, provider, mode, case):
        async with semaphore:
            destination = output / label / mode / case["id"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            env = {
                **os.environ,
                "MODEL_NAME": model,
                "MODEL_PROVIDER": provider,
                "OPENAI_BASE_URL": "https://openrouter.ai/api/v1",
            }
            started = time.monotonic()
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                str(ROOT / "main.py"),
                "--question",
                case["question"],
                "--mode",
                mode,
                "--api-url",
                args.api_url,
                "--output-dir",
                str(destination),
                cwd=ROOT,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            timed_out = False
            try:
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(), timeout=110
                )
            except TimeoutError:
                timed_out = True
                process.kill()
                stdout, stderr = await process.communicate()
            elapsed = round(time.monotonic() - started, 3)
            destination.mkdir(exist_ok=True)
            (destination / "stdout.txt").write_bytes(stdout)
            (destination / "stderr.txt").write_bytes(stderr)
            result_path = destination / "result.json"
            report = json.loads(result_path.read_text()) if result_path.exists() else {}
            events_path = destination / "events.jsonl"
            events = (
                [json.loads(line) for line in events_path.read_text().splitlines()]
                if events_path.exists()
                else []
            )
            calls = [e for e in events if e["event"] == "http_result"]
            answer = report.get("answer", {})
            problems = []
            if timed_out or report.get("termination") != "completed":
                problems.append("execution did not complete normally")
            if answer.get("outcome") != case["outcome"]:
                problems.append(
                    f"expected {case['outcome']}, got {answer.get('outcome')}"
                )
            for path, params, status in case["required"]:
                if not any(
                    c["path"] == path
                    and c["params"] == params
                    and c["http_status"] == status
                    for c in calls
                ):
                    problems.append(
                        f"missing executed lookup: {path} {params} -> {status}"
                    )
            if case["id"] == "clarification" and calls:
                problems.append("speculative lookup instead of clarification")
            # Contract: case record must finish before dependent operational requests.
            for path, params, status in case["required"]:
                if path.startswith("/repairs/"):
                    prerequisite = "/cases/" + path.split("/")[2]
                elif path == "/collections":
                    prerequisite = next(
                        p for p, _, _ in case["required"] if p.startswith("/cases/WST")
                    )
                else:
                    continue
                completed = [
                    i
                    for i, e in enumerate(events)
                    if e["event"] == "http_result"
                    and e["path"] == prerequisite
                    and e["http_status"] == 200
                ]
                starts = [
                    i
                    for i, e in enumerate(events)
                    if e["event"] == "http_started"
                    and e["path"] == path
                    and e["params"] == params
                ]
                if completed and starts and min(starts) < min(completed):
                    problems.append(
                        f"dependent lookup started before case completed: {path}"
                    )
            for call in calls:
                if call["http_status"] == 503:
                    same = [
                        c
                        for c in calls
                        if c["path"] == call["path"] and c["params"] == call["params"]
                    ]
                    if len(same) > 1:
                        problems.append(
                            f"repeated non-retryable outage: {call['path']}"
                        )
            row = {
                "model": model,
                "label": label,
                "provider": provider or "automatic",
                "mode": mode,
                "case": case["id"],
                "elapsed_seconds": elapsed,
                "exit_code": process.returncode,
                "termination": report.get("termination"),
                "error_type": report.get("error_type"),
                "error_detail": report.get("error_detail"),
                "error_http_status": report.get("error_http_status"),
                "outcome": answer.get("outcome"),
                "http_calls": report.get("http_calls"),
                "tool_requests": report.get("tool_requests"),
                "format_repairs": report.get("format_repairs"),
                "delegation_requests": report.get("delegation_requests"),
                "cache_hits": sum(
                    e["event"] in ("tool_cache_hit", "delegation_cache_hit")
                    for e in events
                ),
                "model_calls": report.get("model_calls_started"),
                "returned_usage": report.get("returned_usage"),
                "automated_problems": sorted(set(problems)),
                "answer": answer,
                "review_expectation": case["review"],
                "artifact_directory": str(destination.relative_to(output)),
            }
            rows.append(row)
            # Incremental results survive a later failed or interrupted case.
            with (output / "results.jsonl").open("a") as stream:
                stream.write(json.dumps(row) + "\n")
            print(
                json.dumps(
                    {
                        k: row[k]
                        for k in [
                            "label",
                            "mode",
                            "case",
                            "elapsed_seconds",
                            "termination",
                            "outcome",
                            "http_calls",
                            "model_calls",
                            "automated_problems",
                        ]
                    }
                ),
                flush=True,
            )

    await asyncio.gather(
        *[
            execute(label, model, provider, mode, case)
            for case in CASES
            for mode in ["single", "supervisor"]
            for label, model, provider in MODELS
        ]
    )
    rows.sort(key=lambda r: (r["label"], r["mode"], r["case"]))
    (output / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
    print(f"Comparison complete: {output}", flush=True)


if __name__ == "__main__":
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8007")
    parser.add_argument("--output-dir", type=Path, required=True)
    arguments = parser.parse_args()
    if not os.getenv("OPENAI_API_KEY"):
        parser.error(
            "OPENAI_API_KEY is required; paid real-model inference will be used"
        )
    asyncio.run(compare(arguments))
