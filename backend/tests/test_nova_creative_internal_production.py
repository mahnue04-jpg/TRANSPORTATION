"""Assignment through free preview, durable local media, and completion report."""
from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.creative_ops_report import get_creative_ops_report
from app.core.nova.creative_studio.media_durability import media_storage_status
from app.core.nova.creative_studio.router import _recover_walking_preview_jobs
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from tests.test_nova_creative_central_assignment import _package


def test_assignment_renders_reports_and_recovers(tmp_path, monkeypatch):
    media = tmp_path / "media"
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(media))
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(tmp_path / "ops.json"))
    monkeypatch.delenv("NOVA_CREATIVE_STRIPE_LIVE_ENABLED", raising=False)

    service = CreativeStudioService(CreativeStudioStore())
    imported = service.import_central_assignment("owner-chain", _package())
    project_id = imported["project"]["id"]
    assert imported["paid_generation_authorized"] is False
    assert imported["jobs"] == []

    rendered = service.render_walking_commercial(
        "owner-chain",
        project_id,
        duration_seconds=15,
        organization_id="owner-chain",
    )
    assert rendered["job"]["status"] == "GENERATED"
    assert rendered["true_ai_motion_synthesis"] is False
    assert rendered["lip_sync"] is False
    assert rendered["preview_only"] is True
    video = next(path for path in media.rglob("*.mp4"))
    assert video.stat().st_size > 1000
    status = media_storage_status()
    assert status["writable"] is True
    assert Path(status["media_root"]) == media.resolve() or str(media) in str(status["media_root"])

    report = get_creative_ops_report("owner-chain")
    assert report is not None
    body = report["report"]
    assert body["commercial_sale"] == "BLOCKED"
    assert body["last_job"]["status"] == "GENERATED"
    assert body["last_duration_seconds"] == 15

    stalled = service._start_job("owner-chain", project_id, "walking_commercial_60s")
    service._finish_job(stalled, status="RUNNING", message="Encode disappeared.", asset_ids=[])
    _recover_walking_preview_jobs(service, "owner-chain", project_id)
    recovered = next(
        job for job in service.store.list_jobs(project_id, "owner-chain")
        if job.kind == "walking_commercial_60s"
    )
    assert recovered.status == "ERROR"
    assert video.is_file()


def test_newly_saved_commercial_script_wins_over_an_older_approved_script():
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-script",
        {"title": "Script order", "project_type": "short_video", "platform": "TikTok", "duration_target": 15},
    )
    older = service._save_text_asset(
        owner_id="owner-script",
        project_id=project["id"],
        kind="presenter_script",
        title="Older approved script",
        content="Older approved commercial copy.",
        status="GENERATED",
        metadata={"owner_approved": True},
    )
    saved = service.store.get_project(project["id"], "owner-script")
    saved.metadata = {"approved_presenter_script_asset_id": older.id}
    service.store.save_project(saved)
    service._save_text_asset(
        owner_id="owner-script",
        project_id=project["id"],
        kind="presenter_script",
        title="Customer commercial script",
        content="Meet AMICOR. Explore AMICOR at getamicor.com.",
        status="GENERATED",
        metadata={"selected_for_production": True},
    )
    assert service._customer_script_text("owner-script", project["id"]) == "Meet AMICOR. Explore AMICOR at getamicor.com."
    service._save_text_asset(
        owner_id="owner-script",
        project_id=project["id"],
        kind="presenter_script",
        title="Newer preview script",
        content="Growth Agent plans the next campaign.",
        status="GENERATED",
        metadata={"preview": True},
    )
    assert service._customer_script_text("owner-script", project["id"]) == "Meet AMICOR. Explore AMICOR at getamicor.com."


def test_queued_commercial_finishes_when_local_narration_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("NOVA_CREATIVE_JOBS_ROOT", str(tmp_path / "jobs"))
    monkeypatch.setattr(
        "commercial.production.narration.narration_blockers",
        lambda _voice="female": ["Piper 1.9.2 is not installed"],
    )
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-queue",
        {"title": "Queued fallback", "project_type": "short_video", "platform": "TikTok", "duration_target": 15},
    )
    service.generate_storyboard("owner-queue", project["id"])
    service._save_text_asset(
        owner_id="owner-queue",
        project_id=project["id"],
        kind="presenter_script",
        title="Short script",
        content="Purchasing teams need faster review.",
        status="GENERATED",
        metadata={"selected_for_production": True},
    )
    queued = service.queue_studio_commercial(
        "owner-queue",
        project["id"],
        {"duration_seconds": 15, "presenter": "original-avery", "voice": "female", "background": "studio"},
    )
    job_id = queued["job"]["id"]
    try:
        service.run_queued_studio_commercial("owner-queue", project["id"], job_id)
    except Exception:
        pass
    job = next(row for row in service.store.list_jobs(project["id"], "owner-queue") if row.id == job_id)
    assert job.status in {"GENERATED", "ERROR"}
    assert job.status != "QUEUED"
