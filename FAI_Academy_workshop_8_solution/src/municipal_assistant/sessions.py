"""In-memory chat sessions keyed by the session cookie.

Follows the memory of workshops 3-6 (``conversation.py`` and
``context.py``): the history holds only Staff messages and the assistant's
final replies, and the oldest exchanges are dropped when it exceeds the
context budget. Tool calls and passages are not kept: policy facts must come
from chunks retrieved in the current turn, and their citation numbers are
valid only within it. No database: a restart starts every chat afresh.
"""

import asyncio
import secrets
from dataclasses import dataclass, field

from agents import TResponseInputItem

from .documents.chunking import count_tokens

HISTORY_TOKEN_BUDGET = 6000


@dataclass
class Session:
    session_id: str
    history: list[TResponseInputItem] = field(default_factory=list)
    turns: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def add_exchange(self, message: str, reply: str) -> None:
        self.history += [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]
        while len(self.history) > 2 and _tokens(self.history) > HISTORY_TOKEN_BUDGET:
            self.history = self.history[2:]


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


def _tokens(history: list[TResponseInputItem]) -> int:
    return sum(count_tokens(str(item.get("content", ""))) for item in history)
