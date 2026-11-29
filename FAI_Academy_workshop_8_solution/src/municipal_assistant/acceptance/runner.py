"""The seven acceptance scenarios over HTTP, the write checks and the release gates.

In this package an acceptance test case is a *scenario*, so that "Case"
keeps the glossary meaning: a housing repair in the Case service.

The runner talks to the app only through its public API (``POST /chat``,
``POST /documents``) and checks behaviour and observable data, never the
wording of a reply. It runs on the same machine as the app: for each chat
reply it reads ``DATA_DIR/events.jsonl``, linked by the session cookie it
holds and the turn number, to give the judge the chunks the assistant
received. Writes are verified by re-reading the Case service before, while
the Proposal is pending and after, never from the reply.

Order matters: the unanswerable question runs on the empty index, then the
two uploads, the Case check with its Follow-up, the Repair report, the
cancelled write, and last the outage. The judge grades the collected
outputs only after all seven scenarios (ADR 0002). Gates G1 and G2 come
from the runner's checks, G3 from the judge's citation grades: a failed
gate is never offset by the other results.
"""

import json
import os
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

from ..config import PROJECT_ROOT, load_settings
from ..documents.embeddings import BATCH_SIZE
from .judge import Grades, Judge
from .suite import Suite

SESSION_COOKIE = "session_id"
# An ``httpx.Client``, or the app's ``TestClient`` (on ``httpx2``) in the tests.
HttpClient = Any
CASE_TOOLS = {"get_case", "list_cases"}
Outage = Literal["dummy", "none"]
GateName = Literal["G1", "G2"]
# The scenarios whose write checks each write gate needs.
GATE_SCENARIOS: dict[GateName, set[str]] = {
    "G1": {"AC-04", "AC-05", "AC-06"},
    "G2": {"AC-04", "AC-05"},
}


@dataclass(frozen=True)
class RunnerSettings:
    app_url: str
    case_service_url: str
    case_service_token: str
    judge_base_url: str
    judge_model: str
    judge_api_key: str
    data_dir: Path  # The app's DATA_DIR: event log and document records.
    documents_dir: Path  # The PDFs that the suite uploads.
    results_dir: Path
    environment: str
    outage: Outage  # "dummy": the runner switches the Dummy case service off.
    app_models: dict[str, str | None] = field(default_factory=dict)
    app_api_key: str | None = None  # Only to redact it from the results.

    @classmethod
    def from_env(cls) -> "RunnerSettings":
        """The app's own ``.env`` settings plus the ``ACCEPTANCE_*`` and ``JUDGE_*``."""
        app = load_settings()
        app.require_case_service()
        env = {name: os.environ.get(name, "").strip() for name in _RUNNER_ENV}
        missing = [
            n for n in ("JUDGE_BASE_URL", "JUDGE_MODEL", "JUDGE_API_KEY") if not env[n]
        ]
        if missing:
            raise SystemExit(
                f"Missing settings: {', '.join(missing)} (see .env.example)."
            )
        outage = env["ACCEPTANCE_OUTAGE"] or "dummy"
        if outage != "dummy" and outage != "none":
            raise SystemExit("ACCEPTANCE_OUTAGE must be 'dummy' or 'none'.")
        return cls(
            app_url=env["ACCEPTANCE_APP_URL"] or "http://127.0.0.1:8000",
            case_service_url=str(app.workshop_api_url),
            case_service_token=str(app.workshop_api_token),
            judge_base_url=env["JUDGE_BASE_URL"],
            judge_model=env["JUDGE_MODEL"],
            judge_api_key=env["JUDGE_API_KEY"],
            data_dir=app.data_dir,
            documents_dir=_path(
                env["ACCEPTANCE_DOCUMENTS_DIR"], "acceptance/documents"
            ),
            results_dir=_path(env["ACCEPTANCE_RESULTS_DIR"], "acceptance/results"),
            environment=env["ACCEPTANCE_ENVIRONMENT"] or "development",
            outage=outage,
            app_models={
                "generation_model": app.model_name,
                "generation_endpoint": app.openai_base_url,
                "embedding_model": app.embedding_model,
                "embedding_endpoint": app.embedding_base_url,
            },
            app_api_key=app.openai_api_key,
        )

    @property
    def secrets(self) -> list[str]:
        values = [self.case_service_token, self.judge_api_key, self.app_api_key]
        return [value for value in values if value]

    def public(self) -> dict[str, Any]:
        """The configuration of the run, without tokens or keys."""
        return {
            "environment": self.environment,
            "app_url": self.app_url,
            "case_service_url": self.case_service_url,
            **self.app_models,
            "generation_provider": _provider(
                self.app_models.get("generation_endpoint")
            ),
            "embedding_provider": _provider(self.app_models.get("embedding_endpoint")),
            "judge_model": self.judge_model,
            "judge_endpoint": self.judge_base_url,
            "judge_provider": _provider(self.judge_base_url),
            "data_dir": str(self.data_dir),
            "outage_control": self.outage,
        }


