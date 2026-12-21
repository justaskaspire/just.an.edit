from fastapi.testclient import TestClient

from api.app import create_app
from core.config import Settings
from core.runtime import Runtime


def test_runtime_initializes_data_directory_and_database(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "nested" / "app.sqlite3",
    )
    runtime = Runtime.from_settings(settings)

    runtime.initialize()

    assert settings.data_dir.is_dir()
    assert (settings.data_dir / "tmp").is_dir()
    assert (settings.data_dir / "media").is_dir()
    assert settings.database_path.is_file()


def test_health_endpoint_reports_ok_after_startup(tmp_path):
    settings = Settings(
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "app.sqlite3",
    )
    application = create_app(settings)

    with TestClient(application) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "telegram": "disabled"}
