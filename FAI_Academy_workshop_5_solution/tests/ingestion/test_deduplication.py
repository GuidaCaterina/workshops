"""Fase 8: alias, contesti, versioni, replay, fallimenti e CLI offline."""

import json
from copy import deepcopy
from datetime import timedelta

import pymupdf
import pytest
from pydantic import ValidationError
from test_chunking import flow as flow
from test_chunking import paragraphs
from test_normalization import annotation, normalized
from test_normalization import prepared as prepared
from test_tables import NoOcr
from test_tables import native_tables as native_tables

from municipal_assistant.ingestion.chunking import (
    create_chunking_bundle,
    encode,
    flow_chunks,
    section_prefix,
)
from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.deduplicate import (
    create_deduplication_bundle,
    deduplicate_records,
    load_previous_registry,
    registry_changes,
    registry_for,
)
from municipal_assistant.ingestion.deduplication_schemas import (
    CorpusRegistry,
    DeduplicationBundle,
)
from municipal_assistant.ingestion.extract_ocr import extract_ocr_corpus
from municipal_assistant.ingestion.extract_tables import extract_tables_corpus
from municipal_assistant.ingestion.inventory import (
    InventoryReport,
    check_inventory,
    hash_file,
)
from municipal_assistant.ingestion.normalize import normalize_corpus
from municipal_assistant.ingestion.schemas import (
    ChunkMetadata,
    RecordSet,
    chunk_identifier,
    hash_json,
    hash_text,
)
from municipal_assistant.reporting.deduplication import save_deduplicated


@pytest.fixture
def chunked(prepared):
    args = prepared()
    return args, create_chunking_bundle(normalized(args), args[1].chunking)


@pytest.fixture
def repeated(example_data):
    def create(*, sections=False, audiences=False, table=False, different_rows=False):
        data = deepcopy(example_data)
        document = data["documents"][0]
        document["status"] = "ok"
        data["elements"], data["chunks"] = [], []
        for index in range(2):
            element = deepcopy(example_data["elements"][0])
            element.update(
                element_id=f"fixture-{index}",
                reading_order=index + 1,
                text="Shared statement.",
                raw_text="Shared statement.",
            )
            chunk = deepcopy(example_data["chunks"][0])
            chunk.update(
                text=element["text"], token_count=3, element_ids=[element["element_id"]]
            )
            if sections and index == 1:
                element.update(section_id="other", section_path=["Other"])
                chunk["metadata"].update(section_id="other", section_path=["Other"])
            if audiences and index == 1:
                other = deepcopy(document)
                other.update(document_id="other-doc", audience=["homeowners"])
                data["documents"].append(other)
                element["document_id"] = other["document_id"]
                chunk["metadata"].update(
                    document_id=other["document_id"], audience=other["audience"]
                )
            if table:
                element.update(
                    element_type="table", headers=["Permission"], rows=[["Yes"]]
                )
                chunk["metadata"]["element_type"] = "table"
                chunk["source_row_ids"] = [
                    f"row-{index}" if different_rows else "row-0"
                ]
            chunk["content_hash"] = hash_text(chunk["text"])
            chunk["chunk_id"] = chunk_identifier(
                ChunkMetadata.model_validate(chunk["metadata"]),
                chunk["content_hash"],
                chunk["element_ids"],
                chunk.get("source_row_ids"),
            )
            data["elements"].append(element)
            data["chunks"].append(chunk)
        return RecordSet.model_validate(data)

    return create


def test_exact_pdf_copy_is_an_alias_without_increasing_counts(sample_corpus):
    root, config, manifest, path = sample_corpus
    copy = path.parent / "nested/COPY.PDF"
    copy.parent.mkdir()
    copy.write_bytes(path.read_bytes())
    report = check_inventory(root, config, manifest)
    assert report.status == "ok"
    assert report.present_document_count == report.observed_page_count == 1
    assert report.unexpected_files == []
    alias = report.file_aliases[0]
    assert alias.source_path == "corpus/nested/COPY.PDF"
    assert alias.canonical_source_path == "corpus/sample.pdf"
    assert alias.source_sha256 == manifest.documents[0].source_sha256
    assert alias.document_ids == [manifest.documents[0].document_id]
    assert check_inventory(root, config, manifest).file_aliases == report.file_aliases