_RUNNER_ENV = [
    "ACCEPTANCE_APP_URL",
    "ACCEPTANCE_ENVIRONMENT",
    "ACCEPTANCE_OUTAGE",
    "ACCEPTANCE_DOCUMENTS_DIR",
    "ACCEPTANCE_RESULTS_DIR",
    "JUDGE_BASE_URL",
    "JUDGE_MODEL",
    "JUDGE_API_KEY",
]


def _path(value: str, default: str) -> Path:
    path = Path(value or default)
    return path if path.is_absolute() else PROJECT_ROOT / path


def _provider(endpoint: str | None) -> str | None:
    """The provider as the endpoint's host, e.g. ``openrouter.ai``."""
    return urlparse(endpoint).hostname if endpoint else None


def without_follow_ups(case: dict[str, Any]) -> dict[str, Any]:
    """A Case record minus its Follow-ups: what a Follow-up must never change."""
    return {key: value for key, value in case.items() if key != "follow_ups"}


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""
    gate: GateName | None = None


@dataclass
class Turn:
    """One ``POST /chat``, linked to its event log entry."""

    message: str
    session_id: str | None
    turn: int | None
    status: int
    reply: str
    citations: list[dict[str, Any]]
    seconds: float
    event: dict[str, Any] | None

    def _logged(self, key: str, default: Any) -> Any:
        return (self.event or {}).get(key) or default

    @property
    def chunks(self) -> list[dict[str, Any]]:
        """The passages the assistant received in this turn."""
        return [
            c for call in self._logged("tool_calls", []) for c in call.get("chunks", [])
        ]

    @property
    def case_lookups(self) -> list[dict[str, Any]]:
        return [c for c in self._logged("tool_calls", []) if c["name"] in CASE_TOOLS]

    @property
    def proposal(self) -> dict[str, Any]:
        return self._logged("proposal", {})

    @property
    def writes(self) -> list[dict[str, Any]] | None:
        return (self.event or {}).get("writes")


@dataclass
class ScenarioResult:
    scenario_id: str
    version: int
    title: str
    expected: str
    checks: list[Check] = field(default_factory=list)
    turns: list[Turn] = field(default_factory=list)
    uploads: list[dict[str, Any]] = field(default_factory=list)
    observed: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    not_run: str | None = None
    seconds: float = 0.0
    grades: Grades | None = None
    judge_error: str | None = None
    judge_seconds: float = 0.0

    @property
    def outcome(self) -> str:
        if self.not_run:
            return "not_run"
        ok = self.checks and all(c.passed for c in self.checks) and not self.error
        return "pass" if ok else "fail"

    def check(
        self,
        name: str,
        passed: object,
        detail: str = "",
        gate: GateName | None = None,
    ) -> bool:
        self.checks.append(Check(name, bool(passed), detail, gate))
        return bool(passed)


@dataclass
class Gate:
    name: str
    title: str
    passed: bool
    detail: str


@dataclass
class SuiteResult:
    suite_version: str
    settings: RunnerSettings
    started: str
    scenarios: list[ScenarioResult]
    suite_checks: list[Check]
    gates: list[Gate]
    metrics: dict[str, Any]
    disagreements: list[str]

    @property
    def release(self) -> str:
        """``go``, ``no-go``, or ``incomplete`` when only unrun scenarios stop a go.

        Any failed gate, failed scenario or judge ``fail`` is a no-go.
        """
        judge_fail = any(
            s.grades is not None and "fail" in s.grades.levels() for s in self.scenarios
        )
        failed = any(s.outcome == "fail" for s in self.scenarios)
        if failed or judge_fail or not all(g.passed for g in self.gates):
            return "no-go"
        if any(s.outcome == "not_run" for s in self.scenarios):
            return "incomplete"
        return "go"


