"""Embeddings from the configured model, adapted from workshop 6.

From ``scripts/embedding/embedding_comune.py``: batches of 16, float
encoding, and a check that every input received exactly one vector of the
same size, so an incomplete response never reaches the index.
"""

from typing import Protocol

from openai import OpenAI

from ..config import Settings

BATCH_SIZE = 16


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per text, in the same order."""
        ...


class EmbeddingError(RuntimeError):
    """Raised when the embedding service returns an unusable response."""


class OpenAIEmbedder:
    """OpenAI-compatible embeddings: OpenRouter in development, vLLM on release day."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._client: OpenAI | None = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self._client is None:
            self.settings.require_embeddings()
            self._client = OpenAI(
                api_key=self.settings.openai_api_key,
                base_url=self.settings.embedding_base_url,
                max_retries=2,
                timeout=60,
            )
        vectors: list[list[float]] = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start : start + BATCH_SIZE]
            response = self._client.embeddings.create(
                model=str(self.settings.embedding_model),
                input=batch,
                encoding_format="float",
            )
            by_index = {item.index: item.embedding for item in response.data}
            if len(response.data) != len(batch) or set(by_index) != set(
                range(len(batch))
            ):
                raise EmbeddingError("Incomplete embedding response.")
            vectors.extend(by_index[i] for i in range(len(batch)))
        if len({len(vector) for vector in vectors}) > 1:
            raise EmbeddingError("Embedding vectors have different sizes.")
        return vectors

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
