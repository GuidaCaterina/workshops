"""One chat turn: history in, agent run, checks, citation check, event log out.

New entry point for ``POST /chat``, combining the workshop 7 bounded agent
run and event log with the workshop 6 citation check; the HTTP layer only
maps the result to the contract (reply and citations). The reply is the
agent's prose (ADR 0004), replaced by a prudent reply in the app's words
when nothing in the turn could support it: the agent searched or read the
Case service, but no passage came back and no Case was read (the Case list
counts, unless a Case read failed; see ``TurnContext.unsupported``). The
prudent reply states each failed Case lookup and, after a search, that the
policy documents do not verify an answer; it also replaces a reply that cites
a chunk that was not returned. An empty or unusable reply, and the turn
limit, get their own short replies. A model or provider failure is logged and raised as
``ChatFailed``.

The app, not the model, recognises ``confirm`` and ``cancel`` (the whole
message, ignoring case and surrounding spaces). They act only on the
pending Proposal of the same session, without a model call: ``confirm``
sends it once through ``proposals.execute`` (it stays pending only if
nothing reached the service), ``cancel`` discards it, and either without a
Proposal saves nothing. A turn whose agent prepared a
Proposal gets the app's own description of it as the reply, replacing any
earlier Proposal of the chat; any other message leaves a pending Proposal
pending, with a reminder.
"""

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

from agents import Agent, MaxTurnsExceeded, ModelBehaviorError, TResponseInputItem

from .agent import TurnContext, run_agent
from .cases import CaseService
from .citations import InvalidCitation, PageCitation, cite_reply
from .documents.embeddings import Embedder
from .documents.index import PolicyIndex
from .events import EventLog
from .proposals import Proposal, describe, execute
from .sessions import SessionStore

UNVERIFIED_REPLY = (
    "I cannot verify an answer to this in the available policy documents."
)
INVALID_OUTPUT_REPLY = (
    "I could not prepare a reliable answer this time. Please ask again."
)
TURN_LIMIT_REPLY = (
    "I could not finish checking within the turn limit, so I cannot give a "
    "verified answer. Please ask again."
)
WHICH_CASE = "Which Case do you mean? Please give me its Case reference."
NOTHING_TO_CONFIRM = "There is no pending Proposal to confirm, so nothing was saved."
NOTHING_TO_CANCEL = "There is no pending Proposal to cancel."
CANCELLED = "The Proposal was cancelled. Nothing was saved."
REPLACED = "This Proposal replaces the previous one, which was discarded."
STILL_PENDING = (
    "A Proposal is still pending: reply confirm to save it, or cancel to discard it."
)
COMMANDS = {"confirm", "cancel"}


def prudent_reply(turn: TurnContext) -> str:
    """What the turn established when nothing supports an answer, in the app's words."""
    notes = turn.lookup_notes()
    if not notes and turn.refused_reference and not turn.found("get_case"):
        notes = [WHICH_CASE]
    if turn.searched or not notes:
        notes.append(UNVERIFIED_REPLY)
    return " ".join(notes)


class ChatFailed(RuntimeError):
    """Raised when the model could not produce a reply for the turn."""


@dataclass(frozen=True)
class ChatResult:
    session_id: str
    reply: str
    citations: list[PageCitation]
    proposal_pending: bool


