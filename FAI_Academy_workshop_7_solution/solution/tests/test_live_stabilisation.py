"""Real CLI regressions for observed format, delegation and budget failures."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("LIVE_MODEL_TESTS") != "1",
        reason="Real model calls require explicit paid opt-in",
    ),
]


@pytest.mark.parametrize(
    "case,model,mode,question,expected,extra",
    [
        (
            "no-fabricated-calls",
            "qwen/qwen3.6-35b-a3b",
            "single",
            "Check repair HOU-218: did yesterday's visit take place, and what should staff do next?",
            "answered",
            [],
        ),
        (
            "provider-tool-choice",
            "mistralai/ministral-8b-2512",
            "supervisor",
            "Check repair HOU-218: did yesterday's visit take place, and what should staff do next?",
            "answered",
            [],
        ),
        (
            "mixed",
            "google/gemma-4-26b-a4b-it",
            "single",
            "Please investigate HOU-218 and WST-310 together. What happened to the repair visit and recycling collection? What does the applicable collection notice say about recovery, is that confirmed, and what should staff do next?",
            "answered",
            [],
        ),
        (
            "clarification",
            "qwen/qwen3.6-35b-a3b",
            "supervisor",
            "Someone missed a repair visit yesterday. Can you check it?",
            "needs_clarification",
            [],
        ),
        (
            "specialist-evidence",
            "qwen/qwen3.6-35b-a3b",
            "supervisor",
            "Check HOU-503: did the repair visit take place?",
            "incomplete",
            [],
        ),
        (
            "budget",
            "google/gemma-4-26b-a4b-it",
            "supervisor",
            "Investigate HOU-218 and WST-310 together and report both outcomes.",
            "incomplete",
            ["--max-delegations", "1"],
        ),
    ],
)
def test_stabilised_cli(
    api_url, tmp_path, case, model, mode, question, expected, extra
):
    destination = tmp_path / "run"
    process = subprocess.run(
        [
            sys.executable,
            "main.py",
            "--api-url",
            api_url,
            "--mode",
            mode,
            "--question",
            question,
            "--output-dir",
            str(destination),
            *extra,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=150,
        env={
            **os.environ,
            "MODEL_NAME": model,
            "MODEL_PROVIDER": "" if model.startswith("mistralai/") else "darkbloom",
            "OPENAI_BASE_URL": "https://openrouter.ai/api/v1",
        },
    )
    assert process.returncode in (0, 1), process.stderr
    report = json.loads((destination / "result.json").read_text())
    events = [
        json.loads(line)
        for line in (destination / "events.jsonl").read_text().splitlines()
    ]
    # Nothing returned to the coordinator may cite nonexistent specialist observations.
    observed = set()
    for event in events:
        if event["event"] == "http_result":
            observed.add(event["evidence_id"])
        if event["event"] == "delegation_completed":
            for fact in event["answer"]["facts"]:
                assert set(fact["evidence_ids"]) <= observed, (
                    "Unvalidated specialist claims reached the coordinator"
                )
    assert report["answer"]["outcome"] == expected
    if case == "budget":
        assert report["termination"] == "budget_limit", report
        assert report["delegations"] <= 1
    else:
        assert report["termination"] == "completed", report
    calls = [e for e in events if e["event"] == "http_result"]
    if case == "clarification":
        assert not calls
    elif case == "mixed":
        assert {
            "/cases/HOU-218",
            "/cases/WST-310",
            "/repairs/HOU-218/visits",
            "/collections",
            "/service-notices",
            "/service-rules/repairs",
            "/service-rules/waste",
        } <= {e["path"] for e in calls}
        assert any(
            e["path"] == "/collections"
            and e["params"]
            == {
                "address_id": "ADR-014",
                "date": "2026-11-26",
            }
            for e in calls
        )
    elif case in ("provider-tool-choice", "no-fabricated-calls"):
        assert any(
            e["path"] == "/repairs/HOU-218/visits" and e["http_status"] == 200
            for e in calls
        )
    elif case == "specialist-evidence":
        assert any(
            e["path"] == "/repairs/HOU-503/visits" and e["http_status"] == 503
            for e in calls
        )
