"""The single agent, its read tools and its Proposal tools (ADR 0001).

Adapted from the workshop 7 ``investigator.py``: one agent built on the
``openai-agents`` SDK over Chat Completions, a bounded ``Runner.run``, tools
that record what they observed. The search comes from the workshop 6
``retrieve``: the agent writes the query, the same embedding model used for
indexing turns it into a vector, and Qdrant returns the closest ready chunks.
Whole chunks are kept within a token budget, as in the workshop 6
``pack_context``, and each gets a temporary citation number for this turn
only. Every chunk starts with its document title, so a query that repeats
one title could fill every place with that document: ``select_hits`` gives
one document at most ``SEARCH_PER_DOCUMENT`` places while others have
candidates. The tool shows the agent document ID and pages too, but the app
takes them from the chunk metadata, never from the reply. The final output is
the agent's reply in prose, which ``chat.py`` checks (ADR 0004).

The Case tools are adapted from the workshop 7 ``municipal_tools.py``: the
agent picks the call, the app's ``CaseService`` makes it, and the tool
returns the record or a readable outcome that keeps "unknown reference"
apart from "could not verify". As the workshop 7 ``get_case`` refused
references Staff never supplied, ``get_case`` reads only a reference
that Staff wrote in this chat, so the agent cannot guess one or pick one
from the list: when Staff give none, ``list_cases`` only helps the agent
ask which Case they mean.

The agent has no write tool, as the workshop 7 investigator was read-only.
``propose_repair_report`` and ``propose_follow_up`` only validate the
fields against the contract limits (``proposals.py``) and leave the
``Proposal`` in the turn; an invalid field comes back to the agent, so it
asks Staff for a correction instead. The app shows the Proposal and sends
it only after Confirmation (``chat.py``).
"""

import asyncio
import json
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from agents import (
    Agent,
    Model,
    ModelSettings,
    OpenAIChatCompletionsModel,
    RunConfig,
    RunContextWrapper,
    RunHooks,
    Runner,
    TResponseInputItem,
    function_tool,
)
from openai import AsyncOpenAI
from pydantic import ValidationError

from .cases import CaseLookup, CaseService
from .config import Settings
from .documents.chunking import count_tokens
from .documents.embeddings import Embedder
from .documents.index import PolicyIndex, SearchHit
from .prompts.loader import load_prompt
from .proposals import FollowUp, Proposal, RepairReport

SEARCH_LIMIT = 5
SEARCH_TOKEN_BUDGET = 3000
SEARCH_CANDIDATES = 20  # Read from Qdrant before the per-document quota.
SEARCH_PER_DOCUMENT = 3
MAX_TURNS = 8
MAX_TOKENS = 2500  # Room for reasoning models before the answer.

RUN_CONFIG = RunConfig(tracing_disabled=True)

INSTRUCTIONS = load_prompt("agent_instructions_v4")
CASE_TOOLS = {"get_case", "list_cases"}


