"""Fase 6: fedeltà, annotazioni, metadati, replay e CLI offline."""

import json
import os
from collections import Counter
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from test_tables import native_tables as native_tables
from test_tables import run

from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.config import load_config
from municipal_assistant.ingestion.inventory import load_manifest
from municipal_assistant.ingestion.normalization_schemas import (
    NormalizationAnnotationSet,
    NormalizationBundle,
)
from municipal_assistant.ingestion.normalize import (
    boilerplate_reason,
    can_join_lines,
    clean_text,
    normalize_corpus,
    normalize_records,
)
from municipal_assistant.ingestion.schemas import (
    BoundingBox,
    Document,
    Element,
    RecordSet,
    chunk_identifier,
    hash_text,
)
from municipal_assistant.ingestion.table_schemas import TableBundle
from municipal_assistant.reporting.normalization import gallery, save_normalized

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def prepared(native_tables):
    def create(**kwargs):
        args = native_tables(**kwargs)
        root, config, manifest, _, _ = args
        source = run(args)
        annotation_path = root / config.normalization.annotations_path
        annotation_path.write_text('{"annotations": []}', encoding="utf-8")
        return root, config, manifest, source

    return create


def normalized(args, annotations=None, **kwargs):
    root, config, manifest, source = args
    if annotations is not None:
        (root / config.normalization.annotations_path).write_text(
            json.dumps({"annotations": annotations}), encoding="utf-8"
        )
    return normalize_corpus(
        root, config, manifest, source=source, render=False, **kwargs
    )


def annotation(source, *, field="title", action="replace", **overrides):
    element = source.records.elements[0]
    table = source.tables[0]
    data = {
        "annotation_id": "test.annotation",
        "document_id": element.document_id,
        "source_sha256": source.records.documents[0].source_sha256,
        "element_id": element.element_id,
        "action": action,
        "field": field,
        "expected_text": table.title,
        "replacement": "Normalised items",
        "reason": "Correzione esplicita verificata",
        "evidence": "PDF sintetico del test, pagina 1",
    }
    data.update(overrides)
    return data


@pytest.mark.parametrize(
    "value,expected",
    [
        (
            "  Cafe\u0301\u00a0  µm² €5\r\nNo - unless approved  ",
            "Café µm² €5\nNo - unless approved",
        ),
        ("03451 55 00 11", "03451 55 00 11"),
        ("009", "009"),
        ("N/A", "N/A"),
        ("Yes", "Yes"),
        ("No", "No"),
        ("5 pm to 8 am", "5 pm to 8 am"),
        ("not allowed\nexcept with consent", "not allowed\nexcept with consent"),
    ],
)
def test_conservative_unicode_and_idempotence(value, expected):
    assert clean_text(value) == expected
    assert clean_text(clean_text(value)) == expected


def test_line_join_requires_aligned_consecutive_geometry():
    atoms = [
        {"page": 1, "bbox": [20, 30, 200, 40]},
        {"page": 1, "bbox": [20, 43, 190, 53]},
    ]
    assert can_join_lines("only permitted\nwith consent", atoms)
    columns = deepcopy(atoms)
    columns[1]["bbox"] = [220, 30, 390, 40]
    assert not can_join_lines("Opening hours\nBooking criteria", columns)
    assert not can_join_lines("Contacts:\n03451 55 00 11", atoms)
    assert not can_join_lines("• First\n• Second", atoms)
    assert not can_join_lines("No\nN/A", [])
    atoms[1]["page"] = 2
    assert not can_join_lines("First\nSecond", atoms)


