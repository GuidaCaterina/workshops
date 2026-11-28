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
