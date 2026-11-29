"""Read-only HTTP client for the Case service.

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

CASE_FIELDS = {"case_reference", "title", "status"}


@dataclass(frozen=True)
class CaseLookup:
    request: str
    outcome: Outcome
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
