from pathlib import Path
from types import SimpleNamespace

import pytest
from test_deduplication import chunked as chunked
from test_normalization import prepared as prepared
from test_tables import native_tables as native_tables

from municipal_assistant.ingestion.deduplicate import create_deduplication_bundle
from municipal_assistant.ingestion.inventory import load_manifest
from municipal_assistant.ingestion.quality import (
    assess_quality,
    baseline_for_report,
    empty_quality_report,
    evaluate_evidence_cases,
    load_quality_evidence,
    should_write_baseline,
    validate_quality_artifacts,
)
from municipal_assistant.ingestion.quality_schemas import (
    QualityBaseline,
    QualityEvidenceCase,
    QualityEvidenceSet,
    QualityReport,
    TableRowEvidenceAssertion,
    TextEvidenceAssertion,
)
from municipal_assistant.ingestion.schemas import hash_json
from municipal_assistant.reporting.deduplication import save_deduplicated
from municipal_assistant.reporting.quality import save_quality

ROOT = Path(__file__).resolve().parents[2]


def _records(
    *, element_type="text", text="03451 55 00 00 General Enquiries 9am to 5pm"
):
    element = SimpleNamespace(
        element_id="element-1",
        document_id="phone-contacts",
        page_numbers=[1],
        extraction_status="ok",
        element_type=element_type,
        text=text,
        section_path=[],
        headers=None,
    )
    chunk = SimpleNamespace(
        chunk_id="chunk-1",
        element_ids=[element.element_id],
        source_row_ids=["row-1"],
        metadata=SimpleNamespace(document_id="phone-contacts", page_numbers=[1]),
        text=text,
    )
    document = SimpleNamespace(
        document_id="phone-contacts",
        source_sha256="a" * 64,
        page_count=1,
    )
    return SimpleNamespace(documents=[document], elements=[element], chunks=[chunk])


def _row(values):
    return SimpleNamespace(
        row_id="row-1", cells=[SimpleNamespace(value=value) for value in values]
    )


def test_evidence_suite_has_twenty_cases_pinned_to_manifest():
    evidence = load_quality_evidence(ROOT / "data/fife/quality_evidence.json")
    manifest = load_manifest(ROOT / "data/fife/manifest.expected.json")
    documents = {document.document_id: document for document in manifest.documents}

    assert len(evidence.cases) == 20
    assert {case.document_id for case in evidence.cases} >= {
        "phone-contacts",
        "factoring-written-statement",
        "dunfermline-recycling",
        "bulky-items",
        "council-repairs-responsibility",
        "complaints-procedure",
        "missed-bin",
    }
    assert all(
        case.source_sha256 == documents[case.document_id].source_sha256
        and all(
            1 <= page <= documents[case.document_id].page_count
            for page in case.page_numbers
        )
        for case in evidence.cases
    )


def test_text_evidence_requires_the_content_in_a_linked_chunk():
    case = QualityEvidenceCase(
        case_id="phone-hours",
        document_id="phone-contacts",
        source_sha256="a" * 64,
        page_numbers=[1],
        description="Contatto e orario",
        assertions=[TextEvidenceAssertion(terms=["General Enquiries", "9am to 5pm"])],
    )

    assert evaluate_evidence_cases(_records(), [], [case])[0].status == "passed"
    unlinked = _records()
    unlinked.chunks = []
    assert evaluate_evidence_cases(unlinked, [], [case])[0].status == "failed"


