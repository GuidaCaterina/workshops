import json
from pathlib import Path

import pymupdf
import pytest
from pydantic import ValidationError

from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.config import load_config
from municipal_assistant.ingestion.inspection import inspect_corpus
from municipal_assistant.ingestion.inspection_schemas import (
    AnnotationSet,
    InspectionReport,
    PageInspection,
)
from municipal_assistant.ingestion.inventory import hash_file, load_manifest
from municipal_assistant.reporting.artifacts import artifact_path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def synthetic_pdf(sample_corpus):
    root, config, manifest, path = sample_corpus

    def create(*, text="", image=False, role=None, rotation=0, vectors=False):
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=300, height=400)
            if text:
                page.insert_text((20, 40), text)
            if image:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
                pix.clear_with(210)
                page.insert_image(pymupdf.Rect(30, 100, 130, 180), stream=pix.tobytes())
            if vectors:
                page.draw_rect(pymupdf.Rect(20, 20, 180, 150))
            page.set_rotation(rotation)
            pdf.save(path)
        data = manifest.model_dump(mode="json")
        doc = data["documents"][0]
        doc.update(source_sha256=hash_file(path), size_bytes=path.stat().st_size)
        doc["document_version"] = "sha256:" + doc["source_sha256"]
        updated = type(manifest).model_validate(data)
        (root / config.manifest_path).write_text(json.dumps(data), encoding="utf-8")
        annotations = []
        if role:
            with pymupdf.open(path) as pdf:
                info = pdf[0].get_image_info(hashes=True, xrefs=True)[0]
            annotations = [
                {
                    "document_id": doc["document_id"],
                    "source_sha256": hash_file(path),
                    "page_number": 1,
                    "image_md5": info["digest"].hex(),
                    "image_bbox": list(info["bbox"]),
                    "reason": "Synthetic reviewed image",
                    "evidence": "Test fixture",
                    "regions": [
                        {
                            "bbox": list(info["bbox"]),
                            "role": role,
                            "reason": "Test role",
                        }
                    ],
                }
            ]
        (root / config.inspection.annotations_path).write_text(
            json.dumps(
                {
                    "schema_version": "1.0",
                    "annotations": annotations,
                }
            ),
            encoding="utf-8",
        )
        return root, config, updated, path

    return create


