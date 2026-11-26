"""Continuità delle righe raster, conservando fonti e inferenza per pagina."""

import json
from io import BytesIO

import pymupdf
import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from municipal_assistant.ingestion.extract_ocr import extract_ocr_corpus
from municipal_assistant.ingestion.inventory import hash_file
from municipal_assistant.ingestion.ocr_schemas import OcrBundle


class BoundaryOcr:
    runtime_version = "simulated-boundary"
    effective_parameters = {}

    def __init__(self, *, score=0.99, rotation=0):
        self.score = score
        self.rotation = rotation
        self.calls = 0

    def recognize(self, png):
        self.calls += 1
        width, height = Image.open(BytesIO(png)).size

        def point(x, y):
            x, y = x / 780, y / 780
            if self.rotation == 90:
                x, y = 1 - y, x
            elif self.rotation == 180:
                x, y = 1 - x, 1 - y
            elif self.rotation == 270:
                x, y = y, 1 - x
            return [x * width, y * height]

        if self.calls % 2:
            lines = [
                ("Before", 50, 80, 260),
                ("Yes", 430, 80, 540),
                ("Middle", 50, 300, 260),
                ("No", 430, 300, 540),
                ("Mattres", 50, 690, 260),
            ]
        else:
            lines = [
                ("ses", 50, 70, 260),
                ("Yes", 430, 70, 540),
                ("After", 50, 300, 260),
                ("No", 430, 300, 540),
                ("Last", 50, 600, 260),
                ("Yes", 430, 600, 540),
            ]
        return {
            "boxes": [
                [
                    point(left, y - 10),
                    point(right, y - 10),
                    point(right, y + 10),
                    point(left, y + 10),
                ]
                for _, left, y, right in lines
            ],
            "txts": [text for text, *_ in lines],
            "scores": [
                self.score if self.calls % 2 == 0 and index == 0 else 0.99
                for index in range(len(lines))
            ],
        }

    def close(self):
        pass


@pytest.fixture
def boundary_table(sample_corpus):
    root, config, manifest, path = sample_corpus

    def create(
        *,
        closed_previous=False,
        closed_next=False,
        misaligned=False,
        gap=False,
        nonconsecutive=False,
        rotation=0,
        crop_bbox=(20, 20, 280, 280),
        cropped_short=False,
    ):
        pages = (1, 3 if nonconsecutive else 2)
        annotations = []
        with pymupdf.open() as pdf:
            for page_number in range(1, pages[-1] + 1):
                page = pdf.new_page(width=300, height=300)
                if page_number not in pages:
                    continue
                previous = page_number == 1
                image = Image.new("RGB", (780, 780), "white")
                draw = ImageDraw.Draw(image)
                middle = 475 if misaligned and not previous else 390
                for x in [15, middle, 765]:
                    draw.line((x, 0, x, 779), fill="black", width=3)
                boundaries = [0, 180, 420] if previous else [180, 420, 779]
                if cropped_short:
                    boundaries = [420] if previous else [180]
                if previous and closed_previous:
                    boundaries.append(779)
                if not previous and closed_next:
                    boundaries.append(0)
                for y in boundaries:
                    draw.line((15, y, 765, y), fill="black", width=3)
                png = BytesIO()
                image.save(png, "PNG")
                page.insert_image(pymupdf.Rect(crop_bbox), stream=png.getvalue())
                if previous and gap:
                    page.insert_text((20, 292), "Intervening information", fontsize=5)
                page.set_rotation(rotation)
            pdf.save(path)
        digest = hash_file(path)
        data = manifest.model_dump(mode="json")
        document = data["documents"][0]
        document.update(
            source_sha256=digest,
            document_version=f"sha256:{digest}",
            size_bytes=path.stat().st_size,
            page_count=pages[-1],
        )
        for key in document["treatment"]:
            if key != "notes":
                document["treatment"][key] = []
        data["expected_page_count"] = pages[-1]
        updated = type(manifest).model_validate(data)
        (root / config.manifest_path).write_text(json.dumps(data), encoding="utf-8")
        with pymupdf.open(path) as pdf:
            for page_number in pages:
                info = pdf[page_number - 1].get_image_info(hashes=True)[0]
                annotations.append(
                    {
                        "document_id": document["document_id"],
                        "source_sha256": digest,
                        "page_number": page_number,
                        "image_md5": info["digest"].hex(),
                        "image_bbox": info["bbox"],
                        "reason": "Tabella raster spezzata tra pagine",
                        "evidence": "Griglia sintetica con bordi aperti",
                        "regions": [
                            {
                                "bbox": info["bbox"],
                                "role": "table",
                                "reason": "Frammento della tabella",
                            }
                        ],
                    }
                )
        (root / config.inspection.annotations_path).write_text(
            json.dumps({"schema_version": "1.0", "annotations": annotations}),
            encoding="utf-8",
        )
        return root, config, updated, path

    return create


