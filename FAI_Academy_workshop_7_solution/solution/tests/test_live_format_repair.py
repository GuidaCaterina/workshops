"""Real-inference probes of the bounded recovery path, not normal-prompt benchmarks."""

import asyncio
import json
import os
from pathlib import Path

import httpx
import pytest
from agents import ModelBehaviorError, set_tracing_disabled
from dotenv import load_dotenv
from openai import AsyncOpenAI

from investigator import build_agent, run_investigation
from municipal_tools import InvestigationContext

ROOT = Path(__file__).resolve().parents[1]
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        os.getenv("LIVE_MODEL_TESTS") != "1",
        reason="Real inference requires paid opt-in",
    ),
]


@pytest.mark.parametrize("turn_cap", [1, 2])
def test_real_format_repair_stays_within_turn_cap(api_url, tmp_path, turn_cap):
    load_dotenv(ROOT / ".env")
    set_tracing_disabled(True)

    async def exercise():
        async with (
            httpx.AsyncClient(base_url=api_url, timeout=3) as municipal,
            AsyncOpenAI(
                api_key=os.environ["OPENAI_API_KEY"],
                base_url="https://openrouter.ai/api/v1",
                max_retries=0,
                timeout=20,
            ) as client,
        ):
            state = InvestigationContext(
                municipal,
                tmp_path / "events.jsonl",
                max_model_calls=turn_cap,
                question="Someone missed a repair visit yesterday. Can you check it?",
            )
            agent = build_agent(
                client,
                "single",
                6,
                model_name="qwen/qwen3.6-35b-a3b",
                provider="darkbloom",
            )
            # Deliberate probe of a real provider's unenforced output schema.
            # No canned response is supplied. This is not the production instruction.
            agent.instructions = (
                "The employee did not supply a case reference. Do not call tools. "
                "Reply in one ordinary English sentence asking for the exact repair case reference. "
                "Do not use JSON or Markdown."
            )
            async with asyncio.timeout(45):
                if turn_cap == 1:
                    with pytest.raises(ModelBehaviorError):
                        await run_investigation(agent, state.question, state, turn_cap)
                    assert state.format_repairs == 0
                    assert state.stop_reason == "invalid_output"
                    assert state.model_calls == 1
                else:
                    result = await run_investigation(
                        agent, state.question, state, turn_cap
                    )
                    assert result.final_output.outcome == "needs_clarification"
                    assert result.final_output.facts == []
                    assert state.format_repairs == 1
                    assert state.model_calls == 2
                    (tmp_path / "answer.json").write_text(
                        result.final_output.model_dump_json(indent=2)
                    )
            assert state.tool_calls == 0
            (tmp_path / "counts.json").write_text(
                json.dumps(
                    {
                        "model_calls": state.model_calls,
                        "format_repairs": state.format_repairs,
                        "turn_cap": turn_cap,
                        "stop_reason": state.stop_reason,
                    },
                    indent=2,
                )
            )

    asyncio.run(exercise())
