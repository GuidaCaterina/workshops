"""Acceptance checks against a real HTTP server, never an in-process fake."""

import concurrent.futures
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (tmp_path_factory.mktemp("server") / "server.log").open("w+") as log:
        process = subprocess.Popen(
            [sys.executable, "main.py", "--port", str(port)],
            cwd=ROOT,
            stdout=log,
            stderr=log,
        )
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=3) as client:
                for _ in range(100):
                    if process.poll() is not None:
                        log.seek(0)
                        pytest.fail(f"Server exited during startup: {log.read()}")
                    try:
                        if client.get("/health").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(0.05)
                else:
                    pytest.fail("Server did not become ready")
                yield client
        finally:
            process.terminate()
            process.wait(timeout=10)


def test_investigate_cancelled_visit_and_same_address_collection(api):
    case = api.get("/cases/HOU-218")
    assert case.status_code == 200, case.text
    case = case.json()
    assert case["data"]["status"] == "open"
    assert case["data"]["address_id"] == "ADR-014"
    visits = api.get("/repairs/HOU-218/visits").json()
    assert visits["data"]["visits"][0]["status"] == "cancelled"
    assert visits["data"]["visits"][0]["completed_at"] is None
    assert visits["data"]["replacement_visit"] is None

    collection = api.get(
        "/collections",
        params={
            "address_id": "ADR-014",
            "date": "2026-11-26",
        },
    ).json()
    assert collection["data"]["records"][0]["status"] == "not_completed"
    notices = api.get(
        "/service-notices",
        params={
            "service": "waste",
            "area": case["data"]["area"],
            "date": "2026-11-26",
        },
    ).json()
    assert [n["id"] for n in notices["data"]["notices"]] == ["NOT-101"]
    assert notices["data"]["notices"][0]["recovery_date"] == "2026-11-28"
    assert collection["source"] != notices["source"]
    assert visits["as_of"] == "2026-11-27T09:00:00+01:00"


def test_completed_inspection_is_not_a_completed_repair(api):
    response = api.get("/repairs/HOU-219/visits")
    assert response.status_code == 200, response.text
    visit = response.json()["data"]["visits"][0]
    assert visit["status"] == "completed"
    assert visit["outcome"] == "inspection_only"
    assert api.get("/cases/HOU-219").json()["data"]["status"] == "awaiting_work"
    repaired = api.get("/repairs/HOU-220/visits").json()
    assert repaired["data"]["visits"][0]["outcome"] == "repair_completed"


def test_notices_require_matching_service_area_and_date(api):
    for params in [
        {"service": "waste", "area": "Central", "date": "2026-11-26"},
        {"service": "repairs", "area": "North Valley", "date": "2026-11-26"},
        {"service": "waste", "area": "North Valley", "date": "2026-11-20"},
    ]:
        response = api.get("/service-notices", params=params)
        assert response.status_code == 200, response.text
        assert response.json()["data"]["notices"] == []


def test_absence_outage_wrong_service_and_bad_input_are_distinct(api):
    missing = api.get("/cases/HOU-999")
    assert missing.status_code == 404
    assert missing.json()["status"] == "not_found"
    for _ in range(2):
        outage = api.get("/repairs/HOU-503/visits")
        assert outage.status_code == 503
        assert outage.json()["status"] == "unavailable"
        assert outage.json()["retryable"] is False
    assert api.get("/cases/HOU-503").status_code == 200
    wrong = api.get("/repairs/WST-310/visits")
    assert wrong.status_code == 409
    assert wrong.json()["status"] == "wrong_service"
    no_record = api.get(
        "/collections",
        params={
            "address_id": "ADR-014",
            "date": "2026-11-25",
        },
    )
    assert no_record.status_code == 200
    assert no_record.json()["data"]["records"] == []
    assert (
        api.get(
            "/collections",
            params={
                "address_id": "ADR-999",
                "date": "2026-11-26",
            },
        ).status_code
        == 404
    )
    for path in [
        "/collections?address_id=ADR-014&date=not-a-date",
        "/collections?address_id=ADR-014",
        "/service-notices?service=unknown&area=Central&date=2026-11-26",
        "/cases/HOU-218?unexpected=true",
    ]:
        bad = api.get(path)
        assert bad.status_code == 422, (path, bad.text)
        assert bad.json()["status"] == "invalid_request"


def test_read_only_concurrent_access_and_discoverable_contract(api):
    response = api.get("/cases")
    assert response.status_code == 200, response.text
    before = response.json()
    assert {c["service"] for c in before["data"]["cases"]} == {"repairs", "waste"}
    for method in ["POST", "PUT", "PATCH", "DELETE"]:
        assert (
            api.request(method, "/cases/HOU-218", json={"status": "closed"}).status_code
            == 405
        )
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        results = list(
            executor.map(lambda _: api.get("/cases/HOU-218").json(), range(24))
        )
    assert all(r == results[0] for r in results)
    assert api.get("/cases").json() == before
    spec = api.get("/openapi.json").json()
    for path, operations in spec["paths"].items():
        assert set(operations) == {"get"}, path
    assert not spec.get("components", {}).get("securitySchemes")
    assert api.get("/docs").status_code == 200
    for service in ["repairs", "waste"]:
        rules = api.get(f"/service-rules/{service}")
        assert rules.status_code == 200
        assert rules.json()["data"]["rules"]
    # The public repository must contain no solution/model dependencies.
    dependencies = (ROOT / "pyproject.toml").read_text()
    assert "openai" not in dependencies
