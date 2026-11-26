"""CLI behavior for separate offline and live v7 reports."""

import json
import sys

from municipal_assistant.evaluation import triage_cli


def test_offline_mismatch_fails_and_writes_report(monkeypatch, tmp_path):
    output = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["run_triage_eval.py", "--output", str(output)])
    monkeypatch.setattr(
        triage_cli, "evaluate", lambda **kwargs: {"passed": False, "mode": "offline"}
    )

    assert triage_cli.main() == 1
    assert json.loads(output.read_text())["mode"] == "offline"


def test_live_mismatch_is_report_only(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["run_triage_eval.py", "--live"])
    monkeypatch.setattr(
        triage_cli, "evaluate", lambda **kwargs: {"passed": False, "mode": "live"}
    )

    assert triage_cli.main() == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "live"


def test_live_execution_error_returns_error(monkeypatch, capsys):
    from municipal_assistant.client import AssistantError

    monkeypatch.setattr(sys, "argv", ["run_triage_eval.py", "--live"])

    def fail(**kwargs):
        raise AssistantError("connection_or_timeout", "Model endpoint unavailable")

    monkeypatch.setattr(triage_cli, "evaluate", fail)
    assert triage_cli.main() == 2
    assert "Model endpoint unavailable" in capsys.readouterr().err
