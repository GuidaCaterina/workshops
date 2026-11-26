"""Runs the Workshop 5 pipeline and displays chunks without calling an LLM."""

import argparse
import json
from collections import Counter
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]
CONFIG = "config/latentia-document-preparation.json"
EXPORT = ROOT / "output/latentia-documents/exports/all/current.json"


def comando_documenti(*argomenti):
    """Reuses the original commands without introducing new chunking logic."""
    subprocess.run(
        [sys.executable, str(ROOT / "main.py"), "documents",
         "--config", CONFIG, *argomenti],
        cwd=ROOT,
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", "--verifica", dest="verifica", action="store_true",
        help="Check and display the existing export without rerunning the pipeline.",
    )
    parser.add_argument("--examples", "--esempi", dest="esempi", type=int, default=3, help="Number of chunks to display.")
    args = parser.parse_args()
    if args.esempi < 0:
        parser.error("--examples must be zero or greater")

    try:
        if not args.verifica:
            print("Preparing local OCR models (downloads only if needed).", flush=True)
            comando_documenti("prepare-ocr")
            print("Running extraction, OCR, cleaning, chunking and export from Workshop 5.", flush=True)
            comando_documenti("export")

        if not EXPORT.exists():
            print("Export missing: first run uv run --frozen python fase_1.py")
            return 1

        # The original validator checks export integrity and consistency.
        comando_documenti("validate-export", str(EXPORT), "--check-sources")
        pointer = json.loads(EXPORT.read_text(encoding="utf-8"))
        directory = EXPORT.parent / pointer["run_path"]
        chunks_path = directory / "chunks.jsonl"
        chunks = [json.loads(line) for line in chunks_path.read_text(encoding="utf-8").splitlines()
                  if line.strip()]
        if not chunks:
            raise ValueError("The export contains no chunks.")

        print("\nEXPORTED CHUNKS")
        counts = Counter(chunk["metadata"]["document_id"] for chunk in chunks)
        for document, count in sorted(counts.items()):
            print(f"  {document}: {count} chunk")
        tokens = [chunk["token_count"] for chunk in chunks]
        print(f"Total: {len(counts)} documents, {len(chunks)} chunk")
        print(f"Tokens per chunk: min {min(tokens)}, max {max(tokens)}")
        print(f"Full file: {chunks_path}")

        for chunk in chunks[:args.esempi]:
            meta = chunk["metadata"]
            print(f"\n--- {chunk['chunk_id']} | {chunk['token_count']} token ---")
            print(f"Source: {meta['source_path']} | Pages: {meta['page_numbers']}")
            print(chunk["text"])

        print("\nCheck complete. Compare the displayed text with the referenced PDF pages.")
        return 0
    except subprocess.CalledProcessError as error:
        print("\nPipeline or validation failed: see the error above.")
        return error.returncode
    except (OSError, ValueError, KeyError) as error:
        print(f"\nCannot read the export: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
