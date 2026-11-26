"""Regressioni OCR: fonti, geometria, cache, errori e artefatti offline."""

import json
import multiprocessing
import os
import re
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest
from pydantic import ValidationError

from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.extract_ocr import (
    extract_ocr_corpus,
    line_bbox,
    render_ocr_crop,
)
from municipal_assistant.ingestion.inventory import hash_file
from municipal_assistant.ingestion.ocr_backend import (
    OcrExecutionError,
    OcrTimeout,
    RapidOcrBackend,
    model_manifest,
)
from municipal_assistant.ingestion.ocr_schemas import OcrBundle, OcrResponse
from municipal_assistant.reporting.ocr import gallery, save_ocr

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class FakeBackend:
    runtime_version = "simulated-1"
    effective_parameters = {"test": True}

    def __init__(self, *, score=0.99, empty=False, failures=0):
        self.score = score
        self.empty = empty
        self.failures = failures
        self.calls = 0
        self.closed = 0

    def recognize(self, png):
        self.calls += 1
        if self.calls <= self.failures:
            raise OcrTimeout("Simulated timeout")
        if self.empty:
            return {"boxes": [], "txts": [], "scores": []}
        return {
            "boxes": [
                [[4, 4], [75, 4], [75, 20], [4, 20]],
                [[4, 25], [75, 25], [75, 40], [4, 40]],
            ],
            "txts": ["Service hours", "03451 55 55 00"],
            "scores": [self.score, 0.99],
        }

    def close(self):
        self.closed += 1


@pytest.fixture
def raster_pdf(sample_corpus):
    root, config, manifest, path = sample_corpus

    def create(
        *,
        role="informative_text",
        mixed=False,
        rotation=0,
        excluded=False,
        second_page=False,
    ):
        image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 100), False)
        image.clear_with(255)
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=200, height=300)
            if mixed:
                page.insert_text((20, 35), "Native body", fontsize=12)
            page.insert_image(
                pymupdf.Rect(20, 70, 180, 230), stream=image.tobytes("png")
            )
            page.set_rotation(rotation)
            if second_page:
                extra = pdf.new_page(width=200, height=300)
                extra.insert_text((20, 35), "Second native page")
            pdf.save(path)
        digest = hash_file(path)
        data = manifest.model_dump(mode="json")
        doc = data["documents"][0]
        doc.update(
            source_sha256=digest,
            document_version=f"sha256:{digest}",
            size_bytes=path.stat().st_size,
            page_count=2 if second_page else 1,
        )
        for key in doc["treatment"]:
            if key != "notes":
                doc["treatment"][key] = []
        data["expected_page_count"] = doc["page_count"]
        updated = type(manifest).model_validate(data)
        (root / config.manifest_path).write_text(json.dumps(data), encoding="utf-8")
        with pymupdf.open(path) as pdf:
            info = pdf[0].get_image_info(hashes=True)[0]
        annotations = {
            "schema_version": "1.0",
            "annotations": [
                {
                    "document_id": doc["document_id"],
                    "source_sha256": digest,
                    "page_number": 1,
                    "image_md5": info["digest"].hex(),
                    "image_bbox": info["bbox"],
                    "reason": "Fixture raster revisionata",
                    "evidence": "Rendering sintetico",
                    "regions": [
                        {
                            "bbox": info["bbox"],
                            "role": "footer" if excluded else role,
                            "reason": "Footer escluso"
                            if excluded
                            else "Testo richiesto",
                        }
                    ],
                }
            ],
        }
        (root / config.inspection.annotations_path).write_text(
            json.dumps(annotations), encoding="utf-8"
        )
        return root, config, updated, path

    return create


def run(args, backend=None, **kwargs):
    root, config, manifest, _ = args
    return extract_ocr_corpus(
        root,
        config,
        manifest,
        backend=backend or FakeBackend(),
        verified_models={"models": {}},
        render=kwargs.pop("render", False),
        **kwargs,
    )


