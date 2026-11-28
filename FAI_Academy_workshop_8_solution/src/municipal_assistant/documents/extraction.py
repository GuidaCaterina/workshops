"""Read one PDF page by page: native text, native tables and OCR of images.

Adapted from the workshop 5 inspection, routing, native and table steps.
Workshop 5 sent an image to OCR only when a reviewer had annotated it by
hash; an uploaded PDF has never been reviewed, so here every visible image
large enough to hold text is sent to OCR, while small images (logos, icons)
are skipped. Images already covered by native text (a scan with a text
layer, a background picture) are not sent to OCR either, so the same text
is never indexed twice and a native PDF needs no OCR.
"""

import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pymupdf

from .ocr import OcrEngine

OCR_DPI = 200
MIN_OCR_IMAGE_FRACTION = 0.05
MIN_NATIVE_CHARACTERS_OVER_IMAGE = 20
HEADING_SIZE_RATIO = 1.2
MAX_HEADING_CHARACTERS = 150

Route = Literal["native", "ocr", "mixed", "empty"]


class ExtractionError(ValueError):
    """Raised when the PDF cannot be read or contains no text at all."""


@dataclass(frozen=True)
class Table:
    header: list[str]
    rows: list[list[str]]


@dataclass(frozen=True)
class Block:
    """One extracted element with its page of origin, starting at 1."""

    page: int
    kind: Literal["heading", "text", "table"]
    text: str
    table: Table | None = None


@dataclass(frozen=True)
class ExtractedDocument:
    title: str
    page_count: int
    blocks: list[Block]
    routes: dict[int, Route] = field(default_factory=dict)


def clean_text(value: str) -> str:
    """NFC and horizontal whitespace only, as in workshop 5 normalisation."""
    value = unicodedata.normalize(
        "NFC", value.replace("\r\n", "\n").replace("\r", "\n")
    )
    return "\n".join(
        re.sub(r"[^\S\n]+", " ", line).strip() for line in value.split("\n")
    ).strip()


def extract_document(
    path: Path, ocr: OcrEngine, *, fallback_title: str
) -> ExtractedDocument:
    try:
        pdf = pymupdf.open(path, filetype="pdf")
    except Exception as exc:
        raise ExtractionError(f"Not a readable PDF: {exc}") from exc
    with pdf:
        if pdf.needs_pass:
            raise ExtractionError("The PDF is password protected.")
        if len(pdf) == 0:
            raise ExtractionError("The PDF has no pages.")
        body_size = _body_font_size(pdf)
        blocks: list[Block] = []
        routes: dict[int, Route] = {}
        for number in range(1, pdf.page_count + 1):
            page = pdf.load_page(number - 1)
            page_blocks, route = _extract_page(page, number, ocr, body_size)
            blocks.extend(page_blocks)
            routes[number] = route
        metadata_title = clean_text((pdf.metadata or {}).get("title") or "")
    if not any(block.text for block in blocks):
        raise ExtractionError("No text could be extracted from the PDF.")
    first_heading = next((b.text for b in blocks if b.kind == "heading"), "")
    title = first_heading or metadata_title or fallback_title
    return ExtractedDocument(title, len(routes), blocks, routes)


def _text_layout(page: pymupdf.Page) -> dict:
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    return page.get_text("dict", flags=flags, sort=True)


def _body_font_size(pdf: pymupdf.Document) -> float:
    """The most common font size, weighted by characters, across the document."""
    sizes: dict[float, int] = {}
    for page in pdf:
        for block in _text_layout(page)["blocks"]:
            for line in block.get("lines", []):
                for span in line["spans"]:
                    size = round(span["size"], 1)
                    sizes[size] = sizes.get(size, 0) + len(span["text"].strip())
    return max(sizes, key=lambda size: sizes[size]) if sizes else 0.0


