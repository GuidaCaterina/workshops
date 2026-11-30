"""POST /documents: a Policy document becomes searchable before ``ready``.

Lightweight tests, as in the workshop 5 ingestion tests: PDFs are generated
here, OCR is a fake engine and embeddings are deterministic fake vectors.
"""

import hashlib
import math
import re
from dataclasses import replace

import pymupdf
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from municipal_assistant.app import create_app
from municipal_assistant.config import Settings, load_settings
from municipal_assistant.documents.embeddings import OpenAIEmbedder
from municipal_assistant.documents.ocr import (
    MODELS_DIR,
    OcrError,
    OcrLine,
    RapidOcrEngine,
    verify_models,
)

DIMENSIONS = 64


class FakeEmbedder:
    """Hashed bag of words: texts sharing words get similar vectors."""

    def __init__(self, fail_on_call: int | None = None):
        self.calls = 0
        self.fail_on_call = fail_on_call

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        if self.calls == self.fail_on_call:
            raise RuntimeError("embedding service unavailable")
        return [fake_vector(text) for text in texts]


def fake_vector(text: str) -> list[float]:
    values = [0.0] * DIMENSIONS
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        digest = hashlib.sha256(word.encode()).digest()
        values[digest[0] % DIMENSIONS] += 1.0
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return [v / norm for v in values]


class FakeOcr:
    """Returns the lines given for each call, in order."""

    def __init__(self, *pages: list[str]):
        self.pages = list(pages)
        self.calls = 0

    def recognize(self, png: bytes) -> list[OcrLine]:
        assert png.startswith(b"\x89PNG")
        self.calls += 1
        # One line under the other, as a page of plain text.
        return [
            OcrLine(text, (0.0, 30.0 * n, 400.0, 30.0 * n + 20))
            for n, text in enumerate(self.pages.pop(0))
        ]


def native_pdf(*pages: tuple[str, str]) -> bytes:
    """Each page has a heading and a body paragraph with embedded text."""
    pdf = pymupdf.open()
    for heading, body in pages:
        page = pdf.new_page()
        page.insert_text((72, 90), heading, fontsize=18)
        page.insert_textbox(pymupdf.Rect(72, 110, 520, 770), body, fontsize=11)
    return pdf.tobytes()


def scanned_pdf(*pages: str) -> bytes:
    """Each page is only an image of the text, as a scanner produces."""
    pdf = pymupdf.open()
    for page_text in pages:
        page = pdf.new_page()
        page.insert_image(page.rect, stream=_text_image(page_text))
    return pdf.tobytes()


def _text_image(text: str) -> bytes:
    source = pymupdf.open()
    page = source.new_page()
    page.insert_textbox(pymupdf.Rect(72, 72, 520, 770), text, fontsize=14)
    return page.get_pixmap(dpi=100).tobytes("png")


def upload(client: TestClient, content: bytes, name: str = "policy.pdf"):
    return client.post("/documents", files={"file": (name, content, "application/pdf")})


def policy_index(client: TestClient):
    """The read side that the Phase 3 search tool will use."""
    app = client.app
    assert isinstance(app, FastAPI)
    return app.state.policy_index


def search(client: TestClient, question: str, limit: int = 5):
    return policy_index(client).search(fake_vector(question), limit=limit)


@pytest.fixture
def make_client(tmp_path):
    def make(ocr=None, embedder=None) -> TestClient:
        settings = Settings.from_env({"DATA_DIR": str(tmp_path / "data")})
        app = create_app(
            settings,
            ocr_engine=ocr or FakeOcr(),
            embedder=embedder or FakeEmbedder(),
        )
        return TestClient(app)

    return make


def test_native_pdf_on_empty_index_is_ready_and_searchable(make_client):
    content = native_pdf(
        ("Housing repairs", "Report a broken boiler to the repairs team."),
        ("Emergency repairs", "A gas leak is attended within four hours."),
    )

    with make_client() as client:
        response = upload(client, content)
        hits = search(client, "gas leak emergency four hours")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "ready"
    assert hits[0].document_id == body["document_id"]
    assert hits[0].pages == [2]
    assert "gas leak" in hits[0].text


def test_scanned_pdf_is_read_page_by_page_with_ocr(make_client):
    content = scanned_pdf("Recycling centre opening hours", "Accepted materials")
    ocr = FakeOcr(
        ["Recycling Centre", "Open daily from 8am to 6pm."],
        ["Accepted materials", "Mattresses and paint are accepted."],
    )

    with make_client(ocr=ocr) as client:
        response = upload(client, content)
        hits = search(client, "mattresses paint accepted")

    assert response.status_code == 201
    assert response.json()["status"] == "ready"
    assert ocr.calls == 2
    assert hits[0].pages == [2]
    assert "Mattresses and paint are accepted." in hits[0].text


