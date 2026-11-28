"""Chunks with provenance, adapted from the workshop 5 chunking step.

Same budgets and tokenizer as workshop 5 (``cl100k_base``, target 400,
maximum 512, overlap 50 tokens within the same section). A chunk starts
with the document title and section heading and never crosses a section.
Unlike workshop 5 it also never crosses a page, so every chunk cites the
single page its text comes from (``pages`` stays a list for the payload). Tables become their own chunks with
the header repeated, so headers and values stay associated.
"""

import re
from dataclasses import dataclass
from functools import lru_cache

import tiktoken
from tiktoken import Encoding

from .extraction import Block, ExtractedDocument, Table, table_header, table_row

TOKENIZER = "cl100k_base"
TARGET_TOKENS = 400
MAX_TOKENS = 512
OVERLAP_TOKENS = 50


@dataclass(frozen=True)
class Chunk:
    text: str
    pages: list[int]
    section: str


@lru_cache(maxsize=1)
def get_encoding() -> Encoding:
    return tiktoken.get_encoding(TOKENIZER)


def count_tokens(text: str) -> int:
    return len(get_encoding().encode(text, disallowed_special=()))


def chunk_document(document: ExtractedDocument) -> list[Chunk]:
    chunks: list[Chunk] = []
    for section, blocks in _sections(document):
        prefix = _prefix(document.title, section)
        flow: list[Block] = []
        for block in blocks:
            if block.table is not None:
                chunks.extend(_flow_chunks(prefix, section, flow))
                flow = []
                chunks.extend(_table_chunks(prefix, section, block.page, block.table))
            else:
                flow.append(block)
        chunks.extend(_flow_chunks(prefix, section, flow))
    return chunks


def _sections(document: ExtractedDocument):
    section, blocks = "", []
    for block in document.blocks:
        if block.kind == "heading":
            if blocks:
                yield section, blocks
            section, blocks = block.text, []
        else:
            blocks.append(block)
    if blocks:
        yield section, blocks


def _prefix(title: str, section: str) -> str:
    labels = [title] if not section or section == title else [title, section]
    return "\n".join(labels) + "\n\n"


def _flow_chunks(prefix: str, section: str, blocks: list[Block]) -> list[Chunk]:
    """Pack whole blocks up to the target; split only blocks that do not fit."""
    chunks: list[Chunk] = []
    body: list[tuple[str, int]] = []
    for block in blocks:
        if count_tokens(prefix + block.text) > TARGET_TOKENS:
            if body:
                chunks.append(_chunk(prefix, section, body))
                body = []
            # split_text already overlaps consecutive pieces of the same block.
            chunks.extend(
                _chunk(prefix, section, [(text, block.page)])
                for text in split_text(block.text, prefix)
            )
            continue
        piece = (block.text, block.page)
        if body and body[-1][1] != block.page:
            # A new page starts a new chunk, so each Citation names one page.
            chunks.append(_chunk(prefix, section, body))
            body = [piece]
        elif body and count_tokens(prefix + _join([*body, piece])) > TARGET_TOKENS:
            chunks.append(_chunk(prefix, section, body))
            body = [*_overlap(prefix, body[-1], piece), piece]
        else:
            body.append(piece)
    if body:
        chunks.append(_chunk(prefix, section, body))
    return chunks


def _overlap(
    prefix: str, previous: tuple[str, int], following: tuple[str, int]
) -> list[tuple[str, int]]:
    """About 50 tokens from the end of the previous block, if within the maximum."""
    text, page = previous
    tail = _tail(text)
    if len(tail) < len(text) and " " in tail:
        tail = tail[tail.index(" ") + 1 :]  # Start on a word boundary.
    tail = tail.strip()
    if not tail or count_tokens(prefix + _join([(tail, page), following])) > MAX_TOKENS:
        return []
    return [(tail, page)]


def _tail(text: str) -> str:
    """The last ``OVERLAP_TOKENS`` tokens of a text."""
    tokens = get_encoding().encode(text, disallowed_special=())
    return get_encoding().decode(tokens[-OVERLAP_TOKENS:])


def _join(pieces: list[tuple[str, int]]) -> str:
    return "\n\n".join(text for text, _ in pieces)


def _chunk(prefix: str, section: str, body: list[tuple[str, int]]) -> Chunk:
    return Chunk(prefix + _join(body), sorted({page for _, page in body}), section)


def _table_chunks(prefix: str, section: str, page: int, table: Table) -> list[Chunk]:
    fixed = prefix + "Table:\n" + table_header(table) + "\n"
    chunks: list[Chunk] = []
    rows: list[str] = []
    for row in (table_row(r) for r in table.rows):
        if rows and count_tokens(fixed + "\n".join([*rows, row])) > TARGET_TOKENS:
            chunks.append(Chunk(fixed + "\n".join(rows), [page], section))
            rows = []
        rows.append(row)
    chunks.append(Chunk(fixed + "\n".join(rows), [page], section))
    return chunks


def split_text(text: str, prefix: str) -> list[str]:
    """Split a long block at sentence or word boundaries, with local overlap.

    Simplified from workshop 5 ``split_text``: binary search for the longest
    piece within the target, then back off to the last sentence or space in
    its final quarter; the next piece restarts about 50 tokens earlier.
    """
    pieces: list[str] = []
    start = 0
    while start < len(text):
        low, high, best = start + 1, len(text), start
        while low <= high:
            middle = (low + high) // 2
            if count_tokens(prefix + text[start:middle]) <= TARGET_TOKENS:
                best, low = middle, middle + 1
            else:
                high = middle - 1
        if best == start:
            raise ValueError("The section heading alone exceeds the chunk budget.")
        end = best
        if end < len(text):
            floor = start + max(1, (end - start) * 3 // 4)
            window = text[start:end]
            sentences = [
                m.end() + start
                for m in re.finditer(r"[.!?;:]\s+", window)
                if m.end() + start >= floor
            ]
            spaces = [
                m.end() + start
                for m in re.finditer(r"\s+", window)
                if m.end() + start >= floor
            ]
            end = (sentences or spaces or [end])[-1]
        pieces.append(text[start:end].strip())
        if end >= len(text):
            break
        overlap = len(_tail(text[start:end]))
        restart = max(start + 1, end - overlap)
        space = text.find(" ", restart, end)
        start = space + 1 if space != -1 else end
    return [piece for piece in pieces if piece]
