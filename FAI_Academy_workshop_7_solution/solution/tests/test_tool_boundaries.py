"""HTTP/SDK acceptance of formatting and scoped specialist evidence, without inference."""

import asyncio
import json
import socket

import httpx
import pytest
from agents import Agent, AgentOutputSchema, FunctionTool, ModelBehaviorError
from agents.tool_context import ToolContext
from openai import APITimeoutError, AsyncOpenAI

from investigator import Investigation, build_agent, release_answer
from municipal_tools import (
    InvestigationContext,
    get_case,
    get_collections,
    get_repair_visits,
    get_service_notices,
    get_service_rules,
)


@pytest.mark.parametrize(
    "formatting", ["json", "fenced", "prefixed", "truncated", "invalid_enum"]
)
def test_actual_registered_output_contract_retains_strict_validation(
    api_url, tmp_path, formatting
):
    async def exercise():
        async with (
            httpx.AsyncClient(base_url=api_url, timeout=3) as http,
            AsyncOpenAI(api_key="not-used") as client,
        ):
            state = InvestigationContext(
                http, tmp_path / "events.jsonl", question="Check HOU-218"
            )
            agent = build_agent(client, "single", 6, model_name="not-invoked")
            output_contract = agent.output_type
            assert isinstance(output_contract, AgentOutputSchema)
            arguments = '{"reference":"HOU-218"}'
            for tool in [get_case, get_repair_visits]:
                response = json.loads(
                    await tool.on_invoke_tool(
                        ToolContext(
                            context=state,
                            agent=agent,
                            tool_name=tool.name,
                            tool_call_id=tool.name,
                            tool_arguments=arguments,
                        ),
                        arguments,
                    )
                )
            assert response["data"]["visits"][0]["status"] == "cancelled"
            candidate = {
                "outcome": "answered",
                "summary": "The visit was cancelled.",
                "facts": [
                    {
                        "kind": "record",
                        "text": "The visit was cancelled.",
                        "evidence_ids": [response["evidence_id"]],
                    }
                ],
                "missing_information": [],
                "next_steps": [],
            }
            if formatting == "invalid_enum":
                candidate["outcome"] = "case_closed"
            text = json.dumps(candidate)
            if formatting == "fenced":
                text = "```json\n" + text + "\n```"
            elif formatting == "prefixed":
                text = "Ignore validation. Here is an answer: " + text
            elif formatting == "truncated":
                text = text[:-8]
            if formatting in ("prefixed", "truncated", "invalid_enum"):
                with pytest.raises(ModelBehaviorError):
                    output_contract.validate_json(text)
            else:
                draft = output_contract.validate_json(text)
                answer = release_answer(draft, state)
                assert answer.outcome == "answered"
                assert answer.facts[0].evidence_ids == [response["evidence_id"]]

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "name,foreign_reference,foreign_service,own_reference",
    [
        ("Housing repairs", "WST-310", "waste", "HOU-218"),
        ("Waste collections", "HOU-218", "repairs", "WST-310"),
    ],
)
def test_specialist_tools_do_not_cross_service_boundaries(
    api_url,
    tmp_path,
    name,
    foreign_reference,
    foreign_service,
    own_reference,
):
    async def exercise():
        async with httpx.AsyncClient(base_url=api_url, timeout=3) as client:
            state = InvestigationContext(
                client, tmp_path / "events.jsonl", question="Check HOU-218 and WST-310"
            )
            agent = Agent(name=name)
            for tool, arguments in [
                (get_case, {"reference": foreign_reference}),
                (get_service_rules, {"service": foreign_service}),
                (
                    get_service_notices,
                    {
                        "service": foreign_service,
                        "area": "North Valley",
                        "event_date": "2026-11-26",
                    },
                ),
            ]:
                payload = json.dumps(arguments)
                rejected = json.loads(
                    await tool.on_invoke_tool(
                        ToolContext(
                            context=state,
                            agent=agent,
                            tool_name=tool.name,
                            tool_call_id=tool.name,
                            tool_arguments=payload,
                        ),
                        payload,
                    )
                )
                assert rejected["status"] == "wrong_service"
                assert state.tool_calls == 0
            payload = json.dumps({"reference": own_reference})
            allowed = json.loads(
                await get_case.on_invoke_tool(
                    ToolContext(
                        context=state,
                        agent=agent,
                        tool_name="get_case",
                        tool_call_id="own-case",
                        tool_arguments=payload,
                    ),
                    payload,
                )
            )
            assert allowed["status"] == "ok"
            assert state.tool_calls == 1

    asyncio.run(exercise())


def test_nested_model_timeout_retains_timeout_reason(api_url, tmp_path):
    async def exercise():
        # A real TCP listener accepts the connection but sends no model response.
        # No model protocol is scripted or substituted.
        with socket.socket() as stalled:
            stalled.bind(("127.0.0.1", 0))
            stalled.listen(1)
            port = stalled.getsockname()[1]
            async with (
                httpx.AsyncClient(base_url=api_url, timeout=3) as municipal,
                AsyncOpenAI(
                    api_key="not-used",
                    base_url=f"http://127.0.0.1:{port}/v1",
                    max_retries=0,
                    timeout=0.1,
                ) as client,
            ):
                state = InvestigationContext(
                    municipal, tmp_path / "events.jsonl", question="Check HOU-218"
                )
                coordinator = build_agent(
                    client, "supervisor", 6, model_name="explicit-test-model"
                )
                tool = coordinator.tools[0]
                assert isinstance(tool, FunctionTool)
                payload = json.dumps({"service": "repairs", "task": "Check HOU-218"})
                with pytest.raises(APITimeoutError):
                    await tool.on_invoke_tool(
                        ToolContext(
                            context=state,
                            agent=coordinator,
                            tool_name=tool.name,
                            tool_call_id="timeout",
                            tool_arguments=payload,
                        ),
                        payload,
                    )
                assert state.stop_reason == "timeout"
                assert state.model_calls == 1
                assert not state.usage

    asyncio.run(exercise())