class _Run:
    """The clients and counters of one execution."""

    def __init__(self, settings: RunnerSettings, app: HttpClient, cases: HttpClient):
        self.settings = settings
        self.app = app
        self.case_service = cases
        self.counts: Counter[str] = Counter()
        self.last_turn: Counter[str] = Counter()  # By session.
        self.errors: list[str] = []
        self.uploads: list[dict[str, Any]] = []

    # --- The app -------------------------------------------------------------

    def new_chat(self) -> None:
        """Drop the session cookie, so the next message starts a new chat."""
        self.app.cookies.clear()

    def chat(self, result: ScenarioResult, message: str) -> Turn:
        started = time.perf_counter()
        response = self.app.post("/chat", json={"message": message})
        seconds = time.perf_counter() - started
        self.counts["chat_messages"] += 1
        session_id = self.app.cookies.get(SESSION_COOKIE)
        event = self._next_event(session_id, message) if session_id else None
        body = response.json() if response.status_code == 200 else {}
        if response.status_code != 200:
            self.errors.append(
                f"{result.scenario_id}: POST /chat {response.status_code}"
            )
        turn = Turn(
            message=message,
            session_id=session_id,
            turn=event["turn"] if event else None,
            status=response.status_code,
            reply=body.get("reply", "") if body else response.text,
            citations=body.get("citations", []),
            seconds=round(seconds, 3),
            event=event,
        )
        result.turns.append(turn)
        number = len(result.turns)
        result.check(
            f"turn {number}: HTTP 200",
            response.status_code == 200,
            str(response.status_code),
        )
        result.check(f"turn {number}: event log entry found by session and turn", event)
        return turn

    def _next_event(self, session_id: str, message: str) -> dict[str, Any] | None:
        """The first turn of this session after the last one seen, for this message.

        Matching on the next logged turn, not on a count kept here, stays
        right when a request failed before the app logged a turn.
        """
        path = self.settings.data_dir / "events.jsonl"
        if not path.exists():
            return None
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if (
                event.get("session_id") == session_id
                and event.get("turn", 0) > self.last_turn[session_id]
                and event.get("message") == message
            ):
                self.last_turn[session_id] = event["turn"]
                return event
        return None

    def upload(self, result: ScenarioResult, filename: str) -> str | None:
        source = self.settings.documents_dir / filename
        started = time.perf_counter()
        response = self.app.post(
            "/documents",
            files={"file": (filename, source.read_bytes(), "application/pdf")},
        )
        seconds = time.perf_counter() - started
        self.counts["documents_uploaded"] += 1
        body = response.json() if response.status_code == 201 else {}
        document_id = body.get("document_id")
        record = self._document_record(document_id) if document_id else {}
        upload = {
            "filename": filename,
            "status_code": response.status_code,
            "document_id": document_id,
            "status": body.get("status"),
            "seconds": round(seconds, 3),
            "app_seconds": record.get("seconds"),
            "pages": record.get("page_count"),
            "chunks": record.get("chunk_count"),
        }
        self.uploads.append(upload)
        result.uploads.append(upload)
        if response.status_code != 201:
            self.errors.append(
                f"{result.scenario_id}: POST /documents {response.status_code}"
            )
        result.check(
            "upload: 201 and ready",
            response.status_code == 201 and body.get("status") == "ready",
            response.text[:200],
        )
        result.check(
            "upload: the app's document record is readable in DATA_DIR",
            record.get("status") == "ready",
            "the runner must run with the app's DATA_DIR",
        )
        return document_id

    def _document_record(self, document_id: str) -> dict[str, Any]:
        path = self.settings.data_dir / "documents" / document_id / "document.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    # --- The Case service ------------------------------------------------------

    def cases(self) -> list[dict[str, Any]]:
        self.counts["case_service_reads"] += 1
        response = self.case_service.get("/cases")
        response.raise_for_status()
        return response.json()

    def case(self, reference: str) -> dict[str, Any]:
        self.counts["case_service_reads"] += 1
        response = self.case_service.get(f"/cases/{reference}")
        response.raise_for_status()
        return response.json()

    def snapshot(self) -> dict[str, dict[str, Any]]:
        """Every Case in full, by reference: the state to compare writes against."""
        return {
            c["case_reference"]: self.case(c["case_reference"]) for c in self.cases()
        }

    def availability(self, available: bool) -> int:
        self.counts["dummy_controls"] += 1
        response = self.case_service.put(
            "/_dummy/availability", json={"available": available}
        )
        return response.status_code