def test_table_evidence_checks_cell_association_and_chunk_context():
    case = QualityEvidenceCase(
        case_id="recycling-mattress",
        document_id="phone-contacts",
        source_sha256="a" * 64,
        page_numbers=[1],
        description="La riga Mattress deve essere accettata",
        assertions=[
            TableRowEvidenceAssertion(
                table_title="Accepted materials",
                headers=["Item", "Accepted"],
                row_label="Mattress",
                exact_cells={0: "Mattress", 1: "Yes"},
            )
        ],
    )
    records = _records(element_type="table", text="Accepted materials Mattress No")
    table = SimpleNamespace(
        table_id="element-1",
        document_id="phone-contacts",
        title="Accepted materials",
        status="ok",
        headers=["Item", "Accepted"],
        notes=[],
        rows=[_row(["Mattress", "No"])],
    )
    assert evaluate_evidence_cases(records, [table], [case])[0].status == "failed"

    table.rows = [_row(["Mattress", "Yes"])]
    records.chunks[0].text = "| Item | Accepted |\n| Mattress | Yes |"
    assert evaluate_evidence_cases(records, [table], [case])[0].status == "passed"
    records.chunks[0].source_row_ids = ["another-row"]
    assert evaluate_evidence_cases(records, [table], [case])[0].status == "failed"
    records.chunks[0].source_row_ids = ["row-1"]
    table.headers.reverse()
    assert evaluate_evidence_cases(records, [table], [case])[0].status == "failed"
    table.headers.reverse()

    note_case = case.model_copy(
        update={
            "assertions": [
                TableRowEvidenceAssertion(
                    table_title="Target Times",
                    row_label="Emergency",
                    terms=["Emergency"],
                    table_note_terms=["homeowner consent"],
                )
            ]
        }
    )
    table.title = "Target Times"
    table.rows = [_row(["Emergency", "Immediate attendance"])]
    table.notes = []
    records.chunks[0].text = "| Item | Accepted |\n| Emergency | Immediate attendance |"
    assert evaluate_evidence_cases(records, [table], [note_case])[0].status == "failed"

    table.notes = [SimpleNamespace(text="Work subject to homeowner consent")]
    records.chunks[0].text += " Work subject to homeowner consent"
    assert evaluate_evidence_cases(records, [table], [note_case])[0].status == "passed"


def test_empty_corpus_evidence_is_not_run_and_baseline_requires_acceptance():
    case = QualityEvidenceCase(
        case_id="phone-hours",
        document_id="phone-contacts",
        source_sha256="a" * 64,
        page_numbers=[1],
        description="Contatto e orario",
        assertions=[TextEvidenceAssertion(terms=["General Enquiries"])],
    )
    assert evaluate_evidence_cases(None, [], [case])[0].status == "not_run"

    accepted = SimpleNamespace(status="ok")
    needs_review = SimpleNamespace(status="needs_review")
    baseline = object()
    assert should_write_baseline(accepted, None, set_baseline=False)
    assert should_write_baseline(accepted, baseline, set_baseline=True)
    assert not should_write_baseline(accepted, baseline, set_baseline=False)
    assert not should_write_baseline(needs_review, None, set_baseline=True)


@pytest.fixture
def sample_quality(chunked):
    args, source = chunked
    bundle = create_deduplication_bundle(source)
    document = bundle.records.documents[0]
    table = source.source.tables[0]
    element = next(e for e in bundle.records.elements if e.element_id == table.table_id)
    cases = [
        QualityEvidenceCase(
            case_id=f"source-case-{index}",
            document_id=document.document_id,
            source_sha256=document.source_sha256,
            page_numbers=element.page_numbers,
            description="Riga e intestazioni preservate",
            assertions=[
                TableRowEvidenceAssertion(
                    table_title=table.title,
                    headers=table.headers,
                    terms=[table.rows[0].cells[0].value],
                )
            ],
        )
        for index in range(15)
    ]
    report = assess_quality(
        bundle,
        cases,
        expected_document_count=args[2].expected_document_count,
        expected_page_count=args[2].expected_page_count,
    )
    assert report.status == "ok"
    return args, bundle, cases, report


