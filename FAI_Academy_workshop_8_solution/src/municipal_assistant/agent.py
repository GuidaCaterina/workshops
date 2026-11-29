"""The single agent and its read-only tools (ADR 0001).

Adapted from the workshop 7 ``investigator.py``: one agent built on the
``openai-agents`` SDK over Chat Completions, a bounded ``Runner.run``, tools
that record what they observed. The search comes from the workshop 6
``retrieve``: the agent writes the query, the same embedding model used for
indexing turns it into a vector, and Qdrant returns the closest ready chunks.
Whole chunks are kept within a token budget, as in the workshop 6
``pack_context``, and each gets a temporary citation number for this turn
only. The tool shows the agent document ID and pages too, but the app takes
them from the chunk metadata, never from the reply.

The Case tools are adapted from the workshop 7 ``municipal_tools.py``: the
agent picks the call, the app's ``CaseService`` makes it, and the tool
returns the record or a readable outcome that keeps "unknown reference"
apart from "could not verify". As the workshop 7 ``get_case`` refused
references Staff never supplied, ``get_case`` reads only a reference
that Staff wrote in this chat or that ``list_cases`` returned in this turn,
so the agent cannot guess one.
"""

import asyncio
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from agents import (
    Agent,
    Model,
    ModelSettings,
    OpenAIChatCompletionsModel,
    RunConfig,
    RunContextWrapper,
    Runner,
    TResponseInputItem,
    function_tool,
)
from openai import AsyncOpenAI

from .cases import CaseLookup, CaseService
from .config import Settings
from .documents.chunking import count_tokens
from .documents.embeddings import Embedder
from .documents.index import PolicyIndex, SearchHit
from .prompts.loader import load_prompt

SEARCH_LIMIT = 5
SEARCH_TOKEN_BUDGET = 3000
MAX_TURNS = 8

INSTRUCTIONS = load_prompt("agent_instructions_v2")


@dataclass
class TurnContext:
    """What the tools need and what they saw during one chat turn."""

    embedder: Embedder
    index: PolicyIndex
    cases: CaseService
    staff_text: str = ""  # Every Staff message of the chat, this one included.
    chunks: list[SearchHit] = field(default_factory=list)
    listed: set[str] = field(default_factory=set)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)

    def supplied(self, case_reference: str) -> bool:
        """Listed in this turn, or written whole by Staff somewhere in the chat."""
        if case_reference in self.listed:
            return True
        whole = rf"(?<![\w-]){re.escape(case_reference)}(?![\w-])"
        return bool(case_reference) and re.search(whole, self.staff_text) is not None

    @property
    def searched(self) -> bool:
        return any(call["name"] == "search_policies" for call in self.tool_calls)

    @property
    def case_outcomes(self) -> set[str]:
        """Outcomes of this turn's Case tool calls, refusals included."""
        return {call["outcome"] for call in self.tool_calls if "outcome" in call}

    def record_lookup(self, name: str, lookup: CaseLookup, **fields: Any) -> None:
        call = {"name": name, **fields, **asdict(lookup)}
        if call["error"] is None:
            del call["error"]
        self.tool_calls.append(call)


UNKNOWN_REFERENCE = "The Case service does not recognise this Case reference."
COULD_NOT_VERIFY = (
    "The Case service could not be reached, so nothing about this Case could "
    "be verified. This does not mean that the Case does not exist. Do not "
    "retry in this turn."
)
NOT_SUPPLIED = (
    "This Case reference was neither written by Staff nor returned by "
    "list_cases in this turn. Call list_cases, or ask Staff which Case they "
    "mean; do not guess a reference."
)


def _observation(lookup: CaseLookup, key: str) -> str:
    if lookup.outcome == "found":
        result: dict[str, Any] = {"outcome": "found", key: lookup.record}
    elif lookup.outcome == "unknown_reference":
        result = {"outcome": "unknown_reference", "message": UNKNOWN_REFERENCE}
    else:
        result = {"outcome": "could_not_verify", "message": COULD_NOT_VERIFY}
    return json.dumps(result, ensure_ascii=False)


@function_tool
async def list_cases(ctx: RunContextWrapper[TurnContext]) -> str:
    """List the Cases in the Case service: Case reference, title and status.

    Use it to discover the real Case references; never assume one.
    """
    turn = ctx.context
    lookup = await turn.cases.list_cases()
    turn.record_lookup("list_cases", lookup)
    if lookup.outcome == "found":
        turn.listed.update(case["case_reference"] for case in lookup.record)
    return _observation(lookup, "cases")


@function_tool
async def get_case(ctx: RunContextWrapper[TurnContext], case_reference: str) -> str:
    """Read one Case: title, status, report, observations, appointment date and
    Follow-ups. A recorded inspection is not a completed repair.

    Args:
        case_reference: A Case reference written by Staff or returned by list_cases.
    """
    turn = ctx.context
    case_reference = case_reference.strip()
    if not turn.supplied(case_reference):
        turn.tool_calls.append(
            {
                "name": "get_case",
                "case_reference": case_reference,
                "outcome": "not_supplied",
            }
        )
        return json.dumps({"outcome": "not_supplied", "message": NOT_SUPPLIED})
    lookup = await turn.cases.get_case(case_reference)
    turn.record_lookup("get_case", lookup, case_reference=case_reference)
    return _observation(lookup, "case")


@function_tool
async def search_policies(ctx: RunContextWrapper[TurnContext], query: str) -> str:
    """Search the uploaded Policy documents for passages relevant to the query.

    Args:
        query: A short, self-contained search phrase in English.
    """
    turn = ctx.context
    call: dict[str, Any] = {"name": "search_policies", "query": query}
    turn.tool_calls.append(call)
    try:
        [vector] = await asyncio.to_thread(turn.embedder.embed, [query])
        hits = await asyncio.to_thread(turn.index.search, vector, limit=SEARCH_LIMIT)
    except Exception as exc:
        call["error"] = f"{type(exc).__name__}: {exc}"
        return "The policy search is unavailable right now; no passages were returned."
    passages = []
    tokens = 0
    for hit in hits:  # Whole chunks only, as in the workshop 6 ``pack_context``.
        tokens += count_tokens(hit.text)
        if tokens > SEARCH_TOKEN_BUDGET:
            break
        turn.chunks.append(hit)
        passages.append(
            {
                "citation": len(turn.chunks),
                "document_id": hit.document_id,
                "pages": hit.pages,
                "section": hit.section,
                "text": hit.text,
            }
        )
    call["chunks"] = passages
    if not passages:
        return "No passages were found in the uploaded policy documents."
    return json.dumps(passages, ensure_ascii=False)


def chat_model(settings: Settings) -> Model:
    """Chat Completions on the configured OpenAI-compatible endpoint (ADR 0001)."""
    settings.require_models()
    client = AsyncOpenAI(
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        max_retries=2,
        timeout=120,
    )
    return OpenAIChatCompletionsModel(
        model=str(settings.model_name), openai_client=client
    )


def build_agent(model: Model) -> Agent[TurnContext]:
    return Agent[TurnContext](
        name="Latentia Civic Assistant",
        instructions=INSTRUCTIONS,
        model=model,
        model_settings=ModelSettings(temperature=0, max_tokens=1200),
        tools=[list_cases, get_case, search_policies],
    )


async def run_agent(
    agent: Agent[TurnContext], items: list[TResponseInputItem], turn: TurnContext
) -> str:
    result = await Runner.run(
        agent,
        items,
        context=turn,
        max_turns=MAX_TURNS,
        run_config=RunConfig(tracing_disabled=True),
    )
    return str(result.final_output)
