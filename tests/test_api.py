from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app

client = TestClient(app)


def test_root_returns_200():
    response = client.get("/")
    assert response.status_code == 200


def test_health_returns_200():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_app_version_is_read_from_env(monkeypatch):
    monkeypatch.setenv("APP_VERSION", "v1.2.3")
    test_settings = Settings()
    assert test_settings.app_version == "v1.2.3"
