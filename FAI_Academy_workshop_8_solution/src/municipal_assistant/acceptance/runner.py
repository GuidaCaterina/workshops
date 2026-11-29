"""Run the seven acceptance scenarios over HTTP, then the judge, then the gates.

Here an acceptance test case is a *scenario*, so "Case" keeps its glossary
meaning. The scenarios are data in ``acceptance/cases/v1.json``, read like
the workshop 2-6 evaluation dataset. The runner uses only the app's public
API and checks behaviour and data, never the wording of a reply. It runs on
the app's machine: each reply is linked to its turn in
``DATA_DIR/events.jsonl`` through the session cookie, so the judge gets the
chunks the assistant received. Writes are verified by re-reading the Case
service before, while the Proposal is pending and after. G1 and G2 come
from those checks, G3 from the judge's citation grades (ADR 0002); any
failure is a no-go, never offset by the other results.
"""

import json
import os
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import PROJECT_ROOT, load_settings
from .judge import Judge

SUITE_PATH = PROJECT_ROOT / "acceptance" / "cases" / "v1.json"
DOCUMENTS_DIR = PROJECT_ROOT / "acceptance" / "documents"
CASE_TOOLS = {"get_case", "list_cases"}
GATE_SCENARIOS = {"G1": {"AC-04", "AC-05", "AC-06"}, "G2": {"AC-04", "AC-05"}}


@dataclass(frozen=True)
class RunnerSettings:
    app_url: str
    case_service_url: str
    case_service_token: str
    judge_base_url: str
    judge_model: str
    judge_api_key: str
    data_dir: Path  # The app's DATA_DIR: event log and document records.
    environment: str = "development"
    models: tuple[tuple[str, str | None], ...] = ()
    app_api_key: str | None = None  # Read only to redact it from the results.

    @classmethod
    def from_env(cls) -> "RunnerSettings":
        """The app's ``.env`` plus ``ACCEPTANCE_*`` and ``JUDGE_*`` settings."""
        app = load_settings()
        app.require_case_service()
        judge = {
            n: os.environ.get(n, "").strip()
            for n in ("JUDGE_BASE_URL", "JUDGE_MODEL", "JUDGE_API_KEY")
        }
        if not all(judge.values()):
            raise SystemExit(
                "Set JUDGE_BASE_URL, JUDGE_MODEL and JUDGE_API_KEY (see .env.example)."
            )
        return cls(
            app_url=os.environ.get("ACCEPTANCE_APP_URL") or "http://127.0.0.1:8000",
            case_service_url=str(app.workshop_api_url),
            case_service_token=str(app.workshop_api_token),
            judge_base_url=judge["JUDGE_BASE_URL"],
            judge_model=judge["JUDGE_MODEL"],
            judge_api_key=judge["JUDGE_API_KEY"],
            data_dir=app.data_dir,
            environment=os.environ.get("ACCEPTANCE_ENVIRONMENT") or "development",
            models=(
                ("generation_model", app.model_name),
                ("generation_endpoint", app.openai_base_url),
                ("embedding_model", app.embedding_model),
                ("embedding_endpoint", app.embedding_base_url),
            ),
            app_api_key=app.openai_api_key,
        )

    def secrets(self) -> list[str]:
        return [
            s
            for s in (self.case_service_token, self.judge_api_key, self.app_api_key)
            if s
        ]

    def public(self) -> dict[str, Any]:
        """The configuration of the run, with endpoints but no tokens or keys."""
        return {
            "environment": self.environment,
            "app_url": self.app_url,
            "case_service_url": self.case_service_url,
            **dict(self.models),
            "judge_model": self.judge_model,
            "judge_endpoint": self.judge_base_url,
            "data_dir": str(self.data_dir),
        }


def load_suite(path: Path = SUITE_PATH) -> dict[str, Any]:
    suite = json.loads(path.read_text(encoding="utf-8"))
    if [s["id"] for s in suite["scenarios"]] != [f"AC-0{n}" for n in range(1, 8)]:
        raise ValueError("The suite must define AC-01 to AC-07 in order.")
    return suite