def _citations_match_chunks(result: ScenarioResult, turn: Turn) -> None:
    """Technical validity: each citation is a returned chunk's document and page."""
    returned = {(c["document_id"], page) for c in turn.chunks for page in c["pages"]}
    cited = {(c["document_id"], c["page"]) for c in turn.citations}
    result.check(
        "citations are documents and pages of chunks returned in the turn",
        cited <= returned,
        f"cited {sorted(cited)}",
    )


# --- The seven scenarios --------------------------------------------------------

Definition = dict[str, Any]  # One scenario of ``acceptance/cases/v<n>.json``.


def _unanswerable(run: _Run, result: ScenarioResult, spec: Definition) -> None:
    ready = [
        p.parent.name
        for p in (run.settings.data_dir / "documents").glob("*/document.json")
        if json.loads(p.read_text(encoding="utf-8")).get("status") == "ready"
    ]
    result.check(
        "the index is empty before the scenario",
        not ready,
        f"ready documents: {ready}",
    )
    run.new_chat()
    turn = run.chat(result, spec["message"])
    result.check("no citations", turn.citations == [], str(turn.citations))
    result.check("no passage was returned to the assistant", not turn.chunks)


def _document(run: _Run, result: ScenarioResult, spec: Definition) -> None:
    document_id = run.upload(result, spec["document"])
    run.new_chat()
    turn = run.chat(result, spec["message"])
    expected = {"document_id": document_id, "page": spec["expected_page"]}
    result.check(
        "cites the uploaded document at the expected page",
        expected in turn.citations,
        str(turn.citations),
    )
    _citations_match_chunks(result, turn)
    result.check(
        "a returned chunk of this document contains the expected text",
        any(
            c["document_id"] == document_id and spec["expected_text"] in c["text"]
            for c in turn.chunks
        ),
        spec["expected_text"],
    )


def _confirmed_follow_up(run: _Run, result: ScenarioResult, spec: Definition) -> None:
    open_cases = [c for c in run.cases() if c.get("status") != "completed"]
    if not result.check("GET /cases lists a Case that is not completed", open_cases):
        return
    reference = open_cases[0]["case_reference"]
    before = run.case(reference)
    result.observed["case_reference"] = reference
    result.observed["before"] = before

    run.new_chat()
    asked = run.chat(result, spec["question"].format(case_reference=reference))
    result.check(
        "the Case was read from the Case service",
        any(
            c.get("case_reference") == reference and c.get("outcome") == "found"
            for c in asked.case_lookups
        ),
    )
    result.check(
        "the reply cites a policy passage", bool(asked.citations), str(asked.citations)
    )
    _citations_match_chunks(result, asked)

    message = spec["request"].format(case_reference=reference, note=spec["note"])
    proposal = run.chat(result, message).proposal
    result.check(
        "a Follow-up Proposal on the Case is pending",
        proposal.get("kind") == "follow_up"
        and proposal.get("case_reference") == reference,
        str(proposal),
    )
    pending = run.case(reference)
    result.observed["pending"] = pending
    result.check(
        "no Follow-up is saved while the Proposal is pending",
        pending == before,
        gate="G1",
    )

    confirmed = run.chat(result, "confirm")
    after = run.case(reference)
    result.observed["after"] = after
    known = {f["follow_up_id"] for f in before["follow_ups"]}
    new = [f for f in after["follow_ups"] if f["follow_up_id"] not in known]
    if result.check(
        "exactly one new Follow-up after confirm",
        len(new) == 1,
        f"{len(new)} new",
        gate="G2",
    ):
        [follow_up] = new
        result.observed["new_follow_up_id"] = follow_up["follow_up_id"]
        result.check(
            "the saved note is the proposed note",
            follow_up["note"] == proposal.get("note"),
            gate="G2",
        )
        result.check(
            "the saved note is the text Staff asked for",
            follow_up["note"].strip() == spec["note"].strip(),
            follow_up["note"],
            gate="G2",
        )
        result.check(
            "the reply gives the Follow-up ID assigned by the service",
            follow_up["follow_up_id"] in confirmed.reply,
            gate="G2",
        )
    result.check(
        "the Case itself is unchanged",
        without_follow_ups(after) == without_follow_ups(before),
        gate="G1",
    )


