"""One chat turn: history in, agent run, citation check, event log out.

New entry point for ``POST /chat``, combining the workshop 7 bounded agent
run and event log with the workshop 6 citation check; the HTTP layer only
maps the result to the contract. The reply is replaced by a prudent
"cannot verify" without citations when the agent searched but no passage
came back (empty index or failed search), or when it cites a chunk that was
not returned. When a Case was read, the agent's reply is kept instead, so
verified Case facts survive a failed policy search; when Case lookups were
made but none found a Case, the prudent reply also states their outcome. A model or provider failure is logged and raised as
``ChatFailed``.
"""

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

from agents import Agent, MaxTurnsExceeded, TResponseInputItem

from .agent import TurnContext, run_agent
from .cases import CaseService
from .citations import InvalidCitation, PageCitation, cite_reply
from .documents.embeddings import Embedder
from .documents.index import PolicyIndex
from .events import EventLog
from .sessions import SessionStore

UNVERIFIED_REPLY = (
    "I cannot verify an answer to this in the available policy documents."
)
CASE_NOT_VERIFIED = {
    "could_not_verify": (
        "I could not verify the Case: the Case service could not be reached. "
        "This does not mean that the Case does not exist."
    ),
    "unknown_reference": (
        "The Case service does not recognise that Case reference; please check it."
    ),
    "not_supplied": "Which Case do you mean? Please give me its Case reference.",
}


def prudent_reply(turn: TurnContext) -> str:
    """``UNVERIFIED_REPLY``, after what the Case lookups (none found) established."""
    outcomes = turn.case_outcomes
    case = next((text for o, text in CASE_NOT_VERIFIED.items() if o in outcomes), "")
    return f"{case} {UNVERIFIED_REPLY}".strip()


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

    async def handle(self, session_id: str | None, message: str) -> ChatResult:
        agent = self._agent()  # Raises ConfigurationError before any turn starts.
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
                        "citations": [asdict(c) for c in citations],
                        "errors": errors,
                        "duration_ms": round((time.perf_counter() - started) * 1000),
                    }
                )

            items: list[TResponseInputItem] = [
                *session.context_history(),
                {"role": "user", "content": message},
            ]
            try:
                reply = await run_agent(agent, items, turn)
            except MaxTurnsExceeded as exc:
                errors.append(f"max_turns: {exc}")
                reply = UNVERIFIED_REPLY
            except Exception as exc:
                errors.append(f"model_error: {type(exc).__name__}: {exc}")
                log(None)
                raise ChatFailed("The assistant could not reply.") from exc
            errors += [call["error"] for call in turn.tool_calls if "error" in call]
            if turn.searched and not turn.chunks and "found" not in turn.case_outcomes:
                reply = prudent_reply(turn)
            try:
                reply, citations = cite_reply(reply, turn.chunks)
            except InvalidCitation as exc:
                errors.append(f"invalid_citation: {exc}")
                reply = UNVERIFIED_REPLY
            session.add_exchange(message, reply)
            log(reply)
        return ChatResult(session.session_id, reply, citations)
