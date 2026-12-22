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
