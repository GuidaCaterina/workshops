from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from municipal_assistant.ingestion.schemas import (
    Chunk,
    ChunkMetadata,
    Document,
    Element,
    ExpectedManifest,
    RecordSet,
    chunk_identifier,
    hash_text,
)


def resign(data):
    chunk = data["chunks"][0]
    meta = ChunkMetadata.model_validate(chunk["metadata"])
    chunk["content_hash"] = hash_text(chunk["text"])
    chunk["chunk_id"] = chunk_identifier(
        meta, chunk["content_hash"], chunk["element_ids"]
    )


def test_examples_are_usable_by_all_modules(example_data):
    records = RecordSet.model_validate(example_data)
    assert Document.model_validate_json(records.documents[0].model_dump_json())
    assert Element.model_validate_json(records.elements[0].model_dump_json())
    assert Chunk.model_validate_json(records.chunks[0].model_dump_json())
    assert RecordSet.model_validate_json(records.model_dump_json()) == records


@pytest.mark.parametrize(
    "kind,field",
    [
        ("documents", "document_id"),
        ("documents", "source_sha256"),
        ("documents", "document_version"),
        ("documents", "date_status"),
        ("documents", "published_at"),
        ("documents", "updated_at"),
        ("documents", "acquired_at"),
        ("elements", "element_id"),
        ("elements", "document_id"),
        ("elements", "section_id"),
        ("chunks", "chunk_id"),
        ("chunks", "element_ids"),
    ],
)
def test_required_fields_cannot_be_missing(example_data, kind, field):
    del example_data[kind][0][field]
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize(
    "kind,field",
    [
        ("documents", "document_id"),
        ("elements", "element_id"),
        ("chunks", "chunk_id"),
    ],
)
def test_identifiers_cannot_be_empty(example_data, kind, field):
    example_data[kind][0][field] = ""
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize(
    "kind,field",
    [
        ("documents", "status"),
        ("elements", "extraction_status"),
    ],
)
def test_unknown_states_are_rejected(example_data, kind, field):
    example_data[kind][0][field] = "success_maybe"
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize("pages", [[], [0], [-1], [True], [1, 1], [2, 1], [99]])
def test_element_pages_must_exist(example_data, pages):
    example_data["elements"][0]["page_numbers"] = pages
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


def test_orphan_document_is_rejected(example_data):
    example_data["elements"][0]["document_id"] = "missing-doc"
    with pytest.raises(ValidationError, match="Documento inesistente"):
        RecordSet.model_validate(example_data)


def test_orphan_element_is_rejected(example_data):
    example_data["chunks"][0]["element_ids"] = ["missing-element"]
    resign(example_data)
    with pytest.raises(ValidationError, match="Elemento inesistente"):
        RecordSet.model_validate(example_data)


def test_wrong_chunk_page_is_rejected(example_data):
    example_data["chunks"][0]["metadata"]["page_numbers"] = [2]
    resign(example_data)
    with pytest.raises(ValidationError, match="pagine del chunk"):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("corpus_version", "wrong-v2"),
        ("document_version", "wrong-v2"),
        ("source_sha256", "0" * 64),
        ("source_url", "https://www.fife.gov.uk/wrong"),
        ("audience", ["factored_homeowners"]),
        ("language", "it"),
        ("geographic_scope", "Wrong city"),
        ("source_path", "other/file.pdf"),
    ],
)
def test_chunk_provenance_must_match_document(example_data, field, value):
    example_data["chunks"][0]["metadata"][field] = value
    resign(example_data)
    with pytest.raises(ValidationError, match="non coerente con la fonte"):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("section_id", "different-section"),
        ("element_type", "text"),
        ("extraction_method", "ocr"),
    ],
)
def test_chunk_provenance_must_match_elements(example_data, field, value):
    example_data["chunks"][0]["metadata"][field] = value
    resign(example_data)
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize(
    "state", ["needs_review", "extraction_failed", "excluded", "pending"]
)
def test_diagnostic_elements_cannot_supply_usable_chunks(example_data, state):
    element = example_data["elements"][0]
    element["extraction_status"] = state
    element["review_notes"] = ["Contenuto da verificare alla fonte"]
    if state == "excluded":
        element["exclusion_reason"] = "Contenuto decorativo"
    Element.model_validate(element)
    with pytest.raises(ValidationError, match="elemento non utilizzabile"):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize("state", ["needs_review", "extraction_failed", "excluded"])
