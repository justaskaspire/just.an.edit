import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from api.app import create_app
from api.miniapp_auth import verify_telegram_init_data
from core.config import Settings
from core.models import MediaAsset, MediaKind


BOT_TOKEN = "123456:unit-test-token"
OWNER_ID = 123456789


def signed_init_data(user_id=OWNER_ID, auth_date=None):
    auth_date = int(time.time()) if auth_date is None else auth_date
    values = {
        "auth_date": str(auth_date),
        "user": json.dumps({"id": user_id, "first_name": "Test"}, separators=(",", ":")),
        "query_id": "AAE-test",
    }
    check = "\n".join(f"{key}={value}" for key, value in sorted(values.items()))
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



def test_owner_can_add_move_trim_and_remove_timeline_clip(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects",
            json={"title": "Clip API test"},
            headers=headers,
        ).json()
        project_id = project["id"]
        asset = MediaAsset(
            project_id=project["id"],
            kind=MediaKind.VIDEO,
            original_filename="sample.mp4",
            storage_key="test/sample.mp4",
            size_bytes=100,
            duration_seconds=12,
        )
        client.app.state.runtime.database.save_media_asset(asset)
        track = client.post(
            f"/api/miniapp/projects/{project_id}/tracks",
            json={"name": "Video 1", "kind": "video"},
            headers=headers,
        ).json()

        created = client.post(
            f"/api/miniapp/projects/{project_id}/clips",
            json={
                "asset_id": str(asset.id),
                "track_id": track["id"],
                "timeline_start": 0,
                "source_in": 0,
                "source_out": 8,
                "playback_rate": 1,
            },
            headers=headers,
        )
        assert created.status_code == 201
        clip_id = created.json()["id"]

        moved = client.patch(
            f"/api/miniapp/projects/{project_id}/clips/{clip_id}/position",
            json={"timeline_start": 2},
            headers=headers,
        )
        assert moved.status_code == 200
        assert moved.json()["timeline_start"] == 2

        trimmed = client.patch(
            f"/api/miniapp/projects/{project_id}/clips/{clip_id}/trim",
            json={"source_in": 1, "source_out": 6},
            headers=headers,
        )
        assert trimmed.status_code == 200
        assert trimmed.json()["source_in"] == 1
        assert trimmed.json()["source_out"] == 6

        split = client.post(
            f"/api/miniapp/projects/{project_id}/clips/{clip_id}/split",
            json={"timeline_position": 4.5},
            headers=headers,
        )
        assert split.status_code == 201
        assert split.json()["left"]["source_out"] == 3.5
        left_id = split.json()["left"]["id"]

        removed = client.delete(
            f"/api/miniapp/projects/{project_id}/clips/{left_id}",
            headers=headers,
        )
        assert removed.status_code == 204


def test_owner_can_create_dissolve_transition_and_reject_unsupported_kind(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects",
            json={"title": "Transition API test"},
            headers=headers,
        ).json()
        project_id = project["id"]
        asset = MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="sample.mp4",
            storage_key="test/sample.mp4",
            size_bytes=100,
            duration_seconds=12,
        )
        client.app.state.runtime.database.save_media_asset(asset)
        track = client.post(
            f"/api/miniapp/projects/{project_id}/tracks",
            json={"name": "Video 1", "kind": "video"},
            headers=headers,
        ).json()

        clip_ids = []
        for start in (0, 6):
            clip = client.post(
                f"/api/miniapp/projects/{project_id}/clips",
                json={
                    "asset_id": str(asset.id),
                    "track_id": track["id"],
                    "timeline_start": start,
                    "source_in": 0,
                    "source_out": 8,
                },
                headers=headers,
            )
            assert clip.status_code == 201
            clip_ids.append(clip.json()["id"])

        created = client.post(
            f"/api/miniapp/projects/{project_id}/transitions",
            json={
                "from_clip_id": clip_ids[0],
                "to_clip_id": clip_ids[1],
                "kind": "dissolve",
                "duration_seconds": 1,
            },
            headers=headers,
        )
        assert created.status_code == 201
        assert created.json()["kind"] == "dissolve"
        assert created.json()["duration_seconds"] == 1
        transition_id = created.json()["id"]

        timeline = client.get(
            f"/api/miniapp/projects/{project_id}/timeline",
            headers=headers,
        )
        assert timeline.status_code == 200
        assert len(timeline.json()["timeline"]["transitions"]) == 1
        assert timeline.json()["timeline"]["transitions"][0]["id"] == transition_id

        removed = client.delete(
            f"/api/miniapp/projects/{project_id}/transitions/{transition_id}",
            headers=headers,
        )
        assert removed.status_code == 204
        timeline_after_delete = client.get(
            f"/api/miniapp/projects/{project_id}/timeline",
            headers=headers,
        )
        assert timeline_after_delete.json()["timeline"]["transitions"] == []

        unsupported = client.post(
            f"/api/miniapp/projects/{project_id}/transitions",
            json={
                "from_clip_id": clip_ids[0],
                "to_clip_id": clip_ids[1],
                "kind": "wipe",
                "duration_seconds": 1,
            },
            headers=headers,
        )
        assert unsupported.status_code == 422


