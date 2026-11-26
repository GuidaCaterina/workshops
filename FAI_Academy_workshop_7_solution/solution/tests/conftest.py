"""Real local municipal server shared by CLI and SDK integration scenarios."""

import socket
import subprocess
import time
from pathlib import Path

import httpx
import pytest

SERVER = Path(__file__).resolve().parents[2] / "server"


@pytest.fixture(scope="module")
def api_url(tmp_path_factory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    with (tmp_path_factory.mktemp("api") / "server.log").open("w+") as log:
        process = subprocess.Popen(
            ["uv", "run", "--frozen", "--no-dev", "main.py", "--port", str(port)],
            cwd=SERVER,
            stdout=log,
            stderr=log,
        )
        try:
            url = f"http://127.0.0.1:{port}"
            for _ in range(300):
                if process.poll() is not None:
                    log.seek(0)
                    pytest.fail(log.read())
                try:
                    if httpx.get(url + "/health", timeout=1).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                pytest.fail("Real server did not start")
            yield url
        finally:
            process.terminate()
            process.wait(timeout=10)
