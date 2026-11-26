"""Application dispatch and isolation of the offline document commands."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from municipal_assistant.cli import main

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_document_check_uses_shared_application_entry(sample_corpus, capsys):
    root, *_ = sample_corpus
    assert main(["documents", "--root", str(root), "check"]) == 0
    assert "1/1 PDF" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv,expected",
    [
        (["chat", "hello", "--no-tracing"], ["hello", "--no-tracing"]),
        (["hello", "--no-tracing"], ["hello", "--no-tracing"]),
        ([], []),
    ],
)
def test_explicit_and_existing_chat_calls_dispatch(monkeypatch, argv, expected):
    from municipal_assistant import chat_cli

    received = []
    monkeypatch.setattr(chat_cli, "main", lambda args: received.append(args) or 2)
    assert main(argv) == 2
    assert received == [expected]


def test_documents_run_without_loading_assistant_settings(sample_corpus):
    root, *_ = sample_corpus
    environment = os.environ | {
        "OPENAI_API_KEY": "",
        "OPENAI_BASE_URL": "",
        "CONTEXT_WINDOW_TOKENS": "invalid-chat-setting",
    }
    code = (
        "import sys; from municipal_assistant.cli import main; "
        "result = main(sys.argv[1:]); "
        "assert 'municipal_assistant.assistant' not in sys.modules; "
        "assert 'municipal_assistant.config' not in sys.modules; "
        "assert 'municipal_assistant.tracing' not in sys.modules; "
        "assert 'openai' not in sys.modules; "
        "raise SystemExit(result)"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, "documents", "--root", str(root), "check"],
        cwd=PROJECT_ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "1/1 PDF" in result.stdout
