"""Commercial production stays closed when assets exist but licenses do not."""

from __future__ import annotations

import os
from pathlib import Path

from app.core.nova.creative_studio.customer_commercial import (
    commercial_license_blockers,
    existing_asset_engine_available,
    render_existing_asset_commercial,
)
from commercial.independent_worker.render import CommercialRenderError, render_commercial_job
from commercial.independent_worker.store import JobStore


def test_asset_files_do_not_open_commercial_engine(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("NOVA_CREATIVE_EXISTING_ASSET_COMMERCIAL", "1")
    monkeypatch.delenv("CRYSTAL_WAV2LIP_COMMERCIAL_CLEARED", raising=False)
    monkeypatch.delenv("CRYSTAL_NARRATION_COMMERCIAL_CLEARED", raising=False)
    monkeypatch.delenv("CRYSTAL_LIPSYNC_COMMERCIAL_CLEARED", raising=False)
    monkeypatch.delenv("CRYSTAL_WORKER_READY", raising=False)
    blockers = commercial_license_blockers()
    assert "Wav2Lip is not cleared for commercial use" in blockers
    assert "Narration commercial rights are not cleared" in blockers
    assert existing_asset_engine_available() is False


def test_renderer_refuses_before_narration_or_lipsync(tmp_path, monkeypatch):
    monkeypatch.delenv("CRYSTAL_NARRATION_COMMERCIAL_CLEARED", raising=False)
    try:
        render_existing_asset_commercial(project_id="gate", script="Meet AMICOR.", speech_rate="natural")
        raise AssertionError("commercial render started without license clearance")
    except RuntimeError as exc:
        assert "not ready" in str(exc)
    store = JobStore(tmp_path)
    job = {"job_id": "job1", "payload": {"script": "Meet AMICOR."}}
    try:
        render_commercial_job(job, store)
        raise AssertionError("worker renderer started without license clearance")
    except CommercialRenderError as exc:
        assert "not ready" in str(exc)
    assert not store.artifact_path("job1").exists()


def test_renderer_imports_backend_from_repo_root():
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from commercial.independent_worker.render import ensure_backend_path; ensure_backend_path(); import app.core.nova.creative_studio.customer_commercial",
        ],
        cwd=repo,
        env={"PYTHONPATH": str(repo)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_rc3_screens_are_distinct():
    personal = Path("/cursor/stores/self/artifacts/voiceledger-personal-v3-20261222/voiceledger-personal-overview-rc3.png")
    business = Path("/cursor/stores/self/artifacts/voiceledger-personal-v3-20261222/voiceledger-business-overview-rc3.png")
    assert personal.is_file() and business.is_file()
    assert personal.read_bytes() != business.read_bytes()
    assert os.environ.get("CRYSTAL_NARRATION_COMMERCIAL_CLEARED", "") != "1"