@dataclass
class TurnContext:
    """What the tools need and what they saw during one chat turn."""

    embedder: Embedder
    index: PolicyIndex
    cases: CaseService
    staff_text: str = ""  # Every Staff message of the chat, this one included.
    chunks: list[SearchHit] = field(default_factory=list)
    observations: dict[str, str] = field(default_factory=dict)  # By lookup key.
    prose_reply: str | None = None  # The agent's reply, before the app's checks.
    proposal: Proposal | None = None  # The latest valid Proposal of the turn.
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    model_calls: int = 0  # Counted for the event log, as the phase 6 report asks.

    def supplied(self, case_reference: str) -> bool:
        """Written whole by Staff somewhere in the chat; being listed is not enough."""
        whole = rf"(?<![\w-]){re.escape(case_reference)}(?![\w-])"
        return bool(case_reference) and re.search(whole, self.staff_text) is not None

    @property
    def searched(self) -> bool:
        return any(call["name"] == "search_policies" for call in self.tool_calls)

    @property
    def case_outcomes(self) -> set[str]:
        """Outcomes of this turn's Case service reads, refusals included."""
        return {
            call["outcome"] for call in self.tool_calls if call["name"] in CASE_TOOLS
        }

    @property
    def unsupported(self) -> bool:
        """The agent looked for evidence in this turn, and none supports a reply.

        A passage or a Case read supports it. The Case list supports it too
        (an answer listing the Cases, or a question on which Case is meant),
        but not after a Case read failed: the list says nothing about that Case.
        """
        outcomes = self.case_outcomes
        if not (self.searched or outcomes) or self.chunks or self.found("get_case"):
            return False
        failed = bool({"unknown_reference", "could_not_verify"} & outcomes)
        return failed or not self.found("list_cases")

    def found(self, tool: str) -> bool:
        """Whether a call to this Case tool returned a record in this turn."""
        return any(
            call["name"] == tool and call["outcome"] == "found"
            for call in self.tool_calls
        )

    @property
    def refused_reference(self) -> bool:
        """A Case tool was refused a reference that Staff did not write."""
        return any(call.get("outcome") == "not_supplied" for call in self.tool_calls)

    def lookup_notes(self) -> list[str]:
        """Each failed Case service read of this turn, in the app's words."""
        notes = []
        for call in self.tool_calls:
            reference = call.get("case_reference")
            if call.get("outcome") == "unknown_reference":
                notes.append(
                    f"The Case service does not recognise the Case reference "
                    f"{reference}; please check it."
                )
            elif call.get("outcome") == "could_not_verify" and reference:
                notes.append(
                    f"I could not verify the Case {reference}: the Case service "
                    "could not be reached. This does not mean that the Case does "
                    "not exist."
                )
            elif call.get("outcome") == "could_not_verify":
                notes.append(
                    "I could not verify the list of Cases: the Case service could "
                    "not be reached. This does not mean that there are no Cases."
                )
        return list(dict.fromkeys(notes))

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
    "Staff have not written this Case reference in the chat, so it cannot be "
    "read: ask Staff which Case they mean, optionally listing the references "
    "and titles from list_cases. Do not guess or pick one."
)


REPEATED = "Use this existing observation; do not repeat the lookup."


async def _lookup(
    turn: TurnContext,
    name: str,
    read: Callable[[], Awaitable[CaseLookup]],
    key: str,
    **fields: Any,
) -> tuple[str, CaseLookup | None]:
    """One Case service read per tool, Case and turn, as the workshop 7 cache.

    A repeat gets the first observation back without a new call (and no
    lookup), so a model that keeps reading the same Case cannot loop on the
    Case service.
    """
    cache_key = f"{name}:{fields.get('case_reference', '')}"
    if cache_key in turn.observations:
        turn.tool_calls.append({"name": name, **fields, "outcome": "repeated"})
        repeated = {**json.loads(turn.observations[cache_key]), "instruction": REPEATED}
        return json.dumps(repeated, ensure_ascii=False), None
    lookup = await read()
    turn.record_lookup(name, lookup, **fields)
    turn.observations[cache_key] = _observation(lookup, key)
    return turn.observations[cache_key], lookup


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

    Use it to show Staff the real Case references when asking which Case they
    mean; never assume one.
    """
    turn = ctx.context
    observation, _ = await _lookup(turn, "list_cases", turn.cases.list_cases, "cases")
    return observation


@function_tool
async def get_case(ctx: RunContextWrapper[TurnContext], case_reference: str) -> str:
    """Read one Case: title, status, report, observations, appointment date and
    Follow-ups. A recorded inspection is not a completed repair.

    Args:
        case_reference: A Case reference that Staff wrote in the chat.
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
    observation, _ = await _lookup(
        turn,
        "get_case",
        lambda: turn.cases.get_case(case_reference),
        "case",
        case_reference=case_reference,
    )
    return observation


PROPOSED = (
    "The app now shows this Proposal to Staff exactly as saved here and asks "
    "them to reply confirm or cancel. Nothing has been saved. End your turn "
    "with one short sentence; do not restate the fields or say it was saved."
)
INVALID_PROPOSAL = (
    "This Proposal was not prepared: a field breaks the Case service limits. "
    "Ask Staff for the missing or shorter text; do not invent it."
)


