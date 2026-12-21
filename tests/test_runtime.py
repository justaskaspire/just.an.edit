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


def test_runtime_cleans_only_stale_regular_temp_files(tmp_path):
    import os
    import time

    settings = Settings(
        data_dir=tmp_path / "data",
        database_path=tmp_path / "data" / "app.sqlite3",
    )
    runtime = Runtime.from_settings(settings)
    runtime.initialize()
    try:
        stale = settings.data_dir / "tmp" / "stale.part"
        fresh = settings.data_dir / "tmp" / "fresh.part"
        stale.write_bytes(b"old")
        fresh.write_bytes(b"new")
        old_time = time.time() - 3 * 24 * 60 * 60
        os.utime(stale, (old_time, old_time))

        assert runtime.cleanup_stale_temporary_files(max_age_seconds=24 * 60 * 60) == 1
        assert not stale.exists()
        assert fresh.exists()
    finally:
        runtime.close()