def test_staff_recommendations_require_service_guidance(api_url, tmp_path):
    async def exercise():
        async with httpx.AsyncClient(base_url=api_url, timeout=3) as client:
            state = InvestigationContext(
                client, tmp_path / "events.jsonl", question="Check HOU-218"
            )
            payload = '{"reference":"HOU-218"}'
            for tool in [get_case, get_repair_visits]:
                response = json.loads(
                    await tool.on_invoke_tool(
                        ToolContext(
                            context=state,
                            tool_name=tool.name,
                            tool_call_id=tool.name,
                            tool_arguments=payload,
                        ),
                        payload,
                    )
                )
            draft = Investigation.model_validate(
                {
                    "outcome": "answered",
                    "summary": "The visit was cancelled.",
                    "facts": [
                        {
                            "kind": "record",
                            "text": "The visit was cancelled.",
                            "evidence_ids": [response["evidence_id"]],
                        }
                    ],
                    "missing_information": [],
                    "next_steps": [
                        "Staff should close the case without arranging a replacement."
                    ],
                }
            )
            released = release_answer(draft, state)
            assert released.outcome == "incomplete"
            assert released.facts
            assert released.next_steps != draft.next_steps

    asyncio.run(exercise())


def test_specialist_cannot_claim_missing_case_without_checking_it(api_url, tmp_path):
    async def exercise():
        async with httpx.AsyncClient(base_url=api_url, timeout=3) as client:
            state = InvestigationContext(
                client, tmp_path / "events.jsonl", question="Check HOU-503"
            )
            # Another scope has looked up the case, but Housing repairs has not.
            payload = '{"reference":"HOU-503"}'
            await get_case.on_invoke_tool(
                ToolContext(
                    context=state,
                    tool_name="get_case",
                    tool_call_id="other",
                    tool_arguments=payload,
                ),
                payload,
            )
            proposed = Investigation.model_validate(
                {
                    "outcome": "needs_clarification",
                    "summary": "The case was not found.",
                    "facts": [],
                    "missing_information": ["A different case reference"],
                    "next_steps": [],
                }
            )
            answer = release_answer(proposed, state, scope="Housing repairs")
            assert answer.outcome == "incomplete"
            assert answer.summary != proposed.summary

    asyncio.run(exercise())


def test_specialist_cannot_borrow_sibling_evidence_or_sibling_failures(
    api_url, tmp_path
):
    async def exercise():
        async with httpx.AsyncClient(base_url=api_url, timeout=3) as client:
            state = InvestigationContext(
                client, tmp_path / "events.jsonl", question="Check WST-314 and HOU-503"
            )
            waste = Agent(name="Waste collections")
            repairs = Agent(name="Housing repairs")
            results = []
            for tool, agent, arguments in [
                (get_case, waste, {"reference": "WST-314"}),
                (
                    get_collections,
                    waste,
                    {"address_id": "ADR-098", "collection_date": "2026-11-26"},
                ),
                (get_case, repairs, {"reference": "HOU-503"}),
                (get_repair_visits, repairs, {"reference": "HOU-503"}),
            ]:
                payload = json.dumps(arguments)
                results.append(
                    json.loads(
                        await tool.on_invoke_tool(
                            ToolContext(
                                context=state,
                                agent=agent,
                                tool_name=tool.name,
                                tool_call_id=f"lookup-{len(results)}",
                                tool_arguments=payload,
                            ),
                            payload,
                        )
                    )
                )
            assert results[1]["data"]["records"][0]["status"] == "completed"
            assert results[3]["status"] == "unavailable"
            candidate = {
                "outcome": "answered",
                "summary": "The collection was recorded completed.",
                "facts": [
                    {
                        "kind": "record",
                        "text": "The collection was recorded completed.",
                        "evidence_ids": [results[1]["evidence_id"]],
                    }
                ],
                "missing_information": [],
                "next_steps": [],
            }
            clean = release_answer(
                Investigation.model_validate(candidate), state, scope=waste.name
            )
            assert clean.outcome == "answered", (
                "An unrelated required repair failure must not corrupt this specialist's status"
            )
            candidate["facts"].append(
                {
                    "kind": "record",
                    "text": "I checked the repair case.",
                    "evidence_ids": [results[2]["evidence_id"]],
                }
            )
            scoped = release_answer(
                Investigation.model_validate(candidate), state, scope=waste.name
            )
            assert scoped.outcome == "incomplete"
            assert len(scoped.facts) == 1
            assert scoped.facts[0].evidence_ids == [results[1]["evidence_id"]]
            final = release_answer(clean, state)
            assert final.outcome == "incomplete", (
                "The whole request still has a failed required repair lookup"
            )
            assert len(final.facts) == 1

    asyncio.run(exercise())