def extract(args, backend=None, **options):
    root, config, manifest, _ = args
    return extract_ocr_corpus(
        root,
        config,
        manifest,
        backend=backend or BoundaryOcr(),
        verified_models={"models": {}},
        render=False,
        **options,
    )


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_open_boundary_combines_cells_without_extra_ocr_or_lost_sources(
    boundary_table, rotation
):
    args = boundary_table(rotation=rotation)
    backend = BoundaryOcr(rotation=rotation)
    digest = hash_file(args[3])
    bundle = extract(args, backend)
    assert backend.calls == 2
    assert len(bundle.regions) == len(bundle.records.elements) == 2
    assert [element.page_numbers for element in bundle.records.elements] == [[1], [2]]
    assert all(
        element.extraction_status == "pending" for element in bundle.records.elements
    )
    assert len(bundle.table_continuities) == 1
    continuation = bundle.table_continuities[0]
    assert continuation.status == "ok"
    assert [cell.text for cell in continuation.cells] == ["Mattres\nses", "Yes"]
    assert continuation.previous_region_id == bundle.regions[0].region_id
    assert continuation.next_region_id == bundle.regions[1].region_id
    assert continuation.previous_cache_key == bundle.regions[0].cache_key
    assert continuation.next_cache_key == bundle.regions[1].cache_key
    references = [ref for cell in continuation.cells for ref in cell.source_refs]
    assert {ref.page_number for ref in references} == {1, 2}
    ids = [line_id for ref in references for line_id in ref.line_ids]
    assert len(ids) == len(set(ids)) == 3
    source_lines = {
        line.line_id: line for region in bundle.regions for line in region.lines
    }
    assert {source_lines[line_id].text for line_id in ids} == {"Mattres", "ses", "Yes"}
    assert all(cell.previous_bbox.page_number == 1 for cell in continuation.cells)
    assert all(cell.next_bbox.page_number == 2 for cell in continuation.cells)
    assert hash_file(args[3]) == digest
    assert OcrBundle.model_validate_json(bundle.model_dump_json()) == bundle


@pytest.mark.parametrize(
    "options",
    [
        {"closed_previous": True},
        {"closed_next": True},
        {"misaligned": True},
        {"gap": True},
        {"nonconsecutive": True},
    ],
    ids=["closed-bottom", "closed-top", "columns", "intervening-text", "page-gap"],
)
def test_incompatible_page_boundaries_do_not_join(boundary_table, options):
    bundle = extract(boundary_table(**options))
    assert bundle.table_continuities == []
    assert len(bundle.regions) == 2
    assert sum(len(region.lines) for region in bundle.regions) == 11


def test_low_score_continuation_preserves_text_and_requires_review(boundary_table):
    bundle = extract(boundary_table(), BoundaryOcr(score=0.4))
    assert bundle.report.status == "needs_review"
    assert len(bundle.table_continuities) == 1
    continuation = bundle.table_continuities[0]
    assert continuation.status == "needs_review"
    assert continuation.issues
    assert [cell.text for cell in continuation.cells] == ["Mattres\nses", "Yes"]
    assert bundle.regions[1].lines[0].raw_text == "ses"
    assert bundle.regions[1].lines[0].score == 0.4


def test_internal_crops_with_open_edges_are_not_page_continuations(boundary_table):
    bundle = extract(boundary_table(crop_bbox=(20, 80, 280, 220)))
    assert bundle.table_continuities == []
    assert len(bundle.regions) == 2
    assert sum(len(region.lines) for region in bundle.regions) == 11


def test_short_fragments_with_single_horizontal_separator_can_continue(boundary_table):
    backend = BoundaryOcr()
    bundle = extract(boundary_table(cropped_short=True), backend)
    assert backend.calls == 2
    assert len(bundle.table_continuities) == 1
    continuation = bundle.table_continuities[0]
    assert continuation.status == "ok"
    assert [cell.text for cell in continuation.cells] == ["Mattres\nses", "Yes"]
    references = [ref for cell in continuation.cells for ref in cell.source_refs]
    assert {ref.page_number for ref in references} == {1, 2}
    assert OcrBundle.model_validate_json(bundle.model_dump_json()) == bundle


def test_page_filter_retains_both_ocr_sources_of_continuation(boundary_table):
    args = boundary_table()
    full = extract(args)
    selected = extract(
        args,
        document_id=args[2].documents[0].document_id,
        page_number=2,
    )
    assert selected.report.scope["page_number"] == 2
    assert selected.table_continuities == full.table_continuities
    assert [
        region.model_dump(exclude={"cache_hit"}) for region in selected.regions
    ] == [region.model_dump(exclude={"cache_hit"}) for region in full.regions]
    assert {page.page_number for page in selected.pages} == {1, 2}
    assert {
        page for element in selected.records.elements for page in element.page_numbers
    } == {1, 2}
    assert OcrBundle.model_validate_json(selected.model_dump_json()) == selected


def test_continuation_replay_uses_page_cache_without_extra_inference(boundary_table):
    args = boundary_table()
    backend = BoundaryOcr()
    first = extract(args, backend)
    assert backend.calls == 2
    second = extract(args, backend)
    assert backend.calls == 2
    assert all(region.cache_hit for region in second.regions)
    assert second.table_continuities == first.table_continuities
    assert second.records == first.records


@pytest.mark.parametrize(
    "kind", ["text", "region", "cache", "source", "bbox", "duplicate"]
)
def test_continuation_rejects_tampered_provenance(boundary_table, kind):
    bundle = extract(boundary_table())
    payload = bundle.model_dump(mode="json")
    continuity = payload["table_continuities"][0]
    if kind == "text":
        continuity["cells"][0]["text"] = "Invented text"
    elif kind == "region":
        continuity["next_region_id"] = continuity["previous_region_id"]
    elif kind == "cache":
        continuity["previous_cache_key"] = "0" * 64
    elif kind == "source":
        continuity["cells"][0]["source_refs"][0]["line_ids"] = ["missing-line"]
    elif kind == "bbox":
        continuity["cells"][0]["previous_bbox"]["page_number"] = 2
    else:
        payload["table_continuities"].append(continuity)
    with pytest.raises(ValidationError):
        OcrBundle.model_validate(payload)
