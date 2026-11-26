"""HTTP phase execution, output containment and tracked teaching-corpus integrity."""

import hashlib
import json
import threading
import time
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from municipal_assistant.frontend.documents import DocumentWorkshop
from municipal_assistant.frontend.web import ChatHandler
from municipal_assistant.ingestion.config import load_config
from municipal_assistant.ingestion.inventory import load_manifest
from municipal_assistant.ingestion.quality import evidence_path, load_quality_evidence

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def document_server(sample_corpus):
    root, *_ = sample_corpus
    workshop = DocumentWorkshop(root, "config/document-preparation.json")
    with ThreadingHTTPServer(("127.0.0.1", 0), ChatHandler) as server:
        server.document_workshop = workshop
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def request(path="/api/documents", body=None, *, headers=None):
            connection = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            connection.request(
                "GET" if body is None else "POST",
                path,
                json.dumps(body) if body is not None else None,
                headers or {"Content-Type": "application/json"},
            )
            response = connection.getresponse()
            raw = response.read()
            value = (
                json.loads(raw)
                if "application/json" in response.getheader("Content-Type", "")
                else raw
            )
            connection.close()
            return response.status, value

        yield workshop, request
        workshop.close()
        server.shutdown()
        thread.join(timeout=5)


def completed_run(request, run_id):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        code, result = request(f"/api/documents/runs/{run_id}")
        assert code == 200
        if result["status"] != "running":
            return result
        time.sleep(0.05)
    pytest.fail("The document command did not finish")


def test_phase_button_api_runs_real_check_and_returns_results(document_server):
    workshop, request = document_server
    code, state = request()
    assert code == 200
    assert len(state["phases"]) == 10
    assert state["phases"][0]["status"] == "pending"
    code, run = request("/api/documents/runs", {"phase": 1})
    assert code == 202
    result = completed_run(request, run["id"])
    assert result["status"] == "completed"
    assert result["exit_code"] == 0
    assert "1/1 PDF" in result["log"]
    phase = request()[1]["phases"][0]
    assert phase["status"] == "ok"
    assert phase["rows"][0]["pages"] == 1
    assert phase["files"]
    assert workshop._active is None


@pytest.mark.parametrize(
    "body",
    [
        {"phase": True},
        {"phase": 0},
        {"phase": 11},
        {"phase": "check"},
        {"phase": 1, "command": "anything"},
        {"command": "check"},
    ],
)
def test_browser_cannot_submit_arbitrary_commands(document_server, body):
    workshop, request = document_server
    assert request("/api/documents/runs", body)[0] == 400
    assert not workshop._runs


def test_concurrent_phase_is_rejected_and_review_exit_is_not_success(
    document_server,
    monkeypatch,
):
    workshop, request = document_server
    entered = threading.Event()
    release = threading.Event()
    calls = []

    class Process:
        def __init__(self, args, **kwargs):
            calls.append((args, kwargs))
            self.stdout = self.lines()

        def lines(self):
            entered.set()
            release.wait(timeout=5)
            yield "Contenuto da revisionare\n"

        def wait(self):
            return 1

    monkeypatch.setattr(
        "municipal_assistant.frontend.documents.subprocess.Popen", Process
    )
    code, run = request("/api/documents/runs", {"phase": 1})
    assert code == 202
    assert entered.wait(timeout=5)
    try:
        assert request("/api/documents/runs", {"phase": 2})[0] == 409
    finally:
        release.set()
    result = completed_run(request, run["id"])
    assert result["status"] == "blocked"
    assert result["exit_code"] == 1
    assert "da revisionare" in result["log"]
    args, kwargs = calls[0]
    assert args[2:4] == ["-m", "municipal_assistant"]
    assert "shell" not in kwargs


def test_artifacts_keep_source_bytes_and_deny_secrets_and_traversal(document_server):
    workshop, request = document_server
    phase = request()[1]["phases"][0]
    url = phase["rows"][0]["url"]
    code, pdf = request(url)
    assert code == 200
    manifest = load_manifest(workshop.root / workshop.config.manifest_path)
    assert hashlib.sha256(pdf).hexdigest() == manifest.documents[0].source_sha256
    (workshop.root / ".env").write_text("private", encoding="utf-8")
    for path in [
        "/artifacts/.env",
        "/artifacts/corpus/../../.env",
        "/artifacts/config/document-preparation.json",
    ]:
        assert request(path)[0] == 404
    assert request(headers={"Origin": "https://example.com"})[0] == 403
    assert (
        request(
            "/api/documents/runs",
            {"phase": 1},
            headers={
                "Content-Type": "application/json",
                "Origin": "https://example.com",
            },
        )[0]
        == 403
    )


def test_latentia_corpus_manifest_and_evidence_pin_the_tracked_pdfs():
    config = load_config(ROOT / "config/latentia-document-preparation.json")
    manifest = load_manifest(ROOT / config.manifest_path)
    assert len(manifest.documents) == 12
    assert manifest.expected_page_count == 46
    hashes = {}
    for doc in manifest.documents:
        assert doc.source_path.startswith("data/latentia/documents/")
        assert doc.source_url.startswith("https://civic.latentia.example/")
        assert (
            hashlib.sha256((ROOT / doc.source_path).read_bytes()).hexdigest()
            == doc.source_sha256
        )
        hashes[doc.document_id] = doc.source_sha256
    evidence = load_quality_evidence(ROOT / evidence_path(config))
    assert len(evidence.cases) == 20
    assert all(
        case.source_sha256 == hashes[case.document_id] for case in evidence.cases
    )


