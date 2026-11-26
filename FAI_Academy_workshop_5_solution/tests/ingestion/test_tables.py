"""Fase 5: associazioni, continuazioni, serializzazione e provenienza."""

import json
import os
from pathlib import Path

import pymupdf
import pytest
from pydantic import ValidationError

from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.extract_ocr import extract_ocr_corpus
from municipal_assistant.ingestion.extract_tables import (
    extract_tables_corpus,
    markdown_cell,
    raster_grid,
)
from municipal_assistant.ingestion.inventory import hash_file
from municipal_assistant.ingestion.table_schemas import TableAnnotation, TableBundle
from municipal_assistant.reporting.tables import save_tables

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class NoOcr:
    runtime_version = "simulated"
    effective_parameters = {}

    def recognize(self, png):
        raise AssertionError("Tabelle native: nessuna chiamata OCR")

    def close(self):
        pass


@pytest.fixture
def native_tables(sample_corpus):
    root, config, manifest, path = sample_corpus

    def create(
        *,
        pages=1,
        header="first_row",
        join=False,
        rotation=0,
        unreadable=False,
        second_header="Item",
    ):
        with pymupdf.open() as pdf:
            for index in range(pages):
                page = pdf.new_page(width=300, height=200)
                xs, ys = [20, 110, 230, 280], [40, 65, 110]
                for x in xs:
                    page.draw_line((x, ys[0]), (x, ys[-1]), width=1)
                for y in ys:
                    page.draw_line((xs[0], y), (xs[-1], y), width=1)
                for x, text in zip(
                    xs, ["Item" if index == 0 else second_header, "Notes", "Units"]
                ):
                    page.insert_text((x + 4, 55), text, fontsize=9)
                values = [
                    "Bag" if index == 0 else "70 litres",
                    "Liftable" if index == 0 else "No batteries",
                    "009" if index == 0 else "",
                ]
                for x, text in zip(xs, values):
                    if text:
                        page.insert_text((x + 4, 85), text, fontsize=9)
                page.set_rotation(rotation)
            pdf.save(path)
        digest = hash_file(path)
        data = manifest.model_dump(mode="json")
        doc = data["documents"][0]
        doc.update(
            source_sha256=digest,
            document_version=f"sha256:{digest}",
            size_bytes=path.stat().st_size,
            page_count=pages,
        )
        for key in doc["treatment"]:
            if key != "notes":
                doc["treatment"][key] = []
        doc["treatment"]["native_text_pages"] = list(range(1, pages + 1))
        data["expected_page_count"] = pages
        updated = type(manifest).model_validate(data)
        (root / config.manifest_path).write_text(json.dumps(data), encoding="utf-8")
        source = extract_ocr_corpus(
            root,
            config,
            updated,
            backend=NoOcr(),
            verified_models={"models": {}},
            render=False,
        )
        native_annotations = [
            {
                "document_id": doc["document_id"],
                "source_sha256": digest,
                "page_number": result.page_number,
                "reason": "Tabella sintetica confermata",
                "evidence": "PDF del test",
                "tables": [
                    {
                        "candidate_id": c["candidate_id"],
                        "bbox": c["bbox"],
                        "classification": "table",
                        "reason": "Griglia stampata",
                    }
                    for c in result.inspection.table_candidates
                ],
            }
            for result in source.native.pages
        ]
        (root / config.native_annotations_path).write_text(
            json.dumps({"annotations": native_annotations}), encoding="utf-8"
        )
        source = extract_ocr_corpus(
            root,
            config,
            updated,
            backend=NoOcr(),
            verified_models={"models": {}},
            render=False,
        )
        annotations = []
        for result in source.native.pages:
            candidate = result.inspection.table_candidates[0]
            annotations.append(
                {
                    "document_id": doc["document_id"],
                    "source_sha256": digest,
                    "page_number": result.page_number,
                    "source_key": candidate["candidate_id"],
                    "group_id": "test.table",
                    "title": "Items",
                    "header_policy": header,
                    "column_labels": ["Column 1", "Column 2", "Column 3"]
                    if header == "generated"
                    else [],
                    "expected_rows": 2,
                    "expected_columns": 3,
                    "join_first_row": join and result.page_number == 2,
                    "unreadable_cells": [
                        {"row": 1, "column": 1, "reason": "Illeggibile verificato"}
                    ]
                    if unreadable
                    else [],
                    "reason": "Griglia sintetica",
                    "evidence": "PDF del test",
                }
            )
        target = root / config.tables.annotations_path
        target.write_text(json.dumps({"annotations": annotations}), encoding="utf-8")
        return root, config, updated, source, target

    return create