def test_transition_api_rejects_clips_without_enough_overlap(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects",
            json={"title": "Transition overlap test"},
            headers=headers,
        ).json()
        project_id = project["id"]
        asset = MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="sample.mp4",
            storage_key="test/sample.mp4",
            size_bytes=100,
            duration_seconds=20,
        )
        client.app.state.runtime.database.save_media_asset(asset)
        track = client.post(
            f"/api/miniapp/projects/{project_id}/tracks",
            json={"name": "Video 1", "kind": "video"},
            headers=headers,
        ).json()
        clip_ids = []
        for start in (0, 8):
            clip = client.post(
                f"/api/miniapp/projects/{project_id}/clips",
                json={
                    "asset_id": str(asset.id),
                    "track_id": track["id"],
                    "timeline_start": start,
                    "source_in": 0,
                    "source_out": 8,
                },
                headers=headers,
            )
            clip_ids.append(clip.json()["id"])
        response = client.post(
            f"/api/miniapp/projects/{project_id}/transitions",
            json={
                "from_clip_id": clip_ids[0],
                "to_clip_id": clip_ids[1],
                "kind": "dissolve",
                "duration_seconds": 1,
            },
            headers=headers,
        )
    assert response.status_code == 422


def test_owner_can_update_clip_audio_settings(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects",
            json={"title": "Audio API test"},
            headers=headers,
        ).json()
        project_id = project["id"]
        asset = MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="with-audio.mp4",
            storage_key="test/with-audio.mp4",
            size_bytes=100,
            duration_seconds=8,
            has_audio=True,
        )
        client.app.state.runtime.database.save_media_asset(asset)
        track = client.post(
            f"/api/miniapp/projects/{project_id}/tracks",
            json={"name": "Video 1", "kind": "video"},
            headers=headers,
        ).json()
        clip = client.post(
            f"/api/miniapp/projects/{project_id}/clips",
            json={
                "asset_id": str(asset.id), "track_id": track["id"],
                "timeline_start": 0, "source_in": 0, "source_out": 8,
            },
            headers=headers,
        ).json()

        updated = client.patch(
            f"/api/miniapp/projects/{project_id}/clips/{clip['id']}/audio",
            json={
                "audio_volume": 0.5,
                "audio_muted": False,
                "audio_fade_in_seconds": 1,
                "audio_fade_out_seconds": 2,
            },
            headers=headers,
        )
        assert updated.status_code == 200
        assert updated.json()["audio_volume"] == 0.5
        assert updated.json()["audio_fade_in_seconds"] == 1

        invalid = client.patch(
            f"/api/miniapp/projects/{project_id}/clips/{clip['id']}/audio",
            json={"audio_volume": 3},
            headers=headers,
        )
        assert invalid.status_code == 422



def test_owner_can_create_update_and_delete_timed_captions(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects",
            json={"title": "Caption API test"},
            headers=headers,
        ).json()
        project_id = project["id"]
        asset = MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="sample.mp4",
            storage_key="test/sample.mp4",
            size_bytes=100,
            duration_seconds=8,
        )
        client.app.state.runtime.database.save_media_asset(asset)
        track = client.post(
            f"/api/miniapp/projects/{project_id}/tracks",
            json={"name": "Video 1", "kind": "video"},
            headers=headers,
        ).json()
        clip = client.post(
            f"/api/miniapp/projects/{project_id}/clips",
            json={
                "asset_id": str(asset.id), "track_id": track["id"],
                "timeline_start": 0, "source_in": 0, "source_out": 8,
            },
            headers=headers,
        ).json()

        created = client.post(
            f"/api/miniapp/projects/{project_id}/captions",
            json={
                "text": "Hello world", "start_seconds": 1, "end_seconds": 3,
                "position": "top", "font_size": 32, "text_color": "#12ABEF",
            },
            headers=headers,
        )
        assert created.status_code == 201
        caption_id = created.json()["id"]

        updated = client.patch(
            f"/api/miniapp/projects/{project_id}/captions/{caption_id}",
            json={"text": "Updated", "position": "center"},
            headers=headers,
        )
        assert updated.status_code == 200
        assert updated.json()["text"] == "Updated"
        assert updated.json()["position"] == "center"

        timeline = client.get(
            f"/api/miniapp/projects/{project_id}/timeline",
            headers=headers,
        )
        assert timeline.json()["timeline"]["captions"][0]["id"] == caption_id

        removed = client.delete(
            f"/api/miniapp/projects/{project_id}/captions/{caption_id}",
            headers=headers,
        )
        assert removed.status_code == 204

        invalid = client.post(
            f"/api/miniapp/projects/{project_id}/captions",
            json={"text": "Out of bounds", "start_seconds": 7, "end_seconds": 9},
            headers=headers,
        )
        assert invalid.status_code == 422


