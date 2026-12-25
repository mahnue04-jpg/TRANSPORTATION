"""10-second presenter job wiring stays fail-closed without cleared Crystal footage."""

from __future__ import annotations

from pathlib import Path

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
    saved = svc.store.get_project(project["id"], "owner-10s")
    assert saved.duration_target == 30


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
    job_frames = tmp_path / "presenter-jobs"
    assert not job_frames.exists() or not any(job_frames.rglob("*"))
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


def test_storyboard_coerces_a_previously_stored_unsupported_duration():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "platform": "YouTube", "duration_target": 30},
    )
    row = svc.store.get_project(project["id"], "owner-10s")
    row.duration_target = 12
    svc.store.save_project(row)
    storyboard = svc.generate_storyboard("owner-10s", project["id"])
    assert storyboard["duration_target"] == 30


def test_cancelled_presenter_job_cannot_be_rewritten_by_progress():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    job = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    svc._progress_job(job, progress=0.2, message="Rendering")
    svc.cancel_generation_job("owner-10s", project["id"], job.id)
    current = next(row for row in svc.store.list_jobs(project["id"], "owner-10s") if row.id == job.id)
    svc._progress_job(current, progress=0.9, message="Still rendering")
    svc._finish_job(current, status="GENERATED", message="done", asset_ids=[], provider="local_presenter_renderer")
    finished = svc.get_generation_job("owner-10s", project["id"], job.id)
    assert finished["job"]["status"] == "CANCELLED"
    assert finished["media_generated"] is False


def test_cancel_during_render_does_not_keep_job_output(monkeypatch, tmp_path):
    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    footage = tmp_path / "authorized.mp4"
    footage.write_bytes(b"authorized-presenter-footage")
    commercial = tmp_path / "presenter-10s.mp4"
    commercial.write_bytes(b"job-owned-mp4")
    holder = {}

    def fake_render(**kwargs):
        svc = holder["svc"]
        project_id = holder["project_id"]
        job = next(row for row in svc.store.list_jobs(project_id, "owner-10s") if row.kind == "presenter_commercial_10s")
        svc.cancel_generation_job("owner-10s", project_id, job.id)
        return {
            "commercial": str(commercial),
            "sha256": "abc123",
            "duration_seconds": 10.0,
            "elapsed_seconds": 1.0,
            "timings": {},
            "lip_sync": False,
            "lip_sync_engine": {"blockers": []},
        }

    monkeypatch.setattr(renderer, "render_presenter_job", fake_render)
    monkeypatch.setattr("app.core.nova.creative_studio.providers._resolve_creative_media_url", lambda url: footage)
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )
    svc = _service()
    holder["svc"] = svc
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    holder["project_id"] = project["id"]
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
    assert result["job"]["status"] == "CANCELLED"
    assert result["media_generated"] is False
    assert result["download_asset_id"] is None
    assert not (tmp_path / f"{result['job']['id']}-presenter-10s.mp4").exists()


def test_customer_footage_upload_is_authorized_and_isolated(monkeypatch, tmp_path):
    import subprocess

    clip = tmp_path / "customer.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=3",
            "-pix_fmt", "yuv420p", str(clip),
        ],
        check=True,
        capture_output=True,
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
    uploaded = svc.upload_presenter_footage(
        "owner-10s",
        project["id"],
        data=clip.read_bytes(),
        filename="customer.mp4",
        presenter_id="customer-b",
    )
    assert uploaded["asset"]["metadata"]["authorized_presenter_footage"] is True
    assert uploaded["asset"]["metadata"]["presenter_id"] == "customer-b"
    other = svc.create_project(
        "owner-other",
        {"title": "Other", "project_type": "promo_video", "duration_target": 10},
    )
    try:
        svc.authorize_presenter_footage("owner-other", other["id"], uploaded["asset"]["id"])
    except Exception as exc:
        assert "not found" in str(exc).lower() or "NOT_FOUND" in str(exc)
    else:
        raise AssertionError("another owner must not authorize this footage")


def test_non_crystal_source_time_stays_inside_the_clip():
    from app.core.nova.creative_studio.presenter_job_renderer import _source_time

    duration = 6.0
    for index in (0, 48, 96, 180, 239):
        stamp = _source_time(index, duration, crystal_timeline=False)
        assert 0 <= stamp <= duration


def test_overlong_narration_fails_instead_of_truncating(monkeypatch, tmp_path):
    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    dest = tmp_path / "narration.wav"

    async def fake_save():
        dest.with_suffix(".mp3").write_bytes(b"mp3")

    class FakeCommunicate:
        def __init__(self, *args, **kwargs):
            assert kwargs.get("rate") == "+0%"

        async def save(self, path):
            dest.with_suffix(".mp3").write_bytes(b"mp3")

    monkeypatch.setattr(renderer, "_wav_duration", lambda path: 9.4)
    monkeypatch.setitem(__import__("sys").modules, "edge_tts", type("edge_tts", (), {"Communicate": FakeCommunicate}))
    monkeypatch.setattr(renderer.subprocess, "run", lambda *args, **kwargs: dest.write_bytes(b"wav"))
    try:
        renderer.synthesize_narration(SCRIPT, "coral", dest)
    except renderer.PresenterRenderError as exc:
        assert exc.code == "NARRATION_TOO_LONG"
    else:
        raise AssertionError("overlong narration must fail closed")


def test_second_active_presenter_job_is_rejected():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    job = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    svc._progress_job(job, progress=0.1, message="Rendering")
    try:
        svc.start_presenter_commercial_job(
            "owner-10s",
            project["id"],
            script=SCRIPT,
            voice="coral",
            duration_seconds=10,
            footage_asset_id=None,
            background="bright_executive_office",
        )
    except Exception as exc:
        assert "already running" in str(exc)
    else:
        raise AssertionError("a second presenter job must wait for the active job")