def test_boilerplate_geometry_protects_contacts_and_short_answers(example_data):
    doc = Document.model_validate(example_data["documents"][0])
    page = SimpleNamespace(inspection=SimpleNamespace(unrotated_bbox=[0, 0, 600, 1000]))
    pages = {(doc.document_id, 1): page}
    source = Element.model_validate(example_data["elements"][0])

    def element(text, y, x=40):
        return source.model_copy(
            update={
                "element_type": "text",
                "text": text,
                "page_numbers": [1],
                "bbox": [
                    BoundingBox(
                        page_number=1,
                        unit="pdf_points",
                        coordinates=[x, y, x + 120, y + 12],
                    )
                ],
            }
        )

    assert (
        boilerplate_reason(element("Topic | Fife Council", 10), doc, pages, {})[0]
        == "boilerplate_print_header"
    )
    assert (
        boilerplate_reason(element("Topic | Fife Council", 100), doc, pages, {}) is None
    )
    assert boilerplate_reason(element("03451 55 00 11", 980), doc, pages, {}) is None
    assert (
        boilerplate_reason(
            element("Property Factor Registration No: PF000361", 980), doc, pages, {}
        )
        is None
    )
    assert boilerplate_reason(element("No", 600), doc, pages, {}) is None
    feedback = {
        (doc.document_id, 1): [
            BoundingBox(
                page_number=1, unit="pdf_points", coordinates=[40, 700, 195, 712]
            )
        ]
    }
    assert (
        boilerplate_reason(element("No", 750, 294), doc, pages, feedback)[0]
        == "boilerplate_feedback"
    )
    assert (
        boilerplate_reason(element("Yes, but", 750, 170), doc, pages, feedback)[0]
        == "boilerplate_feedback"
    )
    assert boilerplate_reason(element("No", 900, 294), doc, pages, feedback) is None


def test_preserves_source_cells_ids_raw_and_empty_values(prepared):
    args = prepared(pages=2)
    before = args[3].model_dump(mode="json")
    first = normalized(args)
    second = normalized(args)
    assert first.report.status == "ok"
    assert first.records == second.records
    assert first.tables == second.tables
    assert first.transformations == second.transformations
    assert args[3].model_dump(mode="json") == before
    assert first.source == args[3]
    assert first.records.chunks == []
    assert first.tables[0].rows[0].cells[2].value == "009"
    assert first.tables[0].rows[1].cells[2].value == ""
    for old, new in zip(args[3].records.elements, first.records.elements):
        for field in (
            "element_id",
            "raw_text",
            "source_refs",
            "ocr_source_refs",
            "bbox",
            "reading_order",
            "links",
        ):
            assert getattr(old, field) == getattr(new, field)
        assert new.metadata.audience == args[3].records.documents[0].audience


def test_table_annotation_targets_logical_cell_without_touching_physical_source(
    prepared,
):
    args = prepared(pages=2, join=True)
    table = args[3].tables[0]
    row = table.rows[0]
    field = f"cell:{row.row_id}:0"
    value = row.cells[0].value
    a = annotation(
        args[3], field=field, expected_text=value, replacement=value.replace("\n", " ")
    )
    result = normalized(args, [a])
    assert result.tables[0].rows[0].cells[0].value == value.replace("\n", " ")
    assert result.source.tables[0].rows[0].cells[0].value == value
    assert (
        result.tables[0].rows[0].cells[0].source_cell_ids
        == row.cells[0].source_cell_ids
    )
    assert any(
        t.field == field and t.annotation_id == a["annotation_id"]
        for t in result.transformations
    )


def test_section_metadata_uses_exact_section_and_retains_document_metadata(prepared):
    args = prepared()
    source = args[3]
    element = source.records.elements[0]
    a = annotation(
        source,
        action="metadata",
        element_id=None,
        field="text",
        replacement=None,
        section_id=element.section_id,
        expected_text=element.section_path[-1],
        metadata={"topic": "specific_repairs", "audience": ["council_tenants"]},
    )
    result = normalized(args, [a])
    assert result.records.elements[0].metadata.topic == "specific_repairs"
    assert result.records.elements[0].metadata.audience == ["council_tenants"]
    assert result.records.documents[0].topic == source.records.documents[0].topic
    origins = {e.field: e.origin for e in result.records.elements[0].metadata.evidence}
    assert origins == {
        "topic": "section_annotation",
        "audience": "section_annotation",
        "geographic_scope": "manifest",
    }


