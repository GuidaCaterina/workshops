"""Export pubblicato soltanto dopo validazione, con replay realmente offline."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from test_deduplication import chunked as chunked
from test_normalization import prepared as prepared
from test_quality import sample_quality as sample_quality
from test_tables import native_tables as native_tables

from municipal_assistant.ingestion.commands import main
from municipal_assistant.ingestion.export import (
    DOCUMENT_EVIDENCE_PATH,
    TOKENIZER_ARTIFACT,
    export_corpus,
    read_export,
    scoped_evidence,
    validate_export,
)
from municipal_assistant.ingestion.export_schemas import ExportManifest
from municipal_assistant.ingestion.inventory import check_inventory, hash_file
from municipal_assistant.ingestion.quality import (
    EVIDENCE_CASES_PATH,
    _signed,
    baseline_for_report,
)
from municipal_assistant.ingestion.schemas import ExpectedManifest
from municipal_assistant.reporting.artifacts import write_json

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def export_inputs(sample_quality):
    args, bundle, cases, report = sample_quality
    root, config, manifest = args[:3]
    write_json(
        root / EVIDENCE_CASES_PATH,
        {
            "schema_version": "1.0",
            "cases": [case.model_dump(mode="json") for case in cases],
        },
    )
    write_json(root / DOCUMENT_EVIDENCE_PATH, [])

    def run(**options):
        return export_corpus(
            root, config, manifest, lambda *args, **kwargs: (bundle, None), **options
        )

    return root, config, manifest, bundle, report, run


@pytest.fixture
def exported(export_inputs):
    directory, manifest, problems = export_inputs[-1]()
    assert manifest.status == "ok" and problems == []
    return export_inputs, directory, manifest


def resign(directory):
    path = directory / "manifest.json"
    saved = ExportManifest.model_validate_json(path.read_text(encoding="utf-8"))
    data = {
        name: getattr(saved, name)
        for name in type(saved).model_fields
        if name != "fingerprint"
    }
    data["artifacts"] = {
        name: hash_file(directory / name) for name in data["artifacts"]
    }
    write_json(path, _signed(ExportManifest, **data).model_dump(mode="json"))


def test_export_snapshots_and_baseline_are_stable_until_explicit_replacement(exported):
    inputs, first, manifest = exported
    root, config, _, _, _, run = inputs
    current = first.parent.parent / "current.json"
    first_baseline = (first / "baseline.json").read_bytes()
    second, second_manifest, problems = run()
    assert second != first and problems == []
    assert second_manifest.result_fingerprint == manifest.result_fingerprint
    assert (second / "baseline.json").read_bytes() == first_baseline
    assert read_export(current)[0] == second
    third, _, problems = run(set_baseline=True)
    assert problems == []
    assert (third / "baseline.json").read_bytes() != first_baseline
    assert (first / "baseline.json").read_bytes() == first_baseline
    assert validate_export(current, source_root=root)[1] == []
    assert main(["--root", str(root), "validate-export", str(current)]) == 0
    assert not (root / config.directories.corpus / "baseline.json").exists()


def test_first_corpus_export_seeds_the_existing_quality_baseline(export_inputs):
    root, config, _, _, report, run = export_inputs
    baseline = baseline_for_report(report)
    write_json(
        root / config.directories.output / "quality/all/baseline.json",
        baseline.model_dump(mode="json"),
    )
    _, manifest, problems = run()
    assert problems == []
    assert manifest.comparison_baseline == baseline
    assert manifest.baseline_fingerprint == baseline.fingerprint


@pytest.mark.parametrize("failure", ["empty", "quality", "write", "interrupt"])
def test_failed_attempt_preserves_current_and_active_baseline(
    exported, monkeypatch, failure
):
    import municipal_assistant.reporting.export as writer

    inputs, first, _ = exported
    root, config, manifest, bundle, _, run = inputs
    current = first.parent.parent / "current.json"
    previous_pointer = current.read_bytes()
    previous_baseline = (first / "baseline.json").read_bytes()
    if failure == "empty":
        (root / manifest.documents[0].source_path).unlink()
    elif failure == "quality":
        data = json.loads((root / EVIDENCE_CASES_PATH).read_text(encoding="utf-8"))
        data["cases"][0]["assertions"][0]["terms"] = ["missing evidence"]
        write_json(root / EVIDENCE_CASES_PATH, data)
    else:

        def fail(*args):
            if failure == "interrupt":
                raise KeyboardInterrupt
            raise OSError("simulated publication failure")

        monkeypatch.setattr(writer.os, "replace", fail)
    directory, result, problems = run(set_baseline=True)
    assert problems
    assert result is None or result.status != "ok"
    assert current.read_bytes() == previous_pointer
    assert (first / "baseline.json").read_bytes() == previous_baseline
    assert directory != first
    if failure in {"write", "interrupt"}:
        assert (directory / "failure.json").exists()
        assert not list(first.parent.parent.glob(".current-*.tmp"))
    if failure == "empty":
        report = json.loads(
            (directory / "quality_report.json").read_text(encoding="utf-8")
        )
        assert report["status"] == "blocked"
        assert report["metrics"]["token_mean"] is None
        assert report["evidence_cases"][0]["status"] == "not_run"


@pytest.mark.parametrize(
    "filename", ["chunks.jsonl", TOKENIZER_ARTIFACT, "baseline.json"]
)
def test_corrupt_or_missing_files_fail_before_replay(exported, filename):
    _, directory, _ = exported
    path = directory / filename
    path.unlink()
    _, problems = validate_export(directory)
    assert problems and filename in " ".join(problems)


def test_jsonl_divergence_is_rejected_even_with_updated_hashes(exported):
    _, directory, _ = exported
    (directory / "chunks.jsonl").write_text("", encoding="utf-8")
    resign(directory)
    assert "JSONL" in " ".join(validate_export(directory)[1])


def test_orphan_reference_is_rejected_even_with_updated_hashes(exported):
    _, directory, _ = exported
    path = directory / "elements.jsonl"
    values = [
        json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
    ]
    values = [value for value in values if value["element_type"] != "table"]
    path.write_text(
        "".join(json.dumps(value) + "\n" for value in values), encoding="utf-8"
    )
    resign(directory)
    with pytest.raises(ValueError):
        validate_export(directory)


def test_saved_quality_cannot_be_forged_with_a_new_manifest_hash(exported):
    _, directory, _ = exported
    path = directory / "quality_report.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    report["originals_unchanged"] = False
    write_json(path, report)
    resign(directory)
    with pytest.raises(ValueError, match="Fingerprint"):
        validate_export(directory)


def test_altered_baseline_metrics_cannot_be_accepted_with_valid_fingerprints(exported):
    from municipal_assistant.ingestion.quality_schemas import QualityBaseline

    _, directory, _ = exported
    path = directory / "baseline.json"
    baseline = QualityBaseline.model_validate_json(path.read_text(encoding="utf-8"))
    fields = {
        name: getattr(baseline, name)
        for name in type(baseline).model_fields
        if name != "fingerprint"
    }
    fields["metrics"] = baseline.metrics.model_copy(update={"duplicate_chunk_count": 1})
    changed = _signed(QualityBaseline, **fields)
    write_json(path, changed.model_dump(mode="json"))
    saved = read_export(directory)[1]
    data = {
        name: getattr(saved, name)
        for name in type(saved).model_fields
        if name != "fingerprint"
    }
    data["baseline_fingerprint"] = changed.fingerprint
    data["artifacts"]["baseline.json"] = hash_file(path)
    write_json(
        directory / "manifest.json",
        _signed(ExportManifest, **data).model_dump(mode="json"),
    )
    assert "baseline" in " ".join(validate_export(directory)[1]).lower()


def test_lost_table_in_bundle_is_rejected_even_with_updated_hashes(exported):
    _, directory, _ = exported
    path = directory / "deduplication_bundle.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["source"]["source"]["tables"] = []
    write_json(path, data)
    resign(directory)
    with pytest.raises(ValueError):
        validate_export(directory)


def test_schema_changed_with_updated_hashes_is_rejected(exported):
    _, directory, _ = exported
    path = directory / "schemas/record-set.schema.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["required"] = []
    write_json(path, data)
    resign(directory)
    assert "Schema esportato" in " ".join(validate_export(directory)[1])


def test_source_changed_during_pipeline_is_not_published(exported):
    inputs, first, _ = exported
    root, config, expected, bundle, _, _ = inputs
    current = first.parent.parent / "current.json"
    before = current.read_bytes()

    def changed(*args, **kwargs):
        path = root / expected.documents[0].source_path
        path.write_bytes(path.read_bytes() + b"\n")
        return bundle, None

    _, manifest, problems = export_corpus(root, config, expected, changed)
    assert manifest.status == "blocked" and problems
    assert expected.documents[0].document_id in " ".join(problems)
    assert current.read_bytes() == before


def test_relocated_export_validates_in_fresh_process_without_network_ocr_or_pdf(
    exported, tmp_path
):
    inputs, directory, _ = exported
    root = inputs[0]
    relocated = tmp_path / "relocated"
    shutil.copytree(directory, relocated)
    shutil.rmtree(root / "corpus")
    script = """
