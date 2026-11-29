"""The versioned definitions of the seven acceptance scenarios.

They live in ``acceptance/cases/v<version>.json`` as data: messages, the
PDFs to upload, what must be observed and the behaviour the judge expects.
A result names the suite version and each scenario's version, so it can be
traced back to the definition it ran.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import PROJECT_ROOT

SUITE_PATH = PROJECT_ROOT / "acceptance" / "cases" / "v1.json"
SCENARIO_IDS = [f"AC-0{n}" for n in range(1, 8)]


@dataclass(frozen=True)
class Suite:
    version: str
    scenarios: list[dict[str, Any]]

    def scenario(self, scenario_id: str) -> dict[str, Any]:
        return next(s for s in self.scenarios if s["id"] == scenario_id)


def load_suite(path: Path = SUITE_PATH) -> Suite:
    data = json.loads(path.read_text(encoding="utf-8"))
    suite = Suite(str(data["suite_version"]), data["scenarios"])
    ids = [scenario["id"] for scenario in suite.scenarios]
    if ids != SCENARIO_IDS:
        raise ValueError(f"The suite must define {SCENARIO_IDS} in order, not {ids}.")
    return suite