def test_mixed_pdf_combines_native_text_and_ocr(make_client):
    pdf = pymupdf.open(stream=native_pdf(("Bulky uplift", "Book online.")))
    page = pdf.new_page()
    page.insert_image(page.rect, stream=_text_image("Prices"))
    ocr = FakeOcr(["Uplift prices", "Up to three items cost 25 pounds."])

    with make_client(ocr=ocr) as client:
        response = upload(client, pdf.tobytes())
        hits = search(client, "three items cost pounds")

    assert response.status_code == 201
    assert ocr.calls == 1  # Native text on page 1 is not sent to OCR.
    assert hits[0].pages == [2]
    assert "Up to three items cost 25 pounds." in hits[0].text


def test_scan_with_a_text_layer_uses_the_native_text_without_ocr(make_client):
    content = pymupdf.open(stream=scanned_pdf("Missed bins"))
    content[0].insert_text(
        (72, 90), "Report a missed bin within two working days.", render_mode=3
    )
    ocr = FakeOcr(["Report a missed bin within two working days."])

    with make_client(ocr=ocr) as client:
        response = upload(client, content.tobytes())
        hits = search(client, "missed bin two working days")

    assert response.status_code == 201
    assert ocr.calls == 0
    assert hits[0].text.count("missed bin") == 1


def long_policy(topic: str, pages: int = 3) -> bytes:
    """A policy over several pages, so it yields several chunks."""
    body = "\n".join(
        f"Paragraph {n} about {topic}: residents report the fault and the "
        "team books the repair."
        for n in range(12)
    )
    return native_pdf(*[(f"{topic.title()} part {n}", body) for n in range(pages)])


def test_embedding_failure_is_not_ready_and_leaves_nothing_searchable(make_client):
    content = long_policy("damp")
    embedder = FakeEmbedder(fail_on_call=1)

    with make_client(embedder=embedder) as client:
        response = upload(client, content)
        hits = search(client, "damp mould repair")

    assert response.status_code >= 500
    assert "ready" not in response.json().values()
    assert hits == []


def test_inconsistent_vectors_are_not_indexed(make_client):
    class WrongSizeOnSecondChunk(FakeEmbedder):
        def embed(self, texts):
            vectors = super().embed(texts)
            return [vectors[0], *(v[:-1] for v in vectors[1:])]

    content = long_policy("damp")

    with make_client(embedder=WrongSizeOnSecondChunk()) as client:
        response = upload(client, content)
        hits = search(client, "damp mould repair")

    assert response.status_code >= 500
    assert hits == []


def test_unreadable_pdf_is_rejected_and_not_ready(make_client):
    with make_client() as client:
        not_pdf = upload(client, b"plain text, not a PDF", name="notes.pdf")
        broken = upload(client, b"%PDF-1.7\nbroken", name="broken.pdf")

    assert not_pdf.status_code == 422
    assert broken.status_code == 422
    assert "ready" not in broken.json().values()


def test_document_id_is_generated_not_taken_from_file_name(make_client):
    first = native_pdf(("Missed bins", "Report a missed bin within two days."))
    second = native_pdf(("Bulky uplift", "Book a bulky uplift online."))

    with make_client() as client:
        a = upload(client, first, name="repairs.pdf").json()["document_id"]
        b = upload(client, second, name="repairs.pdf").json()["document_id"]
        hits = search(client, "bulky uplift online")

    assert a != b
    assert "repairs" not in a
    assert hits[0].document_id == b
    assert hits[0].pages == [1]


def test_real_ocr_reads_a_scanned_page(make_client):
    pdf = pymupdf.open()
    page = pdf.new_page(width=420, height=160)
    source = pymupdf.open()
    image_page = source.new_page(width=420, height=160)
    image_page.insert_text((20, 70), "Faults and repairs: +000 55 00 11", fontsize=18)
    page.insert_image(page.rect, stream=image_page.get_pixmap(dpi=150).tobytes("png"))

    with make_client(ocr=RapidOcrEngine()) as client:
        response = upload(client, pdf.tobytes(), name="scan.pdf")
        hits = search(client, "faults repairs")

    assert response.status_code == 201
    assert "55 00 11" in hits[0].text
    assert hits[0].pages == [1]