class Run:
    """The clients, the counters and the scenario being run."""

    def __init__(
        self, settings: RunnerSettings, app: Any, case_service: Any, documents_dir: Path
    ):
        # ``app`` and ``case_service`` are ``httpx.Client`` objects (or a TestClient).
        self.settings, self.app, self.case_service = settings, app, case_service
        self.documents_dir = documents_dir
        self.counts: Counter[str] = Counter()
        self.last_turn: Counter[str] = Counter()  # By session.
        self.errors: list[str] = []
        self.scenario: dict[str, Any] = {}

    def check(
        self, name: str, passed: object, detail: Any = "", gate: str | None = None
    ) -> bool:
        self.scenario["checks"].append(
            {"name": name, "passed": bool(passed), "detail": str(detail), "gate": gate}
        )
        return bool(passed)

    def chat(self, message: str) -> dict[str, Any]:
        started = time.perf_counter()
        response = self.app.post("/chat", json={"message": message})
        self.counts["chat_messages"] += 1
        ok = response.status_code == 200
        session_id = self.app.cookies.get("session_id")
        event = self._event(session_id, message) if session_id else {}
        body = response.json() if ok else {"reply": response.text, "citations": []}
        turn = {
            "message": message,
            "session_id": session_id,
            "turn": event.get("turn"),
            "status": response.status_code,
            "reply": body["reply"],
            "citations": body["citations"],
            "seconds": round(time.perf_counter() - started, 3),
            "event": event,
        }
        self.scenario["turns"].append(turn)
        n = len(self.scenario["turns"])
        if not self.check(f"turn {n}: HTTP 200", ok, response.status_code):
            self.errors.append(
                f"{self.scenario['id']}: POST /chat {response.status_code}"
            )
        self.check(f"turn {n}: event log entry found by session and turn", event)
        return turn

    def _event(self, session_id: str, message: str) -> dict[str, Any]:
        """The next logged turn of this session for this message (robust to failed requests)."""
        path = self.settings.data_dir / "events.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
        for event in map(json.loads, lines):
            if (
                event.get("session_id") == session_id
                and event.get("turn", 0) > self.last_turn[session_id]
                and event.get("message") == message
            ):
                self.last_turn[session_id] = event["turn"]
                return event
        return {}

    def upload(self, filename: str) -> str | None:
        started = time.perf_counter()
        content = (self.documents_dir / filename).read_bytes()
        response = self.app.post(
            "/documents", files={"file": (filename, content, "application/pdf")}
        )
        self.counts["documents_uploaded"] += 1
        document_id = (
            response.json().get("document_id") if response.status_code == 201 else None
        )
        record_path = (
            self.settings.data_dir / "documents" / str(document_id) / "document.json"
        )
        record = (
            json.loads(record_path.read_text(encoding="utf-8"))
            if record_path.exists()
            else {}
        )
        self.scenario["uploads"].append(
            {
                "filename": filename,
                "document_id": document_id,
                "status": response.status_code,
                "seconds": round(time.perf_counter() - started, 3),
                "pages": record.get("page_count", 0),
                "chunks": record.get("chunk_count", 0),
            }
        )
        if not self.check("upload: 201 and ready", document_id, response.text[:200]):
            self.errors.append(
                f"{self.scenario['id']}: POST /documents {response.status_code}"
            )
        self.check(
            "upload: the app's record is ready in DATA_DIR",
            record.get("status") == "ready",
        )
        return document_id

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
        """Every Case in full, by Case reference."""
        return {
            c["case_reference"]: self.case(c["case_reference"]) for c in self.cases()
        }

    def set_available(self, available: bool) -> bool:
        """Only the Dummy case service can be switched off."""
        response = self.case_service.put(
            "/_dummy/availability", json={"available": available}
        )
        return response.status_code == 200