def test_interrupted_presenter_job_is_marked_error():
    from app.core.nova.creative_studio.router import _recover_presenter_jobs

    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    job = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    svc._progress_job(job, progress=0.4, message="Rendering")
    stale = next(row for row in svc.store.list_jobs(project["id"], "owner-10s") if row.id == job.id)
    stale.updated_at = "2026-12-24T00:00:00+00:00"
    svc.store.save_job(stale, create=False)
    _recover_presenter_jobs(svc, "owner-10s", project["id"])
    recovered = svc.get_generation_job("owner-10s", project["id"], job.id)
    assert recovered["job"]["status"] == "ERROR"
    assert recovered["media_generated"] is False


def test_presenter_job_updated_within_extraction_window_is_not_interrupted():
    from datetime import datetime, timedelta, timezone

    from app.core.nova.creative_studio.router import _recover_presenter_jobs

    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    job = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    current = next(row for row in svc.store.list_jobs(project["id"], "owner-10s") if row.id == job.id)
    current.updated_at = (datetime.now(timezone.utc) - timedelta(seconds=60)).isoformat()
    svc.store.save_job(current, create=False)
    _recover_presenter_jobs(svc, "owner-10s", project["id"])
    still = svc.get_generation_job("owner-10s", project["id"], job.id)
    assert still["job"]["status"] == "RUNNING"


