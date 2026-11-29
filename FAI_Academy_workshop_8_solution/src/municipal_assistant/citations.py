"""Citation check, adapted from the workshop 6 ``cite_answer``.

The agent marks supporting passages with the temporary numbers that
``search_policies`` gave them in this turn, e.g. ``[1]`` or ``[1, 3]``. The
app keeps only numbers that match a chunk returned in this turn and takes the
document ID and pages from that chunk's metadata: the model never supplies
IDs or page numbers. Markers are removed from the reply, since the numbers
mean nothing outside the turn.
"""

import re
from dataclasses import dataclass

from .documents.index import SearchHit

# Citation numbers are small (at most a few searches of 5 chunks per turn), so
# a bracketed year such as "[2024]" is text, not a citation.
MARKER = re.compile(r"\s*\[(\d{1,2}(?:\s*,\s*\d{1,2})*)\]")


class InvalidCitation(ValueError):
    """Raised when the reply cites a number that no chunk of this turn has."""


@dataclass(frozen=True)
class PageCitation:
    document_id: str
    page: int


def cite_reply(reply: str, chunks: list[SearchHit]) -> tuple[str, list[PageCitation]]:
    numbers = [int(n) for marker in MARKER.findall(reply) for n in marker.split(",")]
    invalid = [n for n in numbers if not 1 <= n <= len(chunks)]
    if invalid:
        raise InvalidCitation(f"Cited numbers without a chunk: {invalid}")
    citations: list[PageCitation] = []
    for n in dict.fromkeys(numbers):
        chunk = chunks[n - 1]
        if not chunk.document_id or not chunk.pages or min(chunk.pages) < 1:
            raise InvalidCitation(f"Chunk {chunk.chunk_id} lacks document or page.")
        for page in chunk.pages:
            citation = PageCitation(chunk.document_id, page)
            if citation not in citations:
                citations.append(citation)
    return MARKER.sub("", reply).strip(), citations
