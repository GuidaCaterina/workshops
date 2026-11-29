"""The per-document quota of ``search_policies`` (``select_hits``).

The candidates reproduce the AC-03 baseline: the native housing-repairs PDF,
whose title repeats the query's words, held the ten best chunks, and the
scanned contact page with the out-of-hours number came 11th.
"""

from municipal_assistant.agent import select_hits
from municipal_assistant.documents.index import SearchHit


def hit(document_id: str, number: int, score: float) -> SearchHit:
    return SearchHit(
        chunk_id=f"{document_id}#{number}",
        document_id=document_id,
        pages=[1],
        text=f"chunk {number}",
        section="",
        filename=f"{document_id}.pdf",
        score=score,
    )


HOUSING = [hit("housing", n, 0.63 - n / 100) for n in range(1, 11)]


def test_one_document_cannot_take_every_place():
    candidates = [*HOUSING, hit("contact", 2, 0.52), hit("contact", 1, 0.51)]

    chosen = select_hits(candidates)

    assert [h.chunk_id for h in chosen] == [
        "housing#1",
        "housing#2",
        "housing#3",
        "contact#2",
        "contact#1",
    ]


def test_a_single_document_still_fills_every_place():
    chosen = select_hits(HOUSING)

    assert [h.chunk_id for h in chosen] == [f"housing#{n}" for n in range(1, 6)]
