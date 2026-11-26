"""A fixed, read-only snapshot of synthetic municipal systems."""

import logging
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from models import (
    APIError,
    Case,
    CaseList,
    CasesQuery,
    CollectionList,
    CollectionsQuery,
    Dataset,
    NoQuery,
    NoticeList,
    NoticesQuery,
    Result,
    Rules,
    Service,
    Visits,
)

DATA = Dataset.model_validate_json(
    (Path(__file__).parent / "data" / "municipal.json").read_text()
)
logger = logging.getLogger("uvicorn.error")
DESCRIPTION = """
Read-only training systems for the Civic Services Directorate of Latentia.
All records are synthetic; no credentials or model access are required.

**Snapshot:** 27 November 2026 at 09:00 CET. Interpret relative dates against
this snapshot, not your computer's clock. Records never change between requests.

Start with GET /cases to discover references and addresses. For example, HOU-218
is a repair case and WST-310 is a waste enquiry. Descriptions and resident reports
are not verified outcomes: consult the relevant operational records.
GET /service-rules/{service} supplies the integration pilot's operational guidance;
it is not a replacement for the Principality's full procedural documentation.

Success responses contain status, as_of, source and typed data. Empty lists mean
no matching record in this snapshot, not a confirmed negative outcome.
404 means unknown reference/address; 409 means wrong service; 422 means invalid
parameters; 503 means a known subsystem is unavailable. Read error.retryable
before considering retry. The fixed outage examples do not recover on retry.

The visit feed for HOU-503, collection feed for ADR-099, and notices for East Ridge
are deliberately unavailable. These fixtures make partial failures repeatable.
No reset endpoint exists. There are no write operations.
"""
app = FastAPI(
    title="Latentia Municipal Systems",
    version="0.1.0",
    description=DESCRIPTION,
    responses={code: {"model": APIError} for code in [404, 409, 422, 503]},
)


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    status = {
        404: "not_found",
        405: "method_not_allowed",
        409: "wrong_service",
        503: "unavailable",
    }.get(exc.status_code, "request_failed")
    if exc.status_code >= 500:
        logger.warning("Unavailable subsystem: %s", request.url.path)
    return JSONResponse(
        status_code=exc.status_code,
        content=APIError(status=status, message=str(exc.detail)).model_dump(),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError):
    message = "; ".join(
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
        for error in exc.errors()
    )
    return JSONResponse(
        status_code=422,
        content=APIError(status="invalid_request", message=message).model_dump(),
    )


@app.get("/health", tags=["Connection"])
def health(query: Annotated[NoQuery, Query()]):
    """Liveness and the fixed business clock. No downstream availability claim."""
    return {"status": "ok", "as_of": DATA.as_of, "dataset_version": "2026-11-27"}


@app.get("/cases", response_model=Result[CaseList], tags=["Cases"])
def list_cases(query: Annotated[CasesQuery, Query()]):
    """Discover synthetic case references. Optionally filter by service."""
    cases = [
        c for c in DATA.cases if query.service is None or c.service == query.service
    ]
    return Result(as_of=DATA.as_of, source="case-register", data=CaseList(cases=cases))


@app.get("/cases/{reference}", response_model=Result[Case], tags=["Cases"])
def get_case(reference: str, query: Annotated[NoQuery, Query()]):
    """Look up an exact case reference, including its address, area and event date."""
    case = next((c for c in DATA.cases if c.reference == reference), None)
    if case is None:
        raise HTTPException(
            404, "Unknown case reference. Ask the employee to check it."
        )
    return Result(as_of=DATA.as_of, source="case-register", data=case)


@app.get("/repairs/{reference}/visits", response_model=Result[Visits], tags=["Repairs"])
def repair_visits(reference: str, query: Annotated[NoQuery, Query()]):
    """Read visit outcomes. Attendance or inspection alone does not prove repair."""
    case = next((c for c in DATA.cases if c.reference == reference), None)
    if case is None:
        raise HTTPException(404, "Unknown case reference.")
    if case.service != "repairs":
        raise HTTPException(409, "This case belongs to another service.")
    if reference == "HOU-503":
        raise HTTPException(
            503, "The visit feed is unavailable for this case in this snapshot."
        )
    return Result(
        as_of=DATA.as_of,
        source="housing-visit-register",
        data=DATA.visits[reference],
    )


@app.get("/collections", response_model=Result[CollectionList], tags=["Waste"])
def collections(query: Annotated[CollectionsQuery, Query()]):
    """Read collection outcomes for one known address and exact date."""
    if not any(c.address_id == query.address_id for c in DATA.cases):
        raise HTTPException(404, "Unknown address identifier. Check the case record.")
    if query.address_id == "ADR-099":
        raise HTTPException(503, "Collection records are unavailable for this address.")
    records = [
        c
        for c in DATA.collections
        if c.address_id == query.address_id and c.date == query.date
    ]
    return Result(
        as_of=DATA.as_of,
        source="collection-crew-register",
        data=CollectionList(records=records),
    )


@app.get("/service-notices", response_model=Result[NoticeList], tags=["Notices"])
def service_notices(query: Annotated[NoticesQuery, Query()]):
    """Only notices matching the service, area and inclusive effective date range."""
    if query.area == "East Ridge":
        raise HTTPException(503, "The East Ridge notices feed is unavailable.")
    notices = [
        n
        for n in DATA.notices
        if n.service == query.service
        and n.area == query.area
        and n.valid_from <= query.date <= n.valid_to
    ]
    return Result(
        as_of=DATA.as_of,
        source="service-notice-register",
        data=NoticeList(notices=notices),
    )


@app.get("/service-rules/{service}", response_model=Result[Rules], tags=["Guidance"])
def service_rules(service: Service, query: Annotated[NoQuery, Query()]):
    """Read the pilot's operational rules. These do not authorise any action."""
    return Result(
        as_of=DATA.as_of,
        source="civic-services-pilot-guidance",
        data=DATA.rules[service],
    )
