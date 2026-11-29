"""One chat turn: history in, agent run, release, citation check, event log out.

New entry point for ``POST /chat``, combining the workshop 7 bounded agent
run, structured answer and event log with the workshop 6 citation check;
the HTTP layer only maps the result to the contract. The agent's
``Investigation`` is released by ``investigation.release``: unsupported
Facts are dropped and logged, the others stay, and the app writes the reply
text. The reply is replaced by a prudent "cannot verify" without citations
when the agent searched but no passage came back (empty index or failed
search) and no Case was read; when Case lookups were made but none found a
Case, the prudent reply also states their outcome. It is also replaced when
the reply cites a chunk that was not returned, or when the final output is
not a valid ``Investigation``. A model or provider failure is logged and
raised as ``ChatFailed``.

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

from agents import MaxTurnsExceeded, ModelBehaviorError, TResponseInputItem

from .agent import Assistant, TurnContext, run_agent
from .cases import CaseService
from .citations import InvalidCitation, PageCitation, cite_reply
from .documents.embeddings import Embedder
from .documents.index import PolicyIndex
from .events import EventLog
from .investigation import (
    INVALID_OUTPUT_NOTE,
    TURN_LIMIT_NOTE,
    Investigation,
    Support,
    fallback,
    release,
)
from .proposals import Proposal, describe, execute
from .sessions import SessionStore

UNVERIFIED_REPLY = (
    "I cannot verify an answer to this in the available policy documents."
)
INVALID_OUTPUT_REPLY = (
    "I could not prepare a reliable answer this time. Please ask again."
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


def prudent_reply(turn: TurnContext, support: Support) -> str:
    """``UNVERIFIED_REPLY``, after what the Case lookups (none read) established."""
    notes = support.lookup_notes
    if not notes and "not_supplied" in turn.case_outcomes:
        notes = [WHICH_CASE]
    return " ".join([*notes, UNVERIFIED_REPLY])


class ChatFailed(RuntimeError):
    """Raised when the model could not produce a reply for the turn."""


@dataclass(frozen=True)
class ChatResult:
    session_id: str
    reply: str
    citations: list[PageCitation]


class ChatService:
    def __init__(
        self,
        assistant: Callable[[], Assistant],
        embedder: Embedder,
        index: PolicyIndex,
        cases: CaseService,
        events: EventLog,
    ):
        self._assistant = assistant
        self._embedder = embedder
        self._index = index
        self._cases = cases
        self._events = events
        self._sessions = SessionStore()

    async def handle(self, session_id: str | None, message: str) -> ChatResult:
        command = message.strip().lower()
        if command in COMMANDS:
            return await self._command(session_id, message, command)
        assistant = self._assistant()  # Raises ConfigurationError before a turn.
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
            investigation: Investigation | None = None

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
                        "investigation": investigation.model_dump()
                        if investigation
                        else None,
                        "proposal": _dump(turn.proposal),
                        "citations": [asdict(c) for c in citations],
                        "errors": errors,
                        "duration_ms": round((time.perf_counter() - started) * 1000),
                    }
                )

            items: list[TResponseInputItem] = [
                *session.context_history(),
                {"role": "user", "content": message},
            ]
            no_answer: str | None = None  # Why there is no usable final output.
            try:
                investigation = await run_agent(assistant, items, turn)
            except MaxTurnsExceeded as exc:
                errors.append(f"max_turns: {exc}")
                no_answer = TURN_LIMIT_NOTE
            except ModelBehaviorError as exc:
                errors.append(f"invalid_output: {exc}")
                no_answer = INVALID_OUTPUT_NOTE
            except Exception as exc:
                errors.append(f"model_error: {type(exc).__name__}: {exc}")
                log(None)
                raise ChatFailed("The assistant could not reply.") from exc
            errors += [call["error"] for call in turn.tool_calls if "error" in call]
            support = turn.support()
            answer = investigation
            if no_answer and support.cases_read:
                answer = fallback(support, no_answer)  # Keep the Cases read.
            if answer is not None:
                released = release(answer, support)
                errors += [f"unsupported_fact: {d}" for d in released.dropped]
                reply = released.text or UNVERIFIED_REPLY
            elif no_answer == INVALID_OUTPUT_NOTE:
                reply = INVALID_OUTPUT_REPLY
            else:
                reply = prudent_reply(turn, support)
            if turn.searched and not turn.chunks and not support.cases_read:
                reply = prudent_reply(turn, support)
            try:
                reply, citations = cite_reply(reply, turn.chunks)
            except InvalidCitation as exc:
                errors.append(f"invalid_citation: {exc}")
                reply = UNVERIFIED_REPLY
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
        return ChatResult(session.session_id, reply, citations)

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
                    "proposal": _dump(proposal),
                    "writes": writes,
                    "case_reads": reads,
                    "errors": [c["error"] for c in writes + reads if c["error"]],
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                }
            )
        return ChatResult(session.session_id, reply, [])


def _dump(proposal: Proposal | None) -> dict | None:
    return proposal.model_dump() if proposal is not None else None