@pytest.mark.parametrize(
    "problem", ["hash", "text", "element", "cell", "conflict", "document"]
)
def test_obsolete_unresolved_and_conflicting_annotations_require_review(
    prepared, problem
):
    args = prepared()
    a = annotation(args[3])
    annotations = [a]
    if problem == "hash":
        a["source_sha256"] = "0" * 64
    elif problem == "text":
        a["expected_text"] = "Not in the source"
    elif problem == "element":
        a["element_id"] = "missing.element"
    elif problem == "cell":
        a["field"] = "cell:missing:20"
    elif problem == "document":
        a["document_id"] = "unknown-document"
    else:
        annotations.append({**a, "annotation_id": "test.conflict"})
    result = normalized(args, annotations)
    assert result.report.status == "needs_review"
    assert result.report.issues
    assert result.tables[0].title == args[3].tables[0].title
    assert result.records.chunks == []
    assert NormalizationBundle.model_validate_json(result.model_dump_json()) == result


def test_extraction_review_and_failures_never_become_success(prepared):
    args = prepared(unreadable=True)
    result = normalized(args)
    assert result.report.status == "needs_review"
    assert result.records.elements[0].extraction_status == "needs_review"
    assert result.records.elements[0].rows[0][1] is None
    source = args[3].model_copy(deep=True)
    source.records.elements[0].extraction_status = "extraction_failed"
    records, _, _, _ = normalize_records(
        source, NormalizationAnnotationSet(), manifest_path="manifest.json"
    )
    assert records.elements[0].extraction_status == "extraction_failed"
    assert records.elements[0].raw_text == source.records.elements[0].raw_text


@pytest.mark.parametrize(
    "problem",
    [
        "raw",
        "text",
        "bbox",
        "cell",
        "journal",
        "counts",
        "status",
        "scope",
        "source_scope",
    ],
)
def test_bundle_rejects_unrecorded_changes(prepared, problem):
    result = normalized(prepared())
    data = result.model_dump(mode="json")
    if problem == "raw":
        data["records"]["elements"][0]["raw_text"] += " changed"
    elif problem == "text":
        data["records"]["elements"][0]["text"] += " invented"
    elif problem == "bbox":
        data["records"]["elements"][0]["bbox"][0]["coordinates"][0] += 1
    elif problem == "cell":
        data["tables"][0]["rows"][0]["cells"][0]["value"] = "invented"
    elif problem == "journal":
        data["transformations"].pop()
    elif problem == "counts":
        data["report"]["element_count"] += 1
    elif problem == "scope":
        data["report"]["scope"] = {}
    elif problem == "source_scope":
        data["source"]["report"]["scope"]["page_number"] = 1
    else:
        data["report"]["status"] = "needs_review"
    with pytest.raises(ValidationError):
        NormalizationBundle.model_validate(data)


def test_chunk_metadata_follows_all_contributing_elements(example_data):
    data = deepcopy(example_data)
    document = data["documents"][0]
    chunk = data["chunks"][0]
    element = next(
        e for e in data["elements"] if e["element_id"] in chunk["element_ids"]
    )
    fields = {
        "topic": "specific_topic",
        "audience": ["specific_users"],
        "geographic_scope": "Local area",
    }
    element["metadata"] = {
        **fields,
        "evidence": [
            {
                "field": field,
                "origin": "section_annotation",
                "reference": "source.pdf#page=1",
                "reason": "Explicit source evidence",
                "annotation_id": "test.section",
            }
            for field in fields
        ],
    }
    chunk["metadata"].update(fields)
    from municipal_assistant.ingestion.schemas import ChunkMetadata

    chunk["chunk_id"] = chunk_identifier(
        ChunkMetadata.model_validate(chunk["metadata"]),
        hash_text(chunk["text"]),
        chunk["element_ids"],
    )
    assert RecordSet.model_validate(data)
    second = deepcopy(element)
    second["element_id"] += ".second"
    second["metadata"] = None
    second["reading_order"] = None
    data["elements"].append(second)
    chunk["element_ids"].append(second["element_id"])
    chunk["chunk_id"] = chunk_identifier(
        ChunkMetadata.model_validate(chunk["metadata"]),
        chunk["content_hash"],
        chunk["element_ids"],
    )
    assert document["audience"] != fields["audience"]
    with pytest.raises(ValidationError, match="non coerente con la fonte"):
        RecordSet.model_validate(data)