def run(args, **kwargs):
    root, config, manifest, source, _ = args
    return extract_tables_corpus(
        root, config, manifest, source=source, render=False, **kwargs
    )


def test_native_cells_preserve_empty_values_and_numbers(native_tables):
    args = native_tables(pages=2)
    before = hash_file(args[0] / args[2].documents[0].source_path)
    first, second = run(args), run(args)
    assert first.report.status == "ok"
    assert first.records == second.records
    assert first.tables == second.tables
    assert first.report.originals_unchanged
    assert hash_file(args[0] / args[2].documents[0].source_path) == before
    table = first.tables[0]
    assert table.headers == ["Item", "Notes", "Units"]
    assert [[c.value for c in r.cells] for r in table.rows] == [
        ["Bag", "Liftable", "009"],
        ["70 litres", "No batteries", ""],
    ]
    assert first.records.chunks == []
    assert len([e for e in first.records.elements if e.element_type == "table"]) == 1
    assert TableBundle.model_validate_json(first.model_dump_json()) == first


def test_generated_headers_keep_first_printed_row(native_tables):
    bundle = run(native_tables(header="generated"))
    table = bundle.tables[0]
    assert table.header_origin == "generated"
    assert table.headers == ["Column 1", "Column 2", "Column 3"]
    assert len(table.rows) == 2
    assert table.rows[0].cells[0].value == "Item"
    assert "Intestazioni tecniche" in table.markdown


def test_reviewed_continuation_preserves_notes_units_and_source_pages(native_tables):
    args = native_tables(pages=2, join=True)
    bundle = run(args, document_id=args[2].documents[0].document_id, page_number=2)
    table = bundle.tables[0]
    assert len(table.rows) == 1
    assert [c.value for c in table.rows[0].cells] == [
        "Bag\n70 litres",
        "Liftable\nNo batteries",
        "009",
    ]
    assert all(len(c.source_cell_ids) == 2 for c in table.rows[0].cells)
    assert bundle.records.elements[0].page_numbers == [1, 2]
    assert {p.page_number for p in bundle.pages} == {1, 2}
    assert bundle.report.joined_rows == 1


def test_unreadable_cell_is_null_and_requires_review(native_tables):
    bundle = run(native_tables(unreadable=True))
    assert bundle.report.status == "needs_review"
    assert bundle.tables[0].rows[0].cells[1].value is None
    assert "[illeggibile]" in bundle.tables[0].markdown
    assert bundle.tables[0].fragments[0].cells[4].raw_text == "Liftable"


@pytest.mark.parametrize(
    "problem",
    ["missing_annotation", "stale_hash", "wrong_headers", "missing_native_cell"],
)
def test_unresolved_structure_preserves_all_source_lines(native_tables, problem):
    args = native_tables(
        pages=2, second_header="Other" if problem == "wrong_headers" else "Item"
    )
    data = json.loads(args[4].read_text())
    if problem == "missing_annotation":
        data["annotations"] = []
    elif problem == "stale_hash":
        data["annotations"][0]["source_sha256"] = "0" * 64
    elif problem == "wrong_headers":
        pass
    else:
        args[3].native.pages[0].inspection.table_candidates[0]["cell_bboxes"].pop()
    args[4].write_text(json.dumps(data))
    bundle = run(args)
    assert bundle.report.status == "needs_review"
    assert all(t.status == "needs_review" for t in bundle.tables)
    assert all(
        e.extraction_status != "ok"
        for e in bundle.records.elements
        if e.element_type == "table"
    )
    for t in bundle.tables:
        assert not t.rows
        assert all(f.unassigned_sources for f in t.fragments)


