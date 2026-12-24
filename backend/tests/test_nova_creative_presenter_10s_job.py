"""10-second presenter job wiring stays fail-closed without cleared Crystal footage."""

from __future__ import annotations

from app.core.nova.creative_studio.export import _duration_band_ok
from app.core.nova.creative_studio.generation import assemble_short_video
from app.core.nova.creative_studio.models import DURATIONS
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore


SCRIPT = "Meet AMICOR. Discover smarter technology for your everyday business needs at getamicor.com."


def _service() -> CreativeStudioService:
    return CreativeStudioService(CreativeStudioStore())


def test_ten_second_duration_is_allowed_and_storyboard_uses_saved_script():
    assert 10 in DURATIONS
    board = assemble_short_video(
        topic="AMICOR presenter",
        audience="business owners",
        platform="YouTube",
        duration_target=10,
        style="clean social",
        tone="clear",
        cta="Visit getamicor.com.",
        brand_name="AMICOR",
    )
    assert abs(sum(float(scene["duration_seconds"]) for scene in board["scenes"]) - 10.0) < 0.01

    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "platform": "YouTube", "duration_target": 10},
    )
    svc._save_text_asset(
        owner_id="owner-10s",
        project_id=project["id"],
        kind="presenter_script",
        title="Talking presenter script",
        content=SCRIPT,
        status="GENERATED",
    )
    storyboard = svc.generate_storyboard("owner-10s", project["id"])
    assert storyboard["duration_target"] == 10
    assert storyboard["assembly"]["full_script"] == SCRIPT
    assert storyboard["media_generated"] is False
    assert len(storyboard["scenes"]) == 1
    assert storyboard["scenes"][0]["voiceover_text"] == SCRIPT
    assert abs(sum(float(scene["duration_seconds"]) for scene in storyboard["scenes"]) - 10.0) < 0.01
    polled = svc.get_generation_job("owner-10s", project["id"], storyboard["job"]["id"])
    assert polled["media_generated"] is False
    locked = svc.generate_storyboard(
        "owner-10s",
        project["id"],
        visual_style="photorealistic",
        character={"name": "Crystal", "identity_key": "crystal-office"},
    )
    assert "crystal-office" in locked["scenes"][0]["visual_prompt"]
    assert locked["scenes"][0]["voiceover_text"] == SCRIPT


def test_presenter_job_binds_script_and_blocks_without_cleared_crystal_footage():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "platform": "YouTube", "duration_target": 30},
    )
    first = svc.start_presenter_commercial_job(
        "owner-10s",
        project["id"],
        script=SCRIPT,
        voice="coral",
        duration_seconds=10,
        footage_asset_id=None,
        background="bright_executive_office",
    )
    second = svc.start_presenter_commercial_job(
        "owner-10s",
        project["id"],
        script=SCRIPT,
        voice="coral",
        duration_seconds=10,
        footage_asset_id=None,
        background="bright_executive_office",
    )
    assert first["job"]["id"] != second["job"]["id"]
    assert first["job"]["status"] == "BLOCKED"
    assert first["media_generated"] is False
    assert first["paid_provider_charges"] is False
    assert first["video_provider_status"] == "LOCAL_RENDER"
    assert first["binding"]["script"] == SCRIPT
    assert first["binding"]["voice"] == "coral"
    assert first["binding"]["duration_seconds"] == 10
    assert first["binding"]["background"] == "bright_executive_office"
    assert "AH-mih-kor" in first["binding"]["spoken_script"]
    assert "get AH-mih-kor dot com" in first["binding"]["spoken_script"]
    assert any(item.startswith("PRESENTER_FOOTAGE_UNAVAILABLE") for item in first["blockers"])
    videos = [
        asset
        for asset in svc.store.list_assets(project["id"], "owner-10s")
        if asset.kind == "video"
    ]
    assert videos == []
    polled = svc.get_generation_job("owner-10s", project["id"], first["job"]["id"])
    assert polled["binding"]["script_sha256"] == first["binding"]["script_sha256"]
    assert polled["download_asset_id"] is None
    assert polled["media_generated"] is False


def test_generated_image_job_reports_media():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    image = svc._save_text_asset(
        owner_id="owner-10s",
        project_id=project["id"],
        kind="image",
        title="Presenter still",
        content="still",
        status="GENERATED",
        url="/media/nova-creative/still.png",
    )
    job = svc._start_job("owner-10s", project["id"], "image")
    svc._finish_job(job, status="GENERATED", message="Image saved.", asset_ids=[image.id], provider="local")
    polled = svc.get_generation_job("owner-10s", project["id"], job.id)
    assert polled["media_generated"] is True