def _extract_page(
    page: pymupdf.Page, number: int, ocr: OcrEngine, body_size: float
) -> tuple[list[Block], Route]:
    placed: list[tuple[float, Block]] = []
    tables = _native_tables(page)
    for bbox, table in tables:
        placed.append((bbox.y0, Block(number, "table", _table_text(table), table)))
    native = False
    native_boxes: list[tuple[pymupdf.Rect, int]] = []
    for block in _text_layout(page)["blocks"]:
        bbox = pymupdf.Rect(block["bbox"])
        if any(_inside(bbox, table_box) for table_box, _ in tables):
            continue  # Already part of a table, with its structure.
        lines = block.get("lines", [])
        text = clean_text(
            "\n".join("".join(s["text"] for s in line["spans"]) for line in lines)
        )
        if not text:
            continue
        native = True
        native_boxes.append((bbox, len(text)))
        sizes = [
            s["size"] for line in lines for s in line["spans"] if s["text"].strip()
        ]
        heading = (
            body_size > 0
            and statistics.median(sizes) >= body_size * HEADING_SIZE_RATIO
            and len(text) <= MAX_HEADING_CHARACTERS
        )
        kind = "heading" if heading else "text"
        placed.append(
            (
                bbox.y0,
                Block(number, kind, " ".join(text.split("\n")) if heading else text),
            )
        )
    recognised = False
    for bbox in _ocr_regions(page):
        covered = sum(n for box, n in native_boxes if _inside(box, bbox))
        if covered >= MIN_NATIVE_CHARACTERS_OVER_IMAGE:
            continue  # A text layer or text over a background: no OCR needed.
        png = page.get_pixmap(
            dpi=OCR_DPI, clip=bbox * page.rotation_matrix, alpha=False
        ).tobytes("png")
        text = clean_text("\n".join(ocr.recognize(png)))
        if text:
            recognised = True
            placed.append((bbox.y0, Block(number, "text", text)))
    placed.sort(key=lambda item: item[0])
    route: Route = (
        "mixed"
        if native and recognised
        else "native"
        if native or tables
        else "ocr"
        if recognised
        else "empty"
    )
    return [block for _, block in placed], route


def _ocr_regions(page: pymupdf.Page) -> list[pymupdf.Rect]:
    """Visible images large enough to carry text, in unrotated PDF points."""
    visible_page = page.rect * page.derotation_matrix
    regions = []
    for info in page.get_image_info():
        visible = pymupdf.Rect(info["bbox"]) & visible_page
        if visible.is_empty or visible.is_infinite:
            continue
        if visible.get_area() / visible_page.get_area() >= MIN_OCR_IMAGE_FRACTION:
            regions.append(visible)
    return regions


def _native_tables(page: pymupdf.Page) -> list[tuple[pymupdf.Rect, Table]]:
    rotation = page.rotation
    found = []
    try:
        page.set_rotation(0)  # Table geometry in unrotated points, as in workshop 5.
        for candidate in page.find_tables().tables:
            rows = [
                [clean_text(cell or "") for cell in row] for row in candidate.extract()
            ]
            header = [clean_text(name or "") for name in candidate.header.names]
            if not candidate.header.external and rows and rows[0] == header:
                rows = rows[1:]
            rows = [row for row in rows if any(row)]
            if rows or any(header):
                found.append((pymupdf.Rect(candidate.bbox), Table(header, rows)))
    finally:
        page.set_rotation(rotation)
    return found


def _inside(box: pymupdf.Rect, container: pymupdf.Rect) -> bool:
    centre = pymupdf.Point((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2)
    return centre in container


def markdown_cell(value: str) -> str:
    """Structural escaping from the workshop 5 table serialisation."""
    return value.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>")


def table_row(cells: list[str]) -> str:
    return "| " + " | ".join(markdown_cell(cell) for cell in cells) + " |"


def table_header(table: Table) -> str:
    return table_row(table.header) + "\n" + table_row(["---"] * len(table.header))


def _table_text(table: Table) -> str:
    return "\n".join([table_header(table), *(table_row(r) for r in table.rows)])
