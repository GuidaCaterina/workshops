"""The single agent and its ``search_policies`` tool (ADR 0001).

Adapted from the workshop 7 ``investigator.py``: one agent built on the
``openai-agents`` SDK over Chat Completions, a bounded ``Runner.run``, tools
that record what they observed. The search comes from the workshop 6
``retrieve``: the agent writes the query, the same embedding model used for
indexing turns it into a vector, and Qdrant returns the closest ready chunks.
Whole chunks are kept within a token budget, as in the workshop 6
``pack_context``, and each gets a temporary citation number for this turn
only. The tool shows the agent document ID and pages too, but the app takes
them from the chunk metadata, never from the reply.
"""

import asyncio
import json
from dataclasses import dataclass, field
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

from .config import Settings
from .documents.chunking import count_tokens
from .documents.embeddings import Embedder
from .documents.index import PolicyIndex, SearchHit
from .prompts.loader import load_prompt

SEARCH_LIMIT = 5
SEARCH_TOKEN_BUDGET = 3000
MAX_TURNS = 6

INSTRUCTIONS = load_prompt("agent_instructions_v1")


@dataclass
class TurnContext:
    """What the tools need and what they saw during one chat turn."""

    embedder: Embedder
    index: PolicyIndex
    chunks: list[SearchHit] = field(default_factory=list)
    tool_calls: list[dict[str, Any]] = field(default_factory=list)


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
        tools=[search_policies],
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