def test_owner_can_preview_ai_plan_without_saving_or_rendering(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects", json={"title": "AI preview"}, headers=headers
        ).json()
        runtime = client.app.state.runtime
        runtime.database.save_media_asset(MediaAsset(
            project_id=__import__("uuid").UUID(project["id"]),
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key="projects/test/clip.mp4",
            size_bytes=100,
            duration_seconds=6,
        ))
        timeline_before = runtime.database.get_timeline(__import__("uuid").UUID(project["id"]))
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={"instruction": "Make a fast cinematic 5 seconds video"},
            headers=headers,
        )
        timeline_after = runtime.database.get_timeline(__import__("uuid").UUID(project["id"]))
        jobs = runtime.database.list_render_jobs(__import__("uuid").UUID(project["id"]))
    assert response.status_code == 200
    assert response.json()["saved"] is False
    assert response.json()["render_started"] is False
    assert response.json()["plan"]["timeline"]["duration_seconds"] == 5
    assert response.json()["storyboards"] == []
    assert response.json()["scene_analysis_warnings"]
    assert timeline_after == timeline_before
    assert jobs == []


def test_ai_text_provider_is_not_called_without_explicit_opt_in(tmp_path, monkeypatch):
    from ai.editor_brain import AIEditingBrain

    async def forbidden(*args, **kwargs):
        raise AssertionError("Text AI provider must not be called without explicit opt-in")

    monkeypatch.setattr(AIEditingBrain, "interpret", forbidden)
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects", json={"title": "No text AI consent"}, headers=headers
        ).json()
        project_id = __import__("uuid").UUID(project["id"])
        client.app.state.runtime.database.save_media_asset(MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key=f"projects/{project_id}/media/clip.mp4",
            size_bytes=100,
            duration_seconds=6,
        ))
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={"instruction": "Make a cinematic montage"},
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json()["ai_planning_requested"] is False
    assert response.json()["ai_provider_used"] is None
    assert response.json()["saved"] is False
    assert response.json()["render_started"] is False


def test_ai_plan_preview_requires_owner_authentication(tmp_path):
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        response = client.post(
            f"/api/miniapp/projects/{__import__('uuid').uuid4()}/ai/plan",
            json={"instruction": "Make a video"},
        )
    assert response.status_code == 401



def test_ai_plan_preview_includes_storyboard_without_saving_media(tmp_path, monkeypatch):
    from ai.scene_analyzer import SceneBoundary, SceneAnalyzer
    from ai.keyframe_extractor import KeyframeExtractor, KeyframeThumbnail
    from ai.motion_activity_analyzer import MotionActivityAnalyzer, SceneMotionActivity

    monkeypatch.setattr(
        MotionActivityAnalyzer,
        "analyze_scenes",
        lambda self, media_path, scenes: [
            SceneMotionActivity(
                start_seconds=scene.start_seconds,
                end_seconds=scene.end_seconds,
                sample_count=2,
                mean_activity=0.025,
                peak_activity=0.08,
                level="moderate",
            )
            for scene in scenes
        ],
    )
    monkeypatch.setattr(
        KeyframeExtractor,
        "extract",
        lambda self, media_path, timestamps: [
            KeyframeThumbnail(1.0, "image/jpeg", "anBlZw==")
        ],
    )
    monkeypatch.setattr(
        SceneAnalyzer,
        "analyze",
        lambda self, media_path: [SceneBoundary(2.0), SceneBoundary(4.0)],
    )
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects", json={"title": "Storyboard preview"}, headers=headers
        ).json()
        runtime = client.app.state.runtime
        project_id = __import__("uuid").UUID(project["id"])
        storage_key = f"projects/{project_id}/media/clip.mp4"
        media_path = runtime.media_storage.resolve(storage_key)
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"test video placeholder")
        asset = MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key=storage_key,
            size_bytes=22,
            duration_seconds=6,
        )
        runtime.database.save_media_asset(asset)
        timeline_before = runtime.database.get_timeline(project_id)
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={"instruction": "Make a calm video"},
            headers=headers,
        )
        timeline_after = runtime.database.get_timeline(project_id)
        jobs = runtime.database.list_render_jobs(project_id)

    assert response.status_code == 200
    storyboard = response.json()["storyboards"][0]
    assert storyboard["detected_boundaries"] == 2
    assert [scene["keyframe_seconds"] for scene in storyboard["scenes"]] == [1, 3, 5]
    assert len(storyboard["motion_activity"]) == 3
    assert storyboard["motion_activity"][0]["level"] == "moderate"
    assert "keyframes" not in storyboard
    assert response.json()["saved"] is False
    assert response.json()["render_started"] is False
    assert timeline_after == timeline_before
    assert jobs == []



