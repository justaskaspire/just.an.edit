from fastapi.testclient import TestClient

from api.app import create_app
from core.config import Settings


def test_health_reports_telegram_disabled_when_no_bot_token(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        database_path=tmp_path / "test.sqlite3",
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "telegram": "disabled"}


def test_browser_editor_api_is_not_exposed(tmp_path):
    settings = Settings(
        data_dir=tmp_path,
        database_path=tmp_path / "test.sqlite3",
    )
    app = create_app(settings)

    with TestClient(app) as client:
        response = client.get("/api/miniapp/projects")

    assert response.status_code == 404