def test_mixed_page_preserves_native_and_resolves_ocr(raster_pdf):
    args = raster_pdf(mixed=True)
    digest = hash_file(args[3])
    bundle = run(args)
    assert bundle.report.status == "ok"
    assert bundle.records.chunks == []
    assert len(bundle.regions) == 1
    native = next(e for e in bundle.records.elements if e.extraction_method == "native")
    assert native.text == "Native body"
    ocr = next(e for e in bundle.records.elements if e.extraction_method == "ocr")
    assert "03451 55 55 00" in ocr.text
    assert ocr.source_refs == [] and len(ocr.ocr_source_refs) == 1
    assert bundle.records.documents[0].status == "ok"
    assert digest == hash_file(args[3])
    assert OcrBundle.model_validate_json(bundle.model_dump_json()) == bundle


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_crop_coordinate_roundtrip(raster_pdf, rotation):
    args = raster_pdf(rotation=rotation)
    with pymupdf.open(args[3]) as pdf:
        page = pdf[0]
        _, width, height, transform = render_ocr_crop(page, [20, 70, 180, 230], 144)
        quad = [[0, 0], [width, 0], [width, height], [0, height]]
        box = line_bbox(quad, transform, 1)
    assert box.coordinates == pytest.approx((20, 70, 180, 230), abs=0.51)
    bundle = run(args)
    assert bundle.report.status == "ok"
    for line in bundle.regions[0].lines:
        x0, y0, x1, y1 = line.bbox.coordinates
        assert 19 <= x0 < x1 <= 181
        assert 69 <= y0 < y1 <= 231


def test_table_is_pending_without_prose_duplicate(raster_pdf):
    bundle = run(raster_pdf(role="table"))
    elements = bundle.records.elements
    assert len(elements) == 1
    assert elements[0].element_type == "table"
    assert elements[0].extraction_status == "pending"
    assert elements[0].rows is None and elements[0].headers is None
    assert bundle.records.documents[0].status == "partial"
    assert bundle.report.status == "ok"


def test_excluded_footer_never_calls_ocr(raster_pdf):
    backend = FakeBackend()
    bundle = run(raster_pdf(excluded=True), backend)
    assert backend.calls == 0
    assert bundle.regions == []
    assert bundle.pages[0].status == "excluded"


def test_cache_hit_and_corruption_regeneration(raster_pdf):
    args = raster_pdf()
    backend = FakeBackend()
    first = run(args, backend)
    second = run(args, backend)
    assert backend.calls == 1
    assert second.regions[0].cache_hit
    assert first.records == second.records
    cache = (
        args[0]
        / args[1].directories.cache
        / "ocr"
        / (first.regions[0].cache_key + ".json")
    )
    cache.write_text("broken json", encoding="utf-8")
    third = run(args, backend)
    assert backend.calls == 2
    assert third.report.status == "ok"
    assert any("Cache invalida" in note for note in third.report.notes)


def test_cache_invalidation_and_no_cache(raster_pdf):
    args = raster_pdf()
    backend = FakeBackend()
    first = run(args, backend)
    changed = run(args, backend, dpi=144)
    assert first.regions[0].cache_key != changed.regions[0].cache_key
    again = run(args, backend, use_cache=False)
    assert backend.calls == 3
    assert not again.regions[0].cache_hit


@pytest.mark.parametrize(
    "score,empty,code", [(0.2, False, "ocr_low_score"), (0.99, True, "ocr_crop_empty")]
)
def test_low_score_and_empty_output_require_review(raster_pdf, score, empty, code):
    bundle = run(raster_pdf(), FakeBackend(score=score, empty=empty))
    assert bundle.report.status == "needs_review"
    assert bundle.records.documents[0].status == "needs_review"
    assert any(i["code"] == code for i in bundle.report.issues)


def test_timeout_retry_and_exhaustion(raster_pdf):
    backend = FakeBackend(failures=1)
    bundle = run(raster_pdf(), backend)
    assert bundle.report.status == "ok"
    assert backend.calls == 2 and backend.closed == 1
    assert bundle.regions[0].crops[0].attempts == 2
    args = raster_pdf()
    failure = FakeBackend(failures=10)
    bundle = run(args, failure, use_cache=False)
    assert failure.calls == 2
    assert bundle.regions[0].status == "extraction_failed"
    assert bundle.report.status == "needs_review"
    assert (args[0] / bundle.regions[0].raw_response_path).is_file()


def test_validation_errors_do_not_retry(raster_pdf):
    class Broken(FakeBackend):
        def recognize(self, png):
            self.calls += 1
            return {"boxes": [], "txts": ["03451"], "scores": []}

    backend = Broken()
    bundle = run(raster_pdf(), backend)
    assert backend.calls == 1
    assert bundle.regions[0].status == "extraction_failed"