def test_ai_plan_ai_opt_in_without_configured_provider_uses_local_fallback(tmp_path):
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects", json={"title": "AI fallback"}, headers=headers
        ).json()
        project_id = __import__("uuid").UUID(project["id"])
        client.app.state.runtime.database.save_media_asset(MediaAsset(
            project_id=project_id,
            kind=MediaKind.IMAGE,
            original_filename="still.jpg",
            storage_key=f"projects/{project_id}/media/still.jpg",
            size_bytes=10,
        ))
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={"instruction": "Make a cinematic video", "use_ai": True},
            headers=headers,
        )
    assert response.status_code == 200
    data = response.json()
    assert data["ai_planning_requested"] is True
    assert data["ai_provider_used"] is None
    assert data["plan"]["intent"]["style"] == "cinematic"
    assert data["saved"] is False
    assert data["render_started"] is False


def test_ai_visual_analysis_is_off_by_default_and_never_instantiates_provider(tmp_path, monkeypatch):
    from ai.providers.openrouter_vision import OpenRouterVisionProvider

    def forbidden(*args, **kwargs):
        raise AssertionError("Vision provider must not be constructed without explicit opt-in")

    monkeypatch.setattr(OpenRouterVisionProvider, "__init__", forbidden)
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects", json={"title": "Private visual preview"}, headers=headers
        ).json()
        project_id = __import__("uuid").UUID(project["id"])
        storage_key = f"projects/{project_id}/media/clip.mp4"
        media_path = client.app.state.runtime.media_storage.resolve(storage_key)
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"test video placeholder")
        client.app.state.runtime.database.save_media_asset(MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key=storage_key,
            size_bytes=22,
            duration_seconds=6,
        ))
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={"instruction": "Make a short montage"},
            headers=headers,
        )
    assert response.status_code == 200
    assert response.json()["visual_analysis_requested"] is False
    assert response.json()["visual_analysis"] is None
    assert response.json()["creative_decisions"]["decisions"] == []
    assert any(item["code"] == "no_scene_decisions" for item in response.json()["creative_decisions"]["warnings"])