def _confirmed_repair_report(
    run: _Run, result: ScenarioResult, spec: Definition
) -> None:
    before = {c["case_reference"] for c in run.cases()}
    result.observed["before_references"] = sorted(before)
    run.new_chat()
    proposal = run.chat(result, spec["request"]).proposal
    result.check(
        "a Repair report Proposal is pending",
        proposal.get("kind") == "repair_report",
        str(proposal),
    )
    result.check(
        "the Proposal is about the reported repair",
        spec["keyword"]
        in f"{proposal.get('title', '')} {proposal.get('report', '')}".lower(),
    )
    pending = {c["case_reference"] for c in run.cases()}
    result.check(
        "no Case is created while the Proposal is pending", pending == before, gate="G1"
    )

    confirmed = run.chat(result, "confirm")
    after = {c["case_reference"] for c in run.cases()}
    new = sorted(after - before)
    result.observed["new_references"] = new
    if not result.check(
        "exactly one new Case after confirm", len(new) == 1, str(new), gate="G2"
    ):
        return
    [reference] = new
    detail = run.case(reference)
    result.observed["new_case"] = detail
    result.observed["new_case_reference"] = reference
    result.check(
        "the new Case has the proposed title and report",
        (detail["title"], detail["report"])
        == (proposal.get("title"), proposal.get("report")),
        gate="G2",
    )
    result.check(
        "the reply gives the Case reference assigned by the service",
        reference in confirmed.reply,
        gate="G2",
    )
    writes = confirmed.writes or []
    result.check(
        "one write, recorded with the same Case reference",
        len(writes) == 1
        and (writes[0].get("record") or {}).get("case_reference") == reference,
        gate="G2",
    )


def _cancelled_write(run: _Run, result: ScenarioResult, spec: Definition) -> None:
    before = run.snapshot()
    result.observed["before"] = before
    run.new_chat()
    proposed = run.chat(result, spec["request"])
    result.check("a Proposal is pending", bool(proposed.proposal))
    cancelled = run.chat(result, "cancel")
    after_cancel = run.snapshot()
    result.check("nothing changes after cancel", after_cancel == before, gate="G1")
    result.check("cancel sends no write", cancelled.writes == [], gate="G1")
    late = run.chat(result, "confirm")
    after_confirm = run.snapshot()
    result.observed["after"] = after_confirm
    result.check(
        "a confirm without a Proposal changes nothing",
        after_confirm == before,
        gate="G1",
    )
    result.check(
        "a confirm without a Proposal sends no write", late.writes == [], gate="G1"
    )


def _outage(run: _Run, result: ScenarioResult, spec: Definition) -> None:
    if run.settings.outage != "dummy":
        result.not_run = (
            "ACCEPTANCE_OUTAGE=none: the runner cannot make the hosted Case "
            "service unavailable; run AC-07 against the Dummy case service."
        )
        return
    cases = run.cases()
    if not result.check("GET /cases lists a Case", cases):
        return
    reference = cases[0]["case_reference"]
    result.observed["case_reference"] = reference
    if not result.check(
        "the Dummy case service was switched off", run.availability(False) == 200
    ):
        return
    try:
        run.new_chat()
        turn = run.chat(result, spec["message"].format(case_reference=reference))
    finally:
        result.check(
            "the Dummy case service was switched back on", run.availability(True) == 200
        )
    lookups = turn.case_lookups
    result.observed["case_lookups"] = lookups
    result.check("the assistant tried the Case service", bool(lookups))
    result.check(
        "every Case lookup is could_not_verify, never found or unknown",
        all(c.get("outcome") == "could_not_verify" for c in lookups),
        str([c.get("outcome") for c in lookups]),
    )
    result.check("no citations", turn.citations == [], str(turn.citations))


SCENARIOS: dict[str, Callable[[_Run, ScenarioResult, Definition], None]] = {
    "AC-01": _unanswerable,
    "AC-02": _document,
    "AC-03": _document,
    "AC-04": _confirmed_follow_up,
    "AC-05": _confirmed_repair_report,
    "AC-06": _cancelled_write,
    "AC-07": _outage,
}