def test_chunk_metadata_accepts_only_ok(example_data, state):
    example_data["chunks"][0]["metadata"]["extraction_status"] = state
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize("state", ["needs_review", "extraction_failed"])
def test_errors_require_review_notes(example_data, state):
    element = example_data["elements"][0]
    element.update(extraction_status=state, review_notes=[])
    with pytest.raises(ValidationError, match="review_notes"):
        Element.model_validate(element)


def test_exclusions_require_a_reason(example_data):
    element = example_data["elements"][0]
    element.update(extraction_status="excluded", exclusion_reason=None)
    with pytest.raises(ValidationError, match="exclusion_reason"):
        Element.model_validate(element)


def test_empty_is_different_from_failed(example_data):
    element = example_data["elements"][0]
    element.update(text="", extraction_status="empty", review_notes=[])
    assert Element.model_validate(element).extraction_status == "empty"
    element["text"] = "not empty"
    with pytest.raises(ValidationError):
        Element.model_validate(element)


@pytest.mark.parametrize("field", ["published_at", "updated_at"])
def test_unknown_dates_are_explicit(example_data, field):
    example_data["documents"][0][field] = None
    example_data["documents"][0]["date_status"][field] = {
        "status": "unknown",
        "source": None,
        "reason": "Fixture: data non disponibile",
    }
    doc = Document.model_validate(example_data["documents"][0])
    assert getattr(doc, field) is None
    assert getattr(doc.date_status, field).status == "unknown"
    assert getattr(doc.date_status, field).reason


def test_unknown_date_needs_reason(example_data):
    example_data["documents"][0]["date_status"]["published_at"]["reason"] = None
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


def test_known_date_has_iso_format_and_evidence(example_data):
    doc = example_data["documents"][0]
    doc["published_at"] = "2026-10-06"
    doc["date_status"]["published_at"] = {
        "status": "known",
        "source": "Fixture: data visibile a pagina 1",
        "reason": None,
    }
    assert Document.model_validate(doc).published_at.isoformat() == "2026-10-06"
    doc["date_status"]["published_at"]["source"] = None
    with pytest.raises(ValidationError):
        Document.model_validate(doc)


@pytest.mark.parametrize(
    "value", ["06/10/2026", "2026", "2026-02-30", "2026-10-06T00:00:00Z"]
)
def test_source_dates_have_consistent_format(example_data, value):
    example_data["documents"][0]["published_at"] = value
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


def test_known_and_unknown_date_state_cannot_conflict(example_data):
    example_data["documents"][0]["published_at"] = "2026-10-06"
    with pytest.raises(ValidationError, match="date_status"):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize("value", ["2026-10-08T10:00:00", "2026-10-08T10:00:00+02:00"])
def test_timestamps_must_be_utc(example_data, value):
    example_data["documents"][0]["acquired_at"] = value
    with pytest.raises(ValidationError):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize(
    "value", ["C:/file.pdf", "/file.pdf", "../file.pdf", "a/../file.pdf", "a\\file.pdf"]
)
def test_source_paths_are_portable(example_data, value):
    example_data["documents"][0]["source_path"] = value
    with pytest.raises(ValidationError):
        Document.model_validate(example_data["documents"][0])


@pytest.mark.parametrize(
    "value",
    [
        "https://example.com/fife",
        "http://www.fife.gov.uk/test",
        "https://www.fife.gov.uk.evil.example/test",
    ],
)
def test_sources_must_be_official(example_data, value):
    example_data["documents"][0]["source_url"] = value
    with pytest.raises(ValidationError):
        Document.model_validate(example_data["documents"][0])


