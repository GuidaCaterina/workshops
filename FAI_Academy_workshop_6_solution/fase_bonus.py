"""Rebuilds Qdrant with source links, reusing existing vectors."""
from datetime import datetime
import numpy as np
from pathlib import Path

import pymupdf
from qdrant_client import QdrantClient, models
from municipal_assistant.citations import source_metadata
from scripts.embedding.embedding_comune import leggi_chunk
from scripts.retrieval.fase_2 import MODELLI

ROOT = Path(__file__).resolve().parent


def same_vectors(before, after):
    expected = {str(p.id): np.asarray(p.vector) for p in before}
    # Cosine search compares directions after normalization.
    for point in after:
        if str(point.id) not in expected:
            return False
        v, w = expected[str(point.id)], np.asarray(point.vector)
        if not np.allclose(v / np.linalg.norm(v), w / np.linalg.norm(w),
                           rtol=1e-6, atol=1e-7):
            return False
    return True


def read_points(db, name):
    rows, offset = [], None
    while True:
        batch, offset = db.scroll(name, limit=128, offset=offset,
                                  with_payload=True, with_vectors=True)
        rows.extend(batch)
        if offset is None:
            return rows


def main():
    chunks = {c["chunk_id"]: c for c in leggi_chunk()}
    page_counts = {}
    for chunk in chunks.values():
        meta = source_metadata(chunk["metadata"], ROOT)
        path = ROOT / meta["source_path"]
        if str(path) not in page_counts:
            with pymupdf.open(path) as pdf:
                page_counts[str(path)] = len(pdf)
        if max(meta["page_numbers"]) > page_counts[str(path)]:
            raise ValueError("Page number outside the PDF: " + str(path))
        chunk["metadata"] = meta
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    current = ROOT / "qdrant_db"
    fresh = ROOT / f"qdrant_db_bonus_{stamp}"
    backup = ROOT / f"qdrant_db_before_bonus_{stamp}"
    # All replacement paths stay inside the project; nothing is deleted.
    assert all(p.resolve().parent == ROOT.resolve() for p in (current, fresh, backup))
    original = QdrantClient(path=str(current))
    rebuilt = QdrantClient(path=str(fresh))
    reports = []
    try:
        expected = {values[1] for values in MODELLI.values()}
        if {c.name for c in original.get_collections().collections} != expected:
            raise ValueError("Unexpected collections: stopped without replacing the database.")
        for model, name, dimensions in MODELLI.values():
            points = read_points(original, name)
            if points and ({p.payload["chunk_id"] for p in points} != set(chunks) or len(points) != len(chunks)):
                raise ValueError("Corpus mismatch in " + name)
            config = original.get_collection(name).config.params.vectors
            if config.size != dimensions:
                raise ValueError("Dimension mismatch in " + name)
            rebuilt.create_collection(name, vectors_config=config)
            if not points:
                reports.append(f"{name}: collection already empty; preserved empty, no vectors to migrate")
                continue
            for start in range(0, len(points), 64):
                batch = []
                for point in points[start:start+64]:
                    chunk = chunks[point.payload["chunk_id"]]
                    if point.payload["text"] != chunk["text"] or point.payload["embedding_model"] != model:
                        raise ValueError("Text/model mismatch: embeddings must be regenerated.")
                    payload = {**point.payload, "metadata": chunk["metadata"]}
                    batch.append(models.PointStruct(id=point.id, vector=point.vector, payload=payload))
                rebuilt.upsert(name, points=batch, wait=True)
            check = read_points(rebuilt, name)
            if len(check) != len(points) or not same_vectors(points, check):
                raise ValueError("Rebuilt vectors are not equivalent.")
            for point in check:
                assert point.payload["metadata"] == chunks[point.payload["chunk_id"]]["metadata"]
            reports.append(f"{name}: {len(check)} chunks; files, pages and links checked; equivalent vectors (float32 tolerance)")
    finally:
        original.close()
        rebuilt.close()
    current.rename(backup)
    try:
        fresh.rename(current)
    except Exception:
        backup.rename(current)
        raise
    print("\n".join(reports))
    print("Original backup: " + backup.name)
    print("Database rebuilt. No embedding/API calls.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