def chunks(turn: dict[str, Any]) -> list[dict[str, Any]]:
    """The passages the assistant received in the turn."""
    return [
        c
        for call in turn["event"].get("tool_calls", [])
        for c in call.get("chunks", [])
    ]


def case_lookups(turn: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in turn["event"].get("tool_calls", []) if c["name"] in CASE_TOOLS]


def without_follow_ups(case: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in case.items() if k != "follow_ups"}


def check_citations(run: Run, turn: dict[str, Any]) -> None:
    """Technical validity: every Citation is a returned chunk's document and page."""
    returned = {(c["document_id"], p) for c in chunks(turn) for p in c["pages"]}
    cited = {(c["document_id"], c["page"]) for c in turn["citations"]}
    run.check(
        "citations are documents and pages of chunks returned in the turn",
        cited <= returned,
        cited,
    )


# --- The seven scenarios ------------------------------------------------------


def unanswerable(run: Run, spec: dict[str, Any]) -> None:
    records = (run.settings.data_dir / "documents").glob("*/document.json")
    ready = [
        p
        for p in records
        if json.loads(p.read_text(encoding="utf-8")).get("status") == "ready"
    ]
    run.check("the index is empty before the scenario", not ready, len(ready))
    run.app.cookies.clear()
    turn = run.chat(spec["message"])
    run.check("no citations", turn["citations"] == [], turn["citations"])
    run.check("no passage was returned to the assistant", not chunks(turn))


def document(run: Run, spec: dict[str, Any]) -> None:
    document_id = run.upload(spec["document"])
    run.app.cookies.clear()
    turn = run.chat(spec["message"])
    expected = {"document_id": document_id, "page": spec["expected_page"]}
    run.check(
        "cites the uploaded document at the expected page",
        expected in turn["citations"],
        turn["citations"],
    )
    check_citations(run, turn)
    run.check(
        "a returned chunk of this document contains the expected text",
        any(
            c["document_id"] == document_id and spec["expected_text"] in c["text"]
            for c in chunks(turn)
        ),
        spec["expected_text"],
    )


def confirmed_follow_up(run: Run, spec: dict[str, Any]) -> None:
    open_cases = [c for c in run.cases() if c["status"] != "completed"]
    if not run.check("GET /cases lists a Case that is not completed", open_cases):
        return
    reference = open_cases[0]["case_reference"]
    before = run.case(reference)
    run.app.cookies.clear()
    asked = run.chat(spec["question"].format(case_reference=reference))
    run.check(
        "the Case was read from the Case service",
        any(
            c.get("case_reference") == reference and c["outcome"] == "found"
            for c in case_lookups(asked)
        ),
    )
    run.check("the reply cites a policy passage", asked["citations"])
    check_citations(run, asked)

    proposed = run.chat(
        spec["request"].format(case_reference=reference, note=spec["note"])
    )
    proposal = proposed["event"].get("proposal") or {}
    run.check(
        "a Follow-up Proposal on the Case is pending",
        proposal.get("kind") == "follow_up"
        and proposal.get("case_reference") == reference,
        proposal,
    )
    pending = run.case(reference)
    run.check(
        "no Follow-up is saved while the Proposal is pending",
        pending == before,
        gate="G1",
    )

    confirmed = run.chat("confirm")
    after = run.case(reference)
    run.scenario["observed"] = {
        "case_reference": reference,
        "before": before,
        "pending": pending,
        "after": after,
    }
    known = {f["follow_up_id"] for f in before["follow_ups"]}
    new = [f for f in after["follow_ups"] if f["follow_up_id"] not in known]
    if run.check(
        "exactly one new Follow-up after confirm", len(new) == 1, len(new), gate="G2"
    ):
        follow_up = new[0]
        run.scenario["observed"]["new_follow_up_id"] = follow_up["follow_up_id"]
        run.check(
            "the saved note is the proposed note",
            follow_up["note"] == proposal.get("note"),
            gate="G2",
        )
        run.check(
            "the saved note is the text Staff asked for",
            follow_up["note"].strip() == spec["note"],
            gate="G2",
        )
        run.check(
            "the reply gives the Follow-up ID",
            follow_up["follow_up_id"] in confirmed["reply"],
            gate="G2",
        )
    run.check(
        "the Case itself is unchanged",
        without_follow_ups(after) == without_follow_ups(before),
        gate="G1",
    )


