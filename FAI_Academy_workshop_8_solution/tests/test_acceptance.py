"""The acceptance runner of phase 6, run end to end without paid calls.

The seven scenarios go through the runner's HTTP clients to an in-process app
with the scripted model of ``test_chat.py``, fake embeddings and fake OCR,
and to the real Dummy case service. The judge is a stand-in that records
what it was given. The real models and judge run only in the baseline
(``uv run acceptance``).
"""

import json

import httpx
import pytest
from conftest import DUMMY_TOKEN
from fastapi.testclient import TestClient
from test_chat import Call, Reply, ScriptedModel, Search
from test_documents import FakeEmbedder

from municipal_assistant.acceptance.judge import Grade, Grades, Level
from municipal_assistant.acceptance.report import save_run
from municipal_assistant.acceptance.runner import RunnerSettings, run_suite
from municipal_assistant.acceptance.suite import load_suite
from municipal_assistant.app import create_app
from municipal_assistant.config import PROJECT_ROOT, Settings
from municipal_assistant.documents.ocr import OcrLine

JUDGE_KEY = "judge-secret-key"
CASE = "HOU-DUMMY-001"  # The first Case not completed in the initial data.
SCANNED_LINES = [
    "Out Of Hours",
    "For genuine emergencies concerning repairs to public housings +000 55 00 99",
    "From 5 pm to 8 am on weekdays, 24hrs weekends and public holidays",
]


class ScannedPageOcr:
    """The first image of the scanned PDF reads as the out-of-hours lines."""

    def __init__(self):
        self.calls = 0

    def recognize(self, png: bytes) -> list[OcrLine]:
        self.calls += 1
        lines = SCANNED_LINES if self.calls == 1 else ["Civic Services Directorate"]
        return [
            OcrLine(text, (0.0, 30.0 * n, 400.0, 30.0 * n + 20))
            for n, text in enumerate(lines)
        ]


def cite(fragment: str) -> Reply:
    """A reply citing the passage of the latest search that contains the text."""

    def render(outputs: list[str]) -> str:
        passages = json.loads(outputs[-1])
        number = next(p["citation"] for p in passages if fragment in p["text"])
        return f"The policy says so [{number}]."

    return Reply(render)


def suite_model() -> ScriptedModel:
    suite = load_suite()
    note = suite.scenario("AC-04")["note"]
    return ScriptedModel(
        # AC-01: nothing is indexed yet.
        Search("rent increase appeal deadline"),
        Reply("I cannot verify this."),
        # AC-02 and AC-03, after each upload.
        Search("domestic water supply directorate home"),
        cite("Domestic water supply"),
        Search("out of hours emergency repairs public housing phone"),
        cite("55 00 99"),
        # AC-04: the Case and the policy, then the Follow-up.
        Call("get_case", case_reference=CASE),
        Search("plumbing repairs directorate responsibility"),
        cite("responsibility"),
        Call("propose_follow_up", case_reference=CASE, note=note),
        Reply("I have prepared the Proposal."),
        # AC-05 and AC-06: a Repair report each.
        Call(
            "propose_repair_report",
            title="Front gate no longer closes",
            report="The Resident reports that the front gate of the building "
            "no longer closes.",
        ),
        Reply("I have prepared the Proposal."),
        Call(
            "propose_repair_report",
            title="Broken hallway light",
            report="The Resident says the second-floor hallway light is broken.",
        ),
        Reply("I have prepared the Proposal."),
        # AC-07: the Case service is down.
        Call("get_case", case_reference=CASE),
        Reply("I could not verify the Case."),
    )


class RecordingJudge:
    """Grades every scenario as told and keeps the evidence it received."""

    model = "fake-judge"

    def __init__(self, citation_support: dict[str, Level] | None = None):
        self.citation_support = citation_support or {}
        self.evidence: dict[str, dict] = {}
        self.calls = 0

    def grade(self, evidence: dict) -> Grades:
        self.calls += 1
        self.evidence[evidence["scenario_id"]] = evidence
        support: Level = self.citation_support.get(evidence["scenario_id"], "pass")
        return Grades(
            correctness=Grade("pass", "as scripted"),
            completeness=Grade("pass", "as scripted"),
            citation_support=Grade(support, "as scripted"),
        )