def test_alias_never_replaces_a_missing_source(sample_corpus):
    root, config, manifest, path = sample_corpus
    (path.parent / "copy.pdf").write_bytes(path.read_bytes())
    path.unlink()
    report = check_inventory(root, config, manifest)
    assert report.status == "blocked"
    assert report.file_aliases == []
    assert {i.code for i in report.issues} == {"missing_file", "unexpected_file"}


def test_legacy_inventory_and_invalid_alias_references(sample_corpus):
    root, config, manifest, path = sample_corpus
    (path.parent / "copy.pdf").write_bytes(path.read_bytes())
    data = check_inventory(root, config, manifest).model_dump(mode="json")
    legacy = deepcopy(data)
    legacy.pop("file_aliases")
    assert InventoryReport.model_validate(legacy).file_aliases == []
    data["file_aliases"][0]["document_ids"] = ["missing"]
    with pytest.raises(ValidationError, match="fonte attesa"):
        InventoryReport.model_validate(data)


def test_duplicate_chunks_keep_all_source_records_and_alias_ids(repeated):
    source = repeated()
    records, groups = deduplicate_records(source)
    assert len(records.chunks) == 1
    assert records.documents == source.documents
    assert records.elements == source.elements
    assert records.chunks[0] == source.chunks[0]
    assert groups[0].canonical_chunk_id == source.chunks[0].chunk_id
    assert groups[0].duplicate_chunk_ids == [source.chunks[1].chunk_id]


@pytest.mark.parametrize("case", ["sections", "audiences", "different_rows"])
def test_contexts_and_distinct_table_rows_are_not_merged(repeated, case):
    kwargs = {case: True}
    if case == "different_rows":
        kwargs["table"] = True
    source = repeated(**kwargs)
    records, groups = deduplicate_records(source)
    assert records == source
    assert groups == []


def test_partial_overlap_is_not_exact_duplication(repeated):
    source = repeated()
    second = source.chunks[1]
    second.text = "Shared statement. Additional condition."
    second.content_hash = hash_text(second.text)
    second.chunk_id = chunk_identifier(
        second.metadata, second.content_hash, second.element_ids
    )
    source = RecordSet.model_validate(source.model_dump(mode="json"))
    assert deduplicate_records(source) == (source, [])


def registry_with(registry, documents):
    data = registry.model_dump(mode="json", exclude={"fingerprint"})
    data["documents"] = documents
    return CorpusRegistry(**data, fingerprint=hash_json(data))


def test_registry_classifies_added_modified_removed_reprocessed_unchanged(chunked):
    _, source = chunked
    first = create_deduplication_bundle(source)
    registry = first.registry
    assert first.report.changes["added"] == [source.records.documents[0].document_id]
    unchanged = create_deduplication_bundle(source, registry)
    assert unchanged.registry == registry
    assert unchanged.report.changes["unchanged"] == first.report.changes["added"]
    entry = registry.documents[0].model_dump(mode="json")
    modified = deepcopy(entry)
    modified.update(source_sha256="b" * 64, document_version="sha256:" + "b" * 64)
    assert registry_changes(registry_with(registry, [modified]), registry)[
        "modified"
    ] == [entry["document_id"]]
    reprocessed = deepcopy(entry)
    reprocessed["result_sha256"] = "c" * 64
    assert registry_changes(registry_with(registry, [reprocessed]), registry)[
        "reprocessed"
    ] == [entry["document_id"]]
    assert registry_changes(registry_with(registry, []), registry)["removed"] == [
        entry["document_id"]
    ]


