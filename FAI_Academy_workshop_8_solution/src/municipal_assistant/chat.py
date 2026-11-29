"""One chat turn: history in, agent run, citation check, event log out.

New entry point for ``POST /chat``, combining the workshop 7 bounded agent
run and event log with the workshop 6 citation check; the HTTP layer only
maps the result to the contract. The reply is replaced by a prudent
"cannot verify" without citations when the agent searched but no passage
came back (empty index or failed search), or when it cites a chunk that was
not returned. A model or provider failure is logged and raised as
``ChatFailed``.
"""

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

from agents import Agent, MaxTurnsExceeded, TResponseInputItem

from .agent import TurnContext, run_agent
from .citations import InvalidCitation, PageCitation, cite_reply
from .documents.embeddings import Embedder
from .documents.index import PolicyIndex
from .events import EventLog
from .sessions import SessionStore

UNVERIFIED_REPLY = (
    "I cannot verify an answer to this in the available policy documents."
)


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
        events: EventLog,
    ):
        self._agent = agent
        self._embedder = embedder
        self._index = index
        self._events = events
        self._sessions = SessionStore()

    async def handle(self, session_id: str | None, message: str) -> ChatResult:
        agent = self._agent()  # Raises ConfigurationError before any turn starts.
        session = self._sessions.get_or_create(session_id)
        async with session.lock:
            session.turns += 1
            turn = TurnContext(embedder=self._embedder, index=self._index)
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
            if turn.tool_calls and not turn.chunks:
                reply = UNVERIFIED_REPLY
            try:
                reply, citations = cite_reply(reply, turn.chunks)
            except InvalidCitation as exc:
                errors.append(f"invalid_citation: {exc}")
                reply = UNVERIFIED_REPLY
            session.add_exchange(message, reply)
            log(reply)
        return ChatResult(session.session_id, reply, citations)
