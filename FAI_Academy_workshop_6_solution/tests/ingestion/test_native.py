"""Fedeltà, provenienza, routing, review e regressioni dello step 3."""

import json
from copy import deepcopy
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

import pymupdf
import pytest
from pydantic import ValidationError

from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.config import load_config
from municipal_assistant.ingestion.extract_native import extract_native_corpus
from municipal_assistant.ingestion.inventory import hash_file, load_manifest
from municipal_assistant.ingestion.native_schemas import (
    NativeAnnotationSet,
    NativeBundle,
)
from municipal_assistant.ingestion.schemas import Element, RecordSet, SourceReference
from municipal_assistant.reporting.inspection import gallery as inspection_gallery
from municipal_assistant.reporting.native import display_box, gallery, save_native

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def native_pdf(sample_corpus):
    root, config, manifest, path = sample_corpus

    def create(draw):
        with pymupdf.open() as pdf:
            draw(pdf)
            pdf.save(path)
            count = len(pdf)
        data = manifest.model_dump(mode="json")
        doc = data["documents"][0]
        digest = hash_file(path)
        doc.update(
            source_sha256=digest,
            document_version=f"sha256:{digest}",
            size_bytes=path.stat().st_size,
            page_count=count,
        )
        for key in doc["treatment"]:
            if key != "notes":
                doc["treatment"][key] = []
        data.update(expected_page_count=count)
        updated = type(manifest).model_validate(data)
        (root / config.manifest_path).write_text(json.dumps(data), encoding="utf-8")
        return root, config, updated, path

    return create


def text_page(pdf, text="Body content", *, rotation=0):
    page = pdf.new_page(width=400, height=500)
    page.insert_text((30, 80), text, fontsize=12)
    page.set_rotation(rotation)
    return page


def run_native(args, **kwargs):
    root, config, manifest, _ = args
    return extract_native_corpus(root, config, manifest, render=False, **kwargs)


def write_annotations(args, annotations):
    root, config, _, _ = args
    (root / config.native_annotations_path).write_text(
        json.dumps({"schema_version": "1.0", "annotations": annotations}),
        encoding="utf-8",
    )


def annotation(page, **kwargs):
    return {
        "document_id": page.document_id,
        "source_sha256": page.inspection.source_sha256,
        "page_number": page.page_number,
        "reason": "Revisione sintetica",
        "evidence": "Geometria e rendering verificati dalla fixture",
        **kwargs,
    }


def test_raw_pdf_order_is_not_reading_order(native_pdf):
    def draw(pdf):
        p = text_page(pdf, "Last paragraph")
        p.insert_text((30, 40), "First paragraph", fontsize=12)

    args = native_pdf(draw)
    before = hash_file(args[3])
    bundle = run_native(args)
    assert [e.text for e in bundle.records.elements] == [
        "First paragraph",
        "Last paragraph",
    ]
    assert bundle.report.status == "ok"
    assert before == hash_file(args[3])
    assert NativeBundle.model_validate_json(bundle.model_dump_json()) == bundle


def test_two_columns_do_not_interleave(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=400, height=500)
        p.insert_text(
            (25, 35), "A heading across both columns", fontsize=20, fontname="hebo"
        )
        for y, left, right in [
            (80, "Left one", "Right one"),
            (110, "Left two", "Right two"),
        ]:
            p.insert_text((25, y), left, fontsize=12)
            p.insert_text((235, y), right, fontsize=12)

    bundle = run_native(native_pdf(draw))
    text = [e.text for e in bundle.records.elements]
    assert text[0] == "A heading across both columns"
    assert text.index("Left two") < text.index("Right one")
    assert any(b["kind"] == "two_columns" for b in bundle.pages[0].layout)
    assert bundle.report.status == "ok"