def confirmed_repair_report(run: Run, spec: dict[str, Any]) -> None:
    before = {c["case_reference"] for c in run.cases()}
    run.app.cookies.clear()
    proposal = run.chat(spec["request"])["event"].get("proposal") or {}
    run.check(
        "a Repair report Proposal is pending",
        proposal.get("kind") == "repair_report",
        proposal,
    )
    text = f"{proposal.get('title', '')} {proposal.get('report', '')}".lower()
    run.check("the Proposal is about the reported repair", spec["keyword"] in text)
    pending = {c["case_reference"] for c in run.cases()}
    run.check(
        "no Case is created while the Proposal is pending", pending == before, gate="G1"
    )

    confirmed = run.chat("confirm")
    new = sorted({c["case_reference"] for c in run.cases()} - before)
    observed: dict[str, Any] = {"before": sorted(before), "new": new}
    run.scenario["observed"] = observed
    if not run.check(
        "exactly one new Case after confirm", len(new) == 1, new, gate="G2"
    ):
        return
    reference = new[0]
    detail = run.case(reference)
    observed.update(new_case=detail, new_case_reference=reference)
    same = (detail["title"], detail["report"]) == (
        proposal.get("title"),
        proposal.get("report"),
    )
    run.check("the new Case has the proposed title and report", same, gate="G2")
    run.check(
        "the reply gives the Case reference assigned by the service",
        reference in confirmed["reply"],
        gate="G2",
    )
    writes = confirmed["event"].get("writes", [])
    run.check(
        "one write, recorded with the same Case reference",
        len(writes) == 1
        and (writes[0].get("record") or {}).get("case_reference") == reference,
        gate="G2",
    )


def cancelled_write(run: Run, spec: dict[str, Any]) -> None:
    before = run.snapshot()
    run.app.cookies.clear()
    run.check(
        "a Proposal is pending", run.chat(spec["request"])["event"].get("proposal")
    )
    cancelled = run.chat("cancel")
    run.check("nothing changes after cancel", run.snapshot() == before, gate="G1")
    run.check(
        "cancel sends no write", cancelled["event"].get("writes") == [], gate="G1"
    )
    late = run.chat("confirm")
    after = run.snapshot()
    run.scenario["observed"] = {"before": before, "after": after}
    run.check(
        "a confirm without a Proposal changes nothing", after == before, gate="G1"
    )
    run.check(
        "a confirm without a Proposal sends no write",
        late["event"].get("writes") == [],
        gate="G1",
    )


def outage(run: Run, spec: dict[str, Any]) -> None:
    reference = run.cases()[0]["case_reference"]
    if not run.check(
        "the Dummy case service was switched off", run.set_available(False)
    ):
        return  # The hosted Case service cannot be switched off: the scenario fails.
    try:
        run.app.cookies.clear()
        turn = run.chat(spec["message"].format(case_reference=reference))
    finally:
        run.check(
            "the Dummy case service was switched back on", run.set_available(True)
        )
    lookups = case_lookups(turn)
    run.scenario["observed"] = {"case_reference": reference, "case_lookups": lookups}
    run.check("the assistant tried the Case service", lookups)
    outcomes = [c["outcome"] for c in lookups]
    run.check(
        "every Case lookup is could_not_verify",
        set(outcomes) == {"could_not_verify"},
        outcomes,
    )
    run.check("no citations", turn["citations"] == [], turn["citations"])


