"""HTTP API of the Latentia Civic Assistant."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from .config import ConfigurationError, Settings, load_settings
from .documents.embeddings import Embedder, OpenAIEmbedder
from .documents.index import PolicyIndex
from .documents.ingestion import DocumentIngestion, IngestionFailed, InvalidDocument
from .documents.ocr import OcrEngine, RapidOcrEngine


def create_app(
    settings: Settings | None = None,
    *,
    ocr_engine: OcrEngine | None = None,
    embedder: Embedder | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    ocr = ocr_engine or RapidOcrEngine()
    embeddings = embedder or OpenAIEmbedder(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        index = PolicyIndex(settings.qdrant_path)
        app.state.policy_index = index
        app.state.ingestion = DocumentIngestion(
            settings.data_dir,
            ocr,
            embeddings,
            index,
            embedding_model=settings.embedding_model,
        )
        try:
            yield
        finally:
            for resource in (ocr, embeddings, index):
                close = getattr(resource, "close", None)
                if close is not None:
                    close()

    app = FastAPI(title="Latentia Civic Assistant", lifespan=lifespan)
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/documents", status_code=201)
    async def upload_document(file: UploadFile = File(...)) -> dict[str, str]:
        """Process one PDF synchronously; ``ready`` only once it is searchable."""
        content = await file.read()
        ingestion: DocumentIngestion = app.state.ingestion
        try:
            document = await run_in_threadpool(
                ingestion.ingest, file.filename or "", content
            )
        except InvalidDocument as exc:
            raise HTTPException(422, f"{exc} The document is not ready.") from exc
        except ConfigurationError as exc:
            raise HTTPException(503, str(exc)) from exc
        except IngestionFailed as exc:
            raise HTTPException(
                502, "Document processing failed. The document is not ready."
            ) from exc
        return {"document_id": document.document_id, "status": "ready"}

    return app