def test_short_native_text_is_not_a_scan(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(text="Hi", image=True, role="logo")
    before = hash_file(path)
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert report.status == "ok"
    assert pages[0].physical_type == "mixed"
    assert pages[0].decision.route == "native"
    assert pages[0].native_text.strip() == "Hi"
    assert pages[0].images[0].regions[0].action == "exclude"
    assert before == hash_file(path)


@pytest.mark.parametrize("native,expected", [("", "ocr"), ("Native body", "mixed")])
def test_informative_images_require_ocr_even_with_native_text(
    synthetic_pdf, native, expected
):
    root, config, manifest, path = synthetic_pdf(
        text=native, image=True, role="informative_text"
    )
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert report.status == "ok"
    assert pages[0].decision.route == expected
    assert len(pages[0].decision.ocr_region_ids) == 1
    assert pages[0].decision.ocr_executed is False


def test_small_footer_image_is_still_a_raster_page(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(image=True, role="footer")
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert pages[0].images[0].coverage_fraction < 0.1
    assert pages[0].physical_type == "raster"
    assert pages[0].decision.route == "excluded"
    assert report.status == "ok"


def test_unknown_images_are_not_silently_excluded(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(text="Hi", image=True)
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert report.status == "needs_review"
    assert pages[0].decision.route == "needs_review"
    assert pages[0].images[0].classification == "unknown"
    assert not pages[0].decision.excluded_region_ids
    assert main(["--root", str(root), "inspect", "--no-render", "--summary"]) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_sha256", "f" * 64),
        ("image_md5", "e" * 32),
        ("page_number", 2),
        ("document_id", "different-document"),
    ],
)
def test_annotations_are_bound_to_actual_source_and_occurrence(
    synthetic_pdf, field, value
):
    root, config, manifest, path = synthetic_pdf(image=True, role="logo")
    annotations = root / config.inspection.annotations_path
    data = json.loads(annotations.read_text("utf-8"))
    data["annotations"][0][field] = value
    annotations.write_text(json.dumps(data), encoding="utf-8")
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert report.status == "needs_review"
    assert pages[0].images[0].classification == "unknown"


def test_annotation_regions_cannot_leave_unclassified_area(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(image=True, role="logo")
    data = json.loads((root / config.inspection.annotations_path).read_text("utf-8"))
    data["annotations"][0]["regions"][0]["bbox"][2] = 70
    with pytest.raises(ValidationError, match="coprire"):
        AnnotationSet.model_validate(data)


@pytest.mark.parametrize("vectors,physical", [(False, "empty"), (True, "vector")])
def test_empty_or_vector_only_pages_require_review(synthetic_pdf, vectors, physical):
    root, config, manifest, path = synthetic_pdf(vectors=vectors)
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert pages[0].physical_type == physical
    assert report.status == "needs_review"


def test_duplicates_retain_second_path_as_a_verified_alias(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(text="Hello")
    copy = path.parent / "copy.pdf"
    copy.write_bytes(path.read_bytes())
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert report.status == "ok"
    assert len(report.inventory.file_aliases) == 1
    assert len(report.duplicates) == 1
    assert report.duplicates[0].source_paths == ["corpus/copy.pdf", "corpus/sample.pdf"]
    assert len(pages) == 1
    assert report.originals_unchanged


def test_rotated_render_and_image_crop_are_readable(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(
        text="Rotated", image=True, role="logo", rotation=90
    )
    report, pages = inspect_corpus(root, config, manifest, dpi=144)
    page = pages[0]
    assert page.unrotated_bbox == [0, 0, 300, 400]
    assert page.displayed_bbox == [0, 0, 400, 300]
    rendered = pymupdf.Pixmap(root / page.render_path)
    crop = pymupdf.Pixmap(root / page.images[0].preview_path)
    assert (rendered.width, rendered.height) == (800, 600)
    assert (crop.width, crop.height) == (160, 200)
    assert (root / page.images[0].original_path).is_file()
    assert report.originals_unchanged


def test_cli_outputs_everything_and_escapes_pdf_text(synthetic_pdf, capsys):
    root, config, manifest, path = synthetic_pdf(
        text="<script>alert(1)</script>", image=True, role="logo"
    )
    assert main(["--root", str(root), "inspect", "--dpi", "72"]) == 0
    output = capsys.readouterr().out
    assert "<script>alert(1)</script>" in output
    assert '"native_layout"' in output and '"digest_md5"' in output
    assert '"regions"' in output and '"bbox"' in output
    folder = root / "output/documents/inspection/all"
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in (folder / "index.html").read_text(
        "utf-8"
    )
    assert "<script>alert(1)</script>" not in (folder / "index.html").read_text("utf-8")
    report = InspectionReport.model_validate_json(
        (folder / "routing_report.json").read_text("utf-8")
    )
    page = PageInspection.model_validate_json(
        (folder / "page_inventory.jsonl").read_text("utf-8")
    )
    plan = json.loads((folder / "extraction_plan.json").read_text("utf-8"))
    assert report.status == "ok"
    assert plan["pages"][0] == page.decision.model_dump(mode="json")
    assert "native_layout" in (folder / "inspection.txt").read_text("utf-8")


def test_filter_keeps_full_run_report(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(text="Hello")
    args = ["--root", str(root), "inspect", "--no-render", "--summary"]
    assert main(args) == 0
    full = root / "output/documents/inspection/all/routing_report.json"
    before = full.read_bytes()
    doc_id = manifest.documents[0].document_id
    assert main(args + ["--document", doc_id, "--page", "1"]) == 0
    assert full.read_bytes() == before
    assert (full.parent.parent / f"{doc_id}-p1/index.html").is_file()


@pytest.mark.parametrize(
    "args",
    [
        ["--page", "1"],
        ["--document", "missing"],
        ["--dpi", "10"],
        ["--document", "booking-bulky-uplift", "--page", "2"],
    ],
)
def test_invalid_scope_is_rejected_without_outputs(synthetic_pdf, args):
    root, config, manifest, path = synthetic_pdf(text="Hello")
    assert main(["--root", str(root), "inspect", *args]) == 2
    assert not (root / "output/documents").exists()


def test_corrupt_pdf_is_localized(sample_corpus):
    root, config, manifest, path = sample_corpus
    path.write_bytes(b"%PDF-corrupt")
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert report.status == "blocked"
    assert not pages
    assert report.issues[0]["code"] == "document_inspection_failed"


def test_inline_images_have_preview_without_xref(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(text="Inline")
    with pymupdf.open(path) as pdf:
        page = pdf[0]
        xref = pdf.get_new_xref()
        pdf.update_object(xref, "<<>>")
        pdf.update_stream(
            xref,
            (
                b"q 100 0 0 80 30 220 cm\n"
                b"BI /W 1 /H 1 /CS /RGB /BPC 8 ID\n\xff\x00\x00\nEI\nQ"
            ),
        )
        page.set_contents(xref)
        data = pdf.tobytes()
    path.write_bytes(data)
    raw = manifest.model_dump(mode="json")
    raw["documents"][0].update(
        source_sha256=hash_file(path),
        document_version="sha256:" + hash_file(path),
        size_bytes=path.stat().st_size,
    )
    manifest = type(manifest).model_validate(raw)
    report, pages = inspect_corpus(root, config, manifest, dpi=72)
    image = pages[0].images[0]
    assert image.xref == 0
    assert image.original_path is None
    assert (root / image.preview_path).is_file()
    assert report.status == "needs_review"


def test_repeated_image_is_not_collapsed_or_wrongly_annotated(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(
        text="Repeated", image=True, role="logo"
    )
    with pymupdf.open(path) as pdf:
        pdf[0].insert_image(
            pymupdf.Rect(150, 100, 250, 180), xref=pdf[0].get_images()[0][0]
        )
        data = pdf.tobytes()
    path.write_bytes(data)
    digest = hash_file(path)
    raw = manifest.model_dump(mode="json")
    raw["documents"][0].update(
        source_sha256=digest,
        document_version="sha256:" + digest,
        size_bytes=path.stat().st_size,
    )
    manifest = type(manifest).model_validate(raw)
    annotations = root / config.inspection.annotations_path
    raw = json.loads(annotations.read_text("utf-8"))
    raw["annotations"][0]["source_sha256"] = digest
    annotations.write_text(json.dumps(raw), encoding="utf-8")
    report, pages = inspect_corpus(root, config, manifest, render=False)
    first, second = pages[0].images
    assert first.digest_md5 == second.digest_md5
    assert first.image_id != second.image_id
    assert first.classification == "reviewed"
    assert second.classification == "unknown"
    assert report.status == "needs_review"


def test_inspection_repeat_has_same_observations(synthetic_pdf):
    root, config, manifest, path = synthetic_pdf(text="Repeat")
    first, pages1 = inspect_corpus(root, config, manifest, render=False)
    second, pages2 = inspect_corpus(root, config, manifest, render=False)
    exclude = {"checked_at": True, "inventory": {"checked_at": True}}
    assert first.model_dump(exclude=exclude) == second.model_dump(exclude=exclude)
    assert pages1 == pages2


def test_artifact_path_rejects_parent_escape(tmp_path):
    with pytest.raises(ValueError):
        artifact_path(tmp_path, "work/documents/renders", "../corpus/sample.pdf")
    assert not list(tmp_path.iterdir())


def test_real_corpus_acceptance():
    root = PROJECT_ROOT
    config = load_config(PROJECT_ROOT / "config/document-preparation.json")
    if not (root / config.directories.corpus).is_dir():
        pytest.skip("Il corpus didattico locale non è distribuito tramite Git")
    manifest = load_manifest(PROJECT_ROOT / "data/fife/manifest.expected.json")
    report, pages = inspect_corpus(root, config, manifest, render=False)
    assert report.status == "ok"
    assert report.page_count == 46
    assert report.originals_unchanged
    assert report.annotations_used == 14
    assert report.physical_counts == {"mixed": 5, "native": 35, "raster": 6}
    assert report.route_counts == {"excluded": 2, "mixed": 1, "native": 39, "ocr": 4}
    raster = [
        p for p in pages if p.document_id in {"phone-contacts", "dunfermline-recycling"}
    ]
    assert len(raster) == 6
    assert all(
        p.physical_type == "raster" and not p.native_text.strip() for p in raster
    )
    mixed = next(
        p
        for p in pages
        if p.document_id == "factoring-written-statement" and p.page_number == 12
    )
    assert mixed.decision.route == "mixed" and mixed.native_text.strip()
    assert len(mixed.decision.ocr_region_ids) == 1
    housing = [i for p in pages if p.document_id == "housing-repairs" for i in p.images]
    assert len(housing) == 4
    assert all(
        r.role == "interface_icon" and r.action == "exclude"
        for i in housing
        for r in i.regions
    )
    items = [p for p in pages if p.document_id == "bulky-items"]
    assert all(p.table_candidates for p in items)
    assert not any(p.warnings for p in pages)