@pytest.fixture
def native_review_data(document_server):
    workshop, request = document_server
    root, config = workshop.root, workshop.config
    document = load_manifest(root / config.manifest_path).documents[0]
    ids = [f"{document.document_id}.p1.b1.l{i}" for i in (1, 2)]
    candidate = f"{document.document_id}.p1.table1"
    annotation_path = root / config.native_annotations_path
    raw = annotation_path.read_bytes()
    directory = root / config.directories.output / "native/all"
    directory.mkdir(parents=True)
    report = {"annotations_sha256": hashlib.sha256(raw).hexdigest()}
    (directory / "native_report.json").write_text(json.dumps(report), encoding="utf-8")
    page = {
        "document_id": document.document_id,
        "page_number": 1,
        "inspection": {
            "source_sha256": document.source_sha256,
            "render_path": None,
            "rotation": 0,
            "unrotated_bbox": [0, 0, 612, 792],
            "table_candidates": [
                {"candidate_id": candidate, "bbox": [10, 10, 300, 100]}
            ],
        },
        "lines": [
            {"line_id": line_id, "text": text, "bbox": [10, y, 200, y + 10]}
            for line_id, text, y in zip(ids, ["Header", "Value"], [10, 30])
        ],
        "table_reviews": [{"candidate_id": candidate, "line_ids": ids}],
        "issues": [{"code": "reading_order_ambiguous"}],
    }
    (directory / "page_results.jsonl").write_text(
        json.dumps(page) + "\n", encoding="utf-8"
    )
    state = request("/api/documents/native-review")[1]
    payload = {
        "revision": state["revision"],
        "page_key": state["cases"][0]["key"],
        "confirmed": True,
        "reason": "Confronto con la fonte.",
        "line_order": list(reversed(ids)),
        "tables": [
            {
                "candidate_id": candidate,
                "classification": "table",
                "reason": "Righe e colonne nella fonte.",
            }
        ],
    }
    return workshop, request, state, payload, annotation_path, document


def test_manual_review_requires_native_results(document_server):
    _, request = document_server
    code, result = request("/api/documents/native-review")
    assert code == 400
    assert "fase 3" in result["error"]


def test_manual_review_saves_source_bound_decisions_and_persistent_confirmation(
    native_review_data,
):
    workshop, request, state, payload, path, document = native_review_data
    assert state["reviewed_count"] == 0
    assert state["cases"][0]["tables"][0]["classification"] == ""
    assert request(state["cases"][0]["pdf_url"])[0] == 200
    code, saved = request("/api/documents/native-review", payload)
    assert code == 200
    assert saved["changed"] and saved["needs_rerun"]
    assert saved["reviewed_count"] == 1
    annotation = json.loads(path.read_text(encoding="utf-8"))["annotations"][0]
    assert annotation["source_sha256"] == document.source_sha256
    assert annotation["tables"][0]["bbox"] == [10, 10, 300, 100]
    assert annotation["line_order"] == payload["line_order"]
    raw = path.read_bytes()
    payload["revision"] = saved["revision"]
    repeated = request("/api/documents/native-review", payload)[1]
    assert repeated["changed"] is False
    assert path.read_bytes() == raw
    reopened = DocumentWorkshop(workshop.root, workshop.config_path).native_review()
    assert reopened["cases"][0]["reviewed"]
    assert reopened["reviewed_count"] == 1


@pytest.mark.parametrize(
    "change",
    [
        "confirmation",
        "classification",
        "missing_row",
        "duplicate_row",
        "unknown_candidate",
        "extra_field",
    ],
)
def test_manual_review_rejects_incomplete_or_untrusted_decisions(
    native_review_data, change
):
    _, request, _, payload, path, _ = native_review_data
    raw = path.read_bytes()
    if change == "confirmation":
        payload["confirmed"] = False
    elif change == "classification":
        payload["tables"][0]["classification"] = ""
    elif change == "missing_row":
        payload["line_order"].pop()
    elif change == "duplicate_row":
        payload["line_order"][1] = payload["line_order"][0]
    elif change == "unknown_candidate":
        payload["tables"][0]["candidate_id"] = "unknown"
    else:
        payload["source_path"] = ".env"
    assert request("/api/documents/native-review", payload)[0] == 400
    assert path.read_bytes() == raw


def test_manual_review_blocks_stale_inputs_and_concurrent_pipeline(native_review_data):
    workshop, request, _, payload, path, document = native_review_data
    workshop._active = "running"
    assert request("/api/documents/native-review")[0] == 409
    assert request("/api/documents/native-review", payload)[0] == 409
    workshop._active = None
    assert request("/api/documents/native-review", payload)[0] == 200
    raw = path.read_bytes()
    assert request("/api/documents/native-review", payload)[0] == 409
    assert path.read_bytes() == raw
    source = workshop.root / document.source_path
    source.write_bytes(source.read_bytes() + b"\n")
    assert request("/api/documents/native-review")[0] == 409
    assert path.read_bytes() == raw