def test_bundle_rejects_orphan_duplicate_and_modified_native(raster_pdf):
    bundle = run(raster_pdf(mixed=True))
    data = bundle.model_dump(mode="json")
    ocr = next(
        e for e in data["records"]["elements"] if e["extraction_method"] == "ocr"
    )
    ocr["ocr_source_refs"][0]["line_ids"][0] = "missing"
    with pytest.raises(ValidationError):
        OcrBundle.model_validate(data)
    data = bundle.model_dump(mode="json")
    original = next(
        e for e in data["records"]["elements"] if e["extraction_method"] == "native"
    )
    original["text"] = "altered"
    with pytest.raises(ValidationError, match="nativo modificato"):
        OcrBundle.model_validate(data)
    data = bundle.model_dump(mode="json")
    data["regions"][0]["lines"].pop()
    with pytest.raises(ValidationError, match="persa o duplicata"):
        OcrBundle.model_validate(data)


def test_page_filter_keeps_full_document_state_and_scope(raster_pdf):
    args = raster_pdf(mixed=True, second_page=True)
    full = run(args)
    filtered = run(args, page_number=1, document_id=args[2].documents[0].document_id)
    assert filtered.report.scope["page_number"] == 1
    assert len(filtered.pages) == 1
    assert [e.element_id for e in filtered.records.elements] == [
        e.element_id for e in full.records.elements if 1 in e.page_numbers
    ]
    assert len(filtered.native.pages) == 2


def test_annotated_subcrops_and_manual_review_are_source_bound(raster_pdf):
    args = raster_pdf()
    root, config, manifest, _ = args
    region_id = manifest.documents[0].document_id + ".p1.image1.r1"
    annotation = {
        "document_id": manifest.documents[0].document_id,
        "source_sha256": manifest.documents[0].source_sha256,
        "page_number": 1,
        "region_id": region_id,
        "region_bbox": [20, 70, 180, 230],
        "crops": [
            {"crop_id": "numbers", "bbox": [25, 80, 160, 150], "purpose": "Numbers"}
        ],
        "omitted_content_reason": "Excluded label",
        "evidence": "Synthetic source",
    }
    target = root / config.ocr.annotations_path
    target.write_text(
        json.dumps({"schema_version": "1.0", "annotations": [annotation]}),
        encoding="utf-8",
    )
    bundle = run(args, FakeBackend(score=0.8))
    line = bundle.regions[0].lines[0]
    annotation["reviewed_cache_key"] = bundle.regions[0].cache_key
    annotation["reviews"] = [
        {
            "line_id": line.line_id,
            "raw_text": line.raw_text,
            "reason": "Visually checked",
            "evidence": "Synthetic image",
            "reviewer": "Test",
        }
    ]
    target.write_text(
        json.dumps({"schema_version": "1.0", "annotations": [annotation]}),
        encoding="utf-8",
    )
    accepted = run(args)
    assert accepted.report.status == "ok"
    assert accepted.regions[0].lines[0].review is not None
    annotation["source_sha256"] = "0" * 64
    target.write_text(
        json.dumps({"schema_version": "1.0", "annotations": [annotation]}),
        encoding="utf-8",
    )
    stale = run(args)
    assert stale.report.status == "needs_review"


def test_saved_artifacts_scope_escape_and_validation(raster_pdf):
    args = raster_pdf()
    bundle = run(args, render=True)
    root, config, *_ = args
    target = save_ocr(root, config, bundle)
    assert target == root / "output/documents/ocr/all/index.html"
    saved = target.read_text(encoding="utf-8")
    assets = re.findall(r'(?:src|href)="(assets/[^"#]+)"', saved)
    assert len(assets) == 3  # pagina, ritaglio e risposta grezza
    assert all((target.parent / path).is_file() for path in assets)
    assert "../" not in saved
    assert (
        main(
            [
                "--root",
                str(root),
                "validate-ocr",
                "output/documents/ocr/all/ocr_bundle.json",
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
                "output/documents/ocr/all/records.json",
            ]
        )
        == 0
    )
    bundle.regions[0].omitted_content_reason = "<script>alert(1)</script>"
    html = gallery(bundle, root, target.parent)
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "<script>alert(1)</script>" not in html


def test_missing_and_corrupt_models_are_configuration_errors(sample_corpus):
    root, config, *_ = sample_corpus
    with pytest.raises(ValueError, match="prepare-ocr"):
        model_manifest(root, config)
    assert main(["--root", str(root), "extract-ocr", "--summary"]) == 2