def test_heartbeat_does_not_reopen_a_finished_presenter_job():
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    job = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    svc._finish_job(job, status="GENERATED", message="done", asset_ids=["casset_keep"], provider="local_presenter_renderer")
    svc.store.touch_job_heartbeat(job.id, "owner-10s", "2026-12-24T23:59:00+00:00")
    finished = next(row for row in svc.store.list_jobs(project["id"], "owner-10s") if row.id == job.id)
    assert finished.status == "GENERATED"
    assert finished.result_asset_ids == ["casset_keep"]

    from app.core.nova.creative_studio.schema_ensure import ensure_nova_creative_schema
    from app.core.nova.creative_studio.store import DbCreativeStudioStore
    from app.db.session import SessionLocal, engine

    ensure_nova_creative_schema(engine)
    db = SessionLocal()
    heartbeat_db = SessionLocal()
    try:
        worker = CreativeStudioService(DbCreativeStudioStore(db))
        project = worker.create_project(
            "owner-heartbeat",
            {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
        )
        db_job = worker._start_job("owner-heartbeat", project["id"], "presenter_commercial_10s")
        worker._finish_job(db_job, status="GENERATED", message="done", asset_ids=["casset_db"], provider="local_presenter_renderer")
        DbCreativeStudioStore(heartbeat_db).touch_job_heartbeat(db_job.id, "owner-heartbeat", "2026-12-24T23:59:00+00:00")
        saved = next(row for row in worker.store.list_jobs(project["id"], "owner-heartbeat") if row.id == db_job.id)
        assert saved.status == "GENERATED"
        assert saved.result_asset_ids == ["casset_db"]
    finally:
        db.close()
        heartbeat_db.close()


def test_recent_presenter_job_is_not_marked_interrupted():
    from app.core.nova.creative_studio.router import _recover_presenter_jobs

    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    job = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    svc._progress_job(job, progress=0.2, message="Rendering")
    _recover_presenter_jobs(svc, "owner-10s", project["id"])
    current = svc.get_generation_job("owner-10s", project["id"], job.id)
    assert current["job"]["status"] == "RUNNING"


def test_ten_second_job_script_is_separate_from_the_long_default():
    from pathlib import Path

    html = (Path(__file__).resolve().parents[1] / "static/nova-creative/index.html").read_text(encoding="utf-8")
    js = (Path(__file__).resolve().parents[1] / "static/nova-creative/creative.js").read_text(encoding="utf-8")
    assert 'id="presenter-job-script"' in html
    assert SCRIPT in html
    assert 'presenter-job-script' in js
    assert "Meet AMICOR Nova, your AI operations workspace" in html


def test_concurrent_presenter_starts_keep_one_active_job(monkeypatch, tmp_path):
    import threading

    footage = tmp_path / "authorized.mp4"
    footage.write_bytes(b"authorized-presenter-footage")
    monkeypatch.setattr("app.core.nova.creative_studio.providers._resolve_creative_media_url", lambda url: footage)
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
    results = []
    errors = []

    def start():
        try:
            results.append(
                svc.start_presenter_commercial_job(
                    "owner-10s",
                    project["id"],
                    script=SCRIPT,
                    voice="coral",
                    duration_seconds=10,
                    footage_asset_id=asset.id,
                    background="bright_executive_office",
                    wait=False,
                )
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=start) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    active = [
        row
        for row in svc.store.list_jobs(project["id"], "owner-10s")
        if row.kind == "presenter_commercial_10s" and row.status in {"QUEUED", "RUNNING"}
    ]
    assert len(results) == 1
    assert len(errors) == 1
    assert "already running" in str(errors[0])
    assert len(active) == 1
    presenter_jobs = [row for row in svc.store.list_jobs(project["id"], "owner-10s") if row.kind == "presenter_commercial_10s"]
    assert len(presenter_jobs) == 1


def test_rejected_duplicate_presenter_job_is_removed(monkeypatch):
    svc = _service()
    project = svc.create_project(
        "owner-10s",
        {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
    )
    winner = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    real_list = svc.store.list_jobs
    calls = {"count": 0}

    def hide_first_active_check(project_id, owner_id):
        calls["count"] += 1
        rows = real_list(project_id, owner_id)
        if calls["count"] == 1:
            return [row for row in rows if row.id != winner.id]
        return rows

    monkeypatch.setattr(svc.store, "list_jobs", hide_first_active_check)
    try:
        svc.start_presenter_commercial_job(
            "owner-10s",
            project["id"],
            script=SCRIPT,
            voice="coral",
            duration_seconds=10,
            footage_asset_id=None,
            background="bright_executive_office",
            wait=False,
        )
    except Exception as exc:
        assert "already running" in str(exc)
    else:
        raise AssertionError("the later presenter start must be rejected")
    remaining = [row for row in real_list(project["id"], "owner-10s") if row.kind == "presenter_commercial_10s"]
    assert [row.id for row in remaining] == [winner.id]
    assert remaining[0].status == "RUNNING"
    loser = svc._start_job("owner-10s", project["id"], "presenter_commercial_10s")
    svc.store.delete_job(loser.id, "owner-10s")
    svc._finish_job(loser, status="ERROR", message="Presenter render was interrupted.", asset_ids=[], provider="local_presenter_renderer")
    after = [row.id for row in real_list(project["id"], "owner-10s") if row.kind == "presenter_commercial_10s"]
    assert loser.id not in after
    assert winner.id in after


def test_database_cancel_survives_a_stale_worker_session():
    from app.core.nova.creative_studio.schema_ensure import ensure_nova_creative_schema
    from app.core.nova.creative_studio.store import DbCreativeStudioStore
    from app.db.session import SessionLocal, engine

    ensure_nova_creative_schema(engine)
    worker_db = SessionLocal()
    cancel_db = SessionLocal()
    try:
        worker = CreativeStudioService(DbCreativeStudioStore(worker_db))
        canceller = CreativeStudioService(DbCreativeStudioStore(cancel_db))
        project = worker.create_project(
            "owner-stale",
            {"title": "Presenter", "project_type": "promo_video", "duration_target": 10},
        )
        job = worker._start_job("owner-stale", project["id"], "presenter_commercial_10s")
        worker._progress_job(job, progress=0.2, message="Rendering")
        # Load the worker session cache before the other request cancels the job.
        worker.store.list_jobs(project["id"], "owner-stale")
        canceller.cancel_generation_job("owner-stale", project["id"], job.id)
        stale = next(row for row in worker.store.list_jobs(project["id"], "owner-stale") if row.id == job.id)
        worker._progress_job(stale, progress=0.9, message="Still rendering")
        worker._finish_job(stale, status="GENERATED", message="done", asset_ids=[], provider="local_presenter_renderer")
        finished = canceller.get_generation_job("owner-stale", project["id"], job.id)
        assert finished["job"]["status"] == "CANCELLED"
        assert finished["media_generated"] is False
    finally:
        worker_db.close()
        cancel_db.close()


def test_tts_pronunciation_respells_amicor_without_changing_the_owner_spoken_form():
    from app.core.nova.creative_studio.presenter_job_renderer import tts_pronunciation_script
    from app.core.nova.creative_studio.walking_presenter import canonical_spoken_script

    spoken = canonical_spoken_script(SCRIPT)
    tts = tts_pronunciation_script(SCRIPT)
    assert "AH-mih-kor" in spoken
    assert "get AH-mih-kor dot com" in spoken
    assert tts == (
        "Meet Ahmih Kor. Discover smarter technology for your everyday business needs at get Ahmih Kor dot com."
    )
    assert "AH-mih-kor" not in tts


def test_decoded_crystal_frames_match_the_previous_seek_frames(tmp_path):
    import hashlib
    import subprocess

    from app.core.nova.creative_studio.presenter_job_renderer import (
        CRYSTAL_MOTION_SHA256,
        _extract_source_frames,
        _source_time,
        crystal_motion_path,
        probe_footage_duration,
        sha256_file,
    )

    footage = crystal_motion_path()
    assert footage.is_file()
    assert sha256_file(footage) == CRYSTAL_MOTION_SHA256
    frames = _extract_source_frames(footage, tmp_path / "source")
    assert len(frames) == 240
    duration = probe_footage_duration(footage)
    for index in (0, 48, 96, 168, 239):
        stamp = _source_time(index, duration, crystal_timeline=True)
        seek = tmp_path / f"seek-{index:04d}.png"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{stamp:.3f}", "-i", str(footage), "-frames:v", "1", str(seek)],
            check=True,
            capture_output=True,
        )
        assert hashlib.sha256(frames[index].read_bytes()).digest() == hashlib.sha256(seek.read_bytes()).digest()


def test_variable_rate_footage_uses_frame_times_not_reported_fps(tmp_path):
    import subprocess

    from app.core.nova.creative_studio.presenter_job_renderer import (
        nearest_frame_index,
        probe_frame_timestamps,
    )

    clip = tmp_path / "vfr.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=10:duration=1",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=30:duration=1",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0",
            "-vsync",
            "vfr",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        check=True,
        capture_output=True,
    )
    timestamps = probe_frame_timestamps(clip)
    assert len(timestamps) < 50
    chosen = nearest_frame_index(timestamps, 1.0)
    assert abs(timestamps[chosen] - 1.0) <= 0.06
    wrong = min(len(timestamps) - 1, int(round(1.0 * 30)))
    assert wrong != chosen


def test_selected_presenter_frames_stay_bounded(tmp_path):
    from app.core.nova.creative_studio.presenter_job_renderer import (
        FRAME_COUNT,
        _extract_source_frames,
        crystal_motion_path,
    )

    frames = _extract_source_frames(crystal_motion_path(), tmp_path / "source")
    written = list((tmp_path / "source" / "decoded").glob("sel-*.png"))
    assert len(frames) == FRAME_COUNT
    assert 1 <= len(written) <= FRAME_COUNT


def test_frame_times_are_relative_to_a_nonzero_start(tmp_path):
    import subprocess

    from app.core.nova.creative_studio.presenter_job_renderer import (
        nearest_frame_index,
        probe_frame_timestamps,
    )

    clip = tmp_path / "offset.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=10:duration=2",
            "-vf",
            "setpts=PTS+5/TB",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        check=True,
        capture_output=True,
    )
    timestamps = probe_frame_timestamps(clip)
    assert timestamps[0] == 0
    assert nearest_frame_index(timestamps, 0.0) == 0
    assert abs(timestamps[nearest_frame_index(timestamps, 1.0)] - 1.0) <= 0.06


