"""Bounded, request-scoped HTTP tools for the immutable municipal snapshot."""

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

import httpx
from agents import function_tool
from agents.tool_context import ToolContext

Service = Literal["repairs", "waste"]
Area = Literal["North Valley", "Central", "East Ridge"]
SERVICE_BY_AGENT = {"Housing repairs": "repairs", "Waste collections": "waste"}


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class InvestigationContext:
    client: httpx.AsyncClient
    events_path: Path
    max_tool_calls: int = 14
    max_model_calls: int = 20
    max_delegations: int = 3
    question: str = ""
    tool_calls: int = 0
    tool_requests: int = 0
    model_calls: int = 0
    delegations: int = 0
    delegation_requests: int = 0
    format_repairs: int = 0
    stop_reason: str | None = None
    provider_error: dict[str, Any] | None = None
    started: float = field(default_factory=time.monotonic)
    evidence: dict[str, dict[str, Any]] = field(default_factory=dict)
    used_evidence: dict[str, set[str]] = field(default_factory=dict)
    required_failures: set[str] = field(default_factory=set)
    usage: list[dict[str, int]] = field(default_factory=list)
    agent_calls: dict[str, int] = field(default_factory=dict)
    last_outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    cache: dict[str, str] = field(default_factory=dict)
    repeats: dict[tuple[str, str], int] = field(default_factory=dict)
    http_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    delegation_results: dict[str, str] = field(default_factory=dict)
    active_services: set[str] = field(default_factory=set)

    def record(self, event: str, **fields: Any) -> None:
        row = {
            "event": event,
            "elapsed_seconds": round(time.monotonic() - self.started, 4),
            **fields,
        }
        with self.events_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")

    def stop(self, reason: str, message: str) -> None:
        # Latch the application reason before the SDK can wrap this exception.
        self.stop_reason = self.stop_reason or reason
        self.record("execution_stopped", reason=reason, message=message)
        raise BudgetExceeded(message)

    async def get(
        self,
        path: str,
        params: dict[str, str] | None = None,
        *,
        required: bool = True,
        scope: str = "Case investigator",
        rejection: tuple[str, str] | None = None,
    ) -> str:
        if self.tool_requests >= self.max_tool_calls:
            self.stop("budget_limit", "Municipal tool-request budget exhausted")
        self.tool_requests += 1
        if rejection:
            status, message = rejection
            self.record(
                "tool_rejected",
                agent=scope,
                path=path,
                params=params or {},
                status=status,
                message=message,
            )
            return json.dumps(
                {
                    "status": status,
                    "message": message,
                    "evidence_id": None,
                    "retryable": False,
                }
            )
        key = path + json.dumps(params or {}, sort_keys=True)
        # The API is a fixed snapshot. Coalesce concurrent duplicate reads and
        # retain failures too; a second HTTP request cannot produce new evidence.
        async with self.http_lock:
            if key in self.cache:
                evidence_id = self.cache[key]
                repeat_key = (scope, key)
                self.repeats[repeat_key] = self.repeats.get(repeat_key, 0) + 1
                if self.repeats[repeat_key] > 1:
                    self.stop("no_progress", "Repeated lookup supplied no new evidence")
                self.used_evidence.setdefault(scope, set()).add(evidence_id)
                self.record(
                    "tool_cache_hit",
                    agent=scope,
                    evidence_id=evidence_id,
                    path=path,
                    params=params or {},
                )
                return json.dumps(
                    {
                        "evidence_id": evidence_id,
                        **self.evidence[evidence_id]["response"],
                        "cached": True,
                        "instruction": "Use this existing observation; do not repeat the lookup.",
                    },
                    ensure_ascii=False,
                )
            self.tool_calls += 1
            evidence_id = f"E{self.tool_calls}"
            self.record(
                "http_started",
                agent=scope,
                evidence_id=evidence_id,
                path=path,
                params=params or {},
            )
            started = time.monotonic()
            status = None
            try:
                response = await self.client.get(path, params=params)
                status = response.status_code
                body = response.json()
                if not isinstance(body, dict):
                    raise ValueError("Expected a JSON object")
                if status == 200 and (body.get("status") != "ok" or "data" not in body):
                    raise ValueError("Invalid success envelope")
                if status != 200:
                    body = {
                        "status": body.get("status", "unavailable"),
                        "message": body.get("message", "Municipal lookup failed."),
                        "retryable": bool(body.get("retryable", False)),
                    }
            except (httpx.HTTPError, ValueError) as exc:
                body = {
                    "status": "unavailable",
                    "message": "The municipal lookup could not be verified.",
                    "retryable": False,
                    "error_type": type(exc).__name__,
                }
            success = status == 200 and body.get("status") == "ok"
            if required:
                if success:
                    self.required_failures.discard(key)
                else:
                    self.required_failures.add(key)
            row = {
                "evidence_id": evidence_id,
                "path": path,
                "params": params or {},
                "http_status": status,
                "response": body,
                "required": required,
                "duration_seconds": round(time.monotonic() - started, 4),
            }
            self.evidence[evidence_id] = row
            self.cache[key] = evidence_id
            self.used_evidence.setdefault(scope, set()).add(evidence_id)
            self.record("http_result", agent=scope, **row)
            return json.dumps({"evidence_id": evidence_id, **body}, ensure_ascii=False)


