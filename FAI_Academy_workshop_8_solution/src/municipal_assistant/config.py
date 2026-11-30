"""Environment-based settings for the Latentia Civic Assistant.

Adapted from the workshop 1-6 ``config.py``: values come from the process
environment, optionally loaded from ``.env`` at the project root, and are
validated before the code that needs them runs. The ``JUDGE_*`` settings
belong to the acceptance test runner, not to the app (ADR 0002).
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ConfigurationError(ValueError):
    """Raised when a required setting is missing or invalid."""


@dataclass(frozen=True)
class Settings:
    workshop_api_url: str | None
    workshop_api_token: str | None
    openai_base_url: str | None
    openai_api_key: str | None
    model_name: str | None
    embedding_base_url: str | None
    embedding_model: str | None
    data_dir: Path
    qdrant_path: Path
    ocr_timeout_seconds: float = 120  # Raise it only under ARM64 emulation.

    @classmethod
    def from_env(cls, environ: Mapping[str, str]) -> "Settings":
        data_dir = _path(environ, "DATA_DIR", "data")
        return cls(
            workshop_api_url=_text(environ, "WORKSHOP_API_URL"),
            workshop_api_token=_text(environ, "WORKSHOP_API_TOKEN"),
            openai_base_url=_text(environ, "OPENAI_BASE_URL"),
            openai_api_key=_text(environ, "OPENAI_API_KEY"),
            model_name=_text(environ, "MODEL_NAME"),
            embedding_base_url=_text(environ, "EMBEDDING_BASE_URL"),
            embedding_model=_text(environ, "EMBEDDING_MODEL"),
            data_dir=data_dir,
            qdrant_path=_path(environ, "QDRANT_PATH", str(data_dir / "qdrant")),
            ocr_timeout_seconds=_seconds(environ, "OCR_TIMEOUT_SECONDS", 120),
        )

    def require_models(self) -> None:
        """Fail early, naming every missing generation or embedding setting."""
        _require(
            OPENAI_BASE_URL=self.openai_base_url,
            OPENAI_API_KEY=self.openai_api_key,
            MODEL_NAME=self.model_name,
            EMBEDDING_BASE_URL=self.embedding_base_url,
            EMBEDDING_MODEL=self.embedding_model,
        )

    def require_embeddings(self) -> None:
        """Fail early, naming every missing embedding setting."""
        _require(
            EMBEDDING_BASE_URL=self.embedding_base_url,
            OPENAI_API_KEY=self.openai_api_key,
            EMBEDDING_MODEL=self.embedding_model,
        )

    def require_case_service(self) -> None:
        """Fail early, naming every missing Case service setting."""
        _require(
            WORKSHOP_API_URL=self.workshop_api_url,
            WORKSHOP_API_TOKEN=self.workshop_api_token,
        )


def load_settings() -> Settings:
    """Read settings from the environment, after loading the project ``.env``."""
    load_dotenv(PROJECT_ROOT / ".env")
    return Settings.from_env(os.environ)


def _text(environ: Mapping[str, str], name: str) -> str | None:
    return environ.get(name, "").strip() or None


def _path(environ: Mapping[str, str], name: str, default: str) -> Path:
    path = Path(_text(environ, name) or default)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _seconds(environ: Mapping[str, str], name: str, default: float) -> float:
    text = _text(environ, name)
    try:
        value = float(text) if text else default
    except ValueError:
        value = 0
    if value <= 0:
        raise ConfigurationError(f"{name} must be a positive number of seconds.")
    return value


def _require(**values: str | None) -> None:
    missing = [name for name, value in values.items() if not value]
    if missing:
        raise ConfigurationError(
            f"Missing settings: {', '.join(missing)}. "
            "Copy .env.example to .env and fill them in."
        )