def test_cover_art_first_webm_uses_the_presenter_stream(tmp_path):
    import subprocess

    from PIL import Image

    from app.core.nova.creative_studio.presenter_job_renderer import (
        primary_video_stream_index,
        probe_frame_timestamps,
    )

    base = tmp_path / "base.mp4"
    cover = tmp_path / "cover.jpg"
    clip = tmp_path / "cover-first.webm"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=10:duration=2", "-pix_fmt", "yuv420p", str(base)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64:d=1", "-frames:v", "1", str(cover)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(cover),
            "-i",
            str(base),
            "-map",
            "0",
            "-map",
            "1",
            "-c:v",
            "libvpx",
            "-disposition:v:0",
            "attached_pic",
            str(clip),
        ],
        check=True,
        capture_output=True,
    )
    assert primary_video_stream_index(clip) == 1
    assert len(probe_frame_timestamps(clip)) > 1
    extracted = tmp_path / "presenter.png"
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(clip), "-map", f"0:{primary_video_stream_index(clip)}", "-frames:v", "1", str(extracted)],
        check=True,
        capture_output=True,
    )
    assert Image.open(extracted).size == (320, 240)


def test_decode_stops_when_the_cancel_check_raises(tmp_path, monkeypatch):
    import subprocess

    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    started: list[subprocess.Popen] = []
    real_popen = subprocess.Popen

    def tracking_popen(*args, **kwargs):
        process = real_popen(*args, **kwargs)
        started.append(process)
        return process

    monkeypatch.setattr(renderer.subprocess, "Popen", tracking_popen)

    def boom() -> bool:
        if started:
            raise RuntimeError("cancel check failed")
        return False

    try:
        renderer._extract_source_frames(renderer.crystal_motion_path(), tmp_path / "source", cancelled=boom)
    except RuntimeError as exc:
        assert "cancel check failed" in str(exc)
    else:
        raise AssertionError("a failed cancel check must surface")
    assert started
    assert started[0].poll() is not None


def test_longer_presenter_stream_wins_when_frame_counts_are_unknown(tmp_path):
    import subprocess

    from app.core.nova.creative_studio.presenter_job_renderer import primary_video_stream_index

    short = tmp_path / "short.mp4"
    long = tmp_path / "long.mp4"
    long_webm = tmp_path / "long.webm"
    mixed = tmp_path / "mixed.mkv"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=10:duration=0.3", "-pix_fmt", "yuv420p", str(short)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10:duration=2", "-pix_fmt", "yuv420p", str(long)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(long), "-c:v", "libvpx", str(long_webm)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(short), "-i", str(long_webm), "-map", "0:v", "-map", "1:v", "-c", "copy", str(mixed)],
        check=True,
        capture_output=True,
    )
    assert primary_video_stream_index(mixed) == 1


def test_failed_secondary_stream_count_does_not_abort_selection(tmp_path, monkeypatch):
    import subprocess

    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    short = tmp_path / "short.mp4"
    long = tmp_path / "long.mp4"
    mixed = tmp_path / "mixed.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=1", "-pix_fmt", "yuv420p", str(short)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10:duration=2", "-pix_fmt", "yuv420p", str(long)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(short), "-i", str(long), "-map", "0:v", "-map", "1:v", "-c", "copy", str(mixed)],
        check=True,
        capture_output=True,
    )
    real_check_output = subprocess.check_output

    def flaky_check_output(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "-count_frames" in cmd and cmd[cmd.index("-select_streams") + 1] == "0":
            raise subprocess.CalledProcessError(1, cmd)
        return real_check_output(cmd, *args, **kwargs)

    monkeypatch.setattr(renderer.subprocess, "check_output", flaky_check_output)
    assert renderer.primary_video_stream_index(mixed) == 1


def test_failed_longer_stream_count_does_not_select_shorter_stream(tmp_path, monkeypatch):
    import subprocess

    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    short = tmp_path / "short.mp4"
    long = tmp_path / "long.mp4"
    mixed = tmp_path / "mixed.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=1", "-pix_fmt", "yuv420p", str(short)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10:duration=2", "-pix_fmt", "yuv420p", str(long)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(short), "-i", str(long), "-map", "0:v", "-map", "1:v", "-c", "copy", str(mixed)],
        check=True,
        capture_output=True,
    )
    real_check_output = subprocess.check_output

    def flaky_check_output(cmd, *args, **kwargs):
        if isinstance(cmd, list) and "-count_frames" in cmd and cmd[cmd.index("-select_streams") + 1] == "1":
            raise subprocess.CalledProcessError(1, cmd)
        return real_check_output(cmd, *args, **kwargs)

    monkeypatch.setattr(renderer.subprocess, "check_output", flaky_check_output)
    assert renderer.primary_video_stream_index(mixed) == 1


def test_unreadable_stream_count_fails_closed(tmp_path, monkeypatch):
    import subprocess

    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    short = tmp_path / "short.mp4"
    long = tmp_path / "long.mp4"
    mixed = tmp_path / "mixed.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=1", "-pix_fmt", "yuv420p", str(short)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10:duration=2", "-pix_fmt", "yuv420p", str(long)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(short), "-i", str(long), "-map", "0:v", "-map", "1:v", "-c", "copy", str(mixed)],
        check=True,
        capture_output=True,
    )
    real_check_output = subprocess.check_output

    def flaky_check_output(cmd, *args, **kwargs):
        if (
            isinstance(cmd, list)
            and "-select_streams" in cmd
            and cmd[cmd.index("-select_streams") + 1] == "1"
            and ("-count_frames" in cmd or "-count_packets" in cmd)
        ):
            raise subprocess.CalledProcessError(1, cmd)
        return real_check_output(cmd, *args, **kwargs)

    monkeypatch.setattr(renderer.subprocess, "check_output", flaky_check_output)
    try:
        renderer.primary_video_stream_index(mixed)
    except renderer.PresenterRenderError as exc:
        assert exc.code == "FOOTAGE_INVALID"
    else:
        raise AssertionError("an unreadable longer stream must not lose to a shorter counted stream")