def test_response_rejects_nonfinite_or_unmatched_data():
    with pytest.raises(ValidationError):
        OcrResponse(boxes=[], txts=["text"], scores=[])
    with pytest.raises(ValidationError):
        OcrResponse(
            boxes=[[[0, 0], [1, 0], [1, 1], [0, 1]]], txts=["x"], scores=[float("nan")]
        )


def _never_ready(connection, params):
    import time

    time.sleep(10)


def test_real_process_initialization_timeout_is_terminated(monkeypatch):
    import municipal_assistant.ingestion.ocr_backend as module

    monkeypatch.setattr(module, "_worker", _never_ready)
    backend = object.__new__(RapidOcrBackend)
    backend.params = {}
    backend.timeout = 0.05
    backend.process = None
    backend.connection = None
    before = {p.pid for p in multiprocessing.active_children()}
    with pytest.raises(OcrExecutionError, match="Timeout"):
        backend.recognize(b"unused")
    assert backend.process is None and backend.connection is None
    assert {p.pid for p in multiprocessing.active_children()} == before


def test_base_commands_do_not_import_rapidocr(sample_corpus):
    root, *_ = sample_corpus
    program = (
        "import sys; from municipal_assistant.ingestion.commands import main; "
        f"assert main(['--root', {str(root)!r}, 'check']) == 0; "
        "assert 'rapidocr' not in sys.modules; assert 'onnxruntime' not in sys.modules"
    )
    completed = subprocess.run(
        [sys.executable, "-c", program],
        capture_output=True,
        text=True,
        cwd=PROJECT_ROOT,
    )
    assert completed.returncode == 0, completed.stderr


@pytest.mark.parametrize(
    "kind", ["geometry", "missing_native", "wrong_region", "ocr_text"]
)
def test_bundle_rejects_tampered_source_relationships(raster_pdf, kind):
    data = run(raster_pdf(mixed=True)).model_dump(mode="json")
    if kind == "geometry":
        data["regions"][0]["lines"][0]["bbox"]["coordinates"][0] += 1
    elif kind == "missing_native":
        data["records"]["elements"] = [
            e for e in data["records"]["elements"] if e["extraction_method"] != "native"
        ]
    elif kind == "wrong_region":
        data["regions"][0]["source_sha256"] = "0" * 64
    else:
        next(e for e in data["records"]["elements"] if e["extraction_method"] == "ocr")[
            "text"
        ] = "Altered output"
    with pytest.raises(ValidationError):
        OcrBundle.model_validate(data)


def test_valid_json_cache_corruption_is_detected(raster_pdf):
    args = raster_pdf()
    backend = FakeBackend()
    first = run(args, backend)
    cache = (
        args[0]
        / args[1].directories.cache
        / "ocr"
        / (first.regions[0].cache_key + ".json")
    )
    payload = json.loads(cache.read_text(encoding="utf-8"))
    payload["crops"][0]["response"]["txts"][0] = "CORRUPTED"
    cache.write_text(json.dumps(payload), encoding="utf-8")
    again = run(args, backend)
    assert backend.calls == 2
    assert "CORRUPTED" not in again.records.elements[0].text
    assert any("Checksum" in n for n in again.report.notes)


def test_nonfinite_raw_response_remains_valid_diagnostic_json(raster_pdf):
    class Nonfinite(FakeBackend):
        def recognize(self, png):
            response = super().recognize(png)
            response["scores"][0] = float("nan")
            return response

    args = raster_pdf()
    bundle = run(args, Nonfinite())
    assert bundle.regions[0].status == "extraction_failed"
    raw = json.loads(
        (args[0] / bundle.regions[0].raw_response_path).read_text(encoding="utf-8")
    )
    assert raw["requests"][0]["response"]["scores"][0] == {
        "invalid_numeric_value": "nan"
    }


def _ready_then_wait(connection, params):
    import time

    connection.send({"ok": True, "ready": True, "parameters": {}})
    connection.recv()
    time.sleep(10)


def test_real_process_inference_timeout_is_terminated(monkeypatch):
    import municipal_assistant.ingestion.ocr_backend as module

    monkeypatch.setattr(module, "_worker", _ready_then_wait)
    backend = object.__new__(RapidOcrBackend)
    backend.params = {}
    backend.timeout = 2
    backend.process = None
    backend.connection = None
    with pytest.raises(OcrTimeout, match="Timeout OCR dopo"):
        backend.recognize(b"unused")
    assert backend.process is None and backend.connection is None