def test_ai_visual_opt_in_uses_mock_provider_only_with_key_and_frames(tmp_path, monkeypatch):
    from ai.scene_analyzer import SceneBoundary, SceneAnalyzer
    from ai.keyframe_extractor import KeyframeExtractor, KeyframeThumbnail
    from ai.providers.openrouter_vision import OpenRouterVisionProvider
    from ai.visual_models import StoryboardVisualAnalysis, VisualFrameAnalysis

    calls = {}

    def fake_extract(self, media_path, timestamps):
        return [KeyframeThumbnail(1.0, "image/jpeg", "anBlZw==")]

    async def fake_analyze(self, *, instruction, frames, response_model):
        calls["instruction"] = instruction
        calls["frame_count"] = len(frames)
        calls["frame_ids"] = [frame.frame_id for frame in frames]
        assert response_model is StoryboardVisualAnalysis
        return StoryboardVisualAnalysis(
            frames=[VisualFrameAnalysis(
                frame_id=frames[0].frame_id,
                timestamp_seconds=1.0,
                description="A person walking outdoors",
                visible_subjects=["person"],
                confidence=0.7,
                uncertainty_notes=["The exact activity is not fully clear."],
            )],
            overall_summary="Outdoor walking scene.",
            editing_opportunities=["Use as an establishing shot."],
        )

    monkeypatch.setattr(KeyframeExtractor, "extract", fake_extract)
    monkeypatch.setattr(SceneAnalyzer, "analyze", lambda self, path: [SceneBoundary(3.0)])
    monkeypatch.setattr(OpenRouterVisionProvider, "analyze_frames", fake_analyze)

    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        runtime = client.app.state.runtime
        runtime.settings.bot_token = BOT_TOKEN
        runtime.settings.openrouter_api_key = "test-key"
        project = client.post(
            "/api/miniapp/projects", json={"title": "Opt-in visual preview"}, headers=headers
        ).json()
        project_id = __import__("uuid").UUID(project["id"])
        storage_key = f"projects/{project_id}/media/clip.mp4"
        media_path = runtime.media_storage.resolve(storage_key)
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"test video placeholder")
        asset = MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key=storage_key,
            size_bytes=22,
            duration_seconds=6,
        )
        runtime.database.save_media_asset(asset)
        before = runtime.database.get_timeline(project_id)
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={
                "instruction": "Make a calm travel montage",
                "analyze_visuals": True,
            },
            headers=headers,
        )
        after = runtime.database.get_timeline(project_id)
        jobs = runtime.database.list_render_jobs(project_id)

    assert response.status_code == 200
    assert response.json()["visual_analysis_requested"] is True
    assert response.json()["visual_analysis"]["overall_summary"] == "Outdoor walking scene."
    assert all("keyframes" not in item for item in response.json()["storyboards"])
    assert "data_base64" not in response.text
    creative = response.json()["creative_decisions"]
    assert creative["visual_context"] == "Outdoor walking scene."
    assert len(creative["decisions"]) == 2
    assert creative["estimated_duration_seconds"] == 6
    assert calls == {
        "instruction": "Make a calm travel montage",
        "frame_count": 1,
        "frame_ids": [f"{asset.id}:1.000"],
    }
    assert before == after
    assert jobs == []


def test_ai_visual_frame_budget_is_shared_across_videos(tmp_path, monkeypatch):
    from ai.scene_analyzer import SceneBoundary, SceneAnalyzer
    from ai.keyframe_extractor import KeyframeExtractor, KeyframeThumbnail
    from ai.motion_activity_analyzer import MotionActivityAnalyzer
    from ai.providers.openrouter_vision import OpenRouterVisionProvider
    from ai.visual_models import StoryboardVisualAnalysis, VisualFrameAnalysis

    calls = {}

    def fake_extract(self, media_path, timestamps):
        return [
            KeyframeThumbnail(timestamp, "image/jpeg", "anBlZw==")
            for timestamp in timestamps[:6]
        ]

    async def fake_analyze(self, *, instruction, frames, response_model):
        calls["frame_ids"] = [frame.frame_id for frame in frames]
        calls["timestamps"] = [frame.timestamp_seconds for frame in frames]
        assert response_model is StoryboardVisualAnalysis
        return StoryboardVisualAnalysis(
            frames=[
                VisualFrameAnalysis(
                    frame_id=frame.frame_id,
                    timestamp_seconds=frame.timestamp_seconds,
                    description=f"Frame {index + 1}",
                    confidence=0.8,
                )
                for index, frame in enumerate(frames)
            ],
            overall_summary="Frames sampled from both source videos.",
        )

    monkeypatch.setattr(
        SceneAnalyzer, "analyze",
        lambda self, media_path: [SceneBoundary(float(value)) for value in range(1, 8)],
    )
    monkeypatch.setattr(KeyframeExtractor, "extract", fake_extract)
    monkeypatch.setattr(MotionActivityAnalyzer, "analyze_scenes", lambda self, path, scenes: [])
    monkeypatch.setattr(OpenRouterVisionProvider, "analyze_frames", fake_analyze)

    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        runtime = client.app.state.runtime
        runtime.settings.bot_token = BOT_TOKEN
        runtime.settings.openrouter_api_key = "test-key"
        project = client.post(
            "/api/miniapp/projects", json={"title": "Balanced visual sample"}, headers=headers
        ).json()
        project_id = __import__("uuid").UUID(project["id"])
        assets = []
        for filename in ("first.mp4", "second.mp4"):
            storage_key = f"projects/{project_id}/media/{filename}"
            media_path = runtime.media_storage.resolve(storage_key)
            media_path.parent.mkdir(parents=True, exist_ok=True)
            media_path.write_bytes(b"test video placeholder")
            asset = MediaAsset(
                project_id=project_id,
                kind=MediaKind.VIDEO,
                original_filename=filename,
                storage_key=storage_key,
                size_bytes=22,
                duration_seconds=8,
            )
            runtime.database.save_media_asset(asset)
            assets.append(asset)

        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={
                "instruction": "Make a travel montage",
                "analyze_visuals": True,
            },
            headers=headers,
        )

    assert response.status_code == 200
    selected_ids = calls["frame_ids"]
    assert len(selected_ids) == 6
    asset_prefixes = [frame_id.split(":", 1)[0] for frame_id in selected_ids]
    assert asset_prefixes == [
        str(assets[0].id), str(assets[1].id),
        str(assets[0].id), str(assets[1].id),
        str(assets[0].id), str(assets[1].id),
    ]
    # Each asset contributes early, middle, and later samples, not just its opening.
    assert calls["timestamps"] == [0.5, 0.5, 2.5, 2.5, 5.5, 5.5]
    assert len(response.json()["visual_analysis"]["frames"]) == 6


