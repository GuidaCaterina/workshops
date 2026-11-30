import pytest

from municipal_assistant.config import PROJECT_ROOT, ConfigurationError, Settings


def test_missing_case_service_settings_are_named():
    settings = Settings.from_env({"WORKSHOP_API_URL": "http://localhost:8001"})

    with pytest.raises(ConfigurationError, match="WORKSHOP_API_TOKEN"):
        settings.require_case_service()


def test_blank_model_settings_count_as_missing():
    settings = Settings.from_env({"OPENAI_API_KEY": "   "})

    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        settings.require_models()


def test_relative_paths_resolve_from_project_root():
    settings = Settings.from_env({"DATA_DIR": "custom"})

    assert settings.data_dir == PROJECT_ROOT / "custom"
    assert settings.qdrant_path == PROJECT_ROOT / "custom" / "qdrant"


def test_ocr_timeout_defaults_to_120_seconds_and_can_be_raised():
    assert Settings.from_env({}).ocr_timeout_seconds == 120
    assert Settings.from_env({"OCR_TIMEOUT_SECONDS": "900"}).ocr_timeout_seconds == 900


def test_an_invalid_ocr_timeout_is_named():
    with pytest.raises(ConfigurationError, match="OCR_TIMEOUT_SECONDS"):
        Settings.from_env({"OCR_TIMEOUT_SECONDS": "soon"})