def _propose(turn: TurnContext, name: str, build: Callable[[], Proposal]) -> str:
    try:
        proposal = build()
    except ValidationError as exc:
        turn.proposal = None  # Never show an earlier Proposal the agent corrected.
        errors = [
            f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()
        ]
        turn.tool_calls.append({"name": name, "outcome": "invalid", "errors": errors})
        return json.dumps(
            {"outcome": "invalid", "errors": errors, "message": INVALID_PROPOSAL}
        )
    turn.proposal = proposal
    turn.tool_calls.append(
        {"name": name, "outcome": "proposed", "proposal": proposal.model_dump()}
    )
    return json.dumps({"outcome": "proposed", "message": PROPOSED})


@function_tool
async def propose_repair_report(
    ctx: RunContextWrapper[TurnContext], title: str, report: str
) -> str:
    """Prepare a Repair report (a new Case) for Staff to confirm. Saves nothing.

    Args:
        title: A short title of the repair, at most 120 characters.
        report: What the Resident reports, at most 2000 characters.
    """
    return _propose(
        ctx.context,
        "propose_repair_report",
        lambda: RepairReport(title=title, report=report),
    )


@function_tool
async def propose_follow_up(
    ctx: RunContextWrapper[TurnContext], case_reference: str, note: str
) -> str:
    """Prepare a Follow-up note on an existing Case for Staff to confirm. Saves
    nothing. A Follow-up does not change the Case, book a visit or contact the
    Resident.

    Args:
        case_reference: A Case reference that Staff wrote in the chat.
        note: The note for the repairs team, at most 1000 characters.
    """
    turn = ctx.context
    case_reference = case_reference.strip()
    if not turn.supplied(case_reference):
        turn.tool_calls.append(
            {
                "name": "propose_follow_up",
                "case_reference": case_reference,
                "outcome": "not_supplied",
            }
        )
        return json.dumps({"outcome": "not_supplied", "message": NOT_SUPPLIED})
    return _propose(
        turn,
        "propose_follow_up",
        lambda: FollowUp(case_reference=case_reference, note=note),
    )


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
        hits = await asyncio.to_thread(
            turn.index.search, vector, limit=SEARCH_CANDIDATES
        )
    except Exception as exc:
        call["error"] = f"{type(exc).__name__}: {exc}"
        return "The policy search is unavailable right now; no passages were returned."
    passages = []
    tokens = 0
    for hit in select_hits(hits):  # Whole chunks, as in workshop 6 ``pack_context``.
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


def select_hits(hits: list[SearchHit]) -> list[SearchHit]:
    """The best ``SEARCH_LIMIT`` hits, at most ``SEARCH_PER_DOCUMENT`` per document.

    Places nobody else can take go to the next best hits, so a search over a
    single document still returns ``SEARCH_LIMIT`` chunks.
    """
    taken: Counter[str] = Counter()
    first, rest = [], []
    for hit in hits:  # Qdrant returns them best first.
        taken[hit.document_id] += 1
        (first if taken[hit.document_id] <= SEARCH_PER_DOCUMENT else rest).append(hit)
    return sorted((first + rest)[:SEARCH_LIMIT], key=lambda h: h.score, reverse=True)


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
        model_settings=ModelSettings(temperature=0, max_tokens=MAX_TOKENS),
        tools=[
            list_cases,
            get_case,
            search_policies,
            propose_repair_report,
            propose_follow_up,
        ],
    )


class _CountModelCalls(RunHooks[TurnContext]):
    """Counts each model call of the turn, also when the run then fails."""

    async def on_llm_start(
        self,
        context: RunContextWrapper[TurnContext],
        agent: Agent[TurnContext],
        system_prompt: str | None,
        input_items: list[TResponseInputItem],
    ) -> None:
        context.context.model_calls += 1


async def run_agent(
    agent: Agent[TurnContext], items: list[TResponseInputItem], turn: TurnContext
) -> str:
    """The agent's reply in prose, after its tool calls (ADR 0004)."""
    result = await Runner.run(
        agent,
        items,
        context=turn,
        max_turns=MAX_TURNS,
        run_config=RUN_CONFIG,
        hooks=_CountModelCalls(),
    )
    return str(result.final_output or "").strip()