def test_cli_artifacts_scopes_and_validation(prepared, monkeypatch, capsys):
    args = prepared(pages=2)
    root, config, _, source = args
    import municipal_assistant.ingestion.normalize as normalizer

    monkeypatch.setattr(normalizer, "extract_tables_corpus", lambda *a, **kw: source)
    result = main(["--root", str(root), "normalize", "--summary", "--no-render"])
    assert result == 0
    directory = root / config.directories.output / "normalized/all"
    expected = {
        "records.json",
        "documents.jsonl",
        "elements.jsonl",
        "tables.jsonl",
        "transformations.jsonl",
        "normalization_bundle.json",
        "normalization_report.json",
        "normalization.txt",
        "index.html",
    }
    assert expected.issubset({p.name for p in directory.iterdir()})
    assert (
        main(
            [
                "--root",
                str(root),
                "validate-normalized",
                f"{config.directories.output}/normalized/all/normalization_bundle.json",
            ]
        )
        == 0
    )
    assert (
        main(
            [
                "--root",
                str(root),
                "validate-records",
                f"{config.directories.output}/normalized/all/records.json",
            ]
        )
        == 0
    )
    assert main(["--root", str(root), "normalize", "--page", "2"]) == 2
    bundle = normalized(args)
    assert "Testo grezzo e provenienza" in gallery(bundle, {})
    assert "STEP 6" in capsys.readouterr().out
    a = annotation(source, expected_text="stale")
    normalized(args, [a])
    assert main(["--root", str(root), "normalize", "--summary", "--no-render"]) == 1


def test_empty_table_title_annotation_requires_review(prepared):
    args = prepared()
    source = args[-1]
    bundle = normalized(args, [annotation(source, replacement="  \t")])
    assert bundle.report.status == "needs_review"
    assert bundle.tables[0].title == source.tables[0].title
    assert bundle.records.elements[0].extraction_status == "needs_review"
    assert NormalizationBundle.model_validate_json(bundle.model_dump_json()) == bundle


def test_page_scope_keeps_complete_multipage_source(prepared):
    args = prepared(pages=2, join=True)
    root, config, manifest, source = args
    full = normalized(args)
    full_path = save_normalized(root, config, full)
    original_bytes = full_path.read_bytes()
    document_id = source.records.documents[0].document_id
    scoped = source.model_copy(deep=True)
    scoped.report.scope["document_id"] = document_id
    scoped = TableBundle.model_validate(scoped.model_dump(mode="json"))
    args = root, config, manifest, scoped
    filtered = normalized(args, document_id=document_id, page_number=2)
    assert filtered.source.records == source.records
    assert filtered.tables == full.tables
    assert filtered.records.elements[0].page_numbers == [1, 2]
    assert filtered.tables[0].rows[0].cells[0].value == "Bag\n70 litres"
    assert filtered.report.scope == {"document_id": document_id, "page_number": 2}
    assert (
        NormalizationBundle.model_validate_json(filtered.model_dump_json()) == filtered
    )
    assert save_normalized(root, config, filtered) != full_path
    assert full_path.read_bytes() == original_bytes
    with pytest.raises(ValueError, match="fonte completa"):
        normalized(
            (root, config, manifest, source), document_id=document_id, page_number=2
        )