@pytest.mark.skipif(
    os.environ.get("RUN_OCR_CORPUS") != "1",
    reason="Opt-in: RapidOCR locale e corpus del docente",
)
def test_real_corpus_ocr_acceptance_and_repeatability():
    from municipal_assistant.ingestion.config import load_config
    from municipal_assistant.ingestion.inventory import load_manifest

    config = load_config(PROJECT_ROOT / "config/document-preparation.json")
    manifest = load_manifest(PROJECT_ROOT / config.manifest_path)
    first = extract_ocr_corpus(PROJECT_ROOT, config, manifest, render=False)
    second = extract_ocr_corpus(PROJECT_ROOT, config, manifest, render=False)
    assert first.report.status == second.report.status == "ok"
    assert first.records == second.records
    assert first.report.region_counts == {"ok": 11}
    assert len(first.records.elements) == 721
    assert len(first.native.records.elements) == 704
    assert all(r.cache_hit for r in second.regions)
    assert first.report.originals_unchanged
    assert first.records.chunks == []
    native_tables = [
        e
        for e in first.records.elements
        if e.element_type == "table" and e.extraction_method == "native"
    ]
    raster_tables = [
        e
        for e in first.records.elements
        if e.element_type == "table" and e.extraction_method == "ocr"
    ]
    assert len(native_tables) == 8 and len(raster_tables) == 4
    assert all(
        e.extraction_status == "pending" and e.rows is None
        for e in native_tables + raster_tables
    )
    regions = {r.region_id: r for r in first.regions}
    phone = regions["phone-contacts.p1.image1.r2"]
    phone_lines = [line.text for line in phone.lines]
    for expected in [
        "03451 55 00 00 - General Enquiries (9am to 5pm)",
        "03451 55 00 11 - Faults & Repairs (8am to 6pm)",
        (
            "03451 55 00 22 - Environment, including bin enquiries/bulky uplifts "
            "(8am to 6pm)"
        ),
        "0800 028 6231 - Homeless Emergencies (available 24/7)",
        "18001 08451 55 55 00 - BT Text Direct for textphone users",
        "From 5 pm to 8 am on weekdays, 24hrs weekends and public holidays",
    ]:
        assert any(expected in line for line in phone_lines), expected
    panel = regions["factoring-written-statement.p12.image2.r2"]
    numbers = [
        line.text for line in panel.lines if line.crop_id.startswith("language-phone")
    ]
    assert numbers == [
        "03451 55 55 77",
        "03451 55 55 99",
        "03451 55 55 88",
        "03451 55 55 44",
        "03451 55 55 66",
    ]
    texts = {
        r.region_id: "\n".join(line.text for line in r.lines) for r in first.regions
    }
    assert "03451 55 55 00" in texts[panel.region_id]
    assert "18001 01592 55 11 91" in texts[panel.region_id]
    assert "07781 480 185" in texts[panel.region_id]
    assert (
        "9am to 5:00pm (October to March)"
        in texts["dunfermline-recycling.p1.image1.r2"]
    )
    assert "Open 7 days" in texts["dunfermline-recycling.p1.image1.r2"]
    assert "Paint cans (empty)" in texts["dunfermline-recycling.p2.image1.r1"]
    assert (
        "Never pour chemicals down the drain or in your household bins."
        in texts["dunfermline-recycling.p2.image1.r3"]
    )
    assert "Children under the age of 12" in texts["dunfermline-recycling.p3.image1.r1"]
    assert "N/A" in texts["dunfermline-recycling.p3.image1.r2"]
    assert "hwrc.enquiries@fife.gov.uk" in texts["dunfermline-recycling.p3.image1.r2"]
    assert (
        "Hire periods must not be longer than 72"
        in texts["dunfermline-recycling.p3.image1.r2"]
    )
    assert "1 booking in a 7-day period" in texts["dunfermline-recycling.p3.image1.r2"]
    # Il confronto riguarda fedeltà dei valori e regioni; associazioni tra celle
    # e continuazioni sono verifiche specifiche dello step 5.


def test_pdf_changed_during_ocr_never_reports_document_success(raster_pdf):
    args = raster_pdf()

    class ChangesSource(FakeBackend):
        def recognize(self, png):
            with args[3].open("ab") as stream:
                stream.write(b"\n% external change\n")
            return super().recognize(png)

    bundle = run(args, ChangesSource())
    assert bundle.report.status == "blocked"
    assert not bundle.report.originals_unchanged
    assert bundle.records.documents[0].status == "needs_review"
    assert any(i["code"] == "source_changed" for i in bundle.report.issues)
