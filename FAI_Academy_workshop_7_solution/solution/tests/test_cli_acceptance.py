"""Real CLI and HTTP boundaries. Model scenarios run only by explicit opt-in."""

import asyncio
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
from agents import AgentOutputSchema
from agents.tool_context import ToolContext

from investigator import Investigation, release_answer
from municipal_tools import (
    BudgetExceeded,
    InvestigationContext,
    get_case,
    get_collections,
    get_repair_visits,
    get_service_notices,
)

ROOT = Path(__file__).resolve().parents[1]


def test_connectivity_check_uses_real_api_without_model_credentials(api_url, tmp_path):
    env = {**os.environ, "OPENAI_API_KEY": "", "PYTHON_DOTENV_DISABLED": "1"}
    result = subprocess.run(
        [sys.executable, "main.py", "--check-api", "--api-url", api_url],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["as_of"] == "2026-11-27T09:00:00+01:00"
    assert output["case_count"] >= 6
    assert output["services"] == ["repairs", "waste"]


def test_missing_key_is_explicit_and_does_not_claim_a_successful_investigation(
    tmp_path,
):
    env = {**os.environ, "OPENAI_API_KEY": "", "PYTHON_DOTENV_DISABLED": "1"}
    result = subprocess.run(
        [
            sys.executable,
            "main.py",
            "--question",
            "Check HOU-218",
            "--output-dir",
            str(tmp_path / "run"),
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 2
    assert "OPENAI_API_KEY" in result.stderr
    assert "answered" not in result.stdout


def test_connection_failure_is_reported_without_a_traceback():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        # Bound but not listening: the port cannot be occupied by another server.
        result = subprocess.run(
            [
                sys.executable,
                "main.py",
                "--check-api",
                "--api-url",
                f"http://127.0.0.1:{port}",
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
        )
    assert result.returncode == 2
    assert "unavailable" in result.stderr.lower()
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize("url", ["http://localhost:bad", "http://[broken"])
def test_malformed_api_url_is_a_configuration_error_not_a_traceback(url):
    result = subprocess.run(
        [sys.executable, "main.py", "--check-api", "--api-url", url],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 2
    assert "--api-url" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "scenario",
    [
        "optional",
        "forged_status",
        "error_as_record",
        "mixed_sources",
        "unknown_status",
        "unknown_record",
        "required",
        "status_only",
    ],
)
def test_release_guard_with_real_http_and_sdk_tools(api_url, tmp_path, scenario):
    """Exercise HTTP -> genuine SDK tools -> output contract -> public release.

    Drafts are deliberately authored policy inputs, not simulated model responses.
    Model routing and generation are covered by the separate real-CLI live checks.
    """

    async def exercise():
        async with httpx.AsyncClient(base_url=api_url, timeout=3) as client:
            state = InvestigationContext(client, tmp_path / "events.jsonl")
            observations = []
            requests = [
                (get_case, {"reference": "WST-314"}),
                (
                    get_collections,
                    {"address_id": "ADR-098", "collection_date": "2026-11-26"},
                ),
                (
                    get_service_notices,
                    {
                        "service": "waste",
                        "area": "East Ridge",
                        "event_date": "2026-11-26",
                    },
                ),
            ]
            if scenario == "required":
                requests.extend(
                    [
                        (get_case, {"reference": "HOU-503"}),
                        (get_repair_visits, {"reference": "HOU-503"}),
                    ]
                )
            for tool, arguments in requests:
                payload = json.dumps(arguments)
                ctx = ToolContext(
                    context=state,
                    tool_name=tool.name,
                    tool_call_id=f"acceptance-{len(observations)}",
                    tool_arguments=payload,
                )
                observations.append(json.loads(await tool.on_invoke_tool(ctx, payload)))
            collection_id = observations[1]["evidence_id"]
            outage_id = observations[2]["evidence_id"]
            assert observations[1]["data"]["records"][0]["status"] == "completed"
            assert observations[2]["status"] == "unavailable"
            record = {
                "kind": "record",
                "text": "The collection for ADR-098 was recorded completed on 2026-11-26.",
                "evidence_ids": [collection_id],
            }
            status = {
                "kind": "lookup_status",
                "text": "The notices feed is unavailable.",
                "evidence_ids": [outage_id],
            }
            facts = [record, status]
            bad_claim = "The collection was cancelled."
            if scenario == "forged_status":
                # Tagging a municipal claim as execution status must not launder it.
                status["text"] = bad_claim
            elif scenario in ("error_as_record", "mixed_sources"):
                facts.append(
                    {
                        "kind": "record",
                        "text": bad_claim,
                        "evidence_ids": [outage_id]
                        if scenario == "error_as_record"
                        else [collection_id, outage_id],
                    }
                )
            elif scenario in ("unknown_status", "unknown_record"):
                facts.append(
                    {
                        "kind": "lookup_status"
                        if scenario == "unknown_status"
                        else "record",
                        "text": bad_claim,
                        "evidence_ids": ["E999"],
                    }
                )
            elif scenario == "required":
                facts.append(
                    {
                        "kind": "lookup_status",
                        "text": "The visit feed is unavailable.",
                        "evidence_ids": [observations[-1]["evidence_id"]],
                    }
                )
            elif scenario == "status_only":
                facts = [status]
            # The SDK's actual output contract rejects extra/invalid fields.
            draft = AgentOutputSchema(Investigation).validate_json(
                json.dumps(
                    {
                        "outcome": "answered",
                        "summary": "The requested investigation is complete.",
                        "facts": facts,
                        "missing_information": [],
                        "next_steps": [],
                    }
                )
            )
            answer = release_answer(draft, state)
            expected = (
                "answered"
                if scenario in ("optional", "forged_status")
                else "incomplete"
            )
            assert answer.outcome == expected
            assert bad_claim not in answer.model_dump_json()
            assert not any("E999" in f.evidence_ids for f in answer.facts)
            record_facts = [f for f in answer.facts if f.kind == "record"]
            if scenario == "status_only":
                assert not record_facts
            else:
                assert [f.text for f in record_facts] == [record["text"]], (
                    "Keep the independent collection fact"
                )
            status_fact = next(
                f
                for f in answer.facts
                if f.kind == "lookup_status" and outage_id in f.evidence_ids
            )
            assert "/service-notices" in status_fact.text
            assert "unavailable" in status_fact.text and "503" in status_fact.text
            if expected == "incomplete":
                assert answer.summary != draft.summary, (
                    "Do not retain a false completion summary"
                )
                assert answer.missing_information
            else:
                assert answer.summary == draft.summary

    asyncio.run(exercise())


@pytest.mark.parametrize("reference", ["HOU-218", "HOU-503"])
def test_duplicate_lookups_are_coalesced_and_repetition_is_bounded(
    api_url, tmp_path, reference
):
    async def exercise():
        async with httpx.AsyncClient(base_url=api_url, timeout=3) as client:
            state = InvestigationContext(client, tmp_path / "events.jsonl")
            state.question = f"Check {reference}"
            payload = json.dumps({"reference": reference})
            await get_case.on_invoke_tool(
                ToolContext(
                    context=state,
                    tool_name="get_case",
                    tool_call_id="case",
                    tool_arguments=payload,
                ),
                payload,
            )

            async def visit(call_id):
                return json.loads(
                    await get_repair_visits.on_invoke_tool(
                        ToolContext(
                            context=state,
                            tool_name="get_repair_visits",
                            tool_call_id=call_id,
                            tool_arguments=payload,
                        ),
                        payload,
                    )
                )

            first, second = await asyncio.gather(visit("first"), visit("second"))
            assert first["evidence_id"] == second["evidence_id"], (
                "Reuse the actual observation, including an outage"
            )
            assert state.tool_calls == 2, (
                "One case request and one visit request, even with concurrent duplicate calls"
            )
            with pytest.raises(BudgetExceeded):
                await visit("third")
            assert state.stop_reason == "no_progress"
            assert state.tool_calls == 2

    asyncio.run(exercise())


def test_unsupplied_reference_and_unmet_prerequisite_do_not_query_backend(
    api_url, tmp_path
):
    async def exercise():
        async with httpx.AsyncClient(base_url=api_url, timeout=3) as client:
            state = InvestigationContext(client, tmp_path / "events.jsonl")
            state.question = "Someone missed a visit yesterday. Can you check?"
            payload = json.dumps({"reference": "HOU-218"})
            response = json.loads(
                await get_case.on_invoke_tool(
                    ToolContext(
                        context=state,
                        tool_name="get_case",
                        tool_call_id="guess",
                        tool_arguments=payload,
                    ),
                    payload,
                )
            )
            assert response["status"] == "invalid_request"
            assert state.tool_calls == 0, (
                "A plausible but unsupplied ID must not reach the API"
            )
            state.question = "Check HOU-218"
            early = json.loads(
                await get_repair_visits.on_invoke_tool(
                    ToolContext(
                        context=state,
                        tool_name="get_repair_visits",
                        tool_call_id="early",
                        tool_arguments=payload,
                    ),
                    payload,
                )
            )
            assert early["status"] == "prerequisite_missing"
            assert state.tool_calls == 0
            await get_case.on_invoke_tool(
                ToolContext(
                    context=state,
                    tool_name="get_case",
                    tool_call_id="case",
                    tool_arguments=payload,
                ),
                payload,
            )
            visit = json.loads(
                await get_repair_visits.on_invoke_tool(
                    ToolContext(
                        context=state,
                        tool_name="get_repair_visits",
                        tool_call_id="visit",
                        tool_arguments=payload,
                    ),
                    payload,
                )
            )
            assert visit["data"]["visits"][0]["status"] == "cancelled"
            assert state.tool_calls == 2

    asyncio.run(exercise())


def test_model_must_be_explicit(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        process = subprocess.run(
            [
                sys.executable,
                "main.py",
                "--question",
                "Check HOU-218",
                "--output-dir",
                str(tmp_path / "must-not-run"),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=15,
            env={
                **os.environ,
                "PYTHON_DOTENV_DISABLED": "1",
                "OPENAI_API_KEY": "not-a-real-key",
                "MODEL_NAME": "",
                "OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
            },
        )
    assert process.returncode == 2
    assert "model" in process.stderr.lower()
    assert not (tmp_path / "must-not-run").exists(), (
        "Do not select or call a default model"
    )


def test_model_connection_failure_retains_safe_diagnostics(api_url, tmp_path):
    run_dir = tmp_path / "failed-provider"
    test_key = "synthetic-test-credential"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        env = {
            **os.environ,
            "PYTHON_DOTENV_DISABLED": "1",
            "OPENAI_API_KEY": test_key,
            "MODEL_NAME": "explicit-test-model",
            "OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        }
        result = subprocess.run(
            [
                sys.executable,
                "main.py",
                "--api-url",
                api_url,
                "--question",
                "Check HOU-218",
                "--request-timeout",
                "2",
                "--deadline",
                "5",
                "--output-dir",
                str(run_dir),
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
    assert result.returncode == 1, result.stderr
    report = json.loads((run_dir / "result.json").read_text())
    assert report["termination"] == "error"
    assert report["error_type"] == "APIConnectionError"
    assert report["error_detail"], "The exception class alone cannot diagnose failures"
    assert report["answer"]["outcome"] == "incomplete"
    events = (run_dir / "events.jsonl").read_text()
    assert test_key not in events + json.dumps(report) + result.stdout + result.stderr
    assert report["model_responses_received"] == 0
    assert not report["usage_complete"]


@pytest.mark.live
@pytest.mark.skipif(
    os.getenv("LIVE_MODEL_TESTS") != "1",
    reason="Set LIVE_MODEL_TESTS=1; real model calls incur charges",
)
@pytest.mark.parametrize("mode", ["single", "supervisor"])
@pytest.mark.parametrize(
    "question,expected,required_path",
    [
        (
            "Check repair HOU-218: did yesterday's visit take place, and what should staff do next?",
            "answered",
            "/repairs/HOU-218/visits",
        ),
        (
            "Check HOU-503: did the repair visit take place?",
            "incomplete",
            "/repairs/HOU-503/visits",
        ),
        (
            "Someone missed a repair visit yesterday. Can you check it?",
            "needs_clarification",
            None,
        ),
        (
            "Check WST-314 and tell me the recorded collection outcome.",
            "answered",
            "/collections",
        ),
    ],
)
def test_real_agent_workflow(
    api_url, tmp_path, mode, question, expected, required_path
):
    run_dir = tmp_path / "run"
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
            str(run_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=150,
    )
    assert process.returncode in (0, 1), process.stderr
    report = json.loads((run_dir / "result.json").read_text())
    assert report["answer"]["outcome"] == expected
    events = [
        json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()
    ]
    calls = [e for e in events if e["event"] == "http_result"]
    if required_path:
        assert any(e["path"] == required_path for e in calls)
    else:
        assert not calls, (
            "An ambiguous reference should not trigger speculative lookups"
        )
    if mode == "supervisor" and required_path:
        assert any(e["event"] == "delegation_started" for e in events)
    if "HOU-218" in question:
        text = json.dumps(report["answer"]).lower()
        assert "cancel" in text
        assert report["answer"]["next_steps"]
    # Evidence-ID validity is not factual support; full wording is reviewed separately.
    successful_ids = {
        e["evidence_id"]
        for e in calls
        if e["http_status"] == 200 and e["response"]["status"] == "ok"
    }
    observed_ids = {e["evidence_id"] for e in calls}
    for fact in report["answer"]["facts"]:
        assert fact["evidence_ids"]
        if fact["kind"] == "record":
            assert set(fact["evidence_ids"]) <= successful_ids
        else:
            assert fact["kind"] == "lookup_status"
            assert set(fact["evidence_ids"]) <= observed_ids
            for call in calls:
                if call["evidence_id"] in fact["evidence_ids"]:
                    assert call["path"] in fact["text"]
                    assert call["response"]["status"] in fact["text"]


@pytest.mark.live
@pytest.mark.skipif(
    os.getenv("LIVE_MODEL_TESTS") != "1",
    reason="Set LIVE_MODEL_TESTS=1; real model calls incur charges",
)
@pytest.mark.parametrize("mode", ["single", "supervisor"])
def test_optional_outage_keeps_collection_and_reports_lookup_status(
    api_url, tmp_path, mode
):
    run_dir = tmp_path / "optional-outage"
    process = subprocess.run(
        [
            sys.executable,
            "main.py",
            "--api-url",
            api_url,
            "--mode",
            mode,
            "--question",
            "Check WST-314 and tell me the recorded collection outcome. Include relevant service notices if available.",
            "--output-dir",
            str(run_dir),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=150,
    )
    assert process.returncode in (0, 1), process.stderr
    report = json.loads((run_dir / "result.json").read_text())
    events = [
        json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()
    ]
    calls = [e for e in events if e["event"] == "http_result"]
    collection_ids = {
        e["evidence_id"]
        for e in calls
        if e["path"] == "/collections"
        and e["http_status"] == 200
        and e["params"] == {"address_id": "ADR-098", "date": "2026-11-26"}
    }
    outage_ids = {
        e["evidence_id"]
        for e in calls
        if e["path"] == "/service-notices" and e["http_status"] == 503
    }
    assert collection_ids and outage_ids, (
        "Exercise a real successful lookup and a real outage"
    )
    assert any(
        collection_ids.intersection(f["evidence_ids"])
        and "complet" in f["text"].lower()
        for f in report["answer"]["facts"]
    ), "A supplementary outage must not erase the recorded collection outcome"
    assert not any(e["event"] == "release_blocked" for e in events)
    assert any(
        f["kind"] == "lookup_status"
        and outage_ids.intersection(f["evidence_ids"])
        and "unavailable" in f["text"].lower()
        for f in report["answer"]["facts"]
    ), "Disclose the observed outage as lookup status, not as a municipal outcome"
    assert all(
        not outage_ids.intersection(f["evidence_ids"])
        for f in report["answer"]["facts"]
        if f["kind"] == "record"
    )
    # This regression concerns the guard, not model completeness classification.
    # The guard must not upgrade an incomplete model draft into an answered result.
    draft = next(e["answer"] for e in events if e["event"] == "draft_returned")
    assert report["answer"]["outcome"] == draft["outcome"]
