import json
from copy import deepcopy
from pathlib import Path

import pytest
from pypdf import PdfWriter

from municipal_assistant.ingestion.config import PipelineConfig
from municipal_assistant.ingestion.inventory import hash_file
from municipal_assistant.ingestion.schemas import ExpectedManifest

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def example_data():
    return json.loads(
        (PROJECT_ROOT / "data/fife/examples.json").read_text(encoding="utf-8")
    )


@pytest.fixture
def manifest_data():
    return json.loads(
        (PROJECT_ROOT / "data/fife/manifest.expected.json").read_text(encoding="utf-8")
    )


@pytest.fixture
def config_data():
    return json.loads(
        (PROJECT_ROOT / "config/document-preparation.json").read_text(encoding="utf-8")
    )


@pytest.fixture
def sample_corpus(tmp_path, manifest_data, config_data, example_data):
    """PDF sintetico: tutti i test di errore lavorano su copie temporanee."""
    path = tmp_path / "corpus/sample.pdf"
    path.parent.mkdir()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(path)
    doc = deepcopy(manifest_data["documents"][0])
    digest = hash_file(path)
    doc.update(
        source_path="corpus/sample.pdf",
        source_sha256=digest,
        document_version=f"sha256:{digest}",
        page_count=1,
        size_bytes=path.stat().st_size,
    )
    doc["treatment"]["native_text_pages"] = [1]
    manifest_data.update(
        documents=[doc], expected_document_count=1, expected_page_count=1
    )
    config_data["directories"]["corpus"] = "corpus"
    config = PipelineConfig.model_validate(config_data)
    manifest = ExpectedManifest.model_validate(manifest_data)
    for relative, data in (
        ("config/document-preparation.json", config_data),
        (config.manifest_path, manifest_data),
        (config.examples_path, example_data),
        (
            config.inspection.annotations_path,
            {"schema_version": "1.0", "annotations": []},
        ),
        (config.tables.annotations_path, {"schema_version": "1.0", "annotations": []}),
        (config.ocr.annotations_path, {"schema_version": "1.0", "annotations": []}),
        (
            config.native_annotations_path,
            {"schema_version": "1.0", "annotations": []},
        ),
    ):
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data), encoding="utf-8")
    return tmp_path, config, manifest, path
