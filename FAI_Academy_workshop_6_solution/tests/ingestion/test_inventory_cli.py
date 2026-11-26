import json

import pytest
from pypdf import PdfWriter

from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.inventory import check_inventory, hash_file


def codes(report):
    return {issue.code for issue in report.issues}


def test_inventory_verifies_real_pdf_bytes_and_pages(sample_corpus):
    root, config, manifest, path = sample_corpus
    before = hash_file(path)
    report = check_inventory(root, config, manifest)
    assert report.status == "ok"
    assert report.present_document_count == report.observed_page_count == 1
    assert report.documents[0].source_sha256 == before == hash_file(path)
    assert report.documents[0].source_path == "corpus/sample.pdf"
    assert report.configuration == config


def test_missing_file_is_blocking(sample_corpus):
    root, config, manifest, path = sample_corpus
    path.unlink()
    report = check_inventory(root, config, manifest)
    assert report.status == "blocked"
    assert report.present_document_count == report.observed_page_count == 0
    assert "missing_file" in codes(report)


@pytest.mark.parametrize("name", ["unexpected.pdf", "notes.txt", "nested/copy.pdf"])
def test_unexpected_files_are_not_silently_accepted(sample_corpus, name):
    root, config, manifest, path = sample_corpus
    extra = path.parent / name
    extra.parent.mkdir(exist_ok=True)
    extra.write_bytes(path.read_bytes() + b"\n% different bytes")
    report = check_inventory(root, config, manifest)
    assert report.status == "blocked"
    assert report.unexpected_files == ["corpus/" + name]
    assert "unexpected_file" in codes(report)


def test_modified_file_is_blocking_even_with_same_pages(sample_corpus):
    root, config, manifest, path = sample_corpus
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.add_metadata({"/Title": "changed"})
    writer.write(path)
    report = check_inventory(root, config, manifest)
    assert report.documents[0].page_count == 1
    assert report.status == "blocked"
    assert "hash_mismatch" in codes(report)


def test_wrong_page_count_is_blocking(sample_corpus):
    root, config, manifest, path = sample_corpus
    changed = manifest.model_dump(mode="json")
    changed["documents"][0]["page_count"] = 2
    changed["expected_page_count"] = 2
    report = check_inventory(root, config, type(manifest).model_validate(changed))
    assert report.status == "blocked"
    assert "page_count_mismatch" in codes(report)


def test_corrupt_pdf_is_a_localized_failure(sample_corpus):
    root, config, manifest, path = sample_corpus
    path.write_bytes(b"%PDF-1.7\ncorrupt")
    report = check_inventory(root, config, manifest)
    assert report.status == "blocked"
    assert report.documents[0].status == "unreadable"
    issue = next(issue for issue in report.issues if issue.code == "unreadable_pdf")
    assert issue.document_id == manifest.documents[0].document_id
    assert issue.source_path == "corpus/sample.pdf"
    assert issue.phase == "inventory"


def test_missing_corpus_directory_is_reported(sample_corpus):
    root, config, manifest, path = sample_corpus
    path.unlink()
    path.parent.rmdir()
    assert check_inventory(root, config, manifest).status == "blocked"


def test_manifest_source_outside_corpus_is_rejected(sample_corpus):
    root, config, manifest, path = sample_corpus
    changed = manifest.model_dump(mode="json")
    changed["documents"][0]["source_path"] = "other/sample.pdf"
    with pytest.raises(ValueError, match="esterna"):
        check_inventory(root, config, type(manifest).model_validate(changed))


def test_manifest_version_must_match_configuration(sample_corpus):
    root, config, manifest, path = sample_corpus
    config.corpus_version = "different"
    with pytest.raises(ValueError, match="versione"):
        check_inventory(root, config, manifest)


def test_repeat_inventory_is_deterministic_except_timestamp(sample_corpus):
    root, config, manifest, path = sample_corpus
    first = check_inventory(root, config, manifest).model_dump(exclude={"checked_at"})
    second = check_inventory(root, config, manifest).model_dump(exclude={"checked_at"})
    assert first == second


def test_cli_check_saves_report_without_modifying_originals(sample_corpus, capsys):
    root, config, manifest, path = sample_corpus
    before = hash_file(path)
    assert main(["--root", str(root), "check"]) == 0
    report = json.loads(
        (root / "output/documents/inventory_report.json").read_text("utf-8")
    )
    assert report["status"] == "ok"
    assert hash_file(path) == before
    assert "1/1" in capsys.readouterr().out


def test_cli_missing_file_returns_nonzero_and_saves_diagnostics(sample_corpus):
    root, config, manifest, path = sample_corpus
    path.unlink()
    assert main(["--root", str(root), "check"]) == 1
    report = json.loads(
        (root / "output/documents/inventory_report.json").read_text("utf-8")
    )
    assert report["status"] == "blocked"
    assert report["issues"][0]["code"] == "missing_file"


def test_cli_unexpected_file_returns_nonzero(sample_corpus):
    root, config, manifest, path = sample_corpus
    (path.parent / "extra.txt").write_text("unexpected", encoding="utf-8")
    assert main(["--root", str(root), "check"]) == 1


def test_cli_cannot_write_report_over_original(sample_corpus):
    root, config, manifest, path = sample_corpus
    before = hash_file(path)
    assert main(["--root", str(root), "check", "--report", "corpus/sample.pdf"]) == 2
    assert hash_file(path) == before


def test_cli_exports_schemas_and_validates_examples(sample_corpus):
    root, config, manifest, path = sample_corpus
    assert main(["--root", str(root), "validate-records"]) == 0
    assert main(["--root", str(root), "export-schemas"]) == 0
    files = list((root / "output/documents/schemas").glob("*.schema.json"))
    assert len(files) == 45
    assert {"quality-report", "quality-baseline", "quality-evidence-set"} <= {
        file.name.removesuffix(".schema.json") for file in files
    }
    assert {
        "normalization-bundle.schema.json",
        "element-metadata.schema.json",
        "normalization-annotations.schema.json",
    }.issubset({p.name for p in files})
    for file in files:
        schema = json.loads(file.read_text("utf-8"))
        assert schema["type"] == "object"
        assert schema["additionalProperties"] is False


def test_cli_invalid_records_return_validation_error(sample_corpus):
    root, config, manifest, path = sample_corpus
    example = root / config.examples_path
    data = json.loads(example.read_text("utf-8"))
    data["elements"][0]["document_id"] = "missing-doc"
    example.write_text(json.dumps(data), encoding="utf-8")
    assert main(["--root", str(root), "validate-records"]) == 2
