import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from api.app import create_app
from api.miniapp_auth import verify_telegram_init_data
from core.config import Settings


BOT_TOKEN = "123456:unit-test-token"
OWNER_ID = 123456789


def signed_init_data(user_id=OWNER_ID, auth_date=None):
    auth_date = int(time.time()) if auth_date is None else auth_date
    values = {
        "auth_date": str(auth_date),
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
        "query_id": "AAE-test",
    }
    check = "\\n".join(f"{key}={value}" for key, value in sorted(values.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def test_verify_telegram_init_data_valid_signature():
    payload = verify_telegram_init_data(
        signed_init_data(auth_date=1_800_000_000), BOT_TOKEN, now=1_800_000_010
    )
    assert payload["user_id"] == OWNER_ID


def test_verify_telegram_init_data_rejects_tampering():
    data = signed_init_data().replace("Test", "Evil")
    try:
        verify_telegram_init_data(data, BOT_TOKEN, now=1_800_000_010)
    except ValueError as exc:
        assert "signature" in str(exc).lower()
    else:
        raise AssertionError("Tampered initData was accepted")


def test_verify_telegram_init_data_rejects_expired_data():
    try:
        verify_telegram_init_data(
            signed_init_data(auth_date=1_700_000_000),
            BOT_TOKEN,
            now=1_800_000_000,
        )
    except ValueError as exc:
        assert "expired" in str(exc).lower()
    else:
        raise AssertionError("Expired initData was accepted")


def make_client(tmp_path):
    settings = Settings(
        bot_token=None,
        owner_telegram_id=OWNER_ID,
        data_dir=tmp_path,
        database_path=tmp_path / "test.sqlite3",
    )
    return TestClient(create_app(settings))


def test_miniapp_api_requires_telegram_authorization(tmp_path):
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        response = client.get("/api/miniapp/projects")
    assert response.status_code == 401


def test_miniapp_api_rejects_non_owner(tmp_path):
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        response = client.get(
            "/api/miniapp/projects",
            headers={"Authorization": f"tma {signed_init_data(user_id=777)}"},
        )
    assert response.status_code == 403


def test_owner_can_create_project_and_read_timeline(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        created = client.post(
            "/api/miniapp/projects",
            json={"title": "Phone edit"},
            headers=headers,
        )
        assert created.status_code == 201
        project_id = created.json()["id"]

        listed = client.get("/api/miniapp/projects", headers=headers)
        assert listed.status_code == 200
        assert len(listed.json()) == 1

        timeline = client.get(
            f"/api/miniapp/projects/{project_id}/timeline",
            headers=headers,
        )
        assert timeline.status_code == 200
        assert timeline.json()["timeline"]["tracks"] == []


def test_owner_can_create_timeline_track(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects",
            json={"title": "Timeline test"},
            headers=headers,
        ).json()
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/tracks",
            json={"name": "Main video", "kind": "video"},
            headers=headers,
        )
    assert response.status_code == 201
    assert response.json()["kind"] == "video"
