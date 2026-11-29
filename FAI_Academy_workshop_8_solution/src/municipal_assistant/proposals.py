"""Proposals, and the one write that a Confirmation sends.

The agent has no write tool. Its ``propose_*`` tools only validate the
fields against the Case service contract and leave a ``Proposal`` in the
turn; the app keeps it in the chat session as structured data (the
principle of the workshops 4-6 ``ConversationState``), shows it with
``describe`` and, on ``confirm``, sends exactly those fields with
``execute``. The model never rebuilds them.

``execute`` sends one write and never retries it. When the service gives no
usable answer (a timeout, a broken connection, a malformed body), it re-reads
the service, comparing with what it read just before the write, and reports
the write as saved, not saved or uncertain: never uncertain as saved or as
not saved.
"""

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .cases import CaseLookup, CaseService, CaseWrite

ASK_TO_CONFIRM = (
    "Nothing has been saved yet. Reply confirm to save it, or cancel to discard it."
)
FOLLOW_UP_LIMITS = (
    "A Follow-up does not change the Case, book a visit or contact the Resident."
)


class RepairReport(BaseModel):
    """A new Case, as ``POST /cases`` accepts it."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", frozen=True)
    kind: Literal["repair_report"] = "repair_report"
    title: str = Field(min_length=1, max_length=120)
    report: str = Field(min_length=1, max_length=2000)


class FollowUp(BaseModel):
    """A note for an existing Case, as ``POST /cases/{ref}/follow-ups`` accepts it."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid", frozen=True)
    kind: Literal["follow_up"] = "follow_up"
    case_reference: str = Field(min_length=1)
    note: str = Field(min_length=1, max_length=1000)


Proposal = RepairReport | FollowUp


def describe(proposal: Proposal) -> str:
    """The exact fields that ``confirm`` would save, written by the app."""
    if isinstance(proposal, RepairReport):
        return "\n".join(
            [
                "Proposal: a new Repair report, which creates a new Case.",
                f"- Title: {proposal.title}",
                f"- Report: {proposal.report}",
                "",
                ASK_TO_CONFIRM,
            ]
        )
    return "\n".join(
        [
            "Proposal: a Follow-up for the repairs team on an existing Case.",
            f"- Case reference: {proposal.case_reference}",
            f"- Note: {proposal.note}",
            "",
            f"{FOLLOW_UP_LIMITS} {ASK_TO_CONFIRM}",
        ]
    )


@dataclass
class Execution:
    """The reply to ``confirm`` and the Case service calls behind it, for the log.

    ``sent`` is false only when nothing reached the service, so the Proposal
    can stay pending for another ``confirm``.
    """

    reply: str = ""
    sent: bool = True
    writes: list[dict[str, Any]] = field(default_factory=list)
    reads: list[dict[str, Any]] = field(default_factory=list)

    def read(self, lookup: CaseLookup) -> CaseLookup:
        self.reads.append(asdict(lookup))
        return lookup

    def write(self, write: CaseWrite) -> CaseWrite:
        self.writes.append(asdict(write))
        self.sent = write.outcome != "not_sent"
        return write


async def execute(proposal: Proposal, cases: CaseService) -> Execution:
    """Send the confirmed Proposal once and report what the service saved."""
    if isinstance(proposal, RepairReport):
        return await _create_case(proposal, cases)
    return await _add_follow_up(proposal, cases)


async def _create_case(proposal: RepairReport, cases: CaseService) -> Execution:
    execution = Execution()
    before = execution.read(await cases.list_cases())
    write = execution.write(await cases.create_case(proposal.title, proposal.report))
    if write.outcome == "saved":
        reference = write.record["case_reference"]
        execution.reply = f"Saved: the Case service created the Case {reference}."
    else:
        execution.reply = await _unsaved_reply(
            "the Repair report",
            "the new Case is",
            write,
            lambda: _find_new_case(proposal, cases, before, execution),
        )
    return execution


async def _add_follow_up(proposal: FollowUp, cases: CaseService) -> Execution:
    execution = Execution()
    reference = proposal.case_reference
    before = execution.read(await cases.get_case(reference))
    write = execution.write(await cases.add_follow_up(reference, proposal.note))
    if write.outcome == "saved":
        execution.reply = (
            f"Saved: the Follow-up {write.record['follow_up_id']} was added to "
            f"the Case {reference}. {FOLLOW_UP_LIMITS}"
        )
    else:

        async def recheck() -> Recheck:
            after = execution.read(await cases.get_case(reference))
            return _new_follow_up(proposal, before, after)

        execution.reply = await _unsaved_reply(
            f"the Follow-up on the Case {reference}",
            "the Follow-up ID is",
            write,
            recheck,
        )
    return execution


Recheck = str | None
"""What a re-read found: the new record's ID, "" for none, None for unknown."""


async def _find_new_case(
    proposal: RepairReport, cases: CaseService, before: CaseLookup, execution: Execution
) -> Recheck:
    """The new Case with the Proposal's title and report."""
    after = execution.read(await cases.list_cases())
    if before.outcome != "found" or after.outcome != "found":
        return None
    known = {case["case_reference"] for case in before.record}
    matches: list[str] = []
    for case in after.record:
        reference = case["case_reference"]
        if reference in known:
            continue
        detail = execution.read(await cases.get_case(reference))
        if detail.outcome != "found":
            return None
        record = detail.record
        if (record.get("title"), record.get("report")) == (
            proposal.title,
            proposal.report,
        ):
            matches.append(reference)
    return _single(matches)


def _new_follow_up(
    proposal: FollowUp, before: CaseLookup, after: CaseLookup
) -> Recheck:
    """The new Follow-up with the Proposal's note."""
    if before.outcome != "found" or after.outcome != "found":
        return None
    known = {f.get("follow_up_id") for f in before.record.get("follow_ups", [])}
    return _single(
        [
            str(f.get("follow_up_id"))
            for f in after.record.get("follow_ups", [])
            if f.get("follow_up_id") not in known and f.get("note") == proposal.note
        ]
    )


def _single(matches: list[str]) -> Recheck:
    """Two matches cannot tell which record is this write's."""
    if len(matches) > 1:
        return None
    return matches[0] if matches else ""


_NO_ANSWER = (
    "The Case service gave no usable answer in time, so the write was not repeated."
)
_TRY_AGAIN = "Ask me to prepare it again if it is still needed."


async def _unsaved_reply(
    what: str,
    found_label: str,
    write: CaseWrite,
    recheck: Callable[[], Awaitable[Recheck]],
) -> str:
    if write.outcome == "refused":
        return (
            f"Not saved: the Case service refused {what} (HTTP {write.http_status}). "
            f"{_TRY_AGAIN}"
        )
    if write.outcome == "not_sent":
        return (
            f"Not saved: the Case service could not be reached, so {what} was not "
            "sent. The Proposal is still pending: reply confirm to send it, or "
            "cancel to discard it."
        )
    found = await recheck()
    if found is None:
        return (
            f"{_NO_ANSWER} I could not verify whether {what} was saved: it may or "
            "may not have been. Please check the Case service before preparing it "
            "again."
        )
    if found:
        return (
            f"{_NO_ANSWER} Re-reading the Case service shows that it saved {what}: "
            f"{found_label} {found}."
        )
    return (
        f"{_NO_ANSWER} Re-reading the Case service shows that {what} was not "
        f"saved. {_TRY_AGAIN}"
    )