def test_undecodable_secondary_stream_does_not_block_presenter(tmp_path, monkeypatch):
    import subprocess

    from app.core.nova.creative_studio import presenter_job_renderer as renderer

    presenter = tmp_path / "presenter.mp4"
    secondary = tmp_path / "secondary.mp4"
    mixed = tmp_path / "mixed.mkv"
    patched = tmp_path / "patched.mkv"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=10:duration=2", "-pix_fmt", "yuv420p", str(presenter)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=1", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", str(secondary)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(presenter), "-i", str(secondary), "-map", "0:v", "-map", "1:v", "-c", "copy", str(mixed)],
        check=True,
        capture_output=True,
    )
    raw = mixed.read_bytes()
    assert b"V_MPEG4/ISO/ASP" in raw
    patched.write_bytes(raw.replace(b"V_MPEG4/ISO/ASP", b"V_UNSUP/ISO/XXX", 1))
    real_measure = renderer._measure_stream_frames

    def missing_secondary_count(path, stream_index):
        if stream_index == 1:
            return None
        return real_measure(path, stream_index)

    monkeypatch.setattr(renderer, "_measure_stream_frames", missing_secondary_count)
    assert renderer._stream_decodes(patched, 0) is True
    assert renderer._stream_decodes(patched, 1) is False
    assert renderer.primary_video_stream_index(patched) == 0


