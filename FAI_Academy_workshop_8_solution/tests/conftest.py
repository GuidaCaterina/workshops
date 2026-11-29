"""Shared pytest options, as in workshops 3-6, and the Dummy case service.

The real Dummy case service runs once per test session on an ephemeral
local port, adapted from the workshop 7 server tests. The ``api`` fixture
resets it to the initial Cases and yields an authenticated client.
"""

import socket
import subprocess
import sys
import time

import httpx
import pytest

DUMMY_TOKEN = "synthetic-test-token"


def pytest_addoption(parser: pytest.Parser) -> None:
    """Require an explicit flag before running billable model calls."""
    parser.addoption(
        "--run-live",
        action="store_true",
        default=False,
        help="run live model tests that may incur OpenRouter charges",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Skip live tests unless the caller explicitly opts in."""
    if config.getoption("--run-live"):
        return
    skip_live = pytest.mark.skip(reason="live model calls require --run-live")
    for item in items:
        if item.get_closest_marker("live"):
            item.add_marker(skip_live)


def free_port() -> int:
    """A local TCP port that nothing listens on right now."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def dummy_case_service_url():
    """One real service process for the whole run; each test resets its data."""
    port = free_port()
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "municipal_assistant.dummy_case_service",
            "--port",
            str(port),
            "--token",
            DUMMY_TOKEN,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 15
        with httpx.Client(base_url=url, timeout=3) as client:
            while True:
                if process.poll() is not None:
                    pytest.fail("Dummy case service exited during startup")
                try:
                    client.get("/cases")
                    break
                except httpx.TransportError:
                    if time.monotonic() > deadline:
                        pytest.fail("Dummy case service did not become ready")
                    time.sleep(0.05)
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture
def api(dummy_case_service_url):
    """Authenticated client on the Dummy case service, reset to its initial Cases."""
    with httpx.Client(
        base_url=dummy_case_service_url,
        headers={"Authorization": f"Bearer {DUMMY_TOKEN}"},
        timeout=3,
    ) as client:
        assert client.post("/_dummy/reset").status_code == 200
        yield client


@pytest.fixture
def make_client(tmp_path):
    """An app on a temporary ``DATA_DIR`` with the given model and fake OCR.

    Embeddings are the fake vectors of the document tests unless ``embedder``
    is given; other keyword arguments are environment settings.
    """
    from fastapi.testclient import TestClient
    from test_documents import FakeEmbedder, FakeOcr

    from municipal_assistant.app import create_app
    from municipal_assistant.config import Settings

    def make(model, embedder=None, **env: str) -> TestClient:
        settings = Settings.from_env({"DATA_DIR": str(tmp_path / "data"), **env})
        app = create_app(
            settings,
            ocr_engine=FakeOcr(),
            embedder=embedder or FakeEmbedder(),
            model=model,
        )
        return TestClient(app)

    return make