def scanned_table_page(
    rows: list[list[str]],
    *,
    top: float,
    intro: str = "",
    widths: tuple[int, ...] = (220, 120, 120),
) -> bytes:
    """A page image with a bordered table, as in the Recycling Centre scan."""
    source = pymupdf.open()
    page = source.new_page(width=612, height=360)
    if intro:
        page.insert_text((72, top - 30), intro, fontsize=12)
    page.insert_text((72, 345), "Latentia - page footer", fontsize=9)
    height = 28
    edges = [72.0]
    for width in widths:
        edges.append(edges[-1] + width)
    bottom = top + height * len(rows)
    for y in [top + height * n for n in range(len(rows) + 1)]:
        page.draw_line((edges[0], y), (edges[-1], y), color=(0.6, 0.6, 0.6))
    for x in edges:
        page.draw_line((x, top), (x, bottom), color=(0.6, 0.6, 0.6))
    for r, row in enumerate(rows):
        for c, text in enumerate(row):
            page.insert_text((edges[c] + 6, top + height * r + 18), text, fontsize=11)
    return page.get_pixmap(dpi=150).tobytes("png")


def test_scanned_table_keeps_header_and_values_across_pages(make_client):
    header = ["Material", "Accepted", "Booking"]
    pdf = pymupdf.open()
    for image in (  # Short pages keep real OCR fast.
        scanned_table_page(
            [header, ["Bikes", "Yes", "No"], ["Tyres", "No", "No"]],
            top=150,
            intro="Recycling list for the centre",
        ),
        scanned_table_page(
            [["Mattresses", "Yes", "Yes"], ["Paint", "No", "Yes"]], top=40
        ),
    ):
        page = pdf.new_page(width=612, height=360)
        page.insert_image(page.rect, stream=image)

    with make_client(ocr=RapidOcrEngine()) as client:
        response = upload(client, pdf.tobytes(), name="recycling.pdf")
        hits = search(client, "material accepted booking", limit=10)

    assert response.status_code == 201
    tables = {hit.pages[0]: hit.text for hit in hits if "| --- |" in hit.text}
    assert "| Material | Accepted | Booking |" in tables[1]
    assert "| Bikes | Yes | No |" in tables[1]
    # Page 2 continues the table without printing its header again.
    assert "| Material | Accepted | Booking |" in tables[2]
    assert "| Mattresses | Yes | Yes |" in tables[2]
    assert "| Paint | No | Yes |" in tables[2]


def test_new_scanned_table_on_next_page_keeps_its_own_header(make_client):
    pdf = pymupdf.open()
    for image in (
        scanned_table_page(
            [["Material", "Accepted", "Booking"], ["Bikes", "Yes", "No"]], top=150
        ),
        scanned_table_page(
            [["Day", "Opens", "Closes"], ["Monday", "9am", "5pm"]],
            top=70,
            intro="Opening hours",
            widths=(140, 160, 160),
        ),
    ):
        page = pdf.new_page(width=612, height=360)
        page.insert_image(page.rect, stream=image)

    with make_client(ocr=RapidOcrEngine()) as client:
        upload(client, pdf.tobytes(), name="centre.pdf")
        hits = search(client, "opening hours day opens closes", limit=10)

    tables = {hit.pages[0]: hit.text for hit in hits if "| --- |" in hit.text}
    assert "| Day | Opens | Closes |" in tables[2]
    assert "Material" not in tables[2]


def test_packaged_ocr_models_match_their_sha256():
    verify_models()


def test_a_missing_or_altered_ocr_model_is_refused(tmp_path):
    for path in MODELS_DIR.glob("*.onnx"):
        (tmp_path / path.name).write_bytes(path.read_bytes())
    (tmp_path / "PP-OCRv6_rec_small.onnx").write_bytes(b"not the model")
    (tmp_path / "ch_ppocr_mobile_v2.0_cls_mobile.onnx").unlink()

    with pytest.raises(OcrError, match="PP-OCRv6_rec_small.*ch_ppocr_mobile"):
        verify_models(tmp_path)


@pytest.mark.live
def test_live_embedding_model_indexes_a_native_pdf(tmp_path):
    settings = replace(
        load_settings(), data_dir=tmp_path, qdrant_path=tmp_path / "qdrant"
    )
    app = create_app(settings, ocr_engine=FakeOcr())
    content = native_pdf(
        ("Housing repairs", "Report a broken boiler to the repairs team."),
        ("Emergency repairs", "A gas leak is attended within four hours."),
    )

    with TestClient(app) as client:
        response = upload(client, content)
        question = OpenAIEmbedder(settings).embed(["How fast is a gas leak handled?"])
        hits = policy_index(client).search(question[0], limit=1)

    assert response.status_code == 201
    assert hits[0].pages == [2]