@pytest.mark.skipif(
    os.getenv("RUN_NORMALIZATION_CORPUS") != "1", reason="Corpus reale opt-in"
)
def test_real_normalization_acceptance_and_repeatability():
    config = load_config(PROJECT_ROOT / "config/document-preparation.json")
    manifest = load_manifest(PROJECT_ROOT / config.manifest_path)
    source = TableBundle.model_validate_json(
        (PROJECT_ROOT / "output/documents/tables/all/table_bundle.json").read_text(
            encoding="utf-8"
        )
    )
    first = normalize_corpus(PROJECT_ROOT, config, manifest, source=source)
    second = normalize_corpus(PROJECT_ROOT, config, manifest, source=source)
    assert first.report.status == "ok"
    assert first.records == second.records
    assert first.tables == second.tables
    assert first.transformations == second.transformations
    assert first.report.element_count == 715
    assert first.report.page_count == 46
    assert first.report.table_count == 7
    assert first.report.row_count == 119
    assert first.report.source_cell_count == 387
    assert first.report.originals_unchanged
    assert first.records.chunks == []
    assert Counter(e.element_id for e in first.records.elements) == Counter(
        e.element_id for e in source.records.elements
    )
    originals = {e.element_id: e for e in source.records.elements}
    for e in first.records.elements:
        assert e.raw_text == originals[e.element_id].raw_text
        assert e.source_refs == originals[e.element_id].source_refs
        assert e.ocr_source_refs == originals[e.element_id].ocr_source_refs
        assert e.links == originals[e.element_id].links
    phone = next(e for e in first.records.elements if e.document_id == "phone-contacts")
    assert "03451 55 00 11" in phone.text and "5 pm to 8 am" in phone.text
    language = [
        e
        for e in first.records.elements
        if e.document_id == "factoring-written-statement"
        and e.extraction_method == "ocr"
    ]
    assert len(language) == 7
    assert {
        "03451 55 55 77",
        "03451 55 55 99",
        "03451 55 55 88",
        "03451 55 55 44",
        "03451 55 55 66",
    }.issubset({e.text for e in language})
    recycling = next(
        e
        for e in first.records.elements
        if e.element_id == "ocr-8bdba121061dafd84dd45d12"
    )
    assert "///output.supply.worked" in recycling.text
    assert recycling.text.index("Opening hours") < recycling.text.index(
        "Booking before you visit"
    )
    assert "Open 7 days" in recycling.text
    for e in first.records.elements:
        if e.document_id == "council-repairs-responsibility":
            assert e.metadata.audience == ["council_tenants"]
        elif e.document_id == "factoring-written-statement":
            assert e.metadata.audience == ["factored_homeowners"]
    assert any(
        e.extraction_status == "ok" and "PF000361" in e.text
        for e in first.records.elements
    )
    for table, original in zip(first.tables, source.tables):
        assert [r.row_id for r in table.rows] == [r.row_id for r in original.rows]
        for row, old in zip(table.rows, original.rows):
            assert [c.source_cell_ids for c in row.cells] == [
                c.source_cell_ids for c in old.cells
            ]
    bulk = next(t for t in first.tables if t.document_id == "bulky-items")
    assert len(bulk.rows) == 57
    assert bulk.rows[1].cells[2].value == "9"
    assert "70 litres" in bulk.rows[1].cells[0].value
    rejected = next(t for t in first.tables if t.title == "Materials not accepted")
    paint = next(r for r in rejected.rows if r.cells[0].value == "Paint")
    assert all(
        v in paint.cells[1].value
        for v in ["remove the lid", "harden naturally", "sand or cat litter"]
    )
    vehicles = next(t for t in first.tables if t.title == "Vehicle access")
    assert [c.value for c in vehicles.rows[0].cells[1:]] == [
        "Yes",
        "No",
        "No limitation",
    ]
    assert save_normalized(PROJECT_ROOT, config, first).is_file()
    assert NormalizationBundle.model_validate_json(first.model_dump_json()) == first
