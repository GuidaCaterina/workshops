"""Overlap RAG: contesto, provenienza, confini e budget misurato."""

from types import SimpleNamespace

import pytest

from municipal_assistant.ingestion.chunking import (
    encode,
    flow_chunks,
    get_tokenizer,
    group_document,
    overlap_items,
    section_prefix,
)
from municipal_assistant.ingestion.config import ChunkingConfig
from municipal_assistant.ingestion.schemas import Document, Element, RecordSet


@pytest.fixture
def flow(example_data):
    document = Document.model_validate(example_data["documents"][0])
    document.status = "ok"
    template = Element.model_validate(example_data["elements"][0])
    source = SimpleNamespace(
        report=SimpleNamespace(pipeline_version="0.6.0", config_sha256="a" * 64)
    )
    config = ChunkingConfig(target_tokens=90, max_tokens=160, overlap_tokens=20)
    encoding = get_tokenizer(config)

    def element(text, order, **updates):
        text = text.strip()
        return template.model_copy(
            update={
                "element_id": f"fixture-{order}",
                "element_type": "text",
                "text": text,
                "raw_text": text,
                "reading_order": order,
                **updates,
            }
        )

    def chunks(elements, settings=config):
        output = []
        for group in group_document(elements):
            assert isinstance(group, list)
            assert (
                flow_chunks(group, document, source, settings, encoding, output) is None
            )
        # Valida anche la provenienza di tutte le porzioni ripetute.
        RecordSet(documents=[document], elements=elements, chunks=output)
        assert all(chunk.token_count <= settings.max_tokens for chunk in output)
        return output

    return SimpleNamespace(
        element=element,
        chunks=chunks,
        document=document,
        source=source,
        config=config,
        encoding=encoding,
    )


def paragraphs(flow):
    first = flow.element(
        "Tenants must contact the service before arranging any repairs. " * 8
        + "Only with written consent.",
        1,
        page_numbers=[1],
    )
    second = flow.element(
        "Homeowners remain responsible for private repairs and all related costs. " * 8,
        2,
        page_numbers=[2],
    )
    return first, second


def test_budget_boundary_repeats_sentence_and_source_page(flow):
    first, second = paragraphs(flow)
    output = flow.chunks([first, second])
    assert len(output) == 2
    prefix = section_prefix(flow.document, first.section_path) + "\n\n"
    assert "Only with written consent.\n\n" + second.text in output[1].text
    assert output[1].text[len(prefix) :].startswith(("Tenants must", "Only with"))
    assert output[1].text.endswith(second.text)
    assert output[1].element_ids == [first.element_id, second.element_id]
    assert output[1].metadata.page_numbers == [1, 2]
    assert flow.chunks([first, second]) == output


def test_overlap_tracks_multiple_elements_without_cascading(flow):
    settings = flow.config.model_copy(update={"overlap_tokens": 50})
    phone = flow.element("Telephone 03451 55 00 11.", 1)
    hours = flow.element("Open from 9 am to 5 pm.", 2)
    next_rule = flow.element("Batteries are not accepted. " * 15, 3)
    last_rule = flow.element("Paint must remain in its original container. " * 10, 4)
    output = flow.chunks([phone, hours, next_rule, last_rule], settings)
    assert len(output) == 3
    assert phone.text + "\n\n" + hours.text in output[1].text
    assert output[1].element_ids == [
        phone.element_id,
        hours.element_id,
        next_rule.element_id,
    ]
    assert phone.element_id not in output[2].element_ids
    assert hours.element_id not in output[2].element_ids
    assert next_rule.element_id in output[2].element_ids


@pytest.mark.parametrize("mode", ["zero", "legacy"])
def test_overlap_can_be_disabled_and_legacy_behavior_remains(flow, mode):
    updates = (
        {"overlap_tokens": 0}
        if mode == "zero"
        else {"overlap_scope": "text_fallback_same_section"}
    )
    first, second = paragraphs(flow)
    output = flow.chunks([first, second], flow.config.model_copy(update=updates))
    assert len(output) == 2
    assert output[1].element_ids == [second.element_id]
    assert "Only with written consent." not in output[1].text