@function_tool(failure_error_function=None)
async def get_case(ctx: ToolContext[InvestigationContext], reference: str) -> str:
    """Read a supplied HOU-<digits> repair or WST-<digits> waste case reference.
    These are the actual valid formats; no fixed number of digits is required.
    Do not guess another prefix. Let the API establish whether a supplied ID exists.
    Returns service, address ID, area and event date, not proof of a visit outcome.
    If a reference is missing, ask for it instead of guessing or searching other cases.
    """
    reference = reference.strip().upper()
    scope = ctx.agent.name if ctx.agent else "Case investigator"
    own_service = SERVICE_BY_AGENT.get(scope)
    supplied = set(re.findall(r"\b(?:HOU|WST)-[0-9]+\b", ctx.context.question.upper()))
    rejection = None
    if not re.fullmatch(r"(HOU|WST)-[0-9]+", reference) or (
        ctx.context.question and reference not in supplied
    ):
        rejection = (
            "invalid_request",
            "No such exact case reference was supplied by the employee. Ask for the reference; do not guess.",
        )
    if own_service and not reference.startswith(
        "HOU-" if own_service == "repairs" else "WST-"
    ):
        rejection = (
            "wrong_service",
            f"This specialist handles {own_service} only. Leave the other service to the coordinator; do not mark it missing.",
        )
    return await ctx.context.get(
        f"/cases/{quote(reference, safe='')}",
        scope=scope,
        rejection=rejection,
    )


@function_tool(failure_error_function=None)
async def get_repair_visits(
    ctx: ToolContext[InvestigationContext], reference: str
) -> str:
    """Verify attendance/outcome for a repair reference AFTER its case lookup.
    Distinguish cancellation, inspection and repair. Does not book or close anything.
    """
    scope = ctx.agent.name if ctx.agent else "Case investigator"
    reference = reference.strip().upper()
    known = any(
        row["path"] == f"/cases/{reference}"
        and row["http_status"] == 200
        and row["response"].get("status") == "ok"
        for evidence_id in ctx.context.used_evidence.get(scope, set())
        for row in [ctx.context.evidence[evidence_id]]
    )
    return await ctx.context.get(
        f"/repairs/{quote(reference, safe='')}/visits",
        scope=scope,
        rejection=None
        if known
        else (
            "prerequisite_missing",
            "Read this case with get_case first. Do not infer its service or visit outcome.",
        ),
    )


@function_tool(failure_error_function=None)
async def get_collections(
    ctx: ToolContext[InvestigationContext],
    address_id: str,
    collection_date: date,
) -> str:
    """Read collection outcomes using the address ID/date from get_case or the employee.
    Empty records mean no matching evidence, not cancellation or completed collection.
    """
    scope = ctx.agent.name if ctx.agent else "Case investigator"
    address_id = address_id.strip().upper()
    question = ctx.context.question
    known = any(
        row["path"].startswith("/cases/")
        and row["http_status"] == 200
        and row["response"].get("status") == "ok"
        and row["response"]["data"]["address_id"] == address_id
        and (
            row["response"]["data"]["event_date"] == collection_date.isoformat()
            or collection_date.isoformat() in question
        )
        for evidence_id in ctx.context.used_evidence.get(scope, set())
        for row in [ctx.context.evidence[evidence_id]]
    )
    explicit = address_id in question.upper() and (
        collection_date.isoformat() in question
        or (
            collection_date.isoformat() == "2026-11-26"
            and "yesterday" in question.lower()
        )
        or (collection_date.isoformat() == "2026-11-27" and "today" in question.lower())
    )
    return await ctx.context.get(
        "/collections",
        {"address_id": address_id, "date": collection_date.isoformat()},
        scope=scope,
        rejection=None
        if known or explicit
        else (
            "prerequisite_missing",
            "Read the supplied case first to obtain its address ID and date, or ask the employee for both.",
        ),
    )


@function_tool(failure_error_function=None)
async def get_service_notices(
    ctx: ToolContext[InvestigationContext],
    service: Service,
    area: Area,
    event_date: date,
) -> str:
    """Read supplementary notices for the exact service, area and event date.
    Do not browse surrounding dates after an empty result. A recovery date is not a
    guarantee. If notices are themselves the main question, their failure makes
    that part incomplete; otherwise preserve independently verified outcomes.
    """
    scope = ctx.agent.name if ctx.agent else "Case investigator"
    own_service = SERVICE_BY_AGENT.get(scope)
    return await ctx.context.get(
        "/service-notices",
        {"service": service, "area": area, "date": event_date.isoformat()},
        required=False,
        scope=scope,
        rejection=(
            "wrong_service",
            f"Investigate {own_service} only; the coordinator handles the other service.",
        )
        if own_service and service != own_service
        else None,
    )


@function_tool(failure_error_function=None)
async def get_service_rules(
    ctx: ToolContext[InvestigationContext], service: Service
) -> str:
    """Read guidance BEFORE recommending operational next steps for this service.
    Rules for repairs do not cover waste or vice versa. Read each relevant service
    once, then use the returned guidance. Does not authorise or perform an action.
    """
    scope = ctx.agent.name if ctx.agent else "Case investigator"
    own_service = SERVICE_BY_AGENT.get(scope)
    return await ctx.context.get(
        f"/service-rules/{service}",
        scope=scope,
        rejection=(
            "wrong_service",
            f"Investigate {own_service} only; the coordinator handles the other service.",
        )
        if own_service and service != own_service
        else None,
    )