def test_table_preserves_blank_and_unreadable_cells(example_data):
    element = example_data["elements"][0]
    element.update(
        element_type="table", headers=["Material", "Advice"], rows=[["Paint", ""]]
    )
    assert Element.model_validate(element).rows == [["Paint", ""]]
    element["headers"] = ["Material", ""]
    assert Element.model_validate(element).headers[1] == ""
    element["rows"] = [["Paint", None]]
    with pytest.raises(ValidationError, match="illeggibili"):
        Element.model_validate(element)
    element.update(extraction_status="needs_review", review_notes=["Cella illeggibile"])
    assert Element.model_validate(element).rows[0][1] is None


def test_table_columns_cannot_be_lost(example_data):
    element = example_data["elements"][0]
    element.update(element_type="table", headers=["Item", "Units"], rows=[["Sofa"]])
    with pytest.raises(ValidationError, match="cella per intestazione"):
        Element.model_validate(element)


def test_bbox_page_and_coordinates_are_validated(example_data):
    element = example_data["elements"][0]
    element["bbox"] = [
        {"page_number": 2, "coordinates": [1, 2, 3, 4], "unit": "pdf_points"}
    ]
    with pytest.raises(ValidationError):
        Element.model_validate(element)
    element["bbox"][0].update(page_number=1, coordinates=[4, 2, 3, 4])
    with pytest.raises(ValidationError):
        Element.model_validate(element)


def test_chunk_hash_detects_changed_text(example_data):
    example_data["chunks"][0]["text"] += " changed"
    with pytest.raises(ValidationError, match="content_hash"):
        RecordSet.model_validate(example_data)


def test_chunk_id_does_not_depend_on_run_timestamp(example_data):
    first = RecordSet.model_validate(example_data).chunks[0]
    example_data["chunks"][0]["metadata"]["ingested_at"] = datetime(
        2030, 1, 1, tzinfo=timezone.utc
    )
    second = RecordSet.model_validate(example_data).chunks[0]
    assert first.chunk_id == second.chunk_id
    example_data["chunks"][0]["metadata"]["config_sha256"] = "0" * 64
    with pytest.raises(ValidationError, match="chunk_id"):
        RecordSet.model_validate(example_data)


@pytest.mark.parametrize("kind", ["documents", "elements", "chunks"])
def test_identifiers_are_unique(example_data, kind):
    example_data[kind].append(example_data[kind][0].copy())
    with pytest.raises(ValidationError, match="duplicati"):
        RecordSet.model_validate(example_data)


def test_expected_corpus_is_12_sources_and_46_pages(manifest_data):
    manifest = ExpectedManifest.model_validate(manifest_data)
    assert len(manifest.documents) == manifest.expected_document_count == 12
    assert (
        sum(doc.page_count for doc in manifest.documents)
        == manifest.expected_page_count
        == 46
    )
    assert manifest.documents[3].treatment.image_text_pages == [12]
    assert manifest.documents[9].treatment.footer_only_pages == [2]
    assert manifest.documents[10].treatment.image_table_pages == [1, 2, 3]


def test_available_source_dates_have_documented_origins(manifest_data):
    manifest = ExpectedManifest.model_validate(manifest_data)
    known = [doc for doc in manifest.documents if doc.updated_at is not None]
    assert len(known) == 9
    assert all(doc.published_at is None for doc in manifest.documents)
    for doc in known:
        assert doc.date_status.updated_at.status == "known"
        assert "#page=" in doc.date_status.updated_at.source
        assert "Last updated:" in doc.date_status.updated_at.source


@pytest.mark.parametrize(
    "change", ["missing_doc", "wrong_pages", "wrong_version", "bad_treatment"]
)
def test_manifest_cannot_hide_inconsistencies(manifest_data, change):
    if change == "missing_doc":
        manifest_data["documents"].pop()
    elif change == "wrong_pages":
        manifest_data["expected_page_count"] = 999
    elif change == "wrong_version":
        manifest_data["documents"][0]["corpus_version"] = "different"
    else:
        manifest_data["documents"][0]["treatment"]["image_text_pages"] = [99]
    with pytest.raises(ValidationError):
        ExpectedManifest.model_validate(manifest_data)
