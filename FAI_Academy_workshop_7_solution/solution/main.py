"""One-shot CLI: supply a complete request, inspect the answer and recorded actions."""

import argparse
import asyncio
import json
import math
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from agents import MaxTurnsExceeded, set_tracing_disabled
from dotenv import load_dotenv
from openai import APITimeoutError, AsyncOpenAI

from investigator import Investigation, build_agent, release_answer, run_investigation
from municipal_tools import BudgetExceeded, InvestigationContext


async def run(args: argparse.Namespace) -> int:
    async with httpx.AsyncClient(
        base_url=args.api_url.rstrip("/"),
        timeout=args.request_timeout,
        follow_redirects=False,
    ) as municipal:
        if args.check_api:
            try:
                health = await municipal.get("/health")
                health.raise_for_status()
                cases = await municipal.get("/cases")
                cases.raise_for_status()
                data = cases.json()["data"]["cases"]
                print(
                    json.dumps(
                        {
                            **health.json(),
                            "case_count": len(data),
                            "services": sorted({case["service"] for case in data}),
                        }
                    )
                )
                return 0
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                print(
                    "Municipal API unavailable or incompatible. Check its URL and /docs.",
                    file=sys.stderr,
                )
                return 2

        key = os.getenv("OPENAI_API_KEY")
        if not key or key.startswith("sk-or-replace"):
            print(
                "OPENAI_API_KEY is required. No investigation was run.", file=sys.stderr
            )
            return 2
        if not args.model or not args.model.strip():
            print(
                "Select a model with --model or MODEL_NAME. There is no default model.",
                file=sys.stderr,
            )
            return 2
        output = args.output_dir or (
            Path("runs")
            / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
        )
        try:
            output.mkdir(parents=True, exist_ok=False)
        except FileExistsError:
            print(
                "Output directory already exists; choose a new path to preserve prior evidence.",
                file=sys.stderr,
            )
            return 2
        state = InvestigationContext(
            municipal,
            output / "events.jsonl",
            max_tool_calls=args.max_tool_calls,
            max_model_calls=args.max_model_calls,
            max_delegations=args.max_delegations,
            question=args.question,
        )
        state.record(
            "request_started",
            question=args.question,
            mode=args.mode,
            model=args.model,
            provider=args.provider or "automatic",
            limits={
                k: getattr(args, k)
                for k in [
                    "max_turns",
                    "specialist_turns",
                    "max_tool_calls",
                    "max_model_calls",
                    "max_delegations",
                    "deadline",
                    "request_timeout",
                ]
            },
        )
        termination = "completed"
        error_type = None
        error_detail = None
        error_http_status = None
        # Do not send synthetic case conversations to the SDK's default hosted trace exporter.
        # Local application records remain enabled. No private reasoning is requested or logged.
        set_tracing_disabled(True)
        try:
            async with AsyncOpenAI(
                api_key=key,
                base_url=os.getenv("OPENAI_BASE_URL", "https://openrouter.ai/api/v1"),
                timeout=args.request_timeout,
                max_retries=0,
            ) as model:
                agent = build_agent(
                    model,
                    args.mode,
                    args.specialist_turns,
                    model_name=args.model,
                    provider=args.provider,
                )
                async with asyncio.timeout(args.deadline):
                    result = await run_investigation(
                        agent,
                        args.question,
                        state,
                        args.max_turns,
                    )
                draft = Investigation.model_validate(result.final_output)
                state.record("draft_returned", answer=draft.model_dump())
                answer = release_answer(draft, state)
        except Exception as exc:
            error_type = type(exc).__name__
            # Synthetic workshop diagnostics only: redact the credential even if
            # an upstream error happens to echo it, and bound retained error text.
            if state.provider_error:
                error_type = state.provider_error["type"]
                error_detail = state.provider_error["message"].replace(
                    key, "[REDACTED]"
                )
                error_http_status = state.provider_error["http_status"]
            else:
                error_detail = str(exc).replace(key, "[REDACTED]")[:4000]
                error_http_status = getattr(exc, "status_code", None)
            termination = state.stop_reason or (
                "timeout"
                if isinstance(exc, (TimeoutError, APITimeoutError))
                else "turn_limit"
                if isinstance(exc, MaxTurnsExceeded)
                else "budget_limit"
                if isinstance(exc, BudgetExceeded)
                else "error"
            )
            state.record(
                "request_failed",
                termination=termination,
                error_type=error_type,
                error_detail=error_detail,
                http_status=error_http_status,
            )
            answer = Investigation(
                outcome="incomplete",
                summary="Investigation stopped before a verified response was available.",
                facts=[],
                missing_information=[f"Execution ended: {termination} ({error_type})."],
                next_steps=[
                    "Ask the employee to review the available records; do not assume completion."
                ],
            )
        report = {
            "mode": args.mode,
            "model": args.model,
            "provider": args.provider or "automatic",
            "question": args.question,
            "termination": termination,
            "error_type": error_type,
            "error_detail": error_detail,
            "error_http_status": error_http_status,
            "answer": answer.model_dump(),
            "http_calls": state.tool_calls,
            "tool_requests": state.tool_requests,
            "format_repairs": state.format_repairs,
            "delegation_requests": state.delegation_requests,
            "model_calls_started": state.model_calls,
            "model_responses_received": len(state.usage),
            "delegations": state.delegations,
            "returned_usage": {
                name: sum(row[name] for row in state.usage)
                for name in ["input_tokens", "output_tokens", "total_tokens"]
            },
            "usage_complete": state.model_calls == len(state.usage),
            "cost": None,
            "cost_note": "Not measured. Missing or cancelled provider usage is not zero cost.",
        }
        state.record(
            "request_finished", termination=termination, outcome=answer.outcome
        )
        (output / "result.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(answer.model_dump_json(indent=2))
        print(f"Execution evidence: {output.resolve()}", file=sys.stderr)
        return 1 if termination != "completed" or answer.outcome == "incomplete" else 0


def main() -> None:
    load_dotenv(Path(__file__).with_name(".env"))
    parser = argparse.ArgumentParser(
        description="Latentia municipal case investigation (instructor reference)"
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--check-api",
        action="store_true",
        help="Check HTTP connectivity without model credentials",
    )
    action.add_argument(
        "--question",
        help="Complete employee request; resubmit with details after clarification",
    )
    parser.add_argument(
        "--api-url", default=os.getenv("MUNICIPAL_API_URL", "http://127.0.0.1:8000")
    )
    parser.add_argument("--mode", choices=["single", "supervisor"], default="single")
    parser.add_argument(
        "--model",
        default=os.getenv("MODEL_NAME"),
        help="Required model ID, unless MODEL_NAME is set",
    )
    parser.add_argument(
        "--provider",
        default=os.getenv("MODEL_PROVIDER", ""),
        help="Optional OpenRouter provider; blank permits automatic routing",
    )
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--max-turns", type=int, default=8)
    parser.add_argument("--specialist-turns", type=int, default=6)
    parser.add_argument("--max-tool-calls", type=int, default=14)
    parser.add_argument("--max-model-calls", type=int, default=20)
    parser.add_argument("--max-delegations", type=int, default=3)
    parser.add_argument("--deadline", type=float, default=90)
    parser.add_argument("--request-timeout", type=float, default=20)
    args = parser.parse_args()
    for name in [
        "max_turns",
        "specialist_turns",
        "max_tool_calls",
        "max_model_calls",
        "max_delegations",
        "deadline",
        "request_timeout",
    ]:
        value = getattr(args, name)
        if value <= 0 or not math.isfinite(value):
            parser.error(f"--{name.replace('_', '-')} must be positive and finite")
    if args.question is not None and not args.question.strip():
        parser.error("--question cannot be empty")
    try:
        parsed_url = urlsplit(args.api_url)
        _ = parsed_url.port
        url = httpx.URL(args.api_url)
    except (ValueError, httpx.InvalidURL):
        parser.error("--api-url is malformed")
    if (
        url.scheme not in ("http", "https")
        or not url.host
        or url.userinfo
        or url.query
        or url.fragment
    ):
        parser.error(
            "--api-url must be an HTTP(S) base URL without credentials, query or fragment"
        )
    try:
        code = asyncio.run(run(args))
    except KeyboardInterrupt:
        print(
            "Interrupted; any completed events remain in the run directory.",
            file=sys.stderr,
        )
        code = 130
    except (OSError, ValueError) as exc:
        print(
            f"Unable to start the application ({type(exc).__name__}).", file=sys.stderr
        )
        code = 2
    raise SystemExit(code)


if __name__ == "__main__":
    main()