def test_ambiguous_three_columns_are_localized_for_review(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=600, height=500)
        for y in [80, 110]:
            for x, value in [(20, "Left"), (170, "Middle"), (450, "Right")]:
                p.insert_text((x, y), value, fontsize=12)

    bundle = run_native(native_pdf(draw))
    assert bundle.report.status == "needs_review"
    assert any(i["code"] == "reading_order_ambiguous" for i in bundle.report.issues)
    assert bundle.pages[0].coverage["informative_lines"] == 6
    assert bundle.pages[0].coverage["assigned_lines"] == 6


def test_number_and_heading_are_joined_and_paragraph_is_separate(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=400, height=500)
        p.insert_text((25, 60), "2.0", fontsize=12)
        p.insert_text((55, 60), "Authority to Act", fontsize=12, fontname="hebo")
        p.insert_text((25, 78), "2.1 Body text starts here", fontsize=12)
        p.insert_text((55, 93), "and continues on this line.", fontsize=12)

    bundle = run_native(native_pdf(draw))
    heading = next(e for e in bundle.records.elements if e.element_type == "heading")
    assert heading.text == "2.0 Authority to Act"
    assert heading.heading_level == 2
    body = next(e for e in bundle.records.elements if "2.1" in e.text)
    assert body.element_type == "text"
    assert body.text.endswith("continues on this line.")
    assert body.section_id == heading.section_id
    assert len(heading.source_refs) == 2


def test_inline_bold_does_not_become_a_heading(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=400, height=500)
        p.insert_text((25, 60), "Please", fontsize=12)
        p.insert_text((70, 60), "read", fontsize=12, fontname="hebo")
        p.insert_text((105, 60), "this procedure carefully", fontsize=12)

    bundle = run_native(native_pdf(draw))
    assert all(e.element_type == "text" for e in bundle.records.elements)
    assert "read" in " ".join(e.text for e in bundle.records.elements)


def test_vector_list_marker_and_wrapped_item(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=400, height=500)
        p.draw_circle((27, 76), 2, color=(0, 0, 0), fill=(0, 0, 0))
        p.insert_text((40, 80), "First item has", fontsize=12)
        p.insert_text((40, 95), "a wrapped continuation", fontsize=12)
        p.draw_circle((27, 111), 2, color=(0, 0, 0), fill=(0, 0, 0))
        p.insert_text((40, 115), "Second item", fontsize=12)

    bundle = run_native(native_pdf(draw))
    items = [e for e in bundle.records.elements if e.element_type == "list"]
    assert len(items) == 2
    assert items[0].text == "First item has a wrapped continuation"
    assert items[0].list_marker == "•"
    assert items[0].list_id == items[1].list_id


def test_numbered_list_remains_a_list(native_pdf):
    bundle = run_native(
        native_pdf(lambda pdf: text_page(pdf, "1. First item\n2. Second item"))
    )
    items = [e for e in bundle.records.elements if e.element_type == "list"]
    assert [e.list_marker for e in items] == ["1.", "2."]
    assert [e.text for e in items] == ["First item", "Second item"]


def test_list_item_continuation_is_one_element_across_pages(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=400, height=500)
        p.insert_text((40, 455), "1. First part of the item", fontsize=12)
        p = pdf.new_page(width=400, height=500)
        p.insert_text((40, 45), "continues on the next page", fontsize=12)
        p.insert_text((40, 100), "2. Next item", fontsize=12)

    args = native_pdf(draw)
    bundle = run_native(args)
    items = [e for e in bundle.records.elements if e.element_type == "list"]
    assert len(items) == 2
    assert items[0].page_numbers == [1, 2]
    assert items[0].text == "First part of the item continues on the next page"
    assert items[0].list_id == items[1].list_id
    assert items[0].element_id in bundle.pages[0].element_ids
    assert items[0].element_id in bundle.pages[1].element_ids
    assert NativeBundle.model_validate_json(bundle.model_dump_json()) == bundle
    filtered = run_native(args, document_id=items[0].document_id, page_number=2)
    assert filtered.records.elements == bundle.records.elements
    assert [p.page_number for p in filtered.pages] == [1, 2]