def test_registry_ignores_acquisition_and_ingestion_timestamps(chunked):
    _, source = chunked
    old = registry_for(source, source.records)
    changed = source.records.model_copy(deep=True)
    for doc in changed.documents:
        doc.acquired_at += timedelta(days=1)
    for chunk in changed.chunks:
        chunk.metadata.ingested_at += timedelta(days=1)
    assert registry_for(source, changed) == old


@pytest.mark.parametrize("field", ["records", "report", "registry", "duplicates"])
def test_bundle_rejects_tampered_artifacts(chunked, field):
    _, source = chunked
    data = create_deduplication_bundle(source).model_dump(mode="json")
    if field == "records":
        data[field]["chunks"] = []
    elif field == "report":
        data[field]["physical_cell_count"] += 1
    elif field == "registry":
        data[field]["fingerprint"] = "f" * 64
    else:
        key = data["records"]["chunks"][0]["chunk_id"]
        data[field] = [{"canonical_chunk_id": key, "duplicate_chunk_ids": ["missing"]}]
    with pytest.raises(ValidationError):
        DeduplicationBundle.model_validate(data)


def test_failed_upstream_emits_diagnostics_without_advancing_registry(prepared):
    args = prepared()
    root, config, _, _ = args
    source = create_chunking_bundle(normalized(args), config.chunking)
    good = create_deduplication_bundle(source)
    save_deduplicated(root, config, good)
    registry_path = root / "output/documents/deduplicated/all/registry.json"
    before = registry_path.read_bytes()
    bad_normalized = normalized(args, [annotation(args[3], expected_text="stale")])
    assert bad_normalized.report.status != "ok"
    bad = create_deduplication_bundle(
        create_chunking_bundle(bad_normalized, config.chunking), good.registry
    )
    assert bad.report.status != "ok"
    assert bad.records.chunks == []
    assert bad.registry is None
    save_deduplicated(root, config, bad)
    assert registry_path.read_bytes() == before
    assert load_previous_registry(root, config, bad.report.scope) == good.registry
    assert (
        main(
            [
                "--root",
                str(root),
                "validate-deduplicated",
                "output/documents/deduplicated/all/deduplication_bundle.json",
            ]
        )
        == 1
    )


def test_pdf_alias_propagates_through_the_full_native_pipeline(prepared):
    args = prepared()
    root, config, manifest, _ = args
    path = root / manifest.documents[0].source_path
    (path.parent / "copy.pdf").write_bytes(path.read_bytes())
    ocr = extract_ocr_corpus(
        root,
        config,
        manifest,
        backend=NoOcr(),
        verified_models={"models": {}},
        render=False,
    )
    tables = extract_tables_corpus(root, config, manifest, source=ocr, render=False)
    normalized_source = normalize_corpus(
        root, config, manifest, source=tables, render=False
    )
    bundle = create_deduplication_bundle(
        create_chunking_bundle(normalized_source, config.chunking)
    )
    original = create_deduplication_bundle(
        create_chunking_bundle(normalized(args), config.chunking)
    )
    assert bundle.report.status == "ok"
    assert bundle.report.file_alias_count == 1
    assert bundle.records == original.records
    assert bundle.registry.documents == original.registry.documents
    assert bundle.registry.fingerprint != original.registry.fingerprint


