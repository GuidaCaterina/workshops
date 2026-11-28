"""Four Case service routes with in-memory data loaded from a synthetic file."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from secrets import compare_digest
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from starlette.responses import Response


class RepairReport(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=1, max_length=120)
    report: str = Field(min_length=1, max_length=2000)


class FollowUpNote(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    note: str = Field(min_length=1, max_length=1000)


class CaseSummary(BaseModel):
    case_reference: str
    title: str
    status: Literal["reported", "repair_pending", "completed"]


class FollowUp(BaseModel):
    follow_up_id: str
    case_reference: str
    note: str
    created_at: str


class Case(CaseSummary):
    report: str
    observations: list[str]
    appointment_date: str | None
    follow_ups: list[FollowUp]


class Availability(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    available: bool


def create_app(token: str) -> FastAPI:
    if not token.strip():
        raise ValueError("A non-empty Dummy case service token is required")
    app = FastAPI(title="Latentia Dummy case service")
    cases = TypeAdapter(list[Case]).validate_json(
        Path(__file__).with_name("cases.json").read_text()
    )
    records = {case.case_reference: case.model_copy(deep=True) for case in cases}

    available = True

    @app.middleware("http")
    async def authenticate_and_check_availability(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        scheme, _, credential = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not compare_digest(
            credential.encode(), token.encode()
        ):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing Bearer token"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not available and (
            request.url.path == "/cases" or request.url.path.startswith("/cases/")
        ):
            return JSONResponse(
                status_code=503, content={"detail": "Case service unavailable"}
            )
        return await call_next(request)

    @app.put("/_dummy/availability")
    async def set_availability(body: Availability) -> dict[str, bool]:
        nonlocal available
        available = body.available
        return {"available": available}

    @app.post("/_dummy/reset")
    async def reset() -> dict[str, str]:
        nonlocal available
        records.clear()
        records.update(
            (case.case_reference, case.model_copy(deep=True)) for case in cases
        )
        available = True
        return {"status": "reset"}

    @app.get("/cases", response_model=list[CaseSummary])
    async def list_cases():
        return list(records.values())

    @app.get("/cases/{case_reference}", response_model=Case)
    async def get_case(case_reference: str):
        if case_reference not in records:
            raise HTTPException(404, "Unknown Case reference")
        return records[case_reference]

    @app.post("/cases", response_model=Case, status_code=201)
    async def create_case(body: RepairReport):
        case = Case(
            case_reference=f"HOU-{uuid4()}",
            title=body.title,
            report=body.report,
            status="reported",
            observations=[],
            appointment_date=None,
            follow_ups=[],
        )
        records[case.case_reference] = case
        return case

    @app.post(
        "/cases/{case_reference}/follow-ups", response_model=FollowUp, status_code=201
    )
    async def add_follow_up(case_reference: str, body: FollowUpNote):
        case = await get_case(case_reference)
        follow_up = FollowUp(
            follow_up_id=str(uuid4()),
            case_reference=case_reference,
            note=body.note,
            created_at=datetime.now(UTC).isoformat(),
        )
        case.follow_ups.append(follow_up)
        return follow_up

    return app