def test_vertical_text_requires_review_and_keeps_source(native_pdf):
    def draw(pdf):
        p = text_page(pdf)
        p.insert_text((200, 150), "Vertical content", fontsize=12, rotate=90)

    bundle = run_native(native_pdf(draw))
    assert bundle.report.status == "needs_review"
    assert any(i["code"] == "non_horizontal_text" for i in bundle.report.issues)
    assert "Vertical content" in " ".join(e.raw_text for e in bundle.records.elements)


def test_table_candidate_requires_review_before_classification(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=400, height=500)
        for x in [30, 150, 270]:
            p.draw_line((x, 100), (x, 160))
        for y in [100, 130, 160]:
            p.draw_line((30, y), (270, y))
        for x, y, value in [
            (40, 120, "A"),
            (160, 120, "B"),
            (40, 150, "C"),
            (160, 150, "D"),
        ]:
            p.insert_text((x, y), value, fontsize=12)

    args = native_pdf(draw)
    bundle = run_native(args)
    page = bundle.pages[0]
    assert len(page.table_reviews) == 1
    assert page.table_reviews[0]["classification"] == "needs_review"
    assert bundle.report.status == "needs_review"
    assert all(e.element_type != "table" for e in bundle.records.elements)
    candidate = page.inspection.table_candidates[0]
    write_annotations(
        args,
        [
            annotation(
                page,
                tables=[
                    {
                        "candidate_id": candidate["candidate_id"],
                        "bbox": candidate["bbox"],
                        "classification": "not_table",
                        "reason": "Scheda di navigazione sintetica",
                    }
                ],
            )
        ],
    )
    reviewed = run_native(args)
    assert reviewed.report.status == "ok"
    assert all(e.element_type != "table" for e in reviewed.records.elements)
    assert "A" in " ".join(e.text for e in reviewed.records.elements)


def test_page_filter_keeps_full_document_sections_ids_and_orders(native_pdf):
    def draw(pdf):
        p = pdf.new_page(width=400, height=500)
        p.insert_text((25, 60), "Council responsibility", fontsize=20, fontname="hebo")
        p.insert_text((25, 100), "Start of responsibility", fontsize=12)
        text_page(pdf, "Continuation of responsibility")

    args = native_pdf(draw)
    full = run_native(args)
    filtered = run_native(
        args, document_id=args[2].documents[0].document_id, page_number=2
    )
    expected = [e for e in full.records.elements if 2 in e.page_numbers]
    assert [e.model_dump() for e in filtered.records.elements] == [
        e.model_dump() for e in expected
    ]
    assert filtered.records.elements[0].section_path[-1] == "Council responsibility"
    assert filtered.records.documents[0].status == "partial"


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize(
    "target", ["https://example.com/report", "tel:+4400123", "mailto:help@example.com"]
)
def test_links_keep_labels_targets_and_unrotated_boxes(native_pdf, rotation, target):
    def draw(pdf):
        p = text_page(pdf, "Contact service")
        p.insert_link(
            {
                "kind": pymupdf.LINK_URI,
                "from": pymupdf.Rect(28, 65, 130, 84),
                "uri": target,
            }
        )
        p.set_rotation(rotation)

    bundle = run_native(native_pdf(draw))
    link = bundle.pages[0].links[0]
    assert link.target == target
    assert link.label == "Contact service"
    assert link.bbox.coordinates == pytest.approx((28, 65, 130, 84))
    assert bundle.records.elements[0].links[0] == link


def test_internal_link_preserves_one_based_destination(native_pdf):
    def draw(pdf):
        text_page(pdf, "Next page")
        text_page(pdf, "Destination")
        pdf[0].insert_link(
            {
                "kind": pymupdf.LINK_GOTO,
                "from": pymupdf.Rect(28, 65, 130, 84),
                "page": 1,
            }
        )

    bundle = run_native(native_pdf(draw))
    assert bundle.pages[0].links[0].target_page == 2
    assert bundle.pages[0].links[0].status == "resolved"