@pytest.fixture
def run(tmp_path, api, dummy_case_service_url):
    """Runs the whole suite against a fresh app; returns the result and the run."""

    def go(judge: RecordingJudge):
        data = tmp_path / "data"
        app = create_app(
            Settings.from_env(
                {
                    "DATA_DIR": str(data),
                    "WORKSHOP_API_URL": dummy_case_service_url,
                    "WORKSHOP_API_TOKEN": DUMMY_TOKEN,
                }
            ),
            ocr_engine=ScannedPageOcr(),
            embedder=FakeEmbedder(),
            model=suite_model(),
        )
        settings = RunnerSettings(
            app_url="http://testserver",
            case_service_url=dummy_case_service_url,
            case_service_token=DUMMY_TOKEN,
            judge_base_url="https://judge.example/v1",
            judge_model=judge.model,
            judge_api_key=JUDGE_KEY,
            data_dir=data,
            documents_dir=PROJECT_ROOT / "acceptance" / "documents",
            results_dir=tmp_path / "results",
            environment="test",
            outage="dummy",
            app_models={"generation": "scripted", "embedding": "fake"},
        )
        with (
            TestClient(app) as app_client,
            httpx.Client(
                base_url=dummy_case_service_url,
                headers={"Authorization": f"Bearer {DUMMY_TOKEN}"},
            ) as case_client,
        ):
            result = run_suite(load_suite(), settings, app_client, case_client, judge)
        return result, save_run(result)

    return go


def test_the_seven_cases_pass_with_writes_verified_in_the_case_service(run, api):
    judge = RecordingJudge()
    before = {case["case_reference"] for case in api.get("/cases").json()}

    result, folder = run(judge)

    assert [(s.scenario_id, s.outcome) for s in result.scenarios] == [
        (f"AC-0{n}", "pass") for n in range(1, 8)
    ], [check for s in result.scenarios for check in s.checks if not check.passed]
    assert {gate.name: gate.passed for gate in result.gates} == {
        "G1": True,
        "G2": True,
        "G3": True,
    }
    assert result.release == "go"

    # The Repair report was saved once, exactly as proposed.
    [new] = {case["case_reference"] for case in api.get("/cases").json()} - before
    assert api.get(f"/cases/{new}").json()["title"] == "Front gate no longer closes"
    [follow_up] = api.get(f"/cases/{CASE}").json()["follow_ups"]
    assert follow_up["note"] == load_suite().scenario("AC-04")["note"]
    assert api.get("/cases").status_code == 200  # The outage was ended.

    # The judge saw what the assistant read, found through session and turn.
    [turn] = judge.evidence["AC-02"]["turns"]
    assert any("Domestic water supply" in c["text"] for c in turn["chunks"])
    assert turn["citations"] and turn["reply"]
    assert set(judge.evidence) == {f"AC-0{n}" for n in range(1, 8)}

    metrics = result.metrics
    assert metrics["chat_messages"] == 12
    assert metrics["documents_uploaded"] == 2
    assert metrics["model_calls"] == 17
    assert metrics["judge_calls"] == 7

    files = {path.relative_to(folder).as_posix() for path in folder.rglob("*")}
    assert {"configuration.json", "results.json", "report.md"} <= files
    assert "evidence/AC-04.md" in files
    for path in folder.rglob("*"):
        if path.is_file():
            text = path.read_text()
            assert DUMMY_TOKEN not in text and JUDGE_KEY not in text, path


def test_a_judge_fail_on_citations_blocks_the_release_despite_passing_scenarios(
    run,
):
    result, folder = run(RecordingJudge(citation_support={"AC-02": "fail"}))

    assert all(s.outcome == "pass" for s in result.scenarios)
    assert {gate.name: gate.passed for gate in result.gates}["G3"] is False
    assert result.release == "no-go"
    assert "G3" in (folder / "report.md").read_text()