def test_cli_reruns_replace_artifacts_and_keep_a_stable_fingerprint(
    chunked, monkeypatch
):
    args, source = chunked
    root, config, _, _ = args
    calls = []

    def prepare(*args, **kwargs):
        calls.append(kwargs)
        return source.source

    monkeypatch.setattr(
        "municipal_assistant.ingestion.normalize.normalize_corpus", prepare
    )
    argv = [
        "--root",
        str(root),
        "deduplicate",
        "--no-render",
        "--no-cache",
        "--summary",
    ]
    assert main(argv) == 0
    directory = root / "output/documents/deduplicated/all"
    first = CorpusRegistry.model_validate_json(
        (directory / "registry.json").read_text(encoding="utf-8")
    )
    assert main(argv) == 0
    second = CorpusRegistry.model_validate_json(
        (directory / "registry.json").read_text(encoding="utf-8")
    )
    assert first == second
    lines = (directory / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(source.records.chunks)
    assert calls[0]["use_cache"] is False and calls[0]["page_number"] is None
    report = json.loads(
        (directory / "deduplication_report.json").read_text(encoding="utf-8")
    )
    assert report["changes"]["unchanged"] == [source.records.documents[0].document_id]
    assert (
        main(
            [
                "--root",
                str(root),
                "validate-deduplicated",
                "output/documents/deduplicated/all/deduplication_bundle.json",
            ]
        )
        == 0
    )
    with pytest.raises(SystemExit) as error:
        main(["--root", str(root), "deduplicate", "--page", "1"])
    assert error.value.code == 2


@pytest.mark.parametrize("legacy", [False, True])
def test_overlap_trace_measures_generated_text_and_ignores_repeated_titles(
    flow, legacy
):
    settings = flow.config.model_copy(
        update={
            "overlap_scope": "text_fallback_same_section"
            if legacy
            else "text_same_section"
        }
    )
    if legacy:
        elements = [
            flow.element(
                " ".join(
                    f"Rule {i}: No repairs without written consent." for i in range(80)
                ),
                1,
            )
        ]
    else:
        elements = list(paragraphs(flow))
    output, trace = [], []
    assert (
        flow_chunks(
            elements,
            flow.document,
            flow.source,
            settings,
            flow.encoding,
            output,
            overlap_trace=trace,
        )
        is None
    )
    assert len(trace) == len(output) - 1
    for item, previous, current in zip(trace, output, output[1:]):
        assert item["previous_chunk_id"] == previous.chunk_id
        assert item["chunk_id"] == current.chunk_id
        assert item["text"].strip() in previous.text
        assert item["text"].strip() in current.text
        assert item["token_count"] == len(encode(flow.encoding, item["text"]))
        assert set(item["element_ids"]) <= set(previous.element_ids) & set(
            current.element_ids
        )
        assert (
            section_prefix(flow.document, elements[0].section_path) not in item["text"]
        )
    records = RecordSet(documents=[flow.document], elements=elements, chunks=output)
    assert deduplicate_records(records) == (records, [])


def test_explicit_manifest_update_replaces_all_chunks_for_the_modified_pdf(prepared):
    old_args = prepared()
    old = create_deduplication_bundle(
        create_chunking_bundle(normalized(old_args), old_args[1].chunking)
    )
    new_args = prepared(pages=2)
    root, config, updated_manifest, _ = new_args
    assert check_inventory(root, config, old_args[2]).status == "blocked"
    assert check_inventory(root, config, updated_manifest).status == "ok"
    new = create_deduplication_bundle(
        create_chunking_bundle(normalized(new_args), config.chunking), old.registry
    )
    assert new.report.status == "ok"
    assert new.report.changes["modified"] == [old.records.documents[0].document_id]
    assert set(c.chunk_id for c in old.records.chunks).isdisjoint(
        c.chunk_id for c in new.records.chunks
    )
    assert new.registry.documents[0].chunk_ids == [
        c.chunk_id for c in new.records.chunks
    ]
    assert new.report.source_row_count == new.report.retained_row_count == 2


def test_previous_registry_scope_and_missing_chunk_references_are_rejected(chunked):
    _, source = chunked
    good = create_deduplication_bundle(source)
    data = good.registry.model_dump(mode="json", exclude={"fingerprint"})
    data["scope"]["document_id"] = "another-scope"
    previous = CorpusRegistry(**data, fingerprint=hash_json(data))
    with pytest.raises(ValueError, match="Scope"):
        create_deduplication_bundle(source, previous)
    data = good.model_dump(mode="json")
    data["source"]["records"]["chunks"][0]["element_ids"] = ["missing"]
    with pytest.raises(ValidationError):
        DeduplicationBundle.model_validate(data)


@pytest.mark.parametrize("overlap_tokens", [0, 20])
def test_deduplication_bundle_covers_real_generated_duplicates_and_overlap(
    sample_corpus, overlap_tokens
):
    root, config, manifest, path = sample_corpus
    with pymupdf.open() as pdf:
        for _ in range(2):
            page = pdf.new_page(width=600, height=800)
            assert (
                page.insert_textbox(
                    (50, 250, 550, 550),
                    "Tenants must contact the service before arranging any repairs. "
                    * 10,
                    fontsize=10,
                )
                > 0
            )
        pdf.save(path)
    data = manifest.model_dump(mode="json")
    digest = hash_file(path)
    data["documents"][0].update(
        source_sha256=digest,
        document_version="sha256:" + digest,
        page_count=2,
        size_bytes=path.stat().st_size,
    )
    data["documents"][0]["treatment"]["native_text_pages"] = [1, 2]
    data["expected_page_count"] = 2
    manifest = type(manifest).model_validate(data)
    config.chunking.target_tokens = 90
    config.chunking.max_tokens = 160
    config.chunking.overlap_tokens = overlap_tokens
    (root / config.normalization.annotations_path).write_text(
        '{"annotations": []}', encoding="utf-8"
    )
    ocr = extract_ocr_corpus(
        root,
        config,
        manifest,
        backend=NoOcr(),
        verified_models={"models": {}},
        render=False,
    )
    tables = extract_tables_corpus(root, config, manifest, source=ocr, render=False)
    source = normalize_corpus(root, config, manifest, source=tables, render=False)
    upstream = create_chunking_bundle(source, config.chunking)
    bundle = create_deduplication_bundle(upstream)
    assert bundle.report.status == "ok"
    assert len(upstream.records.chunks) == 2
    assert bundle.records.elements == upstream.records.elements
    if overlap_tokens:
        assert bundle.report.duplicate_chunk_count == 0
        assert len(bundle.records.chunks) == 2
        assert bundle.report.intentional_overlap_chunk_count == 1
        assert (
            bundle.report.intentional_overlap_tokens
            == bundle.overlaps[0].token_count
            > 0
        )
    else:
        assert bundle.report.duplicate_chunk_count == 1
        assert len(bundle.records.chunks) == 1
        assert bundle.duplicates[0].duplicate_chunk_ids == [
            upstream.records.chunks[1].chunk_id
        ]
        assert bundle.report.intentional_overlap_tokens == 0
    assert DeduplicationBundle.model_validate_json(bundle.model_dump_json()) == bundle


@pytest.mark.parametrize("failure", ["missing", "modified"])
def test_cli_source_failures_keep_the_last_valid_registry(
    prepared, monkeypatch, failure
):
    root, config, manifest, _ = prepared()

    def local_ocr(*args, **kwargs):
        return extract_ocr_corpus(
            *args, **kwargs, backend=NoOcr(), verified_models={"models": {}}
        )

    monkeypatch.setattr(
        "municipal_assistant.ingestion.extract_tables.extract_ocr_corpus", local_ocr
    )
    argv = ["--root", str(root), "deduplicate", "--no-render", "--summary"]
    assert main(argv) == 0
    directory = root / "output/documents/deduplicated/all"
    previous = (directory / "registry.json").read_bytes()
    path = root / manifest.documents[0].source_path
    if failure == "missing":
        (path.parent / "copy.pdf").write_bytes(path.read_bytes())
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b"\n% changed source")
    assert main(argv) == 1
    assert (directory / "registry.json").read_bytes() == previous
    bundle = DeduplicationBundle.model_validate_json(
        (directory / "deduplication_bundle.json").read_text(encoding="utf-8")
    )
    assert bundle.report.status == "blocked"
    assert bundle.records.chunks == []
    assert bundle.registry is None
