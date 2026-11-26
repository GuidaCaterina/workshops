"""Run the Workshop 2 golden-set evaluation against the application prompt."""

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

DEFAULT_DATASET_PATH = Path(__file__).with_name("dataset.json")
Task = Callable[[str], Mapping[str, Any]]
Scorer = Callable[[Mapping[str, Any], Mapping[str, Any]], bool]


def run_evaluation(
    dataset_path: Path = DEFAULT_DATASET_PATH,
    *,
    task: Task,
    evaluators: Mapping[str, Mapping[str, Scorer]],
    prompt_version: str,
) -> dict[str, Any]:
    """Run a task and its evaluators over the fixed dataset."""
    dataset = load_dataset(dataset_path)
    cases: list[dict[str, Any]] = []
    aggregates = {dimension: _empty_aggregate() for dimension in evaluators}
    tag_aggregates: dict[str, dict[str, int | float]] = {}

    for case in dataset["cases"]:
        metadata = case["metadata"]
        case_id = metadata["case_id"]
        tag = metadata.get("tag", "unknown")
        dimension = dimension_for_case(case_id)
        aggregate = aggregates[dimension]
        aggregate["total"] += 1
        tag_aggregate = tag_aggregates.setdefault(
            tag,
            {"total": 0, "passed": 0, "contract_failures": 0},
        )
        tag_aggregate["total"] += 1
        task_result = task(case["input"]["text"])

        case_result: dict[str, Any] = {
            "case_id": case_id,
            "tag": tag,
            "dimension": dimension,
            "input": case["input"],
            "expected": case["output"],
            "raw_output": task_result.get("raw_output"),
        }
        if not task_result.get("contract_valid"):
            aggregate["contract_failures"] += 1
            tag_aggregate["contract_failures"] += 1
            case_result.update(
                {
                    "contract_valid": False,
                    "passed": False,
                    "errors": task_result.get("errors", []),
                }
            )
            cases.append(case_result)
            continue

        output = task_result["output"]
        evaluator_scores = {
            name: scorer(output, case["output"])
            for name, scorer in evaluators[dimension].items()
        }
        score_value = sum(evaluator_scores.values()) / len(evaluator_scores)
        passed = all(evaluator_scores.values())
        aggregate["score_sum"] += score_value
        aggregate["passed"] += int(passed)
        tag_aggregate["passed"] += int(passed)
        case_result.update(
            {
                "output": output,
                "contract_valid": True,
                "score": {
                    "score": score_value,
                    "passed": passed,
                    "evaluator_scores": evaluator_scores,
                },
                "passed": passed,
            }
        )
        cases.append(case_result)

    for aggregate in aggregates.values():
        aggregate["pass_rate"] = (
            aggregate["passed"] / aggregate["total"] if aggregate["total"] else 0.0
        )
        aggregate["mean_score"] = (
            aggregate["score_sum"] / aggregate["total"] if aggregate["total"] else 0.0
        )
        del aggregate["score_sum"]

    for aggregate in tag_aggregates.values():
        aggregate["pass_rate"] = aggregate["passed"] / aggregate["total"]

    return {
        "dataset_id": dataset["dataset_id"],
        "dataset_version": dataset["version"],
        "prompt_version": prompt_version,
        "aggregates": aggregates,
        "tag_aggregates": dict(sorted(tag_aggregates.items())),
        "passed": all(case["passed"] for case in cases),
        "cases": cases,
    }


def _empty_aggregate() -> dict[str, Any]:
    return {
        "total": 0,
        "passed": 0,
        "contract_failures": 0,
        "score_sum": 0.0,
    }


def load_dataset(path: Path) -> Mapping[str, Any]:
    """Read the shared local and Phoenix evaluation dataset format."""
    dataset = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(dataset, Mapping) or not isinstance(dataset.get("cases"), list):
        raise TypeError("The evaluation dataset must contain a 'cases' list.")
    return dataset


def dimension_for_case(case_id: str) -> str:
    """Select the evaluation dimension encoded by a golden-set case ID."""
    if case_id.startswith("extract-"):
        return "information_extraction"
    if case_id.startswith("urgency-"):
        return "urgency_assessment"
    raise ValueError(
        f"Cannot select an evaluation dimension for case '{case_id}'. "
        "Use an extract- or urgency- case ID."
    )