def test_ten_second_export_band_does_not_accept_a_fifteen_second_file():
    assert _duration_band_ok(10.0, 10) is True
    assert _duration_band_ok(15.0, 10) is False
    assert _duration_band_ok(15.0, 15) is True


def test_cancel_does_not_apply_to_a_scene_job():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    job = svc._start_job("owner-10s", project["id"], "video")
    try:
        svc.cancel_generation_job("owner-10s", project["id"], job.id)
    except Exception as exc:
        assert "10 second presenter job" in str(exc)
    else:
        raise AssertionError("scene jobs must not be cancelled by the presenter control")
    still = svc.get_generation_job("owner-10s", project["id"], job.id)
    assert still["job"]["status"] == "RUNNING"


def test_presenter_job_rejects_a_non_ten_second_duration():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 30},
    )
    try:
        svc.start_presenter_commercial_job(
            "owner-10s",
            project["id"],
            script=SCRIPT,
            voice="coral",
            duration_seconds=30,
            footage_asset_id=None,
            background="bright_executive_office",
        )
    except Exception as exc:
        assert "10 second" in str(exc)
    else:
        raise AssertionError("30 second jobs must not start on the 10 second presenter path")


def test_authorized_footage_runs_local_renderer_and_isolates_output(monkeypatch, tmp_path):
    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    footage = tmp_path / "authorized.mp4"
    footage.write_bytes(b"authorized-presenter-footage")
    commercial = tmp_path / "presenter-10s.mp4"
    commercial.write_bytes(b"job-owned-mp4")

    def fake_render(**kwargs):
        assert kwargs["footage_path"] == footage
        assert "AH-mih-kor" not in kwargs["script"]
        return {
            "commercial": str(commercial),
            "sha256": "abc123",
            "duration_seconds": 10.0,
            "elapsed_seconds": 1.25,
            "timings": {"composite": 1.0},
            "lip_sync": False,
            "lip_sync_engine": {"blockers": ["No commercially cleared photoreal lip-sync engine is installed on this host"]},
        }

    monkeypatch.setattr(renderer, "render_presenter_job", fake_render)
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._resolve_creative_media_url",
        lambda url: footage,
    )
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )

    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    asset = svc._save_text_asset(
        owner_id="owner-10s",
        project_id=project["id"],
        kind="video",
        title="Authorized presenter footage",
        content="",
        status="GENERATED",
        url="/media/nova-creative/authorized.mp4",
        metadata={"authorized_presenter_footage": True, "presenter_id": "customer-a"},
    )
    result = svc.start_presenter_commercial_job(
        "owner-10s",
        project["id"],
        script=SCRIPT,
        voice="coral",
        duration_seconds=10,
        footage_asset_id=asset.id,
        background="bright_executive_office",
        wait=True,
    )
    assert result["job"]["status"] == "GENERATED"
    assert result["media_generated"] is True
    assert result["download_asset_id"]
    assert result["download_asset_id"] != asset.id
    video = next(row for row in svc.store.list_assets(project["id"], "owner-10s") if row.id == result["download_asset_id"])
    assert video.metadata["job_id"] == result["job"]["id"]
    other = svc.create_project(
        "owner-other",
        {"title": "Other", "project_type": "promo_video", "duration_target": 10},
    )
    try:
        svc.open_asset_file("owner-other", other["id"], video.id)
    except Exception as exc:
        assert "not found" in str(exc).lower() or "NOT_FOUND" in str(exc)
    else:
        raise AssertionError("another owner must not open this job output")


def test_register_crystal_footage_verifies_recovered_hash(monkeypatch, tmp_path):
    from app.core.nova.creative_studio.presenter_job_renderer import CRYSTAL_MOTION_SHA256, crystal_motion_path

    path = crystal_motion_path()
    if not path.is_file():
        return
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    registered = svc.register_authorized_presenter_footage("owner-10s", project["id"], presenter_id="crystal")
    assert registered["sha256"] == CRYSTAL_MOTION_SHA256
    assert registered["asset"]["metadata"]["authorized_crystal_footage"] is True
    assert registered["asset"]["metadata"]["finished_commercial"] is False
