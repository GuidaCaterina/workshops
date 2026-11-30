"""In-memory chat sessions keyed by the session cookie.

Follows the memory of workshops 3-6 (``conversation.py`` and
``context.py``): the history holds only Staff messages and the assistant's
final replies. As in ``prepare_context``, the saved history stays whole and
each turn sends the agent a copy reduced by ``truncate_oldest``: the oldest
user/assistant pairs are dropped until it fits the budget, counting each
message's text plus 4 tokens of overhead for role and separators. Tool
calls and passages are not kept: policy facts must come
from chunks retrieved in the current turn, and their citation numbers are
valid only within it. No database: a restart starts every chat afresh.

The session also keeps the chat's pending ``Proposal``, at most one: only
this chat's cookie can confirm or cancel it.
"""

import asyncio
import secrets
from dataclasses import dataclass, field

from agents import TResponseInputItem

from .documents.chunking import count_tokens
from .proposals import Proposal

HISTORY_TOKEN_BUDGET = 6000
MESSAGE_OVERHEAD = 4


@dataclass
class Session:
    session_id: str
    history: list[TResponseInputItem] = field(default_factory=list)
    turns: int = 0
    proposal: Proposal | None = None  # Pending until confirm or cancel.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def add_exchange(self, message: str, reply: str) -> None:
        self.history += [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]

    def staff_messages(self) -> list[str]:
        """Every Staff message saved in this chat, oldest first."""
        return [
            str(m.get("content", "")) for m in self.history if m.get("role") == "user"
        ]

    def context_history(self) -> list[TResponseInputItem]:
        """The most recent complete pairs that fit the budget; the history is unchanged."""
        trimmed = list(self.history)
        while trimmed and _message_tokens(trimmed) > HISTORY_TOKEN_BUDGET:
            trimmed = trimmed[2:]  # Drop the oldest user + assistant pair.
        return trimmed


class SessionStore:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}

    def get_or_create(self, session_id: str | None) -> Session:
        """Return the cookie's session, or a new one with a fresh random ID."""
        if session_id and session_id in self._sessions:
            return self._sessions[session_id]
        session = Session(secrets.token_urlsafe(24))
        self._sessions[session.session_id] = session
        return session

    def discard(self, session_id: str | None) -> None:
        """Forget one chat, including any pending Proposal it owns."""
        if session_id:
            self._sessions.pop(session_id, None)


def _message_tokens(messages: list[TResponseInputItem]) -> int:
    """Message text plus the per-message overhead, as in workshop 6 ``context.py``."""
    return sum(
        count_tokens(str(message.get("content", ""))) + MESSAGE_OVERHEAD
        for message in messages
    )
