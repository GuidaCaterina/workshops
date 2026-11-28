"""HTTP checks adapted from the Workshop 7 server."""

import socket
import subprocess
import sys
import time

import httpx
import pytest


@pytest.fixture
def api():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "municipal_assistant.dummy_case_service",
            "--port",
            str(port),
            "--token",
            "synthetic-test-token",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Authorization": "Bearer synthetic-test-token"},
            timeout=3,
        ) as client:
            for _ in range(100):
                if process.poll() is not None:
                    pytest.fail("Dummy case service exited during startup")
                try:
                    if client.get("/cases").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.05)
            else:
                pytest.fail("Dummy case service did not become ready")
            yield client
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_discover_cases_and_distinguish_inspection_from_repair(api):
    response = api.get("/cases")
    assert response.status_code == 200
    summaries = response.json()
    assert summaries
    assert all(set(c) == {"case_reference", "title", "status"} for c in summaries)
    cases = [api.get(f"/cases/{c['case_reference']}").json() for c in summaries]
    assert any(c["status"] == "repair_pending" and c["observations"] for c in cases)
    assert any(c["follow_ups"] for c in cases)
    for case in cases:
        assert set(case) == {
            "case_reference",
            "title",
            "status",
            "report",
            "observations",
            "appointment_date",
            "follow_ups",
        }


def test_create_case_is_trimmed_and_immediately_readable(api):
    response = api.post(
        "/cases",
        json={"title": "  Broken door  ", "report": "  Door will not close.  "},
    )
    assert response.status_code == 201
    case = response.json()
    reference = case["case_reference"]
    assert case == {
        "case_reference": reference,
        "title": "Broken door",
        "report": "Door will not close.",
        "status": "reported",
        "observations": [],
        "appointment_date": None,
        "follow_ups": [],
    }
    assert api.get(f"/cases/{reference}").json() == case
    assert {
        "case_reference": reference,
        "title": "Broken door",
        "status": "reported",
    } in api.get("/cases").json()


def test_follow_up_is_saved_without_changing_case(api):
    from datetime import datetime
    from uuid import UUID

    reference = api.get("/cases").json()[0]["case_reference"]
    before = api.get(f"/cases/{reference}").json()
    response = api.post(
        f"/cases/{reference}/follow-ups", json={"note": "  Still cold.  "}
    )
    assert response.status_code == 201
    follow_up = response.json()
    assert set(follow_up) == {"follow_up_id", "case_reference", "note", "created_at"}
    assert UUID(follow_up["follow_up_id"]).version == 4
    assert datetime.fromisoformat(follow_up["created_at"]).tzinfo is not None
    assert follow_up["case_reference"] == reference
    assert follow_up["note"] == "Still cold."
    after = api.get(f"/cases/{reference}").json()
    assert after.pop("follow_ups") == before.pop("follow_ups") + [follow_up]
    assert after == before


@pytest.mark.parametrize(
    "field,limit", [("title", 120), ("report", 2000), ("note", 1000)]
)
def test_only_valid_fields_are_saved_after_trimming(api, field, limit):
    reference = api.get("/cases").json()[0]["case_reference"]
    path = f"/cases/{reference}/follow-ups" if field == "note" else "/cases"
    valid = (
        {"note": "Valid"} if field == "note" else {"title": "Valid", "report": "Valid"}
    )
    before = api.get("/cases").json()
    detail_before = api.get(f"/cases/{reference}").json()
    for value in ["", " \t\n ", "x" * (limit + 1), None, 42, []]:
        response = api.post(path, json={**valid, field: value})
        assert response.status_code == 422
    for body in [{}, {**valid, "unexpected": "value"}]:
        assert api.post(path, json=body).status_code == 422
    assert api.get("/cases").json() == before
    assert api.get(f"/cases/{reference}").json() == detail_before
    for value in ["x", "x" * limit]:
        response = api.post(path, json={**valid, field: "  " + value + "  "})
        assert response.status_code == 201
        assert response.json()[field] == value


def test_unknown_references_return_404(api):
    assert api.get("/cases/unknown").status_code == 404
    assert (
        api.post("/cases/unknown/follow-ups", json={"note": "Hello"}).status_code == 404
    )


@pytest.mark.parametrize(
    "authorization", ["", "Bearer wrong", "Basic synthetic-test-token"]
)
def test_every_route_requires_valid_bearer_token(api, authorization):
    for method, path, body in [
        ("GET", "/cases", None),
        ("GET", "/cases/unknown", None),
        ("POST", "/cases", {"title": "Door", "report": "Broken"}),
        ("POST", "/cases/unknown/follow-ups", {"note": "Hello"}),
        ("POST", "/_dummy/reset", None),
        ("PUT", "/_dummy/availability", {"available": False}),
        ("GET", "/docs", None),
        ("GET", "/openapi.json", None),
    ]:
        assert (
            api.request(
                method, path, json=body, headers={"Authorization": authorization}
            ).status_code
            == 401
        )


def test_outage_blocks_reads_and_writes_and_reset_restores_initial_data(api):
    initial = api.get("/cases").json()
    reference = initial[0]["case_reference"]
    initial_detail = api.get(f"/cases/{reference}").json()
    api.post("/cases", json={"title": "Door", "report": "Broken"})
    api.post(f"/cases/{reference}/follow-ups", json={"note": "Still broken"})
    assert api.put("/_dummy/availability", json={"available": False}).status_code == 200
    for method, path, body in [
        ("GET", "/cases", None),
        ("GET", f"/cases/{reference}", None),
        ("GET", "/cases/unknown", None),
        ("POST", "/cases", {"title": "Window", "report": "Broken"}),
        ("POST", f"/cases/{reference}/follow-ups", {"note": "Another note"}),
    ]:
        assert api.request(method, path, json=body).status_code == 503
    assert api.put("/_dummy/availability", json={"available": True}).status_code == 200
    assert len(api.get("/cases").json()) == len(initial) + 1
    assert (
        len(api.get(f"/cases/{reference}").json()["follow_ups"])
        == len(initial_detail["follow_ups"]) + 1
    )
    assert api.put("/_dummy/availability", json={"available": False}).status_code == 200
    assert api.post("/_dummy/reset").status_code == 200
    assert api.get("/cases").json() == initial
    assert api.get(f"/cases/{reference}").json() == initial_detail
