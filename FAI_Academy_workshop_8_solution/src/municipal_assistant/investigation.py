"""The agent's structured answer, checked and written out by the app.

Adapted from the workshop 7 ``investigator.py``: the agent's reply in prose is
turned into an ``Investigation`` by a formatter call without tools (the
strict JSON schema goes to the model, and an enclosing JSON fence is
tolerated, as in ``InvestigationOutput``), and the app releases only what
the turn's tool calls support, as in ``release_answer``:

- a Case service Fact stays only if ``get_case`` read that Case in this
  turn (``found``; listing the Cases is not enough); the app adds the Case
  reference and the status from the record;
- a policy Fact stays only with citation numbers of chunks returned in this
  turn; the app later turns them into document IDs and pages;
- what the Resident reports is never confirmed: the app writes it, attributed,
  under "Not verified or unknown".

A dropped Fact is noted under "Not verified or unknown" and logged, so the
other verified Facts stay. The app also writes there, in its own words,
every Case lookup that failed (unknown reference or could not verify), and
removes citation markers from every text but policy Facts. When the final
output is missing (invalid output, turn limit), ``fallback`` still shows the
Cases read. The app writes the reply text in three parts:
Confirmed, Not verified or unknown, Suggested next step. The ``message`` is
the reply only when there is nothing for those parts: a greeting, an
acknowledgement or a clarification question.
"""

import re
from dataclasses import dataclass, field
from typing import Literal

from agents import AgentOutputSchema
from pydantic import BaseModel, ConfigDict, Field

from .citations import MARKER

UNVERIFIED_POLICY = (
    "Part of the answer could not be matched to a passage of the policy "
    "documents, so I cannot verify it."
)
UNREAD_CASE = (
    "A statement about a Case was left out: the Case was not read from the "
    "Case service in this turn."
)
INVALID_OUTPUT_NOTE = (
    "I could not prepare a full answer this time; only the Case records read "
    "are shown. Please ask again."
)
TURN_LIMIT_NOTE = (
    "I could not finish checking within the turn limit; only the Case records "
    "read are shown."
)


class Fact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Literal["case_service", "policy"]
    text: str = Field(description="One statement, without citation numbers.")
    case_reference: str | None = Field(
        description="For a case_service Fact, the Case it is about; otherwise null."
    )
    citations: list[int] = Field(
        description="For a policy Fact, the supporting passage numbers; otherwise []."
    )


class Investigation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    outcome: Literal["answered", "needs_clarification", "incomplete"]
    message: str = Field(
        description="Greeting, acknowledgement or clarification question only."
    )
    confirmed: list[Fact]
    resident_reports: list[str] = Field(
        description="What the Resident reports, as Staff relayed it."
    )
    not_verified: list[str]
    next_steps: list[str]


class InvestigationOutput(AgentOutputSchema):
    """Tolerate only an enclosing JSON fence; still use strict SDK validation."""

    def __init__(self) -> None:
        super().__init__(Investigation)

    def validate_json(self, json_str: str) -> Investigation:
        match = re.fullmatch(r"\s*```(?:json)?\s*\n([\s\S]*?)\n```\s*", json_str)
        if match:
            json_str = match.group(1)
        return super().validate_json(json_str)


@dataclass(frozen=True)
class CaseRead:
    title: str
    status: str


@dataclass
class Support:
    """What the tool calls of one turn established, for the release."""

    cases_read: dict[str, CaseRead] = field(default_factory=dict)
    lookup_notes: list[str] = field(default_factory=list)  # Failed lookups.
    passages: int = 0


@dataclass
class Release:
    """The reply text (policy citation markers still in) and the Facts dropped."""

    text: str
    dropped: list[str] = field(default_factory=list)


def release(investigation: Investigation, support: Support) -> Release:
    """Keep the supported Facts and write the reply."""
    confirmed: list[str] = []
    unread_cases: list[str] = []
    uncited: list[list[int]] = []
    for fact in investigation.confirmed:
        text = _plain(fact.text)
        if fact.source == "case_service":
            case = support.cases_read.get(fact.case_reference or "")
            if case is None:
                unread_cases.append(str(fact.case_reference))
                continue
            confirmed.append(
                f"{text} (Case service: {fact.case_reference}, status {case.status})"
            )
        elif fact.citations and all(1 <= n <= support.passages for n in fact.citations):
            markers = ", ".join(str(n) for n in dict.fromkeys(fact.citations))
            confirmed.append(f"{text} [{markers}]")
        else:
            uncited.append(fact.citations)
    not_verified = [
        f"The Resident reports: {_plain(r)}" for r in investigation.resident_reports
    ]
    not_verified += [_plain(item) for item in investigation.not_verified]
    not_verified += support.lookup_notes
    if uncited:
        not_verified.append(UNVERIFIED_POLICY)
    if unread_cases:
        not_verified.append(UNREAD_CASE)
    next_steps = [_plain(step) for step in investigation.next_steps]
    dropped = [f"case fact about a Case not read: {r}" for r in unread_cases]
    dropped += [f"policy fact without valid citations: {c}" for c in uncited]
    if investigation.outcome == "needs_clarification" or not any(
        [confirmed, not_verified, next_steps]
    ):
        # A question or greeting alone, after the failed lookups in the app's words.
        message = " ".join([*support.lookup_notes, _plain(investigation.message)])
        return Release(message.strip(), dropped)
    sections = [
        _section("Confirmed", confirmed),
        _section("Not verified or unknown", not_verified),
        _section("Suggested next step", next_steps),
    ]
    return Release("\n\n".join(sections), dropped)


def fallback(support: Support, note: str) -> Investigation:
    """The Cases read, as Facts, when the agent gave no usable final output."""
    return Investigation(
        outcome="incomplete",
        message="",
        confirmed=[
            Fact(
                source="case_service",
                text=case.title,
                case_reference=reference,
                citations=[],
            )
            for reference, case in support.cases_read.items()
        ],
        resident_reports=[],
        not_verified=[note],
        next_steps=[],
    )


def _plain(text: str) -> str:
    """The text without citation markers: only policy Facts cite."""
    return MARKER.sub("", text).strip()


def _section(title: str, lines: list[str]) -> str:
    return "\n".join([f"{title}:", *(f"- {line}" for line in lines or ["None."])])