def test_ai_visual_opt_in_without_api_key_sends_no_frames(tmp_path, monkeypatch):
    from ai.providers.openrouter_vision import OpenRouterVisionProvider

    def forbidden(*args, **kwargs):
        raise AssertionError("Provider must not be constructed without an API key")

    monkeypatch.setattr(OpenRouterVisionProvider, "__init__", forbidden)
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        client.app.state.runtime.settings.bot_token = BOT_TOKEN
        project = client.post(
            "/api/miniapp/projects", json={"title": "No key"}, headers=headers
        ).json()
        project_id = __import__("uuid").UUID(project["id"])
        storage_key = f"projects/{project_id}/media/clip.mp4"
        media_path = client.app.state.runtime.media_storage.resolve(storage_key)
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"test video placeholder")
        client.app.state.runtime.database.save_media_asset(MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key=storage_key,
            size_bytes=22,
            duration_seconds=6,
        ))
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={"instruction": "Make a video", "analyze_visuals": True},
            headers=headers,
        )
    assert response.status_code == 200
    assert response.json()["visual_analysis"] is None
    assert any("No frames were sent" in warning for warning in response.json()["visual_analysis_warnings"])


def test_ai_visual_opt_in_is_blocked_when_openrouter_paid_billing_is_enabled(tmp_path, monkeypatch):
    from ai.keyframe_extractor import KeyframeExtractor, KeyframeThumbnail
    from ai.scene_analyzer import SceneAnalyzer
    from ai.providers.openrouter_vision import OpenRouterVisionProvider

    def forbidden(*args, **kwargs):
        raise AssertionError("Visual provider must not be constructed when paid billing is enabled")

    monkeypatch.setattr(OpenRouterVisionProvider, "__init__", forbidden)
    monkeypatch.setattr(SceneAnalyzer, "analyze", lambda self, path: [])
    monkeypatch.setattr(
        KeyframeExtractor,
        "extract",
        lambda self, path, timestamps: [KeyframeThumbnail(1.0, "image/jpeg", "anBlZw==")],
    )
    headers = {"Authorization": f"tma {signed_init_data()}"}
    with make_client(tmp_path) as client:
        runtime = client.app.state.runtime
        runtime.settings.bot_token = BOT_TOKEN
        runtime.settings.openrouter_api_key = "test-key"
        runtime.settings.openrouter_paid_billing_enabled = True
        project = client.post(
            "/api/miniapp/projects", json={"title": "Paid billing guard"}, headers=headers
        ).json()
        project_id = __import__("uuid").UUID(project["id"])
        storage_key = f"projects/{project_id}/media/clip.mp4"
        media_path = runtime.media_storage.resolve(storage_key)
        media_path.parent.mkdir(parents=True, exist_ok=True)
        media_path.write_bytes(b"test video placeholder")
        runtime.database.save_media_asset(MediaAsset(
            project_id=project_id,
            kind=MediaKind.VIDEO,
            original_filename="clip.mp4",
            storage_key=storage_key,
            size_bytes=22,
            duration_seconds=6,
        ))
        response = client.post(
            f"/api/miniapp/projects/{project['id']}/ai/plan",
            json={"instruction": "Analyze the visuals", "analyze_visuals": True},
            headers=headers,
        )

    assert response.status_code == 200
    assert response.json()["visual_analysis"] is None
    assert any("paid billing is marked enabled" in warning for warning in response.json()["visual_analysis_warnings"])
