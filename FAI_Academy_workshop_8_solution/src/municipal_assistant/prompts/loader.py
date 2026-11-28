"""Location-independent prompt loading, as in workshops 1-6."""

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent


def load_prompt(name: str) -> str:
    """Load the UTF-8 prompt ``prompts/<name>.txt`` without depending on the working directory."""
    return (PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()