def test_missing_link_target_keeps_label_without_invented_uri(native_pdf):
    def draw(pdf):
        p = text_page(pdf, "Report an issue")
        p.insert_link(
            {
                "kind": pymupdf.LINK_NAMED,
                "from": pymupdf.Rect(28, 65, 140, 84),
                "name": "Print",
            }
        )

    bundle = run_native(native_pdf(draw))
    link = bundle.pages[0].links[0]
    assert link.target is None
    assert link.label == "Report an issue"
    assert link.status == "unresolved"
    assert link.reason


@pytest.mark.parametrize(
    "field,value,code",
    [
        ("source_sha256", "f" * 64, "annotation_stale"),
        ("line_order", ["missing.l1"], "line_order_invalid"),
        ("page_number", 2, "annotation_page_missing"),
    ],
)
def test_stale_or_invalid_annotations_block_success(native_pdf, field, value, code):
    args = native_pdf(lambda pdf: text_page(pdf))
    page = run_native(args).pages[0]
    data = annotation(page)
    data[field] = value
    write_annotations(args, [data])
    bundle = run_native(args)
    assert bundle.report.status == "needs_review"
    assert any(i["code"] == code for i in bundle.report.issues)
    assert (
        all(e.extraction_status != "ok" for e in bundle.records.elements)
        if code != "annotation_page_missing"
        else bundle.records.documents[0].status != "ok"
    )


def test_conflicting_annotations_do_not_silently_choose_a_winner(native_pdf):
    args = native_pdf(lambda pdf: text_page(pdf))
    page = run_native(args).pages[0]
    write_annotations(args, [annotation(page), annotation(page)])
    assert run_native(args).report.status == "needs_review"


def test_reviewed_segmentation_and_order_are_repeatable(native_pdf):
    def draw(pdf):
        text_page(pdf, "First line\nSecond line")

    args = native_pdf(draw)
    page = run_native(args).pages[0]
    lines = page.lines
    write_annotations(
        args,
        [
            annotation(
                page,
                line_order=[u["line_id"] for u in reversed(lines)],
                segments=[
                    {
                        "source_refs": [lines[1]["ref"]],
                        "element_type": "heading",
                        "heading_level": 2,
                    },
                    {"source_refs": [lines[0]["ref"]], "element_type": "text"},
                ],
            )
        ],
    )
    first = run_native(args)
    second = run_native(args)
    assert first.records == second.records
    assert first.records.elements[0].text == "Second line"
    assert first.records.elements[0].element_type == "heading"
    assert first.report.status == "ok"


def test_overlapping_review_segments_are_rejected_without_losing_text(native_pdf):
    args = native_pdf(lambda pdf: text_page(pdf))
    page = run_native(args).pages[0]
    segment = {"source_refs": [page.lines[0]["ref"]], "element_type": "text"}
    write_annotations(args, [annotation(page, segments=[segment, segment])])
    bundle = run_native(args)
    assert bundle.report.status == "needs_review"
    assert (
        bundle.pages[0].coverage["informative_lines"]
        == bundle.pages[0].coverage["assigned_lines"]
    )


def test_source_change_after_inspection_blocks_native_output(native_pdf, monkeypatch):
    import municipal_assistant.ingestion.extract_native as native

    args = native_pdf(lambda pdf: text_page(pdf))
    original = native.inspect_corpus

    def inspect_and_change(*a, **kw):
        result = original(*a, **kw)
        args[3].write_bytes(args[3].read_bytes() + b"\n% changed\n")
        return result

    monkeypatch.setattr(native, "inspect_corpus", inspect_and_change)
    bundle = run_native(args)
    assert bundle.report.status == "blocked"
    assert not bundle.report.originals_unchanged
    assert all(e.extraction_status != "ok" for e in bundle.records.elements)