def test_authorized_still_makes_labeled_hold_video_and_stays_isolated(monkeypatch, tmp_path):
    from io import BytesIO

    from PIL import Image

    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )
    image = Image.new("RGB", (320, 480), (20, 80, 140))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    svc = _service()
    project = svc.create_project(
        "owner-still",
        {"title": "Still", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    try:
        svc.upload_presenter_still(
            "owner-still",
            project["id"],
            data=buffer.getvalue(),
            filename="owner-still.png",
            authorized=False,
        )
    except Exception as exc:
        assert "Authorize" in str(exc) or "STILL_NOT_AUTHORIZED" in str(exc)
    else:
        raise AssertionError("an unauthorized still must be rejected")
    uploaded = svc.upload_presenter_still(
        "owner-still",
        project["id"],
        data=buffer.getvalue(),
        filename="owner-still.png",
        authorized=True,
    )
    assert uploaded["asset"]["metadata"]["authorized_presenter_still"] is True
    assert uploaded["asset"]["metadata"]["genuine_animation"] is False
    started = svc.start_still_image_video("owner-still", project["id"], still_asset_id=uploaded["asset"]["id"])
    finished = svc.run_still_image_video("owner-still", project["id"], started["job"]["id"])
    assert finished["job"]["status"] == "GENERATED"
    assert finished["lip_sync"] is False
    assert finished["download_asset_id"]
    video = next(row for row in svc.store.list_assets(project["id"], "owner-still") if row.id == finished["download_asset_id"])
    assert video.metadata["generation_class"] == "still_image_hold"
    assert video.metadata["genuine_motion"] is False
    assert video.metadata["lip_sync"] is False
    path = tmp_path / Path(video.url).name
    assert path.is_file()
    import subprocess

    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        text=True,
    )
    assert abs(float(probe.strip()) - 15.0) < 0.4
    other = svc.create_project(
        "owner-other-still",
        {"title": "Other", "project_type": "promo_video", "duration_target": 15},
    )
    try:
        svc.start_still_image_video("owner-other-still", other["id"], still_asset_id=uploaded["asset"]["id"])
    except Exception as exc:
        assert "not found" in str(exc).lower() or "NOT_FOUND" in str(exc)
    else:
        raise AssertionError("another owner must not animate this still")


def test_cancelled_still_image_job_keeps_no_video(monkeypatch, tmp_path):
    from io import BytesIO

    from PIL import Image

    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )
    image = Image.new("RGB", (320, 480), (40, 90, 30))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    svc = _service()
    project = svc.create_project(
        "owner-still-cancel",
        {"title": "Still cancel", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    uploaded = svc.upload_presenter_still(
        "owner-still-cancel",
        project["id"],
        data=buffer.getvalue(),
        filename="owner-still.png",
        authorized=True,
    )
    started = svc.start_still_image_video(
        "owner-still-cancel",
        project["id"],
        still_asset_id=uploaded["asset"]["id"],
    )
    cancelled = svc.cancel_generation_job("owner-still-cancel", project["id"], started["job"]["id"])
    assert cancelled["job"]["status"] == "CANCELLED"
    finished = svc.run_still_image_video("owner-still-cancel", project["id"], started["job"]["id"])
    assert finished["job"]["status"] == "CANCELLED"
    assert finished["download_asset_id"] is None
    assert list(tmp_path.glob("*-still.mp4")) == []


def _still_png() -> bytes:
    from io import BytesIO

    from PIL import Image

    image = Image.new("RGB", (320, 480), (40, 90, 30))
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_second_still_job_is_rejected_while_one_is_running(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )
    svc = _service()
    project = svc.create_project(
        "owner-still-active",
        {"title": "Still active", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    uploaded = svc.upload_presenter_still(
        "owner-still-active",
        project["id"],
        data=_still_png(),
        filename="owner-still.png",
        authorized=True,
    )
    first = svc.start_still_image_video("owner-still-active", project["id"], still_asset_id=uploaded["asset"]["id"])
    try:
        svc.start_still_image_video("owner-still-active", project["id"], still_asset_id=uploaded["asset"]["id"])
    except Exception as exc:
        assert "already running" in str(exc).lower() or "STILL_JOB_ACTIVE" in str(exc)
    else:
        raise AssertionError("a second still job must not start while the first is active")
    assert first["job"]["status"] in {"QUEUED", "RUNNING"}


def test_still_start_drops_the_job_that_loses_the_store_race(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )
    svc = _service()
    project = svc.create_project(
        "owner-still-race",
        {"title": "Still race", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    uploaded = svc.upload_presenter_still(
        "owner-still-race",
        project["id"],
        data=_still_png(),
        filename="owner-still.png",
        authorized=True,
    )
    original = svc.store.list_jobs
    calls = {"n": 0}

    def list_jobs(project_id, owner_id):
        rows = original(project_id, owner_id)
        calls["n"] += 1
        if calls["n"] == 1:
            return rows
        winner = type("Winner", (), {})()
        winner.id = "cjob_earlier_winner"
        winner.kind = "still_image_animation"
        winner.status = "RUNNING"
        winner.created_at = "2026-01-01T00:00:00+00:00"
        return [winner, *rows]

    svc.store.list_jobs = list_jobs
    try:
        svc.start_still_image_video("owner-still-race", project["id"], still_asset_id=uploaded["asset"]["id"])
    except Exception as exc:
        assert "already running" in str(exc).lower() or "STILL_JOB_ACTIVE" in str(exc)
    else:
        raise AssertionError("the later still job must lose the store race")
    assert not any(row.kind == "still_image_animation" for row in original(project["id"], "owner-still-race"))


def test_late_still_cancel_removes_the_saved_video(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )
    svc = _service()
    project = svc.create_project(
        "owner-still-late",
        {"title": "Still late", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    uploaded = svc.upload_presenter_still(
        "owner-still-late",
        project["id"],
        data=_still_png(),
        filename="owner-still.png",
        authorized=True,
    )
    started = svc.start_still_image_video("owner-still-late", project["id"], still_asset_id=uploaded["asset"]["id"])
    original = svc._save_text_asset

    def save_then_cancel(**kwargs):
        asset = original(**kwargs)
        if kwargs.get("kind") == "video":
            svc.cancel_generation_job("owner-still-late", project["id"], started["job"]["id"])
        return asset

    svc._save_text_asset = save_then_cancel
    finished = svc.run_still_image_video("owner-still-late", project["id"], started["job"]["id"])
    assert finished["job"]["status"] == "CANCELLED"
    assert finished["download_asset_id"] is None
    assert list(tmp_path.glob("*-still.mp4")) == []
    assert not any(
        row.kind == "video" and (row.metadata or {}).get("job_id") == started["job"]["id"]
        for row in svc.store.list_assets(project["id"], "owner-still-late")
    )


def test_still_encoder_failure_marks_the_job_error(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path, "/media/nova-creative"),
    )

    def missing_encoder(*_args, **_kwargs):
        raise FileNotFoundError("ffmpeg")

    monkeypatch.setattr("app.core.nova.creative_studio.service.subprocess.Popen", missing_encoder)
    svc = _service()
    project = svc.create_project(
        "owner-still-error",
        {"title": "Still error", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    uploaded = svc.upload_presenter_still(
        "owner-still-error",
        project["id"],
        data=_still_png(),
        filename="owner-still.png",
        authorized=True,
    )
    started = svc.start_still_image_video("owner-still-error", project["id"], still_asset_id=uploaded["asset"]["id"])
    finished = svc.run_still_image_video("owner-still-error", project["id"], started["job"]["id"])
    assert finished["job"]["status"] == "ERROR"
    assert finished["download_asset_id"] is None
    assert list(tmp_path.glob("*-still.mp4")) == []


def test_still_preview_guards_against_stale_writes_and_false_failure():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "static/nova-creative/creative.js").read_text(encoding="utf-8")
    assert "async function showProtectedMedia(element, assetUrl, stillCurrent)" in js
    assert "if (stillCurrent && !stillCurrent()) return false;" in js
    assert "previewFailed = true;" in js
    assert "Still-image video finished, but the preview could not be loaded." in js
    assert 'current.status === "CANCELLED"' in js
    assert "The earlier still job was cancelled." in js
    assert "The earlier still job finished." in js
    assert "This still has no video of its own yet." in js


def _tone_wav(path, seconds: float) -> None:
    import math
    import struct
    import wave

    rate = 24000
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        frames = bytearray()
        for index in range(int(rate * seconds)):
            sample = int(8000 * math.sin(2 * math.pi * 220 * index / rate))
            frames.extend(struct.pack("<h", sample))
        handle.writeframes(frames)


def test_talking_cartoon_renders_distinct_scenes_and_stays_isolated(monkeypatch, tmp_path):
    from app.core.nova.creative_studio.talking_cartoon import render_talking_cartoon, scene_plan, viseme_for_token

    assert viseme_for_token("scene") == "open"
    assert viseme_for_token("please") == "closed"
    plan = scene_plan(15)
    assert len(plan) == 3
    assert len({row["background"] for row in plan}) == 3
    wav = tmp_path / "tone.wav"
    _tone_wav(wav, 2.0)
    output = tmp_path / "cartoon.mp4"
    rendered = render_talking_cartoon(output=output, duration_seconds=15, narration_wav=wav)
    assert rendered["generation_class"] == "talking_cartoon_2d"
    assert rendered["photoreal_image_to_video"] is False
    assert rendered["scene_count"] == 3
    assert output.is_file()
    import subprocess

    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(output)],
        text=True,
    )
    assert abs(float(probe.strip()) - 15.0) < 0.4

    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path / "media", "/media/nova-creative"),
    )
    (tmp_path / "media").mkdir()
    svc = _service()
    project = svc.create_project(
        "owner-cartoon",
        {"title": "Cartoon", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    started = svc.start_talking_cartoon_job("owner-cartoon", project["id"])
    assert started["job"]["kind"] == "talking_cartoon"
    other = svc.create_project("owner-other-cartoon", {"title": "Other", "project_type": "promo_video", "duration_target": 15})
    try:
        svc.get_generation_job("owner-other-cartoon", other["id"], started["job"]["id"])
    except Exception as exc:
        assert "not found" in str(exc).lower() or "NOT_FOUND" in str(exc)
    else:
        raise AssertionError("another owner must not read this cartoon job")
    cancelled = svc.cancel_generation_job("owner-cartoon", project["id"], started["job"]["id"])
    assert cancelled["job"]["status"] == "CANCELLED"


def test_cartoon_scenes_follow_spoken_duration_and_custom_cast(tmp_path):
    from app.core.nova.creative_studio.talking_cartoon import (
        build_production_scenes,
        render_talking_cartoon,
        resolve_character,
        time_scenes_to_narration,
    )

    scenes = build_production_scenes(
        15,
        mode="cartoon",
        background="park",
        custom_scenes=[
            {"script": "Nova opens the park scene.", "background": "park", "gesture": "wave", "speaker": "primary"},
            {"script": "River answers with a second voice.", "background": "night", "gesture": "point", "speaker": "second"},
        ],
        second_character=True,
    )
    timed = time_scenes_to_narration(scenes, [1.2, 2.4], 15)
    assert timed[0]["speech_end"] == 1.2
    assert timed[1]["start"] == 1.2
    assert timed[1]["end"] == 15
    wav = tmp_path / "tone.wav"
    _tone_wav(wav, 3.6)
    output = tmp_path / "cast.mp4"
    rendered = render_talking_cartoon(
        output=output,
        duration_seconds=15,
        narration_wav=wav,
        scenes=timed,
        characters=[resolve_character("nova"), resolve_character("river")],
        width=720,
        height=1280,
    )
    assert rendered["character_count"] == 2
    assert rendered["scene_count"] == 2
    assert output.is_file()


def test_original_soundtrack_and_music_video_stay_local(monkeypatch, tmp_path):
    from app.core.nova.creative_studio.soundtrack import write_original_score
    from app.core.nova.creative_studio.talking_cartoon import narration_alternatives

    score = tmp_path / "score.wav"
    meta = write_original_score(score, seconds=2.0, mood="warm")
    assert meta["original_music_generated"] is True
    assert meta["paid_provider_charges"] is False
    assert score.stat().st_size > 1000
    report = narration_alternatives()
    assert report["cleared_alternative_selected"] is False
    assert report["current_status"] == "AMBER"

    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path / "media", "/media/nova-creative"),
    )
    (tmp_path / "media").mkdir()
    svc = _service()
    project = svc.create_project(
        "owner-score",
        {"title": "Score", "project_type": "music_video", "platform": "YouTube", "duration_target": 15},
    )
    started = svc.start_studio_production_job("owner-score", project["id"], mode="soundtrack", options={"mood": "night"})
    finished = svc.run_studio_production_job("owner-score", project["id"], started["job"]["id"])
    assert finished["job"]["status"] == "GENERATED"
    assert finished["download_asset_id"]
    audio = next(row for row in svc.store.list_assets(project["id"], "owner-score") if row.id == finished["download_asset_id"])
    assert audio.kind == "audio"
    assert audio.metadata["original_music_generated"] is True

    movie = svc.create_project(
        "owner-movie",
        {"title": "Movie", "project_type": "animated_movie", "platform": "TikTok", "duration_target": 15},
    )
    started_movie = svc.start_studio_production_job(
        "owner-movie",
        movie["id"],
        mode="movie",
        options={"second_character": "river", "background": "auto"},
    )
    binding = next(row for row in svc.store.list_assets(movie["id"], "owner-movie") if row.kind == "presenter_job_binding")
    assert binding.metadata["second_character"]["voice"] == "guy"
    assert started_movie["job"]["kind"] == "animated_movie"
    svc.cancel_generation_job("owner-movie", movie["id"], started_movie["job"]["id"])


def test_interrupted_cartoon_job_is_recovered(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "app.core.nova.creative_studio.providers._creative_media_root_and_prefix",
        lambda: (tmp_path / "media", "/media/nova-creative"),
    )
    (tmp_path / "media").mkdir()
    svc = _service()
    project = svc.create_project(
        "owner-stale-cartoon",
        {"title": "Stale", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    started = svc.start_talking_cartoon_job("owner-stale-cartoon", project["id"])
    job = next(row for row in svc.store.list_jobs(project["id"], "owner-stale-cartoon") if row.id == started["job"]["id"])
    job.updated_at = "2020-01-01T00:00:00+00:00"
    svc.store.save_job(job, create=False)
    from app.core.nova.creative_studio.router import _cartoon_workers, _recover_cartoon_jobs

    _cartoon_workers.add(started["job"]["id"])
    _recover_cartoon_jobs(svc, "owner-stale-cartoon", project["id"])
    recovered = svc.get_generation_job("owner-stale-cartoon", project["id"], started["job"]["id"])
    assert recovered["job"]["status"] == "ERROR"
    assert started["job"]["id"] not in _cartoon_workers
    restarted = svc.start_talking_cartoon_job("owner-stale-cartoon", project["id"])
    assert restarted["job"]["id"] != started["job"]["id"]
    svc.cancel_generation_job("owner-stale-cartoon", project["id"], restarted["job"]["id"])


def test_cartoon_ui_restores_jobs_and_separates_preview_failure():
    from pathlib import Path

    js = (Path(__file__).resolve().parents[1] / "static/nova-creative/creative.js").read_text(encoding="utf-8")
    html = (Path(__file__).resolve().parents[1] / "static/nova-creative/index.html").read_text(encoding="utf-8")
    assert "async function restoreCartoonState(detail)" in js
    assert "clearCartoonPlayer();" in js
    assert "Studio output finished, but the preview could not be loaded." in js
    assert "id=\"cartoon-character\"" in html
    assert "id=\"cartoon-scene-1-background\"" in html
    assert "id=\"start-animated-movie\"" in html
    assert "id=\"start-original-soundtrack\"" in html
    assert "id=\"start-music-video\"" in html
    assert "Make talking cartoon" in html
    assert "cartoonPollInFlight = false;" in js
    assert "cartoonEpoch === cartoonUiEpoch" in js
    assert "cartoonPollInFlight && cartoonPollActiveId === latestJob.id" in js


def test_error_cartoon_job_cannot_be_rewritten_as_running_or_generated():
    svc = _service()
    project = svc.create_project(
        "owner-error-lock",
        {"title": "Error lock", "project_type": "promo_video", "platform": "YouTube", "duration_target": 15},
    )
    started = svc.start_talking_cartoon_job("owner-error-lock", project["id"])
    job = next(row for row in svc.store.list_jobs(project["id"], "owner-error-lock") if row.id == started["job"]["id"])
    svc._finish_job(job, status="ERROR", message="Studio render was interrupted.", asset_ids=list(job.result_asset_ids or []))
    stale = next(row for row in svc.store.list_jobs(project["id"], "owner-error-lock") if row.id == job.id)
    late = type(stale)(**{**stale.as_dict(), "status": "RUNNING", "message": "late worker"})
    svc.store.save_job(late, create=False)
    current = svc.get_generation_job("owner-error-lock", project["id"], job.id)
    assert current["job"]["status"] == "ERROR"
    progressed = svc._progress_job(stale, progress=0.8, message="late progress")
    assert progressed.status == "ERROR"
    finished = svc.run_talking_cartoon_job("owner-error-lock", project["id"], job.id)
    assert finished["job"]["status"] == "ERROR"


def test_genre_soundtrack_lyrics_and_master_stay_local(tmp_path):
    from app.core.nova.creative_studio.soundtrack import master_soundtrack, write_original_lyrics, write_original_score

    score = tmp_path / "hiphop.wav"
    meta = write_original_score(score, seconds=2.0, genre="hiphop", tempo=90, instruments={"drums": True, "bass": True, "keys": False, "melody": True})
    assert meta["genre"] == "hiphop"
    assert meta["tempo"] == 90
    assert meta["instruments"]["keys"] is False
    lyrics = write_original_lyrics(genre="gospel", theme="the studio")
    assert lyrics["original_lyrics"] is True
    assert len(lyrics["lines"]) == 4
    mastered = master_soundtrack(score, tmp_path / "master.wav")
    assert mastered["mastering"] is True
    assert mastered["commercial_master_certified"] is False
    assert (tmp_path / "master.wav").is_file()

    svc = _service()
    project = svc.create_project(
        "owner-long-movie",
        {"title": "Long movie", "project_type": "animated_movie", "platform": "YouTube", "duration_target": 90},
    )
    started = svc.start_studio_production_job("owner-long-movie", project["id"], mode="movie", options={"second_character": "river"})
    assert started["duration_seconds"] == 90
    svc.cancel_generation_job("owner-long-movie", project["id"], started["job"]["id"])
    saved = svc.save_studio_draft("owner-long-movie", project["id"], {"genre": "cinematic", "lyrics": "Open wide"})
    assert saved["studio_draft"]["genre"] == "cinematic"


def test_unset_musetalk_root_is_not_reported_as_installed(monkeypatch):
    from app.core.nova.creative_studio.presenter_job_renderer import lipsync_engine_status

    monkeypatch.delenv("AMICOR_MUSETALK_ROOT", raising=False)
    monkeypatch.delenv("CRYSTAL_LIPSYNC_COMMERCIAL_CLEARED", raising=False)
    status = lipsync_engine_status()
    assert status["available"] is False
    assert status["cleared"] is False
    assert not any("MuseTalk files are present" in item for item in status["blockers"])


def test_offline_score_refinement_signal_and_controls(tmp_path):
    import math
    import struct
    import wave
    import pytest
    from app.core.nova.creative_studio.soundtrack import (
        SoundtrackError, write_original_score,
    )

    def render(name, genre, instruments=None):
        path = tmp_path / (name + ".wav")
        result = write_original_score(
            path, seconds=2, genre=genre, tempo=90, instruments=instruments,
        )
        assert result["paid_provider_charges"] is False
        with wave.open(str(path), "rb") as wav:
            assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 24000)
            assert wav.getnframes() == 48000
            samples = struct.unpack("<48000h", wav.readframes(48000))
        assert samples[0] == samples[-1] == 0
        assert 0 < max(abs(x) for x in samples) < 32767
        assert math.sqrt(sum(x*x for x in samples) / len(samples)) > 100
        return samples

    hiphop = render("hiphop", "hiphop")
    assert hiphop == render("repeat", "hiphop")
    assert hiphop != render("rnb", "rnb")
    assert hiphop != render("cinematic", "cinematic")
    assert hiphop != render("drums_only", "hiphop", {
        "drums": True, "bass": False, "keys": False, "melody": False,
    })
    with pytest.raises(SoundtrackError) as exc:
        write_original_score(tmp_path / "invalid.wav", seconds=2, genre="hiphop", tempo=0)
    assert exc.value.code == "TEMPO_INVALID"
    with pytest.raises(SoundtrackError) as exc:
        write_original_score(tmp_path / "silent.wav", seconds=2, genre="hiphop",
                             instruments=dict.fromkeys(("drums", "bass", "keys", "melody"), False))
    assert exc.value.code == "INSTRUMENT_REQUIRED"


def test_music_video_tempo_changes_character_motion():
    from PIL import ImageChops
    from app.core.nova.creative_studio.talking_cartoon import render_cartoon_frame

    args = dict(width=640, height=480, background="stage",
                gesture="wave", viseme="rest", blink=False, frame_index=9)
    slow = render_cartoon_frame(**args, music_tempo=60)
    fast = render_cartoon_frame(**args, music_tempo=120)
    ordinary = render_cartoon_frame(**args)
    assert ImageChops.difference(slow, fast).getbbox() is not None
    assert ImageChops.difference(slow, ordinary).getbbox() is not None
    assert ImageChops.difference(ordinary, render_cartoon_frame(**args, music_tempo=None)).getbbox() is None