@pytest.mark.parametrize(
    "problem",
    [
        "duplicate_reference",
        "lost_reference",
        "cell_geometry",
        "cell_value",
        "element_provenance",
        "row_id",
    ],
)
def test_bundle_rejects_corrupted_provenance_and_structure(native_tables, problem):
    bundle = run(native_tables(pages=2))
    data = bundle.model_dump(mode="json")
    table = data["tables"][0]
    cell = table["fragments"][0]["cells"][3]
    if problem == "duplicate_reference":
        cell["source_refs"] *= 2
    elif problem == "lost_reference":
        cell["source_refs"] = []
    elif problem == "cell_geometry":
        cell["bbox"]["coordinates"][0] += 2
    elif problem == "cell_value":
        cell["value"] = "Wrong"
    elif problem == "element_provenance":
        data["records"]["elements"][0]["source_refs"] = []
    else:
        table["rows"][1]["row_id"] = table["rows"][0]["row_id"]
    with pytest.raises(ValidationError):
        TableBundle.model_validate(data)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("a|b", r"a\|b"),
        (r"a\b", r"a\\b"),
        ("<script>", "&lt;script&gt;"),
        ("a\r\nb", "a<br>b"),
        ("", ""),
        (None, "[illeggibile]"),
    ],
)
def test_markdown_serialization_escapes_structure(value, expected):
    assert markdown_cell(value) == expected


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_grid_coordinates_are_unrotated_pdf_points(native_tables, rotation):
    args = native_tables(rotation=rotation)
    annotation = TableAnnotation.model_validate(
        json.loads(args[4].read_text())["annotations"][0]
    )
    with pymupdf.open(args[0] / args[2].documents[0].source_path) as pdf:
        page = pdf[0]
        grid, _, params = raster_grid(page, [18, 38, 282, 112], 300, annotation)
        assert page.rotation == rotation
        assert len(grid) == 2 and len(grid[0]) == 3
        assert grid[0][0] == pytest.approx([20, 40, 110, 65], abs=0.4)
        assert params["pixel_to_pdf"][0] == pytest.approx(72 / 300)
    bundle = run(args)
    assert bundle.report.status == "ok", bundle.report.issues
    assert bundle.tables[0].rows[0].cells[2].value == "009"


def test_cli_artifacts_and_validation(native_tables, monkeypatch, capsys):
    args = native_tables()
    bundle = run(args)
    import municipal_assistant.ingestion.extract_tables as module

    monkeypatch.setattr(module, "extract_tables_corpus", lambda *a, **k: bundle)
    root = args[0]
    assert (
        main(["--root", str(root), "extract-tables", "--summary", "--no-render"]) == 0
    )
    output = root / "output/documents/tables/all"
    for name in [
        "records.json",
        "table_bundle.json",
        "tables.md",
        "cells.jsonl",
        "fragments.jsonl",
        "index.html",
        "extraction.txt",
    ]:
        assert (output / name).is_file()
    assert (
        main(
            [
                "--root",
                str(root),
                "validate-tables",
                "output/documents/tables/all/table_bundle.json",
            ]
        )
        == 0
    )
    assert "Bundle tabelle valido" in capsys.readouterr().out
    assert "Anteprima non salvata" in (output / "index.html").read_text(
        encoding="utf-8"
    )
    assert main(["--root", str(root), "validate-tables", "absent.json"]) == 2


def test_cli_revision_and_invalid_scope_exit_codes(native_tables, monkeypatch):
    args = native_tables(unreadable=True)
    bundle = run(args)
    import municipal_assistant.ingestion.extract_tables as module

    monkeypatch.setattr(module, "extract_tables_corpus", lambda *a, **k: bundle)
    assert main(["--root", str(args[0]), "extract-tables", "--summary"]) == 1
    with pytest.raises(ValueError, match="Filtro"):
        run(args, page_number=1)
    with pytest.raises(ValueError, match="DPI"):
        run(args, dpi=30)