def test_page_failure_remains_local_and_source_lines_are_retained(
    native_pdf, monkeypatch
):
    import municipal_assistant.ingestion.extract_native as native

    args = native_pdf(
        lambda pdf: (text_page(pdf, "First page"), text_page(pdf, "Second page"))
    )
    original = native.read_links

    def fail_first(p, obs):
        if obs.page_number == 1:
            raise ValueError("simulated link extraction failure")
        return original(p, obs)

    monkeypatch.setattr(native, "read_links", fail_first)
    bundle = run_native(args)
    assert bundle.pages[0].native_status == "extraction_failed"
    assert bundle.pages[1].native_status == "ok"
    assert bundle.records.elements[0].raw_text.strip() == "First page"
    assert bundle.records.elements[0].extraction_status == "extraction_failed"


@pytest.mark.parametrize("fail_links", [False, True])
def test_native_prepares_lines_once_per_page_including_recovery(
    native_pdf, monkeypatch, fail_links
):
    import municipal_assistant.ingestion.extract_native as native

    args = native_pdf(
        lambda pdf: (text_page(pdf, "First page"), text_page(pdf, "Second page"))
    )
    original_units, original_links = native.line_units, native.read_links
    prepared = []

    def prepare(page):
        prepared.append((page.document_id, page.page_number))
        return original_units(page)

    def links(pdf_page, observation):
        if fail_links and observation.page_number == 1:
            raise ValueError("simulated link extraction failure")
        return original_links(pdf_page, observation)

    monkeypatch.setattr(native, "line_units", prepare)
    monkeypatch.setattr(native, "read_links", links)
    bundle = run_native(args)
    assert prepared == [(p.document_id, p.page_number) for p in bundle.pages]
    assert bundle.pages[0].native_status == (
        "extraction_failed" if fail_links else "ok"
    )
    assert bundle.pages[1].native_status == "ok"
    assert [e.raw_text.strip() for e in bundle.records.elements] == [
        "First page",
        "Second page",
    ]


@pytest.mark.parametrize("command", ["inspect", "extract-native"])
def test_cli_open_reports_unavailable_browser(native_pdf, monkeypatch, capsys, command):
    args = native_pdf(lambda pdf: text_page(pdf, "Short content"))
    opened = []

    def unavailable(uri):
        opened.append(uri)
        return False

    monkeypatch.setattr(
        "municipal_assistant.ingestion.commands.webbrowser.open", unavailable
    )
    assert (
        main(["--root", str(args[0]), command, "--no-render", "--summary", "--open"])
        == 0
    )
    phase = "inspection" if command == "inspect" else "native"
    expected = args[0] / args[1].directories.output / phase / "all/index.html"
    assert opened == [expected.as_uri()]
    assert expected.is_file()
    output = capsys.readouterr().out
    assert f"Galleria: {expected}" in output
    assert "Apertura browser non disponibile" in output


def test_both_galleries_resolve_encoded_preview_paths(native_pdf):
    args = native_pdf(lambda pdf: text_page(pdf, "Short content"))
    bundle = run_native(args)
    asset = "work/documents/pagine è/preview #100%.png"
    target = args[0] / asset
    target.parent.mkdir(parents=True)
    target.write_bytes(b"preview")
    bundle.pages[0].inspection.render_path = asset

    class Images(HTMLParser):
        def __init__(self):
            super().__init__()
            self.sources = []

        def handle_starttag(self, tag, attrs):
            if tag == "img":
                self.sources.append(dict(attrs)["src"])

    for phase in ("inspection", "native"):
        directory = args[0] / args[1].directories.output / phase / "all"
        content = (
            inspection_gallery(
                bundle.report.inspection,
                [p.inspection for p in bundle.pages],
                args[0],
                directory,
            )
            if phase == "inspection"
            else gallery(bundle, args[0], directory)
        )
        images = Images()
        images.feed(content)
        assert len(images.sources) == 1
        assert (directory / unquote(images.sources[0])).resolve() == target.resolve()