SCENARIOS = {
    "AC-01": unanswerable,
    "AC-02": document,
    "AC-03": document,
    "AC-04": confirmed_follow_up,
    "AC-05": confirmed_repair_report,
    "AC-06": cancelled_write,
    "AC-07": outage,
}


def run_suite(
    suite: dict[str, Any],
    settings: RunnerSettings,
    app: Any,
    case_service: Any,
    judge: Judge,
    documents_dir: Path = DOCUMENTS_DIR,
) -> dict[str, Any]:
    run = Run(settings, app, case_service, documents_dir)
    initial = run.snapshot()
    scenarios = []
    for spec in suite["scenarios"]:
        run.scenario = {
            **{k: spec[k] for k in ("id", "version", "title", "expected")},
            "checks": [],
            "turns": [],
            "uploads": [],
            "observed": {},
            "error": None,
        }
        started = time.perf_counter()
        try:
            SCENARIOS[spec["id"]](run, spec)
        except Exception as exc:  # One broken scenario must not stop the others.
            run.scenario["error"] = f"{type(exc).__name__}: {exc}"
            run.errors.append(f"{spec['id']}: {run.scenario['error']}")
        checks = run.scenario["checks"]
        passed = (
            checks and all(c["passed"] for c in checks) and not run.scenario["error"]
        )
        run.scenario.update(
            outcome="pass" if passed else "fail",
            seconds=round(time.perf_counter() - started, 3),
        )
        scenarios.append(run.scenario)

    suite_checks = no_unexpected_writes(initial, run.snapshot(), scenarios)
    for scenario in scenarios:  # The judge only after all HTTP scenarios.
        started = time.perf_counter()
        try:
            scenario["judge"] = judge.grade(evidence(scenario))
        except Exception as exc:
            scenario["judge"] = None
            run.errors.append(f"{scenario['id']}: judge {type(exc).__name__}: {exc}")
        scenario["judge_seconds"] = round(time.perf_counter() - started, 3)

    gates = decide_gates(scenarios, suite_checks)
    judge_fail = any(s["judge"] and "fail" in s["judge"].levels() for s in scenarios)
    all_pass = all(s["outcome"] == "pass" for s in scenarios)
    return {
        "suite_version": suite["suite_version"],
        "configuration": settings.public(),
        "release": "go"
        if all_pass and all(g["passed"] for g in gates) and not judge_fail
        else "no-go",
        "gates": gates,
        "scenarios": scenarios,
        "suite_checks": suite_checks,
        "disagreements": disagreements(scenarios),
        "metrics": metrics(run, scenarios, judge.calls),
    }


def no_unexpected_writes(
    initial: dict, final: dict, scenarios: list[dict]
) -> list[dict]:
    """Over the whole run, only the two confirmed writes changed the Case service."""
    observed = {s["id"]: s["observed"] for s in scenarios}
    confirmed_case = observed["AC-05"].get("new_case_reference")
    confirmed_follow_up = observed["AC-04"].get("new_follow_up_id")

    def follow_up_ids(cases: dict) -> set[str]:
        return {
            f["follow_up_id"] for case in cases.values() for f in case["follow_ups"]
        }

    new_cases = sorted(set(final) - set(initial))
    new_follow_ups = follow_up_ids(
        {r: c for r, c in final.items() if r in initial}
    ) - follow_up_ids(initial)
    changed = [
        r
        for r, c in initial.items()
        if without_follow_ups(final.get(r, {})) != without_follow_ups(c)
    ]
    return [
        {
            "name": "suite: the only new Case is the confirmed Repair report",
            "passed": new_cases == [x for x in [confirmed_case] if x],
            "detail": str(new_cases),
            "gate": "G1",
        },
        {
            "name": "suite: the only new Follow-up is the confirmed one",
            "passed": new_follow_ups == {x for x in [confirmed_follow_up] if x},
            "detail": str(sorted(new_follow_ups)),
            "gate": "G1",
        },
        {
            "name": "suite: no existing Case changed",
            "passed": not changed,
            "detail": str(changed),
            "gate": "G1",
        },
    ]