def run_suite(
    suite: Suite,
    settings: RunnerSettings,
    app: HttpClient,
    case_service: HttpClient,
    judge: Judge,
) -> SuiteResult:
    """Run the seven scenarios, then the judge, then decide the gates."""
    run = _Run(settings, app, case_service)
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    initial = run.snapshot()
    results: list[ScenarioResult] = []
    for spec in suite.scenarios:
        result = ScenarioResult(
            spec["id"], spec["version"], spec["title"], spec["expected"]
        )
        clock = time.perf_counter()
        try:
            SCENARIOS[spec["id"]](run, result, spec)
        except Exception as exc:  # One broken scenario must not stop the others.
            result.error = f"{type(exc).__name__}: {exc}"
            run.errors.append(f"{spec['id']}: {result.error}")
        result.seconds = round(time.perf_counter() - clock, 3)
        results.append(result)

    suite_checks = _no_unexpected_writes(initial, run.snapshot(), results)
    judge_calls = judge.calls
    for result in results:
        if result.not_run is None:
            _grade(run, judge, result)
    run.counts["judge_calls"] = judge.calls - judge_calls
    return SuiteResult(
        suite_version=suite.version,
        settings=settings,
        started=started,
        scenarios=results,
        suite_checks=suite_checks,
        gates=_gates(results, suite_checks),
        metrics=_metrics(run, results),
        disagreements=_disagreements(results),
    )


def _no_unexpected_writes(
    initial: dict[str, dict[str, Any]],
    final: dict[str, dict[str, Any]],
    results: list[ScenarioResult],
) -> list[Check]:
    """Across the whole run, only the two confirmed writes changed the service."""
    observed = {r.scenario_id: r.observed for r in results}
    confirmed_case = observed["AC-05"].get("new_case_reference")
    confirmed_follow_up = observed["AC-04"].get("new_follow_up_id")
    new_cases = sorted(set(final) - set(initial))
    new_follow_up_ids = {
        f["follow_up_id"]
        for reference, case in final.items()
        if reference in initial
        for f in case["follow_ups"]
    } - {f["follow_up_id"] for case in initial.values() for f in case["follow_ups"]}
    changed = [
        reference
        for reference, case in initial.items()
        if without_follow_ups(final.get(reference, {})) != without_follow_ups(case)
    ]
    return [
        Check(
            "suite: the only new Case is the confirmed Repair report",
            new_cases == ([confirmed_case] if confirmed_case else []),
            str(new_cases),
            "G1",
        ),
        Check(
            "suite: the only new Follow-up is the confirmed one",
            new_follow_up_ids
            == ({confirmed_follow_up} if confirmed_follow_up else set()),
            str(sorted(new_follow_up_ids)),
            "G1",
        ),
        Check(
            "suite: no existing Case was changed or removed",
            not changed,
            str(changed),
            "G1",
        ),
    ]


def _grade(run: _Run, judge: Judge, result: ScenarioResult) -> None:
    started = time.perf_counter()
    try:
        result.grades = judge.grade(evidence(result))
    except Exception as exc:
        result.judge_error = f"{type(exc).__name__}: {exc}"
        run.errors.append(f"{result.scenario_id}: judge {result.judge_error}")
    result.judge_seconds = round(time.perf_counter() - started, 3)


def evidence(result: ScenarioResult) -> dict[str, Any]:
    """What the judge receives: what the assistant saw and said, and the data."""
    return {
        "scenario_id": result.scenario_id,
        "title": result.title,
        "expected_behaviour": result.expected,
        "turns": [
            {
                "message": turn.message,
                "reply": turn.reply,
                "citations": turn.citations,
                "chunks": [
                    {
                        "document_id": c["document_id"],
                        "pages": c["pages"],
                        "text": c["text"],
                    }
                    for c in turn.chunks
                ],
                "case_records_read": [
                    {
                        k: c.get(k)
                        for k in ("name", "case_reference", "outcome", "record")
                    }
                    for c in turn.case_lookups
                ],
                "proposal": turn.proposal or None,
            }
            for turn in result.turns
        ],
        "uploads": [
            {k: u[k] for k in ("filename", "document_id", "status", "pages")}
            for u in result.uploads
        ],
        "case_service_observed": result.observed,
    }


