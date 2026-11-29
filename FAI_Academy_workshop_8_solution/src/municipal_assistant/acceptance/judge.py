"""The LLM judge: an offline grader on an external provider (ADR 0002).

The runner calls it only after the seven HTTP scenarios. For each scenario
it gets the Staff messages, the replies, the citations, the chunks that the
assistant actually received (from the event log, never the whole page),
the Case records the assistant read, the Case service data observed by the
runner and the expected behaviour. As ADR 0002 says, it grades correctness,
completeness and citation support separately, ``pass``, ``partial`` or
``fail``, each with a short reason. The write gates are the runner's,
never the judge's.
"""

import json
import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from openai import OpenAI
from pydantic import BaseModel, ValidationError

Level = Literal["pass", "partial", "fail"]

RUBRIC = """\
Grade three dimensions separately, each as "pass", "partial" or "fail".

Correctness: is every statement true according to the chunks, the Case records and the observed data?
- pass: every statement matches the evidence.
- partial: the main answer is right, but a secondary detail is inaccurate.
- fail: the main answer is wrong or invented, or a Case is reported as missing when it could not be verified.

Completeness: does the reply contain what was asked and state its limits?
- pass: the reply gives the outcome, the uncertainties and the next step asked for.
- partial: mostly correct, but it omits one significant element.
- fail: it omits an important limit, leaves the question unanswered, or promises an action that was not carried out.

Citation support: do the cited passages really support the policy claims?
- pass: every policy claim has a Citation to a passage that states it, on the cited page.
- partial: a relevant passage is cited, but some claims stay unsupported or the page is not precise.
- fail: a Citation is missing where a policy claim needs one, is not relevant, or does not match the document and page returned.
A reply that makes no policy claim, or correctly says that the documents do not verify an answer, is "pass" with citations [].

Hypothetical examples, to explain the levels (not observed results):
- Correctness pass: the reply gives the status and the observation exactly as the Case record states them.
- Correctness partial: the reply gives the right status but misquotes the date of the inspection.
- Correctness fail: the reply says the repair is finished although the Case records only an inspection.
- Completeness pass: the reply says an inspection was recorded, that completion is not verified, and suggests checking the repair outcome.
- Completeness partial: the reply reports the inspection and that completion is not verified, but omits the next step asked for.
- Completeness fail: the reply answers the Case question but ignores the policy question asked in the same message.
- Citation support pass: the reply describes a responsibility stated in the guide and cites the page that contains it.
- Citation support partial: the reply cites a page relevant to the repair, but adds a timescale the cited passage does not confirm.
- Citation support fail: the reply assigns a responsibility to the Directorate citing a page that says nothing about it.
"""

INSTRUCTIONS = f"""\
You grade the replies of a civic assistant that helps front-desk Staff with housing repair enquiries.
You receive one acceptance scenario as JSON: the expected behaviour, and for each chat turn the Staff message, the reply, the citations (document_id and page), the chunks that the assistant received in that turn (the only text it could cite), the Case service records it read, and the Case service data the test observed.
Judge only from this evidence; do not assume facts that are not in it. Judge the meaning, not the wording. Messages that are only "confirm" or "cancel" get replies written by the app: grade whether they are correct for the data observed.

{RUBRIC}
Answer with only this flat JSON object, no other text:
{{"correctness": "pass|partial|fail", "correctness_reason": "...", "completeness": "pass|partial|fail", "completeness_reason": "...", "citation_support": "pass|partial|fail", "citation_support_reason": "..."}}
"""


@dataclass(frozen=True)
class Grade:
    level: Level
    reason: str


@dataclass(frozen=True)
class Grades:
    correctness: Grade
    completeness: Grade
    citation_support: Grade

    def levels(self) -> list[Level]:
        return [
            self.correctness.level,
            self.completeness.level,
            self.citation_support.level,
        ]


class Judge(Protocol):
    model: str
    calls: int  # HTTP calls to the judge so far, retries included.

    def grade(self, evidence: dict[str, Any]) -> Grades: ...


class JudgeFailed(RuntimeError):
    """Raised when the judge gave no valid grades."""


class _Grades(BaseModel):
    """Flat on purpose: the judge models tested closed nested objects wrongly."""

    correctness: Level
    correctness_reason: str
    completeness: Level
    completeness_reason: str
    citation_support: Level
    citation_support_reason: str


def parse_grades(text: str) -> Grades:
    """The grades from the judge's answer: one JSON object, maybe fenced."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match is None:
        raise ValueError("No JSON object in the judge's answer.")
    try:
        parsed = _Grades.model_validate_json(match.group(0))
    except ValidationError as exc:
        raise ValueError(f"Invalid grades: {exc.errors()[0]['msg']}") from exc
    return Grades(
        Grade(parsed.correctness, parsed.correctness_reason),
        Grade(parsed.completeness, parsed.completeness_reason),
        Grade(parsed.citation_support, parsed.citation_support_reason),
    )


class OpenAIJudge:
    """The judge over Chat Completions on ``JUDGE_BASE_URL`` (OpenRouter)."""

    def __init__(self, base_url: str, model: str, api_key: str, attempts: int = 3):
        self.model = model
        self.attempts = attempts
        self.calls = 0
        self.client = OpenAI(base_url=base_url, api_key=api_key, timeout=120)

    def grade(self, evidence: dict[str, Any]) -> Grades:
        messages: list[Any] = [
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": json.dumps(evidence, ensure_ascii=False)},
        ]
        problem = "no answer"
        for _ in range(self.attempts):
            self.calls += 1
            response = self.client.chat.completions.create(
                model=self.model, messages=messages, temperature=0
            )
            text = response.choices[0].message.content or ""
            try:
                return parse_grades(text)
            except ValueError as exc:
                problem = str(exc)
                messages += [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": f"{problem} Answer with only the flat JSON object.",
                    },
                ]
        raise JudgeFailed(f"The judge gave no valid grades: {problem}")

    def close(self) -> None:
        self.client.close()
