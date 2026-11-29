"""Preview how a PDF is read, without embeddings or indexing (no API cost).

Usage: ``uv run python -m municipal_assistant.documents path/to/policy.pdf``
"""

import argparse
from pathlib import Path

from .chunking import chunk_document
from .extraction import ExtractionError, extract_document
from .ocr import RapidOcrEngine


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Show the text and chunks extracted from one PDF."
    )
    parser.add_argument("pdf", type=Path)
    args = parser.parse_args()
    ocr = RapidOcrEngine()
    try:
        document = extract_document(args.pdf, ocr, fallback_title=args.pdf.stem)
    except ExtractionError as exc:
        print(f"Cannot read {args.pdf}: {exc}")
        return 1
    finally:
        ocr.close()
    chunks = chunk_document(document)
    print(f"Title: {document.title}")
    print(f"Pages ({document.page_count}): {document.routes}")
    print(f"Chunks: {len(chunks)}")
    for number, chunk in enumerate(chunks, 1):
        print(f"\n=== chunk {number} | pages {chunk.pages} | section {chunk.section!r}")
        print(chunk.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
