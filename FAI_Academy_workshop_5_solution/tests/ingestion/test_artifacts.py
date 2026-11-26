"""Regressioni sui formati condivisi e sui percorsi degli artefatti."""

import json
from urllib.parse import unquote

import pytest

from municipal_assistant.reporting.artifacts import (
    jsonl,
    relative_asset_url,
    write_artifacts,
    write_json,
)


def test_utf8_json_and_jsonl_preserve_content_and_record_boundaries(tmp_path):
    records = [{"text": 'Città\n"contatti"'}, {"text": "العربية"}]
    base = "output/documents/report con spazi"
    write_artifacts(tmp_path, base, {"pages.jsonl": jsonl(iter(records))})
    write_json(tmp_path / base / "records.json", {"records": records})

    lines = (tmp_path / base / "pages.jsonl").read_text("utf-8").splitlines()
    assert len(lines) == 2
    assert [json.loads(line) for line in lines] == records
    text = (tmp_path / base / "records.json").read_text("utf-8")
    assert "Città" in text and "العربية" in text
    assert text.endswith("\n")
    assert json.loads(text) == {"records": records}


def test_relative_asset_url_resolves_spaces_unicode_and_url_delimiters(tmp_path):
    directory = tmp_path / "output/documents/report con spazi"
    directory.mkdir(parents=True)
    asset = "work/documents/pagine è/preview #100%.png"
    target = tmp_path / asset
    target.parent.mkdir(parents=True)
    target.write_bytes(b"preview")

    url = relative_asset_url(tmp_path, asset, directory)
    assert " " not in url and "#" not in url and "\\" not in url
    assert "%C3%A8" in url and "%23" in url and "%25" in url
    assert (directory / unquote(url)).resolve() == target.resolve()


def test_shared_writer_rejects_escape_without_touching_original(tmp_path):
    original = tmp_path / "corpus/sample.pdf"
    original.parent.mkdir()
    original.write_bytes(b"original PDF")
    with pytest.raises(ValueError):
        write_artifacts(
            tmp_path, "output/documents", {"../../corpus/sample.pdf": "modified"}
        )
    assert original.read_bytes() == b"original PDF"
    assert not (tmp_path / "output").exists()
