"""HTTP API of the Latentia Civic Assistant."""

from fastapi import FastAPI

from .config import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Latentia Civic Assistant")
    app.state.settings = settings or load_settings()

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