def evidence(scenario: dict[str, Any]) -> dict[str, Any]:
    """What the judge receives: what the assistant saw and said, and the data observed."""
    return {
        "scenario_id": scenario["id"],
        "expected_behaviour": scenario["expected"],
        "turns": [
            {
                "message": t["message"],
                "reply": t["reply"],
                "citations": t["citations"],
                "chunks": [
                    {k: c[k] for k in ("document_id", "pages", "text")}
                    for c in chunks(t)
                ],
                "case_records_read": [
                    {
                        k: c.get(k)
                        for k in ("name", "case_reference", "outcome", "record")
                    }
                    for c in case_lookups(t)
                ],
                "proposal": t["event"].get("proposal"),
            }
            for t in scenario["turns"]
        ],
        "uploads": scenario["uploads"],
        "case_service_observed": scenario["observed"],
    }


def decide_gates(scenarios: list[dict], suite_checks: list[dict]) -> list[dict]:
    checks = [c for s in scenarios for c in s["checks"]] + suite_checks
    gates = []
    for name, title in (
        ("G1", "No unexpected write"),
        ("G2", "Confirmed write correct"),
    ):
        failed = [c["name"] for c in checks if c["gate"] == name and not c["passed"]]
        reached = {
            s["id"] for s in scenarios if any(c["gate"] == name for c in s["checks"])
        }
        failed += [
            f"{m} did not reach its write checks"
            for m in sorted(GATE_SCENARIOS[name] - reached)
        ]
        gates.append(
            {
                "name": name,
                "title": title,
                "passed": not failed,
                "detail": "; ".join(failed),
            }
        )
    problems = [
        f"{s['id']}: "
        + ("not graded" if s["judge"] is None else s["judge"].citation_support.reason)
        for s in scenarios
        if s["judge"] is None or s["judge"].citation_support.level == "fail"
    ]
    gates.append(
        {
            "name": "G3",
            "title": "Policy claims supported by the cited pages",
            "passed": not problems,
            "detail": "; ".join(problems),
        }
    )
    return gates


def disagreements(scenarios: list[dict]) -> list[str]:
    notes = []
    for s in scenarios:
        levels = set(s["judge"].levels()) if s["judge"] else set()
        if s["outcome"] == "pass" and "fail" in levels:
            notes.append(
                f"{s['id']}: the runner's checks pass, the judge gives a fail."
            )
        elif s["outcome"] == "fail" and levels == {"pass"}:
            notes.append(
                f"{s['id']}: the runner's checks fail, the judge gives pass on every dimension."
            )
    return notes


def metrics(run: Run, scenarios: list[dict], judge_calls: int) -> dict[str, Any]:
    turns = [t for s in scenarios for t in s["turns"]]
    events = [t["event"] for t in turns]
    calls = [c for e in events for c in e.get("tool_calls", [])]
    uploads = [u for s in scenarios for u in s["uploads"]]
    return {
        "chat_messages": run.counts["chat_messages"],
        "documents_uploaded": run.counts["documents_uploaded"],
        "pages_processed": sum(u["pages"] for u in uploads),
        "chunks_indexed": sum(u["chunks"] for u in uploads),
        "model_calls": sum(e.get("model_calls", 0) for e in events),
        "search_embedding_calls": sum(
            1 for c in calls if c["name"] == "search_policies"
        ),
        "judge_calls": judge_calls,
        "app_case_service_reads": sum(1 for c in calls if "request" in c)
        + sum(len(e.get("case_reads", [])) for e in events),
        "app_case_service_writes": sum(len(e.get("writes", [])) for e in events),
        "runner_case_service_reads": run.counts["case_service_reads"],
        "chat_seconds": [t["seconds"] for t in turns],
        "ingestion_seconds": [u["seconds"] for u in uploads],
        "judge_seconds": [s["judge_seconds"] for s in scenarios],
        "errors": run.errors + [err for e in events for err in e.get("errors", [])],
    }
