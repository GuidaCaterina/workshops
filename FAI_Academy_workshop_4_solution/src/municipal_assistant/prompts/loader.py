"""Location-independent prompt loading and triage stage rendering."""

import json
from pathlib import Path
from string import Template

from ..config import (
    ANSWER_PROMPT,
    CLASSIFICATION_PROMPT,
    EXTRACTION_PROMPT,
    ROUTING_PROMPT,
)
from ..triage import (
    CANONICAL_DETAIL_ALIASES,
    OPTIONAL,
    REQUIRED,
    Category,
    category_extraction_model,
)

CLASSIFICATION_LABELS = (*Category.__args__, "multiple")

PROMPTS_DIR = Path(__file__).resolve().parent


def load_prompt(name: str) -> str:
    """Load a named UTF-8 prompt without depending on the working directory."""
    return (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()


def stage_instructions(stage: str, *, category: Category | None = None) -> str:
    if stage == "routing":
        return load_prompt(ROUTING_PROMPT)
    if stage == "classification":
        return Template(load_prompt(CLASSIFICATION_PROMPT)).substitute(
            categories=", ".join(CLASSIFICATION_LABELS)
        )
    if stage == "answer":
        return load_prompt(ANSWER_PROMPT)
    if stage == "extraction":
        assert category is not None
        aliases = CANONICAL_DETAIL_ALIASES.get(category, {})
        catalogue = {
            "category": category,
            "required": [name for name, _ in REQUIRED.get(category, ())],
            "optional": OPTIONAL.get(category, ()),
            "canonical_values": {
                name: sorted(set(values.values())) for name, values in aliases.items()
            },
        }
        return Template(load_prompt(EXTRACTION_PROMPT)).substitute(
            catalogue=json.dumps(catalogue, separators=(",", ":")),
            contract=json.dumps(
                category_extraction_model(category).model_json_schema(),
                separators=(",", ":"),
            ),
        )
    raise ValueError(f"Unknown model stage: {stage}")
