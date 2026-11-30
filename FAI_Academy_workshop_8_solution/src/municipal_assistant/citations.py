"""Validate policy passage citations and derive document/page metadata.

Accept single numbers, comma-separated lists and inclusive ASCII-hyphen ranges.
Numbers refer only to chunks returned in this turn. Numeric-looking markers
with malformed syntax are errors; bracketed years and text labels stay as text.
"""

import re
from dataclasses import dataclass

from .documents.index import SearchHit

MARKER = re.compile(r"\s*\[([^\[\]\n]*)\]")
PART = re.compile(r"([0-9]{1,2})(?:\s*-\s*([0-9]{1,2}))?")


class InvalidCitation(ValueError):
    """Raised for malformed citations or references without supporting metadata."""


@dataclass(frozen=True)
class PageCitation:
    document_id: str
    page: int


def _is_citation(content: str) -> bool:
    content = content.strip()
    # Preserve bracketed years, as in the existing contract, and text labels
    # such as [Case service]. Passage numbers are at most two digits.
    return (
        re.fullmatch(r"[0-9]{4}", content) is None
        and re.match(r"[-+.,;\s]*[0-9]", content) is not None
    )


def _numbers(content: str, chunk_count: int) -> list[int]:
    numbers: list[int] = []
    for part in content.split(","):
        match = PART.fullmatch(part.strip())
        if match is None:
            raise InvalidCitation(f"Malformed citation: [{content}]")
        start = int(match[1])
        end = int(match[2]) if match[2] is not None else start
        # Validate before expanding, including the bounds of the entire range.
        if not 1 <= start <= end <= chunk_count:
            raise InvalidCitation(f"Citation outside returned chunks: [{content}]")
        numbers.extend(range(start, end + 1))
    return numbers


def cite_reply(reply: str, chunks: list[SearchHit]) -> tuple[str, list[PageCitation]]:
    numbers: list[int] = []
    for marker in MARKER.finditer(reply):
        if _is_citation(marker[1]):
            numbers.extend(_numbers(marker[1], len(chunks)))

    citations: list[PageCitation] = []
    for n in dict.fromkeys(numbers):
        chunk = chunks[n - 1]
        if not chunk.document_id or not chunk.pages or min(chunk.pages) < 1:
            raise InvalidCitation(f"Chunk {chunk.chunk_id} lacks document or page.")
        for page in chunk.pages:
            citation = PageCitation(chunk.document_id, page)
            if citation not in citations:
                citations.append(citation)

    text = MARKER.sub(
        lambda marker: "" if _is_citation(marker[1]) else marker[0], reply
    ).strip()
    return text, citations
