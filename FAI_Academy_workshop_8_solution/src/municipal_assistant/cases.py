"""HTTP client for the Case service: reads, and writes after Confirmation.

Adapted from the workshop 7 ``InvestigationContext.get``: the app, not the
model, makes the call, with URL and Bearer token from the settings, and
every response or failure becomes one of three distinct outcomes:

- ``found``: a 200 with the expected JSON shape;
- ``unknown_reference``: a 404 for a Case reference;
- ``could_not_verify``: a 503, a timeout, a network error, another status,
  missing settings or a malformed body. It never means that a Case does not
  exist.

A ``CaseLookup`` keeps what is safe to log: the request line (``GET`` and
the path, never the headers), the HTTP status, the record returned and a
technical error. The token stays inside the ``httpx`` client.

The two writes (``create_case`` and ``add_follow_up``) are called only by
``proposals.execute``, after Confirmation, and never retried. A
``CaseWrite`` keeps the request line, status, body and one outcome:

- ``saved``: a 2xx with the new Case reference or Follow-up ID;
- ``refused``: a 4xx or a 503, so the service answered without saving;
- ``not_sent``: missing settings, or no connection: nothing reached the
  service;
- ``no_response``: a timeout, a broken or malformed answer, or another 5xx,
  after the request may have arrived. Whether it was saved is not known.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote

import httpx

from .config import ConfigurationError, Settings

TIMEOUT_SECONDS = 5

Outcome = Literal["found", "unknown_reference", "could_not_verify"]

WriteOutcome = Literal["saved", "refused", "not_sent", "no_response"]

CASE_FIELDS = {"case_reference", "title", "status"}


@dataclass(frozen=True)
class CaseLookup:
    request: str
    outcome: Outcome
    http_status: int | None = None
    record: Any = None
    error: str | None = None
    duration_ms: int = 0


@dataclass(frozen=True)
class CaseWrite:
    request: str
    outcome: WriteOutcome
    http_status: int | None = None
    record: Any = None
    error: str | None = None
    duration_ms: int = 0


class CaseService:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client: httpx.AsyncClient | None = None

    async def list_cases(self) -> CaseLookup:
        return await self._get("/cases", _is_case_list)

    async def get_case(self, case_reference: str) -> CaseLookup:
        return await self._get(
            f"/cases/{quote(case_reference, safe='')}",
            lambda body: _is_case(body, case_reference),
            not_found=True,
        )

    async def create_case(self, title: str, report: str) -> CaseWrite:
        """``POST /cases``; saved only with a new Case reference."""
        return await self._post(
            "/cases",
            {"title": title, "report": report},
            lambda body: (
                isinstance(body, dict) and isinstance(body.get("case_reference"), str)
            ),
        )

    async def add_follow_up(self, case_reference: str, note: str) -> CaseWrite:
        """``POST /cases/{case_reference}/follow-ups``; saved only with its ID."""
        return await self._post(
            f"/cases/{quote(case_reference, safe='')}/follow-ups",
            {"note": note},
            lambda body: (
                isinstance(body, dict) and isinstance(body.get("follow_up_id"), str)
            ),
        )

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    def _http(self) -> httpx.AsyncClient:
        """Created on the first lookup, so the app starts without Case settings."""
        if self._client is None:
            self._settings.require_case_service()
            self._client = httpx.AsyncClient(
                base_url=str(self._settings.workshop_api_url),
                headers={
                    "Authorization": f"Bearer {self._settings.workshop_api_token}"
                },
                timeout=TIMEOUT_SECONDS,
            )
        return self._client

    async def _get(
        self,
        path: str,
        valid: Callable[[Any], bool],
        *,
        not_found: bool = False,
    ) -> CaseLookup:
        request = f"GET {path}"
        started = time.perf_counter()

        def lookup(outcome: Outcome, **fields: Any) -> CaseLookup:
            elapsed = round((time.perf_counter() - started) * 1000)
            return CaseLookup(request, outcome, duration_ms=elapsed, **fields)

        try:
            response = await self._http().get(path)
        except ConfigurationError as exc:
            return lookup("could_not_verify", error=f"ConfigurationError: {exc}")
        except httpx.HTTPError as exc:
            return lookup("could_not_verify", error=f"{type(exc).__name__}: {exc}")
        status = response.status_code
        if status == 404 and not_found:
            return lookup("unknown_reference", http_status=status)
        if status != 200:
            return lookup(
                "could_not_verify",
                http_status=status,
                error=f"HTTP {status} from {request}",
            )
        try:
            body = response.json()
        except ValueError:
            body = None
        if not valid(body):
            return lookup(
                "could_not_verify",
                http_status=status,
                error=f"Unexpected response body from {request}",
            )
        return lookup("found", http_status=status, record=body)

    async def _post(
        self, path: str, payload: dict[str, str], valid: Callable[[Any], bool]
    ) -> CaseWrite:
        """One request, never repeated: a retry could save the write twice."""
        request = f"POST {path}"
        started = time.perf_counter()

        def write(outcome: WriteOutcome, **fields: Any) -> CaseWrite:
            elapsed = round((time.perf_counter() - started) * 1000)
            return CaseWrite(request, outcome, duration_ms=elapsed, **fields)

        try:
            response = await self._http().post(path, json=payload)
        except ConfigurationError as exc:
            return write("not_sent", error=f"ConfigurationError: {exc}")
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            return write("not_sent", error=f"{type(exc).__name__}: {exc}")
        except httpx.HTTPError as exc:
            return write("no_response", error=f"{type(exc).__name__}: {exc}")
        status = response.status_code
        if not 200 <= status < 300:
            # A 503 is refused before processing; another 5xx may follow a save.
            refused = status < 500 or status == 503
            return write(
                "refused" if refused else "no_response",
                http_status=status,
                error=f"HTTP {status} from {request}",
            )
        try:
            body = response.json()
        except ValueError:
            body = None
        if not valid(body):
            return write(
                "no_response",
                http_status=status,
                error=f"Unexpected response body from {request}",
            )
        return write("saved", http_status=status, record=body)


def _is_case_list(body: Any) -> bool:
    return isinstance(body, list) and all(
        isinstance(case, dict) and CASE_FIELDS <= case.keys() for case in body
    )


def _is_case(body: Any, case_reference: str) -> bool:
    return (
        isinstance(body, dict)
        and CASE_FIELDS <= body.keys()
        and body["case_reference"] == case_reference
    )