@pytest.mark.skipif(
    os.environ.get("RUN_TABLE_CORPUS") != "1",
    reason="Opt-in: corpus del docente e modelli OCR locali",
)
def test_real_tables_acceptance_and_repeatability():
    from municipal_assistant.ingestion.config import load_config
    from municipal_assistant.ingestion.inventory import load_manifest

    config = load_config(PROJECT_ROOT / "config/document-preparation.json")
    manifest = load_manifest(PROJECT_ROOT / config.manifest_path)
    first = extract_tables_corpus(PROJECT_ROOT, config, manifest, render=False)
    second = extract_tables_corpus(PROJECT_ROOT, config, manifest, render=False)
    assert first.report.status == second.report.status == "ok"
    assert first.records == second.records
    assert first.tables == second.tables
    assert first.report.fragment_count == 12
    assert first.report.table_counts == {"ok": 7}
    assert first.report.row_count == 119
    assert first.report.joined_rows == 2
    assert first.report.attached_notes == 1
    assert first.report.non_table_preserved == 708
    assert len(first.records.elements) == 715
    assert all(r.cache_hit for r in second.source.regions)
    assert first.report.originals_unchanged
    assert first.records.chunks == []
    bulk = next(t for t in first.tables if t.document_id == "bulky-items")
    assert len(bulk.rows) == 57 and len(bulk.fragments) == 5
    bags = bulk.rows[1].cells
    assert "70 litres" in bags[0].value and "batteries" in bags[1].value
    assert bags[2].value == "9"
    ebike = next(
        r.cells for r in bulk.rows if r.cells[0].value == "E-bikes / e-scooters"
    )
    assert "Remove any batteries." in ebike[1].value and ebike[2].value == ""
    accepted = next(t for t in first.tables if t.title == "Accepted materials")
    assert len(accepted.rows) == 36
    mattress = next(r.cells for r in accepted.rows if r.cells[0].value == "Mattresses")
    assert mattress[1].value == "Yes" and len(mattress[0].source_cell_ids) == 2
    assert (
        next(
            r.cells for r in accepted.rows if r.cells[0].value == "Paint cans (empty)"
        )[1].value
        == "Yes"
    )
    rejected = next(t for t in first.tables if t.title == "Materials not accepted")
    paint = next(r.cells for r in rejected.rows if r.cells[0].value == "Paint")
    assert all(
        s in paint[1].value
        for s in [
            "remove the lid",
            "harden naturally",
            "sand or cat litter",
            "recycling centre",
        ]
    )
    vehicles = next(t for t in first.tables if t.title == "Vehicle access")
    car = vehicles.rows[0].cells
    assert [c.value for c in car[1:]] == ["Yes", "No", "No limitation"]
    hire = next(
        r.cells for r in vehicles.rows if r.cells[0].value.startswith("Hire vehicles")
    )
    assert [c.value for c in hire[1:3]] == ["Yes", "Yes"]
    assert (
        "72\nhours" in hire[3].value and "hwrc.enquiries@fife.gov.uk" in hire[3].value
    )
    forbidden = next(
        r.cells for r in vehicles.rows if r.cells[0].value.startswith("Large vans")
    )
    assert [c.value for c in forbidden[1:]] == ["No", "N/A", ""]
    repair = next(t for t in first.tables if "Target Times" in t.title)
    assert repair.rows[0].cells[0].value == "Emergency"
    assert len(repair.notes) == 1
    assert "homeowner consent" in repair.notes[0].text
    phones = next(t for t in first.tables if "report a communal" in t.title)
    assert phones.rows[0].cells[1].value == "03451 55 00 11"
    assert phones.rows[1].cells[1].value == "03451 55 00 99"
    gallery_path = save_tables(PROJECT_ROOT, config, first)
    assert gallery_path.is_file()
