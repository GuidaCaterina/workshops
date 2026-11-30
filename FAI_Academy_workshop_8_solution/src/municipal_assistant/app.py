"""HTTP API of the Latentia Civic Assistant."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from functools import cache
from pathlib import Path

from agents import Agent, Model
from fastapi import Cookie, FastAPI, File, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .agent import TurnContext, build_agent, chat_model
from .cases import CaseService
from .chat import ChatFailed, ChatService
from .config import ConfigurationError, Settings, load_settings
from .documents.embeddings import Embedder, OpenAIEmbedder
from .documents.index import PolicyIndex
from .documents.ingestion import DocumentIngestion, IngestionFailed, InvalidDocument
from .documents.ocr import OcrEngine, RapidOcrEngine
from .events import EventLog

SESSION_COOKIE = "session_id"


class ChatRequest(BaseModel):
    message: str = Field(min_length=1)


class Citation(BaseModel):
    document_id: str
    page: int = Field(ge=1)


class ChatResponse(BaseModel):
    reply: str
    citations: list[Citation]
    proposal_pending: bool


def create_app(
    settings: Settings | None = None,
    *,
    ocr_engine: OcrEngine | None = None,
    embedder: Embedder | None = None,
    model: Model | None = None,
) -> FastAPI:
    settings = settings or load_settings()
    ocr = ocr_engine or RapidOcrEngine(settings.ocr_timeout_seconds)
    embeddings = embedder or OpenAIEmbedder(settings)

    @cache
    def agent() -> Agent[TurnContext]:
        """Built on the first chat, so the app starts without model settings."""
        return build_agent(model or chat_model(settings))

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
        cases = CaseService(settings)
        app.state.chat = ChatService(
            agent,
            embeddings,
            index,
            cases,
            EventLog(settings.data_dir / "events.jsonl"),
        )
        try:
            yield
        finally:
            await cases.aclose()
            for resource in (ocr, embeddings, index):
                close = getattr(resource, "close", None)
                if close is not None:
                    close()

    app = FastAPI(title="Latentia Civic Assistant", lifespan=lifespan)
    app.state.settings = settings
    static_dir = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/", include_in_schema=False)
    def staff_page() -> FileResponse:
        return FileResponse(static_dir / "index.html")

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

    @app.post("/chat")
    async def chat(
        request: ChatRequest,
        response: Response,
        session_id: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> ChatResponse:
        chat_service: ChatService = app.state.chat
        try:
            result = await chat_service.handle(session_id, request.message)
        except ConfigurationError as exc:
            raise HTTPException(503, str(exc)) from exc
        except ChatFailed as exc:
            raise HTTPException(502, f"{exc} Please try again.") from exc
        response.set_cookie(
            SESSION_COOKIE, result.session_id, httponly=True, samesite="lax"
        )
        return ChatResponse(
            reply=result.reply,
            citations=[
                Citation(document_id=c.document_id, page=c.page)
                for c in result.citations
            ],
            proposal_pending=result.proposal_pending,
        )

    @app.post("/session/reset", status_code=204)
    def reset_session(
        response: Response,
        session_id: str | None = Cookie(default=None, alias=SESSION_COOKIE),
    ) -> Response:
        """Forget the current chat and expire its HttpOnly session cookie."""
        chat_service: ChatService = app.state.chat
        chat_service.reset(session_id)
        response.delete_cookie(
            SESSION_COOKIE, httponly=True, samesite="lax", path="/"
        )
        response.status_code = 204
        return response

    return app
