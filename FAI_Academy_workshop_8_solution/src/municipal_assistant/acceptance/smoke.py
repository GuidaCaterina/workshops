"""``uv run smoke-check``: the Delivery Pack smoke check against a running app.

The three steps of the Delivery Pack, over HTTP only, so they run the same
against the app in its container: ``/health`` and the Case list; a new chat
on the empty index that cannot verify the answer; the upload of *Public
housing repairs - responsibilities*, then a fresh chat that names the
Directorate and cites the returned document at page 1. It calls the
configured generation and embedding models. Exit code 0 only if every step
passes. Start the app with an empty ``DATA_DIR``.
"""

import os
from typing import Any

import httpx

from ..config import load_settings
from .runner import DOCUMENTS_DIR

WATER_QUESTION = (
    "Who is responsible for the domestic water supply in a directorate home?"
)
SMOKE_PDF = DOCUMENTS_DIR / "Public housing repairs - responsibilities - Latentia.pdf"


def smoke_check(app: Any, cases: Any) -> list[tuple[str, bool, str]]:
    """Return each step as (name, passed, detail); ``app`` keeps the cookies."""
    steps: list[tuple[str, bool, str]] = []

    def step(name: str, passed: object, detail: object) -> None:
        steps.append((name, bool(passed), str(detail)))

    health = app.get("/health")
    step("GET /health returns 200", health.status_code == 200, health.status_code)
    listed = cases.get("/cases")
    found = listed.json() if listed.status_code == 200 else []
    step("the Case service lists Cases", found, f"{listed.status_code}, {len(found)}")

    app.cookies.clear()
    empty = app.post("/chat", json={"message": WATER_QUESTION})
    body = empty.json() if empty.status_code == 200 else {}
    step(
        "on the empty index the answer cannot be verified, without citations",
        "not verify" in body.get("reply", "").lower() and body.get("citations") == [],
        body or empty.status_code,
    )

    upload = app.post(
        "/documents",
        files={"file": (SMOKE_PDF.name, SMOKE_PDF.read_bytes(), "application/pdf")},
    )
    record = upload.json() if upload.status_code == 201 else {}
    document_id = record.get("document_id")
    step(
        "the upload returns 201, a document_id and ready",
        document_id and record.get("status") == "ready",
        record or upload.status_code,
    )

    app.cookies.clear()
    answer = app.post("/chat", json={"message": WATER_QUESTION})
    body = answer.json() if answer.status_code == 200 else {}
    step(
        "a fresh chat names the Directorate",
        "Directorate" in body.get("reply", ""),
        body or answer.status_code,
    )
    step(
        "the answer cites the uploaded document at page 1",
        document_id
        and {"document_id": document_id, "page": 1} in body.get("citations", []),
        body.get("citations"),
    )
    return steps


def main() -> None:
    settings = load_settings()
    settings.require_case_service()
    app_url = os.environ.get("ACCEPTANCE_APP_URL") or "http://127.0.0.1:8000"
    headers = {"Authorization": f"Bearer {settings.workshop_api_token}"}
    print(f"Delivery Pack smoke check against {app_url}")
    # The upload returns only once the PDF is searchable.
    with (
        httpx.Client(base_url=app_url, timeout=900) as app,
        httpx.Client(
            base_url=str(settings.workshop_api_url), headers=headers, timeout=10
        ) as cases,
    ):
        steps = smoke_check(app, cases)
    for name, passed, detail in steps:
        print(f"  {'pass' if passed else 'FAIL'}  {name}: {detail}")
    passed = all(ok for _, ok, _ in steps)
    print(f"Smoke check: {'PASS' if passed else 'FAIL'}")
    raise SystemExit(0 if passed else 1)


if __name__ == "__main__":
    main()