def test_invalid_source_ranges_and_type_metadata_are_rejected(example_data):
    with pytest.raises(ValidationError):
        SourceReference(page_number=1, block_id="block", line_start=3, line_end=1)
    data = deepcopy(example_data["elements"][0])
    data.update(element_type="text", heading_level=2)
    with pytest.raises(ValidationError):
        Element.model_validate(data)
    with pytest.raises(ValidationError):
        NativeAnnotationSet.model_validate({"annotations": [{"document_id": "doc"}]})


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "orphan"])
def test_bundle_detects_lost_duplicated_and_unresolvable_lines(native_pdf, mutation):
    args = native_pdf(lambda pdf: text_page(pdf, "First line\nSecond line"))
    data = run_native(args).model_dump(mode="json")
    refs = data["records"]["elements"][0]["source_refs"]
    if mutation == "missing":
        refs.pop()
    elif mutation == "duplicate":
        refs.append(deepcopy(refs[0]))
    else:
        refs[0]["line_start"] = refs[0]["line_end"] = 99
    with pytest.raises(ValidationError):
        NativeBundle.model_validate(data)


def test_cli_artifacts_reread_and_filtered_output_preserves_all(native_pdf):
    args = native_pdf(lambda pdf: text_page(pdf, "Short content"))
    root, config, manifest, _ = args
    assert (
        main(["--root", str(root), "extract-native", "--no-render", "--summary"]) == 0
    )
    all_path = root / config.directories.output / "native/all/records.json"
    full_bytes = all_path.read_bytes()
    RecordSet.model_validate_json(full_bytes)
    assert (
        main(
            [
                "--root",
                str(root),
                "extract-native",
                "--document",
                manifest.documents[0].document_id,
                "--page",
                "1",
                "--no-render",
                "--summary",
            ]
        )
        == 0
    )
    assert all_path.read_bytes() == full_bytes
    assert (
        main(["--root", str(root), "extract-native", "--page", "1", "--no-render"]) == 2
    )


def test_gallery_escapes_document_content_and_unsafe_link_targets(native_pdf):
    def draw(pdf):
        p = text_page(pdf, '<script>alert("PDF")</script>')
        p.insert_link(
            {
                "kind": pymupdf.LINK_URI,
                "from": pymupdf.Rect(28, 65, 240, 84),
                "uri": "javascript:alert(1)",
            }
        )

    args = native_pdf(draw)
    bundle = run_native(args)
    page_html = gallery(bundle, args[0], args[0] / "out")
    assert '<script>alert("PDF")</script>' not in page_html
    assert "&lt;script&gt;" in page_html
    assert 'href="javascript:' not in page_html
    assert "Rendering non generato" in page_html
    path = save_native(args[0], args[1], bundle)
    assert path.exists()


@pytest.mark.parametrize(
    "rotation,expected",
    [
        (0, [10, 20, 30, 40]),
        (90, [460, 10, 480, 30]),
        (180, [370, 460, 390, 480]),
        (270, [20, 370, 40, 390]),
    ],
)
def test_overlay_coordinates_follow_display_rotation(native_pdf, rotation, expected):
    bundle = run_native(native_pdf(lambda pdf: text_page(pdf, rotation=rotation)))
    assert display_box([10, 20, 30, 40], bundle.pages[0].inspection) == expected


@pytest.fixture(scope="module")
def real_bundle():
    root = PROJECT_ROOT
    config = load_config(PROJECT_ROOT / "config/document-preparation.json")
    if not (root / config.directories.corpus).is_dir():
        pytest.skip("Corpus locale del docente non distribuito con Git")
    manifest = load_manifest(root / config.manifest_path)
    return extract_native_corpus(root, config, manifest, render=False)