class ChatService:
    def __init__(
        self,
        agent: Callable[[], Agent[TurnContext]],
        embedder: Embedder,
        index: PolicyIndex,
        cases: CaseService,
        events: EventLog,
    ):
        self._agent = agent
        self._embedder = embedder
        self._index = index
        self._cases = cases
        self._events = events
        self._sessions = SessionStore()

    def reset(self, session_id: str | None) -> None:
        """Discard the current chat and its pending Proposal."""
        self._sessions.discard(session_id)

    async def handle(self, session_id: str | None, message: str) -> ChatResult:
        command = message.strip().lower()
        if command in COMMANDS:
            return await self._command(session_id, message, command)
        agent = self._agent()  # Raises ConfigurationError before a turn.
        session = self._sessions.get_or_create(session_id)
        async with session.lock:
            session.turns += 1
            turn = TurnContext(
                embedder=self._embedder,
                index=self._index,
                cases=self._cases,
                staff_text="\n".join([*session.staff_messages(), message]),
            )
            started = time.perf_counter()
            errors: list[str] = []
            citations: list[PageCitation] = []

            def log(reply: str | None) -> None:
                self._events.write(
                    {
                        "event": "chat_turn",
                        "session_id": session.session_id,
                        "turn": session.turns,
                        "message": message,
                        "reply": reply,
                        "tool_calls": turn.tool_calls,
                        "prose_reply": turn.prose_reply,
                        "proposal": _dump(turn.proposal),
                        "model_calls": turn.model_calls,
                        "citations": [asdict(c) for c in citations],
                        "errors": errors
                        + [c["error"] for c in turn.tool_calls if "error" in c],
                        "duration_ms": round((time.perf_counter() - started) * 1000),
                    }
                )

            items: list[TResponseInputItem] = [
                *session.context_history(),
                {"role": "user", "content": message},
            ]
            try:
                turn.prose_reply = await run_agent(agent, items, turn)
                if turn.unsupported:
                    reply = prudent_reply(turn)
                else:
                    reply = turn.prose_reply or INVALID_OUTPUT_REPLY
            except MaxTurnsExceeded as exc:
                errors.append(f"max_turns: {exc}")
                reply = TURN_LIMIT_REPLY
            except ModelBehaviorError as exc:
                errors.append(f"invalid_output: {exc}")
                reply = INVALID_OUTPUT_REPLY
            except Exception as exc:
                errors.append(f"model_error: {type(exc).__name__}: {exc}")
                log(None)
                raise ChatFailed("The assistant could not reply.") from exc
            try:
                reply, citations = cite_reply(reply, turn.chunks)
            except InvalidCitation as exc:
                errors.append(f"invalid_citation: {exc}")
                reply = prudent_reply(turn)
            if turn.proposal is not None:
                # The app shows the exact fields; the agent's words are not needed.
                replaced = session.proposal is not None
                session.proposal = turn.proposal
                reply = describe(turn.proposal)
                citations = []
                if replaced:
                    reply = f"{REPLACED}\n\n{reply}"
            elif session.proposal is not None:
                reply = f"{reply}\n\n{STILL_PENDING}"
            session.add_exchange(message, reply)
            log(reply)
        return ChatResult(
            session.session_id, reply, citations, session.proposal is not None
        )

    async def _command(
        self, session_id: str | None, message: str, command: str
    ) -> ChatResult:
        """``confirm`` or ``cancel``, on this session's pending Proposal only."""
        session = self._sessions.get_or_create(session_id)
        async with session.lock:
            session.turns += 1
            started = time.perf_counter()
            # Taken out before the write, so it can never be sent twice.
            proposal, session.proposal = session.proposal, None
            writes: list[dict] = []
            reads: list[dict] = []
            if proposal is None:
                reply = (
                    NOTHING_TO_CONFIRM if command == "confirm" else NOTHING_TO_CANCEL
                )
            elif command == "cancel":
                reply = CANCELLED
            else:
                result = await execute(proposal, self._cases)
                reply, writes, reads = result.reply, result.writes, result.reads
                if not result.sent:
                    session.proposal = proposal
            session.add_exchange(message, reply)
            self._events.write(
                {
                    "event": "chat_turn",
                    "session_id": session.session_id,
                    "turn": session.turns,
                    "message": message,
                    "reply": reply,
                    "command": command,
                    "model_calls": 0,
                    "proposal": _dump(proposal),
                    "writes": writes,
                    "case_reads": reads,
                    "errors": [c["error"] for c in writes + reads if c["error"]],
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                }
            )
        return ChatResult(session.session_id, reply, [], session.proposal is not None)


def _dump(proposal: Proposal | None) -> dict | None:
    return proposal.model_dump() if proposal is not None else None
