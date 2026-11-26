"""Associazioni raster con adattatore OCR simulato, senza modelli reali."""

import json
from io import BytesIO

import pymupdf
import pytest
from PIL import Image, ImageDraw

from municipal_assistant.ingestion.extract_ocr import extract_ocr_corpus
from municipal_assistant.ingestion.extract_tables import extract_tables_corpus
from municipal_assistant.ingestion.inventory import hash_file
from municipal_assistant.ingestion.table_schemas import TableBundle


class GridOcr:
    runtime_version = "simulated-grid"
    effective_parameters = {}

    def __init__(self, score=0.99, ambiguous=False):
        self.score, self.ambiguous, self.calls = score, ambiguous, 0

    def recognize(self, png):
        self.calls += 1
        w, h = Image.open(BytesIO(png)).size
        boxes = []
        for y in [0.18, 0.6]:
            for x in [0.15, 0.52, 0.85]:
                left, right = x - 0.09, x + 0.09
                if self.ambiguous and y == 0.6 and x == 0.15:
                    left, right = 0.25, 0.41
                boxes.append(
                    [
                        [left * w, (y - 0.03) * h],
                        [right * w, (y - 0.03) * h],
                        [right * w, (y + 0.03) * h],
                        [left * w, (y + 0.03) * h],
                    ]
                )
        return {
            "boxes": boxes,
            "txts": ["Vehicle", "Allowed", "Booking", "Hire van", "Yes", "N/A"],
            "scores": [0.99] * 5 + [self.score],
        }

    def close(self):
        pass


@pytest.fixture
def raster_table(sample_corpus):
    root, config, manifest, path = sample_corpus

    def create(*, score=0.99, ambiguous=False):
        image = Image.new("RGB", (900, 300), "white")
        draw = ImageDraw.Draw(image)
        for x in [5, 300, 650, 895]:
            draw.line((x, 5, x, 295), fill="black", width=3)
        for y in [5, 85, 295]:
            draw.line((5, y, 895, y), fill="black", width=3)
        png = BytesIO()
        image.save(png, "PNG")
        with pymupdf.open() as pdf:
            page = pdf.new_page(width=300, height=220)
            page.insert_image(pymupdf.Rect(20, 70, 280, 170), stream=png.getvalue())
            pdf.save(path)
        digest = hash_file(path)
        data = manifest.model_dump(mode="json")
        doc = data["documents"][0]
        doc.update(
            source_sha256=digest,
            document_version=f"sha256:{digest}",
            size_bytes=path.stat().st_size,
        )
        for key in doc["treatment"]:
            if key != "notes":
                doc["treatment"][key] = []
        with pymupdf.open(path) as pdf:
            info = pdf[0].get_image_info(hashes=True)[0]
        annotations = {
            "annotations": [
                {
                    "document_id": doc["document_id"],
                    "source_sha256": digest,
                    "page_number": 1,
                    "image_md5": info["digest"].hex(),
                    "image_bbox": info["bbox"],
                    "reason": "Tabella raster sintetica",
                    "evidence": "Griglia del test",
                    "regions": [
                        {
                            "bbox": info["bbox"],
                            "role": "table",
                            "reason": "Tabella informativa",
                        }
                    ],
                }
            ]
        }
        (root / config.inspection.annotations_path).write_text(
            json.dumps(annotations), encoding="utf-8"
        )
        updated = type(manifest).model_validate(data)
        engine = GridOcr(score, ambiguous)
        source = extract_ocr_corpus(
            root,
            config,
            updated,
            backend=engine,
            verified_models={"models": {}},
            render=False,
        )
        region = source.regions[0]
        table_annotations = {
            "annotations": [
                {
                    "document_id": doc["document_id"],
                    "source_sha256": digest,
                    "page_number": 1,
                    "source_key": region.region_id,
                    "group_id": "vehicles",
                    "title": "Vehicles",
                    "header_policy": "first_row",
                    "expected_rows": 2,
                    "expected_columns": 3,
                    "reason": "Tre colonne verificate",
                    "evidence": "Griglia del test",
                }
            ]
        }
        (root / config.tables.annotations_path).write_text(
            json.dumps(table_annotations), encoding="utf-8"
        )
        return root, config, updated, source, engine

    return create


@pytest.mark.parametrize("score", [0.99, 0.4])
def test_raster_cells_preserve_associations_and_low_score_review(raster_table, score):
    root, config, manifest, source, engine = raster_table(score=score)
    bundle = extract_tables_corpus(root, config, manifest, source=source, render=False)
    table = bundle.tables[0]
    assert table.headers == ["Vehicle", "Allowed", "Booking"]
    assert [c.value for c in table.rows[0].cells] == ["Hire van", "Yes", "N/A"]
    assert table.fragments[0].geometry_method == "raster_lines"
    assert table.fragments[0].preview_path is None
    assert (
        table.status
        == bundle.report.status
        == ("ok" if score == 0.99 else "needs_review")
    )
    assert engine.calls == 1
    assert len(table.fragments[0].cells) == 6
    assert TableBundle.model_validate_json(bundle.model_dump_json()) == bundle


def test_raster_line_crossing_border_requires_review(raster_table):
    root, config, manifest, source, _ = raster_table(ambiguous=True)
    bundle = extract_tables_corpus(root, config, manifest, source=source, render=False)
    assert bundle.report.status == "needs_review"
    assert not bundle.tables[0].rows
    assert len(bundle.tables[0].fragments[0].unassigned_sources) == 6