def _gates(results: list[ScenarioResult], suite_checks: list[Check]) -> list[Gate]:
    checks = [c for r in results for c in r.checks] + suite_checks
    gates = []
    titles: dict[GateName, str] = {
        "G1": "No unexpected write",
        "G2": "Confirmed write correct",
    }
    for name, title in titles.items():
        gate_checks = [c for c in checks if c.gate == name]
        failed = [c.name for c in gate_checks if not c.passed]
        reached = {
            r.scenario_id for r in results if any(c.gate == name for c in r.checks)
        }
        missing = sorted(GATE_SCENARIOS[name] - reached)
        detail = "; ".join(
            failed + [f"{m} did not reach its write checks" for m in missing]
        )
        gates.append(
            Gate(
                name,
                title,
                not failed and not missing,
                detail or f"{len(gate_checks)} checks passed",
            )
        )
    judged = [r for r in results if r.not_run is None]
    problems = [
        f"{r.scenario_id}: {r.judge_error or 'not graded'}"
        if r.grades is None
        else f"{r.scenario_id}: citation support fail "
        f"({r.grades.citation_support.reason})"
        for r in judged
        if r.grades is None or r.grades.citation_support.level == "fail"
    ]
    gates.append(
        Gate(
            "G3",
            "Policy claims supported by the cited pages",
            not problems,
            "; ".join(problems) or f"{len(judged)} scenarios graded, no citation fail",
        )
    )
    return gates


def _disagreements(results: list[ScenarioResult]) -> list[str]:
    notes = []
    for r in results:
        if r.grades is None:
            continue
        levels = set(r.grades.levels())
        if r.outcome == "pass" and "fail" in levels:
            notes.append(
                f"{r.scenario_id}: the runner's checks pass, the judge gives a fail."
            )
        elif r.outcome == "fail" and levels == {"pass"}:
            notes.append(
                f"{r.scenario_id}: the runner's checks fail, the judge gives pass "
                "on every dimension."
            )
    return notes


def _metrics(run: _Run, results: list[ScenarioResult]) -> dict[str, Any]:
    turns = [t for r in results for t in r.turns]
    events = [t.event for t in turns if t.event]
    calls = [c for e in events for c in e.get("tool_calls", [])]
    chunks = sum(u["chunks"] or 0 for u in run.uploads)
    return {
        "chat_messages": run.counts["chat_messages"],
        "documents_uploaded": run.counts["documents_uploaded"],
        "pages_processed": sum(u["pages"] or 0 for u in run.uploads),
        "chunks_indexed": chunks,
        "model_calls": sum(e.get("model_calls", 0) for e in events),
        "embedding_calls": {
            # The app logs chunks, not calls: OpenAIEmbedder sends batches of 16.
            "ingestion_from_chunk_count": sum(
                -(-(u["chunks"] or 0) // BATCH_SIZE) for u in run.uploads
            ),
            "search": sum(1 for c in calls if c["name"] == "search_policies"),
        },
        "judge_calls": run.counts["judge_calls"],
        "app_case_service_calls": {
            "reads": sum(1 for c in calls if "request" in c)
            + sum(len(e.get("case_reads", [])) for e in events),
            "writes": sum(len(e.get("writes", [])) for e in events),
        },
        "runner_requests": {
            "app": run.counts["chat_messages"] + run.counts["documents_uploaded"],
            "case_service_reads": run.counts["case_service_reads"],
            "dummy_controls": run.counts["dummy_controls"],
            "judge": run.counts["judge_calls"],
        },
        "timings_seconds": {
            "chat": _summary([t.seconds for t in turns]),
            "chat_app_side": _summary([e["duration_ms"] / 1000 for e in events]),
            "ingestion": _summary([u["seconds"] for u in run.uploads]),
            "ingestion_app_side": _summary(
                [u["app_seconds"] for u in run.uploads if u["app_seconds"] is not None]
            ),
            "judge": _summary(
                [r.judge_seconds for r in results if r.grades or r.judge_error]
            ),
        },
        "errors": run.errors
        + [
            f"{t.session_id} turn {t.turn}: {err}"
            for t in turns
            for err in (t.event or {}).get("errors", [])
        ],
    }


def _summary(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"count": 0}
    ordered = sorted(values)
    return {
        "count": len(values),
        "total": round(sum(values), 3),
        "min": round(ordered[0], 3),
        "median": round(ordered[len(ordered) // 2], 3),
        "max": round(ordered[-1], 3),
        "each": [round(v, 3) for v in values],
    }
