import pytest
from pydantic import ValidationError

from municipal_assistant.ingestion.config import PipelineConfig, resolve_path


def test_budget_and_mandatory_policy(config_data):
    config = PipelineConfig.model_validate(config_data)
    assert (
        config.chunking.target_tokens,
        config.chunking.max_tokens,
        config.chunking.overlap_tokens,
    ) == (400, 512, 50)
    assert config.chunking.overlap_scope == "text_same_section"
    assert config.image_policy.mixed_pages == "per_block"
    assert config.image_policy.informative_text == "required"
    assert config.image_policy.tables == "required"


@pytest.mark.parametrize(
    "field,value",
    [
        ("overlap_tokens", -1),
        ("overlap_tokens", 400),
        ("overlap_tokens", 513),
        ("target_tokens", 513),
        ("max_tokens", 0),
        ("overlap_tokens", True),
    ],
)
def test_invalid_chunking_is_rejected(config_data, field, value):
    config_data["chunking"][field] = value
    with pytest.raises(ValidationError):
        PipelineConfig.model_validate(config_data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("informative_text", "exclude"),
        ("tables", "optional"),
        ("mixed_pages", "native_text_only"),
        ("originals", "overwrite"),
        ("maps", "interpret"),
    ],
)
def test_mandatory_image_policy_cannot_be_disabled(config_data, field, value):
    config_data["image_policy"][field] = value
    with pytest.raises(ValidationError):
        PipelineConfig.model_validate(config_data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("timeout_seconds", 0),
        ("max_retries", -1),
        ("max_retries", 99),
        ("render_dpi", 0),
        ("preserve_raw_responses", False),
        ("inventory_engine_version", "unlocked"),
    ],
)
def test_extractor_settings_are_bounded(config_data, field, value):
    config_data["extractor"][field] = value
    with pytest.raises(ValidationError):
        PipelineConfig.model_validate(config_data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("output", "tmp/pdfs/dunfermline2/out"),
        ("output", "tmp"),
        ("work", "output/documents/work"),
        ("cache", "outside/cache"),
        ("renders", "work/documents/cache"),
        ("output", "../out"),
        ("output", "C:/out"),
        ("output", "/out"),
    ],
)
def test_directories_protect_originals_and_work_files(config_data, field, value):
    config_data["directories"][field] = value
    with pytest.raises(ValidationError):
        PipelineConfig.model_validate(config_data)


def test_relative_paths_survive_package_relocation(tmp_path, config_data):
    config = PipelineConfig.model_validate(config_data)
    path = resolve_path(tmp_path, config.directories.corpus)
    assert path == tmp_path / "tmp/pdfs/dunfermline2"


def test_resolved_output_alias_cannot_point_to_originals(tmp_path, config_data):
    corpus = tmp_path / "tmp/pdfs/dunfermline2"
    corpus.mkdir(parents=True)
    (tmp_path / "output").mkdir()
    try:
        (tmp_path / "output/documents").symlink_to(corpus, target_is_directory=True)
    except OSError:
        pytest.skip("Creazione symlink non disponibile su questo host")
    config = PipelineConfig.model_validate(config_data)
    with pytest.raises(ValidationError, match="sovrapposte"):
        config.resolve_directories(tmp_path)