import builtins, os, socket, sys
sys.path.insert(0, 'src')
os.environ['TIKTOKEN_CACHE_DIR'] = 'missing-global-cache'
def blocked(*args, **kwargs):
    raise AssertionError('network is forbidden')
socket.socket.connect = blocked
socket.create_connection = blocked
original_import = builtins.__import__
def guarded(name, *args, **kwargs):
    if name.split('.')[0] in {'rapidocr', 'onnxruntime', 'openai'}:
        raise AssertionError('model engines are forbidden')
    return original_import(name, *args, **kwargs)
builtins.__import__ = guarded
from municipal_assistant.ingestion.commands import main
raise SystemExit(main(['--root', sys.argv[2], 'validate-export', sys.argv[1]]))
"""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(relocated),
            str(tmp_path / "absent-project"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert validate_export(relocated)[1] == []
    assert validate_export(relocated, source_root=root)[1]


def test_single_document_inventory_ignores_other_expected_missing_sources(
    sample_corpus,
):
    root, config, manifest, path = sample_corpus
    data = manifest.model_dump(mode="json")
    other = dict(
        data["documents"][0], document_id="other", source_path="corpus/other.pdf"
    )
    data.update(
        documents=data["documents"] + [other],
        expected_document_count=2,
        expected_page_count=2,
    )
    expanded = ExpectedManifest.model_validate(data)
    assert check_inventory(root, config, expanded).status == "blocked"
    scoped = check_inventory(
        root, config, expanded, document_id=manifest.documents[0].document_id
    )
    assert scoped.status == "ok"
    assert scoped.expected_document_count == scoped.present_document_count == 1
    (root / other["source_path"]).write_bytes(path.read_bytes())
    assert (
        check_inventory(
            root, config, expanded, document_id=manifest.documents[0].document_id
        ).status
        == "ok"
    )
    (root / "corpus/foreign.txt").write_text("unexplained", encoding="utf-8")
    assert (
        check_inventory(
            root, config, expanded, document_id=manifest.documents[0].document_id
        ).status
        == "blocked"
    )


def test_every_manifest_document_has_scoped_evidence_and_full_suite_stays_twenty():
    manifest = ExpectedManifest.model_validate_json(
        (ROOT / "data/fife/manifest.expected.json").read_text(encoding="utf-8")
    )
    assert len(scoped_evidence(ROOT)) == 20
    for document in manifest.documents:
        cases = scoped_evidence(ROOT, document.document_id)
        assert cases and all(
            case.document_id == document.document_id
            and case.source_sha256 == document.source_sha256
            and max(case.page_numbers) <= document.page_count
            for case in cases
        )