def test_empty_report_roundtrip_has_no_successful_downstream_checks():
    case = QualityEvidenceCase(
        case_id="absent",
        document_id="absent",
        source_sha256="a" * 64,
        page_numbers=[1],
        description="Fonte assente",
        assertions=[TextEvidenceAssertion(terms=["expected"])],
    )
    report = empty_quality_report(
        [case],
        expected_document_count=12,
        expected_page_count=46,
        pipeline_version="test",
        corpus_version="test",
        config_sha256="b" * 64,
    )
    assert QualityReport.model_validate_json(report.model_dump_json()) == report
    assert report.status == "blocked"
    assert report.metrics.token_mean is None
    assert report.metrics.content_coverage_percent is None
    assert not any(check.status == "passed" for check in report.checks)


def test_fingerprints_roundtrip_and_content_drift_requires_review(sample_quality):
    args, bundle, cases, report = sample_quality
    assert QualityReport.model_validate_json(report.model_dump_json()) == report
    baseline = baseline_for_report(report)
    assert QualityBaseline.model_validate_json(baseline.model_dump_json()) == baseline
    changed = baseline.model_dump(mode="json")
    changed["result_fingerprint"] = "f" * 64
    changed["fingerprint"] = hash_json(
        {
            key: value
            for key, value in changed.items()
            if key not in {"fingerprint", "established_at"}
        }
    )
    comparison = assess_quality(
        bundle,
        cases,
        expected_document_count=args[2].expected_document_count,
        expected_page_count=args[2].expected_page_count,
        previous_baseline=QualityBaseline.model_validate(changed),
    )
    assert comparison.status == "needs_review"
    assert comparison.baseline_comparison.result_changed
    assert comparison.checks[-1].status == "failed"


def test_missing_final_chunks_fail_coverage_even_with_ok_upstream(sample_quality):
    args, bundle, cases, _ = sample_quality
    lost = bundle.model_copy(
        update={
            "records": bundle.records.model_copy(update={"chunks": []}),
        }
    )
    report = assess_quality(
        lost,
        cases,
        expected_document_count=args[2].expected_document_count,
        expected_page_count=args[2].expected_page_count,
    )
    assert report.status == "needs_review"
    assert report.metrics.covered_element_count == 0
    assert (
        next(c for c in report.checks if c.check_id == "content_coverage").status
        == "failed"
    )
    assert (
        next(c for c in report.checks if c.check_id == "table_fidelity").status
        == "failed"
    )


def test_saved_quality_replays_without_ocr_and_failed_run_preserves_baseline(
    sample_quality, monkeypatch
):
    args, bundle, cases, report = sample_quality
    root, config, manifest, _ = args
    evidence_path = root / "data/fife/quality_evidence.json"
    evidence_path.parent.mkdir(parents=True, exist_ok=True)
    evidence_path.write_text(
        QualityEvidenceSet(cases=cases).model_dump_json(),
        encoding="utf-8",
    )
    save_deduplicated(root, config, bundle)
    path, _, written = save_quality(root, config, report, None)
    assert written
    baseline_path = path.parent / "baseline.json"
    baseline_bytes = baseline_path.read_bytes()
    baseline = QualityBaseline.model_validate_json(baseline_bytes)

    def forbidden_ocr(*args, **kwargs):
        pytest.fail("validate-quality ha rieseguito l'OCR")

    monkeypatch.setattr(
        "municipal_assistant.ingestion.extract_ocr.extract_ocr_corpus",
        forbidden_ocr,
    )
    assert validate_quality_artifacts(root, config, path, manifest)[1] == []
    bad_cases = [
        case.model_copy(
            update={
                "assertions": [
                    TextEvidenceAssertion(terms=["not present in the source"])
                ],
            }
        )
        for case in cases
    ]
    rejected = assess_quality(
        bundle,
        bad_cases,
        expected_document_count=manifest.expected_document_count,
        expected_page_count=manifest.expected_page_count,
    )
    assert rejected.status == "needs_review"
    assert not save_quality(root, config, rejected, baseline, set_baseline=True)[2]
    assert baseline_path.read_bytes() == baseline_bytes
    assert validate_quality_artifacts(root, config, path, manifest)[1]