def test_overlap_reduces_to_fit_512_without_truncating_new_content(flow):
    settings = ChunkingConfig()
    first = flow.element("No repairs without approval. " * 15 + "Yes.", 1)
    prefix = section_prefix(flow.document, first.section_path) + "\n\n"
    second_text = "Boundary "
    while len(encode(flow.encoding, prefix + second_text + "Boundary ")) <= 507:
        second_text += "Boundary "
    second = flow.element(second_text, 2)
    output = flow.chunks([first, second], settings)
    assert len(output) == 2
    assert output[1].text.startswith(prefix + "Yes.\n\n")
    assert output[1].text.endswith(second.text)
    assert output[1].token_count <= 512


def test_long_element_has_overlap_at_entry_inside_and_exit(flow):
    first = flow.element("This service requires consent. " * 10, 1)
    long = flow.element(
        " ".join(
            f"Rule {index}: Do not leave waste outside. Keep the pavement clear."
            for index in range(70)
        ),
        2,
    )
    last = flow.element("Contact the council for assistance. " * 10, 3)
    output = flow.chunks([first, long, last])
    assert len(output) > 4
    assert output[1].element_ids == [first.element_id, long.element_id]
    assert output[-1].element_ids == [long.element_id, last.element_id]
    assert all(c.element_ids == [long.element_id] for c in output[2:-1])
    assert all("pavement" in c.text for c in output[1:-1])
    assert first.element_id not in output[-1].element_ids


@pytest.mark.parametrize("boundary", ["section", "audience", "scope", "excluded"])
def test_overlap_stops_at_incompatible_groups(flow, boundary):
    first, second = paragraphs(flow)
    elements = [first, second]
    if boundary == "section":
        second.section_id = "another-section"
        second.section_path = ["Another section"]
    elif boundary in {"audience", "scope"}:
        first.metadata = SimpleNamespace(
            topic="repairs", audience=["tenants"], geographic_scope="Fife"
        )
        second.metadata = SimpleNamespace(
            topic="repairs",
            audience=["homeowners"] if boundary == "audience" else ["tenants"],
            geographic_scope="Elsewhere" if boundary == "scope" else "Fife",
        )
    else:
        second.reading_order = 3
        elements.insert(
            1,
            flow.element(
                "Print footer",
                2,
                extraction_status="excluded",
                exclusion_reason="Footer",
            ),
        )
    output = []
    for group in group_document(elements):
        assert (
            flow_chunks(
                group, flow.document, flow.source, flow.config, flow.encoding, output
            )
            is None
        )
    assert len(output) == 2
    assert output[1].element_ids == [second.element_id]
    assert "Only with written consent." not in output[1].text


def test_long_sentence_falls_back_to_whole_words_and_preserves_unicode(flow):
    text = "Café 03451 55 00 11 – no consent unless authorised " * 8
    element = flow.element(text, 1)
    result = overlap_items(
        [(element, text)],
        "Next paragraph.",
        "Context\n\n",
        flow.config,
        flow.encoding,
    )
    assert len(result) == 1
    tail = result[0][1]
    assert text.endswith(tail)
    start = len(text) - len(tail)
    assert text[start - 1].isspace()
    assert "\ufffd" not in tail
    assert len(encode(flow.encoding, tail)) <= flow.config.overlap_tokens


def test_table_interrupts_text_overlap(flow):
    first, second = paragraphs(flow)
    second.reading_order = 3
    table = flow.element("| Item | Value |", 2, element_type="table")
    groups = list(group_document([first, table, second]))
    assert groups == [[first], table, [second]]
    output = []
    for group in (groups[0], groups[2]):
        assert (
            flow_chunks(
                group, flow.document, flow.source, flow.config, flow.encoding, output
            )
            is None
        )
    assert output[1].element_ids == [second.element_id]
