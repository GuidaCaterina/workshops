"""Local Qdrant index of Policy document chunks, adapted from workshop 6.

Workshop 6 filled a prepared collection once from an export; here the
collection is created by the first upload and grows at runtime. Each
document's chunks are written as ``processing`` and switched to ``ready``
only once all of them are stored; search returns only ``ready`` chunks, and
a failed write removes the document's chunks.
"""

import threading
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from .chunking import Chunk

COLLECTION = "policy_chunks"


class IndexWriteError(RuntimeError):
    """Raised when vectors do not match the chunks or the collection."""


@dataclass(frozen=True)
class SearchHit:
    chunk_id: str
    document_id: str
    pages: list[int]
    text: str
    section: str
    filename: str
    score: float


def _document_filter(document_id: str) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(
                key="document_id", match=models.MatchValue(value=document_id)
            )
        ]
    )


READY = models.Filter(
    must=[models.FieldCondition(key="status", match=models.MatchValue(value="ready"))]
)


class PolicyIndex:
    """One client per storage path, as local Qdrant requires; calls are serialised."""

    def __init__(self, path: Path):
        path.mkdir(parents=True, exist_ok=True)
        self._client = QdrantClient(path=str(path))
        self._lock = threading.Lock()

    def add_document(
        self,
        document_id: str,
        filename: str,
        chunks: list[Chunk],
        vectors: list[list[float]],
        embedding_model: str | None,
    ) -> None:
        if not chunks or len(vectors) != len(chunks):
            raise IndexWriteError("Each chunk needs exactly one vector.")
        size = len(vectors[0])
        if any(len(vector) != size for vector in vectors):
            raise IndexWriteError("Vectors have different sizes.")
        points = [
            models.PointStruct(
                id=str(uuid5(NAMESPACE_URL, f"{document_id}/{number}")),
                vector=vector,
                payload={
                    "chunk_id": f"{document_id}#{number}",
                    "document_id": document_id,
                    "filename": filename,
                    "pages": chunk.pages,
                    "section": chunk.section,
                    "text": chunk.text,
                    "embedding_model": embedding_model,
                    "status": "processing",
                },
            )
            for number, (chunk, vector) in enumerate(zip(chunks, vectors), 1)
        ]
        with self._lock:
            try:
                self._ensure_collection(size)
                self._client.upsert(COLLECTION, points=points, wait=True)
                self._client.set_payload(
                    COLLECTION,
                    payload={"status": "ready"},
                    points=_document_filter(document_id),
                    wait=True,
                )
            except Exception:
                self._remove(document_id)
                raise

    def search(self, vector: list[float], *, limit: int) -> list[SearchHit]:
        with self._lock:
            if not self._client.collection_exists(COLLECTION):
                return []
            points = self._client.query_points(
                COLLECTION,
                query=vector,
                query_filter=READY,
                limit=limit,
                with_payload=True,
            ).points
        return [
            SearchHit(
                chunk_id=p.payload["chunk_id"],
                document_id=p.payload["document_id"],
                pages=list(p.payload["pages"]),
                text=p.payload["text"],
                section=p.payload["section"],
                filename=p.payload["filename"],
                score=p.score,
            )
            for p in points
            if p.payload is not None
        ]

    def close(self) -> None:
        self._client.close()

    def _ensure_collection(self, size: int) -> None:
        if not self._client.collection_exists(COLLECTION):
            self._client.create_collection(
                COLLECTION,
                vectors_config=models.VectorParams(
                    size=size, distance=models.Distance.COSINE
                ),
            )
        params = self._client.get_collection(COLLECTION).config.params.vectors
        if not isinstance(params, models.VectorParams) or params.size != size:
            raise IndexWriteError(
                "The index was built with a different embedding size: "
                "use an empty QDRANT_PATH after changing EMBEDDING_MODEL."
            )

    def _remove(self, document_id: str) -> None:
        if self._client.collection_exists(COLLECTION):
            self._client.delete(
                COLLECTION,
                points_selector=models.FilterSelector(
                    filter=_document_filter(document_id)
                ),
                wait=True,
            )