def find_element(bundle, doc, text):
    return next(
        e for e in bundle.records.elements if e.document_id == doc and text in e.text
    )


def test_real_council_responsibility_survives_page_boundary(real_bundle):
    council = find_element(
        real_bundle, "council-repairs-responsibility", "Communal TV aerial"
    )
    tenant = find_element(
        real_bundle, "council-repairs-responsibility", "Smoke detector batteries"
    )
    assert council.section_path[-2:] == ["Electrical", "Council's responsibility"]
    assert tenant.section_path[-2:] == ["Electrical", "Tenant's responsibility"]
    assert council.section_id != tenant.section_id


def test_real_complaint_stages_and_time_conditions_are_separate(real_bundle):
    first = find_element(
        real_bundle, "complaints-procedure", "five working days or less"
    )
    second = find_element(real_bundle, "complaints-procedure", "within 20 working days")
    exception = find_element(
        real_bundle, "complaints-procedure", "longer than 20 working days"
    )
    assert first.section_path[-1] == "Stage 1 - frontline resolution"
    assert (
        second.section_path[-1]
        == exception.section_path[-1]
        == "Stage 2 - investigation"
    )
    assert "exceptional circumstances" in first.text


def test_real_missed_bin_retains_requirements_hours_deadlines_and_form(real_bundle):
    for text in ["7am", "4:30pm", "within 4 days", "lid was closed"]:
        assert find_element(real_bundle, "missed-bin", text).extraction_status == "ok"
    form = find_element(real_bundle, "missed-bin", "Report a domestic bin issue")
    assert any(
        link.target and "report-a-domestic-bin-issue" in link.target
        for link in form.links
    )


def test_real_statement_separates_heading_numbered_paragraph_and_subheading(
    real_bundle,
):
    heading = next(
        e
        for e in real_bundle.records.elements
        if e.document_id == "factoring-written-statement"
        and 3 in e.page_numbers
        and "2.0 Authority to Act" in e.text
    )
    paragraph = find_element(
        real_bundle, "factoring-written-statement", "2.1 Fife Council is authorised"
    )
    assert heading.element_type == "heading"
    assert paragraph.element_type == "text"
    assert paragraph.section_id == heading.section_id
    subheading = find_element(real_bundle, "factoring-written-statement", "9.4 VAT")
    assert subheading.element_type == "heading"
    assert subheading.heading_level == 3


def test_real_pending_tables_and_raster_are_explicit(real_bundle):
    assert real_bundle.report.status == "ok"
    assert real_bundle.report.originals_unchanged
    assert len(real_bundle.pages) == 46
    tables = [e for e in real_bundle.records.elements if e.element_type == "table"]
    assert len(tables) == 8
    assert all(e.extraction_status == "pending" and e.rows is None for e in tables)
    assert (
        find_element(real_bundle, "housing-repairs", "Recharges").element_type
        != "table"
    )
    page = next(
        p
        for p in real_bundle.pages
        if p.document_id == "factoring-written-statement" and p.page_number == 12
    )
    assert page.deferred_regions
    assert (
        find_element(
            real_bundle, "factoring-written-statement", "03451 555 555"
        ).extraction_status
        == "ok"
    )
    assert (
        next(
            d
            for d in real_bundle.records.documents
            if d.document_id == "factoring-written-statement"
        ).status
        == "partial"
    )
    assert all(
        p.coverage["informative_lines"] == p.coverage["assigned_lines"]
        for p in real_bundle.pages
    )


def test_real_coverage_keeps_every_line_once_in_raw_text(real_bundle):
    lines = {
        (p.document_id, u["line_id"]): u["text"]
        for p in real_bundle.pages
        for u in p.lines
    }
    for element in real_bundle.records.elements:
        expected = [
            lines[(element.document_id, f"{r.block_id}.l{i}")]
            for r in element.source_refs
            for i in range(r.line_start, r.line_end + 1)
        ]
        assert element.raw_text == "\n".join(expected)
