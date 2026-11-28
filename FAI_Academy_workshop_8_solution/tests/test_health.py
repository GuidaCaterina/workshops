from fastapi.testclient import TestClient

from municipal_assistant.app import create_app
from municipal_assistant.config import Settings


def test_health_returns_200_when_app_is_ready(tmp_path):
    settings = Settings.from_env({"DATA_DIR": str(tmp_path)})

    with TestClient(create_app(settings)) as client:
        response = client.get("/health")

    assert response.status_code == 200
