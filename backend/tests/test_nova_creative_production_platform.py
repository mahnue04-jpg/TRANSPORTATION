"""Shared production platform stays offline, tenant-scoped, and honest."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.nova.creative_studio.production_platform import (
    cancel_workspace_job,
    compose_division_instrumental,
    create_workspace_project,
    forget_production_platform_memory,
    get_workspace_project,
    kids_safety_gate,
    list_workspace_projects,
    music_production_plan,
    production_platform_status,
    recover_workspace_job,
    register_character,
    reset_production_platform_for_tests,
    resolve_project_asset,
    restore_workspace,
    backup_workspace,
    store_human_recording,
    submit_workspace_job,
)


@pytest.fixture(autouse=True)
def _reset_platform(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_PLATFORM_DIR", str(tmp_path / "platform"))
    reset_production_platform_for_tests()
    yield
    reset_production_platform_for_tests()


def test_platform_lists_ten_divisions_and_does_not_claim_revenue():
    status = production_platform_status()
    assert len(status["divisions"]) == 10
    assert status["public_sales_enabled"] is False
    assert status["actual_revenue_usd"] == 0.0
    assert status["simulated_payments_are_revenue"] is False
    assert status["five_second_accepted"] is True
    assert status["rejected_thirty_second_commercial_approved"] is False
    assert status["fifteen_second_owner_accepted"] is False
    singing = next(row for row in status["providers"] if row["id"] == "singing-provider")
    assert singing["available"] is False
    quotes = {row["duration_seconds"]: row["total_usd"] for row in status["cost_estimates"]["commercial_quotes"]}
    assert quotes[15] == 2.31
    assert quotes[30] == 4.62
    assert quotes[60] == 9.24


def test_workspace_jobs_are_owner_scoped_and_idempotent():
    project = create_workspace_project("owner-a", division="drama", title="Lobby", output_format="16:9")
    first = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="plan",
        payload={"scene": "lobby"},
        idempotency_key="drama-1",
    )
    second = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="plan",
        payload={"scene": "lobby"},
        idempotency_key="drama-1",
    )
    assert first["id"] == second["id"]
    assert first["paid_generation"] is False
    with pytest.raises(KeyError):
        get_workspace_project("owner-b", project["id"])
    recovered = recover_workspace_job("owner-a", first["id"])
    assert recovered["recovered"] is True
    assert recovered["resubmitted"] is False
    cancelled = cancel_workspace_job("owner-a", first["id"])
    assert cancelled["id"] == first["id"]


def test_workspace_recovers_after_memory_reset():
    project = create_workspace_project("org-1:owner-a", division="movie", title="Reel", output_format="16:9")
    forget_production_platform_memory()
    restored = get_workspace_project("org-1:owner-a", project["id"])
    assert restored["title"] == "Reel"
    assert list_workspace_projects("org-2:owner-a") == []


def test_spend_ceiling_and_kids_safety_fail_closed():
    project = create_workspace_project("owner-a", division="kids_movie", title="Lesson")
    with pytest.raises(ValueError, match="cannot authorize spending"):
        submit_workspace_job(
            "owner-a",
            project["id"],
            kind="plan",
            idempotency_key="paid",
            spend_ceiling_usd=1.0,
        )
    blocked = kids_safety_gate(
        "A bedtime story.",
        age_band="6-8",
        parental_review=False,
        collects_child_data=False,
    )
    assert blocked["allowed"] is False
    privacy = kids_safety_gate(
        "A bedtime story.",
        age_band="6-8",
        parental_review=True,
        collects_child_data=True,
    )
    assert privacy["allowed"] is False
    allowed = kids_safety_gate(
        "A bedtime story about sharing.",
        age_band="6-8",
        parental_review=True,
        collects_child_data=False,
    )
    assert allowed["allowed"] is True
    with pytest.raises(ValueError, match="Parental review"):
        submit_workspace_job(
            "owner-a",
            project["id"],
            kind="produce",
            payload={"story": "A bedtime story about sharing.", "parental_review": False},
            idempotency_key="kids-hold",
        )


def test_music_plan_does_not_treat_speech_as_singing(tmp_path):
    plan = music_production_plan(
        title="Morning",
        genre="gospel",
        lyrics="Original hook",
        request_singing=True,
    )
    assert plan["singing_generated"] is False
    assert plan["spoken_tts_is_not_singing"] is True
    score = compose_division_instrumental(Path(tmp_path) / "score.wav", seconds=2.0)
    assert score["test_tone"] is False
    assert score["rights"]["status"] == "GREEN"
    assert score["sha256"]
    assert Path(score["path"]).is_file()


def test_offline_division_production_writes_local_audio_and_blocks_impersonation():
    voice = create_workspace_project("owner-a", division="voice", title="Narration")
    spoken = submit_workspace_job(
        "owner-a",
        voice["id"],
        kind="produce",
        payload={"script": "Welcome to AMICOR. Business work stays clear.", "voice_id": "en_US-ljspeech-medium"},
        idempotency_key="voice-1",
    )
    assert spoken["result"]["paid_generation"] is False
    assert spoken["result"]["singing"] is False
    assert "AMICOR" in spoken["result"]["caption_script"]
    assert "Ah-mih-kor" in spoken["result"]["spoken_script"]
    assert spoken["result"]["asset"]["sha256"]
    with pytest.raises(ValueError, match="impersonation|safety screen"):
        submit_workspace_job(
            "owner-a",
            voice["id"],
            kind="produce",
            payload={"script": "Hello", "impersonate": True},
            idempotency_key="voice-clone",
        )

    drama = create_workspace_project("owner-a", division="drama", title="Lobby")
    drama_job = submit_workspace_job(
        "owner-a",
        drama["id"],
        kind="produce",
        payload={},
        idempotency_key="drama-produce",
    )
    assert drama_job["result"]["identity_continuity_ok"] is True
    assert drama_job["result"]["lip_sync_verified"] is False
    assert drama_job["result"]["rendered_performance"] is False
    assert drama_job["result"]["audio_asset"]["sha256"]

    music = create_workspace_project("owner-a", division="music", title="Song")
    music_job = submit_workspace_job(
        "owner-a",
        music["id"],
        kind="produce",
        payload={"title": "Morning", "genre": "afrobeats", "lyrics": "Original hook\nSecond line", "request_singing": True},
        idempotency_key="music-produce",
    )
    assert music_job["result"]["singing_generated"] is False
    assert music_job["result"]["spoken_tts_is_not_singing"] is True
    assert music_job["result"]["rights_status"] == "GREEN"

    kids = create_workspace_project("owner-a", division="kids_movie", title="Lesson")
    kids_job = submit_workspace_job(
        "owner-a",
        kids["id"],
        kind="produce",
        payload={
            "story": "A bedtime story about sharing.",
            "parental_review": True,
            "age_band": "6-8",
            "scenes": ["The friends share a book.", "They learn to take turns."],
        },
        idempotency_key="kids-produce",
    )
    assert kids_job["result"]["animated_scenes_generated"] is False
    assert kids_job["result"]["scene_count"] == 2

    identity_project = create_workspace_project("owner-a", division="cartoon", title="Cast")
    locked = register_character(
        "owner-a",
        identity_project["id"],
        {"name": "Nia", "appearance": "Original cartoon fox, teal jacket", "voice": "en_US-ljspeech-medium"},
    )
    again = register_character(
        "owner-a",
        identity_project["id"],
        {"name": "Nia", "appearance": "Original cartoon fox, teal jacket", "voice": "en_US-ljspeech-medium"},
    )
    assert locked["identity_key"] == again["identity_key"]
    with pytest.raises(ValueError, match="identity is locked"):
        register_character(
            "owner-a",
            identity_project["id"],
            {"name": "Nia", "appearance": "Different cartoon fox", "voice": "en_US-ljspeech-medium"},
        )


def test_production_platform_create_route_is_not_shadowed():
    from app.core.nova.creative_studio.router import router as creative_router

    posts = [
        route
        for route in creative_router.routes
        if getattr(route, "path", "") == "/api/nova/creative/production-platform/projects"
        and "POST" in getattr(route, "methods", set())
    ]
    assert len(posts) == 1
    assert posts[0].endpoint.__name__ == "create_production_project"


def test_controlled_composition_changes_with_genre_and_key(tmp_path):
    from app.core.nova.creative_studio.local_composition import compose_controlled_score

    gospel = compose_controlled_score(tmp_path / "gospel.wav", seconds=2.0, genre="gospel", musical_key="C", tempo_bpm=96)
    jazz = compose_controlled_score(tmp_path / "jazz.wav", seconds=2.0, genre="jazz", musical_key="G", tempo_bpm=120, rhythm="swing")
    assert gospel["sha256"] != jazz["sha256"]
    assert gospel["singing"] is False
    assert jazz["third_party_samples"] is False


def test_recording_upload_requires_consent_and_stays_private():
    project = create_workspace_project("owner-a", division="voice", title="Upload")
    with pytest.raises(ValueError, match="consent"):
        store_human_recording(
            "owner-a",
            project["id"],
            audio_bytes=b"RIFF....WAVE",
            filename="take.wav",
            owner_consent=False,
            rights_attestation=True,
        )
    stored = store_human_recording(
        "owner-a",
        project["id"],
        audio_bytes=b"RIFF\x00\x00\x00\x00WAVEowner-take",
        filename="take.wav",
        owner_consent=True,
        rights_attestation=True,
    )
    assert stored["public_url"] is None
    assert stored["consent_recorded"] is True
    path = resolve_project_asset("owner-a", project["id"], stored["asset"]["id"])
    assert path.is_file()
    with pytest.raises(KeyError):
        resolve_project_asset("owner-b", project["id"], stored["asset"]["id"])


def test_workspace_backup_restores_projects():
    project = create_workspace_project("owner-a", division="movie", title="Backup reel")
    backup_workspace()
    forget_production_platform_memory()
    restored = restore_workspace()
    assert restored["restored"] is True
    assert get_workspace_project("owner-a", project["id"])["title"] == "Backup reel"


def test_music_video_renders_lyric_preview_without_singing():
    project = create_workspace_project("owner-a", division="music_video", title="Lyric", output_format="9:16")
    job = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="produce",
        payload={"lyrics": "Original line one\nOriginal line two", "genre": "pop", "musical_key": "D", "tempo_bpm": 100, "seconds": 2},
        idempotency_key="lyric-1",
    )
    assert job["result"]["singing_generated"] is False
    assert job["result"]["lyric_video_rendered"] is True
    assert job["result"]["lyric_video_asset"]["sha256"]
    assert job["result"]["performance_picture_generated"] is False


def test_movie_preview_is_labeled_preview_only():
    project = create_workspace_project("owner-a", division="movie", title="Scenes")
    job = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="produce",
        payload={"scenes": ["The team arrives.", "The team finishes the review."]},
        idempotency_key="movie-1",
    )
    assert job["result"]["preview_only"] is True
    assert job["result"]["rendered_performance"] is False
    assert job["result"]["preview_asset"]["kind"] == "video"


def test_recording_rejects_mismatched_audio_bytes():
    project = create_workspace_project("owner-a", division="voice", title="Bad upload")
    with pytest.raises(ValueError, match="do not match"):
        store_human_recording(
            "owner-a",
            project["id"],
            audio_bytes=b"not-audio",
            filename="take.wav",
            owner_consent=True,
            rights_attestation=True,
        )


def test_enterprise_snapshot_is_tenant_scoped_and_keeps_sales_off():
    from app.core.nova.creative_studio.production_platform import enterprise_production_snapshot

    create_workspace_project("org-a:owner", division="voice", title="A")
    create_workspace_project("org-b:owner", division="music", title="B")
    snapshot = enterprise_production_snapshot("org-a:owner")
    titles = {row["title"] for row in snapshot["production_orders"]}
    assert titles == {"A"}
    assert snapshot["actual_revenue_usd"] == 0.0
    assert snapshot["pricing"]["sales_enabled"] is False
    assert snapshot["revenue_pathway"]["moneymaker_introductory_price_usd"] == 29.0
    assert snapshot["revenue_pathway"]["studio_checkout_price_usd"] == 49.0
    assert snapshot["revenue_pathway"]["price_change_authorized"] is False
    backup = backup_workspace()
    assert "backup" not in backup
    assert backup["backup_present"] is True


def test_production_platform_routes_require_authentication():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.nova.creative_studio.router import router

    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    response = client.get("/api/nova/creative/production-platform/status")
    assert response.status_code == 401


def test_default_commercial_script_keeps_duration_beats():
    from app.core.nova.creative_studio.production_platform import _commercial_beats

    beats = _commercial_beats(
        60,
        {
            "script": "Welcome to AMICOR. Business work stays clear.",
            "scenes": ["Welcome to AMICOR.", "Business work stays clear."],
        },
    )
    assert len(beats) == 6
    assert beats[-1] == "Visit getamicor.com."
    custom = _commercial_beats(
        15,
        {
            "script": "Welcome to AMICOR. Business work stays clear.",
            "scenes": ["A custom opening.", "A custom close."],
        },
    )
    assert custom[0] == "A custom opening."
    spoken = _commercial_beats(30, {"script": "Owners review drafts. Follow-ups stay private."})
    assert spoken[0] == "Owners review drafts."
    assert spoken[1] == "Follow-ups stay private."
    domain = _commercial_beats(15, {"script": "Review the draft. Visit getamicor.com today."})
    assert domain[0] == "Review the draft."
    assert domain[1] == "Visit getamicor.com today."
    assert domain[-1] != "Visit getamicor.com."


def test_editing_rejects_video_outside_the_project():
    from app.core.nova.creative_studio.production_platform import _PROJECTS, _LOCK, _persist_locked

    project = create_workspace_project("owner-a", division="editing", title="Escape")
    with _LOCK:
        _PROJECTS[project["id"]]["assets"] = [
            {"id": "aud", "kind": "audio", "filename": "../outside.wav", "label": "narration"},
            {"id": "vid", "kind": "video", "filename": "../outside.mp4", "label": "preview"},
        ]
        _persist_locked()
    with pytest.raises(ValueError, match="outside|stored"):
        submit_workspace_job(
            "owner-a",
            project["id"],
            kind="produce",
            payload={},
            idempotency_key="escape-edit",
        )


def test_interrupted_job_can_be_listed_and_resumed():
    from app.core.nova.creative_studio.production_platform import (
        _JOBS,
        _LOCK,
        _persist_locked,
        forget_production_platform_memory,
        list_workspace_jobs,
        resume_workspace_job,
    )

    project = create_workspace_project("owner-a", division="voice", title="Restart")
    job = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="plan",
        payload={"script": "Welcome to AMICOR."},
        idempotency_key="restart-plan",
    )
    with _LOCK:
        _JOBS[job["id"]]["status"] = "running"
        _JOBS[job["id"]]["worker_pid"] = 99999999
        _persist_locked()
    forget_production_platform_memory()
    listed = list_workspace_jobs("owner-a")
    assert listed[0]["status"] == "interrupted"
    resumed = resume_workspace_job("owner-a", job["id"])
    assert resumed["resumed"] is True
    assert resumed["status"] == "completed"
    assert resumed["id"] != job["id"]
    other = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="plan",
        payload={"script": "Second plan."},
        idempotency_key=f"{job['idempotency_key']}-resume",
    )
    again = resume_workspace_job("owner-a", job["id"])
    assert again["id"] != other["id"]
    assert again["id"] == resumed["id"]
    with _LOCK:
        _JOBS[resumed["id"]]["status"] = "failed"
        _persist_locked()
    retried = resume_workspace_job("owner-a", job["id"])
    assert retried["id"] != resumed["id"]
    assert retried["status"] == "completed"
    assert resume_workspace_job("owner-a", job["id"])["id"] == retried["id"]
    from app.core.nova.creative_studio.production_platform import platform_root

    store = platform_root() / "workspace.json"
    payload = json.loads(store.read_text(encoding="utf-8"))
    payload["jobs"][retried["id"]]["status"] = "failed"
    store.write_text(json.dumps(payload), encoding="utf-8")
    stale_retry = resume_workspace_job("owner-a", job["id"])
    assert stale_retry["id"] != retried["id"]
    assert stale_retry["status"] == "completed"


def test_commercial_durations_stay_preview_only_and_preserve_fifteen_second_file():
    preserved = Path("/opt/cursor/artifacts/amicor-15s-narration-only-commercial.mp4")
    before = preserved.read_bytes() if preserved.is_file() else b""
    for duration in (15, 30, 60):
        project = create_workspace_project("owner-a", division="commercial", title=f"Spot {duration}")
        job = submit_workspace_job(
            "owner-a",
            project["id"],
            kind="produce",
            payload={"duration_seconds": duration},
            idempotency_key=f"commercial-{duration}",
        )
        result = job["result"]
        assert result["duration_seconds"] == duration
        assert result["preview_only"] is True
        assert result["rendered_performance"] is False
        assert result["lip_sync_verified"] is False
        assert result["cta"] == "getamicor.com"
        assert result["paid_generation"] is False
        assert result["preview_asset"]["sha256"]
        assert result["rendered_duration_seconds"] >= duration - 0.35
        assert result["preserved_fifteen_second_replaced"] is False
    if preserved.is_file():
        assert preserved.read_bytes() == before


def test_editing_assembles_stored_preview_without_claiming_performance():
    project = create_workspace_project("owner-a", division="movie", title="Assembly")
    produced = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="produce",
        payload={"scenes": ["The team arrives.", "The team finishes the review."]},
        idempotency_key="movie-for-edit",
    )
    assert produced["result"]["preview_asset"]["sha256"]
    edit_project = create_workspace_project("owner-a", division="editing", title="Edit")
    from app.core.nova.creative_studio.production_platform import _PROJECTS, _LOCK, _persist_locked, platform_root
    import shutil

    source = platform_root() / "projects" / project["id"]
    dest = platform_root() / "projects" / edit_project["id"]
    dest.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        if item.is_file():
            shutil.copy2(item, dest / item.name)
    source_assets = list(get_workspace_project("owner-a", project["id"])["assets"])
    with _LOCK:
        live = _PROJECTS[edit_project["id"]]
        live["assets"] = source_assets
        _persist_locked()
    assembled = submit_workspace_job(
        "owner-a",
        edit_project["id"],
        kind="produce",
        payload={},
        idempotency_key="edit-1",
    )
    assert assembled["result"]["video_assembled"] is True
    assert assembled["result"]["preview_only"] is True
    assert assembled["result"]["video_asset"]["sha256"]
    assert assembled["result"]["paid_generation"] is False


def test_cross_process_idempotency_waits_for_the_live_worker(tmp_path, monkeypatch):
    import os
    import subprocess
    import textwrap

    monkeypatch.setenv("NOVA_CREATIVE_PLATFORM_DIR", str(tmp_path / "xproc"))
    reset_production_platform_for_tests()
    project = create_workspace_project("owner-a", division="voice", title="Cross")
    env = os.environ.copy()
    env["NOVA_CREATIVE_PLATFORM_DIR"] = str(tmp_path / "xproc")
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1])
    env["PYTEST_CURRENT_TEST"] = "cross-process-worker"
    worker = textwrap.dedent(
        f"""
        import json
        from app.core.nova.creative_studio.production_platform import submit_workspace_job
        job = submit_workspace_job(
            "owner-a",
            "{project['id']}",
            kind="produce",
            payload={{"script": "Welcome to AMICOR."}},
            idempotency_key="shared-key",
        )
        print(json.dumps({{"id": job["id"], "status": job["status"], "duplicate": job.get("duplicate")}}))
        """
    )
    procs = [
        subprocess.Popen(["python3", "-c", worker], cwd=env["PYTHONPATH"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for _ in range(2)
    ]
    results = []
    for proc in procs:
        out, err = proc.communicate(timeout=60)
        assert proc.returncode == 0, err
        results.append(json.loads(out.strip().splitlines()[-1]))
    assert results[0]["id"] == results[1]["id"]
    assert {row["status"] for row in results} == {"completed"}


def test_concurrent_idempotency_returns_one_job():
    import threading

    project = create_workspace_project("owner-a", division="voice", title="Once")
    results: list[dict] = []

    def run():
        results.append(
            submit_workspace_job(
                "owner-a",
                project["id"],
                kind="produce",
                payload={"script": "Welcome to AMICOR."},
                idempotency_key="same-voice",
            )
        )

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 2
    assert results[0]["id"] == results[1]["id"]
    assert results[0]["status"] == "completed"


def test_waiting_resume_does_not_restart_after_owner_cancels(monkeypatch):
    import threading
    import time

    from app.core.nova.creative_studio import production_platform as platform
    from app.core.nova.creative_studio.production_platform import (
        _JOBS,
        _LOCK,
        _persist_locked,
        cancel_workspace_job,
        list_workspace_jobs,
        resume_workspace_job,
    )

    project = create_workspace_project("owner-a", division="voice", title="Cancel wait")
    job = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="plan",
        payload={"script": "Welcome to AMICOR."},
        idempotency_key="cancel-wait-plan",
    )
    with _LOCK:
        _JOBS[job["id"]]["status"] = "failed"
        _persist_locked()

    started = threading.Event()
    release = threading.Event()
    real_plan = platform.plan_division_work

    def slow_plan(division, payload=None):
        started.set()
        assert release.wait(15)
        return real_plan(division, payload)

    monkeypatch.setattr(platform, "plan_division_work", slow_plan)
    results: list[dict] = []
    errors: list[BaseException] = []

    def resume():
        try:
            results.append(resume_workspace_job("owner-a", job["id"]))
        except BaseException as exc:  # noqa: BLE001 - capture thread failures for the assertion
            errors.append(exc)

    first = threading.Thread(target=resume)
    first.start()
    assert started.wait(10)
    running = [row for row in list_workspace_jobs("owner-a") if row["status"] == "running"]
    assert len(running) == 1
    second = threading.Thread(target=resume)
    second.start()
    time.sleep(0.4)
    cancel_workspace_job("owner-a", running[0]["id"])
    release.set()
    first.join(15)
    second.join(15)
    assert errors == []
    jobs = list_workspace_jobs("owner-a")
    resume_jobs = [row for row in jobs if str(row.get("idempotency_key") or "").startswith("resume-")]
    assert resume_jobs
    assert all(row["status"] == "cancelled" for row in resume_jobs)
    assert not any(row["status"] == "completed" and str(row.get("idempotency_key") or "").startswith("resume-") for row in jobs)
    assert results
    assert all(row.get("status") == "cancelled" for row in results)


def test_cancelled_job_can_resume_without_deleting_the_project():
    from app.core.nova.creative_studio.production_platform import (
        _JOBS,
        _LOCK,
        _persist_locked,
        resume_workspace_job,
    )

    project = create_workspace_project("owner-a", division="soundtrack", title="Resume")
    job = submit_workspace_job(
        "owner-a",
        project["id"],
        kind="plan",
        payload={"mood": "steady"},
        idempotency_key="score-plan",
    )
    with _LOCK:
        _JOBS[job["id"]]["status"] = "cancelled"
        _JOBS[job["id"]]["payload"] = {"mood": "steady"}
        _persist_locked()
    resumed = resume_workspace_job("owner-a", job["id"])
    assert resumed["resumed"] is True
    assert resumed["status"] == "completed"
    assert get_workspace_project("owner-a", project["id"])["title"] == "Resume"
    with pytest.raises(KeyError):
        resume_workspace_job("owner-b", job["id"])


def test_owner_asset_playback_supports_range_download_and_tenant_isolation(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import UserContext, get_current_user_context
    from app.core.nova.creative_studio.router import router
    from app.core.nova.router import require_nova_access

    monkeypatch.setenv("NOVA_CREATIVE_PLATFORM_DIR", str(tmp_path / "platform-http"))
    reset_production_platform_for_tests()
    project = create_workspace_project("org-a:owner-a", division="voice", title="Private voice")
    job = submit_workspace_job(
        "org-a:owner-a",
        project["id"],
        kind="produce",
        payload={"script": "Welcome to AMICOR."},
        idempotency_key="private-voice",
    )
    asset_id = job["result"]["asset"]["id"]
    app = FastAPI()
    app.include_router(router)
    holder = {"user": UserContext(user_id="owner-a", email="owner@amicor.test", role="admin", organization_id="org-a")}
    app.dependency_overrides[require_nova_access] = lambda: None
    app.dependency_overrides[get_current_user_context] = lambda: holder["user"]
    client = TestClient(app)
    path = f"/api/nova/creative/production-platform/projects/{project['id']}/assets/{asset_id}"
    played = client.get(path)
    assert played.status_code == 200, played.text
    assert played.headers["accept-ranges"] == "bytes"
    assert played.headers["content-disposition"].lower().startswith("inline")
    ranged = client.get(path, headers={"Range": "bytes=0-15"})
    assert ranged.status_code == 206, ranged.text
    assert ranged.content == played.content[:16]
    downloaded = client.get(path + "?download=1")
    assert downloaded.status_code == 200
    assert "attachment" in downloaded.headers["content-disposition"].lower()
    holder["user"] = UserContext(user_id="owner-b", email="other@amicor.test", role="admin", organization_id="org-b")
    hidden = client.get(path)
    assert hidden.status_code == 404


def test_fifteen_second_owner_review_page_and_range_playback(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.nova.creative_studio.owner_preview import mint_owner_review_token
    from app.core.nova.creative_studio.production_platform import FIFTEEN_SECOND_REVIEW_CHECKSUM
    from app.core.nova.creative_studio.router import webhook_router

    preserved = Path("/opt/cursor/artifacts/amicor-15s-narration-only-commercial.mp4")
    if not preserved.is_file():
        pytest.skip("preserved 15-second commercial is not in this environment")
    monkeypatch.setenv("JWT_SECRET", "unit-test-review-secret")
    minted = mint_owner_review_token(checksum=FIFTEEN_SECOND_REVIEW_CHECKSUM, filename=preserved.name)
    app = FastAPI()
    app.include_router(webhook_router)
    client = TestClient(app)
    page = client.get(minted["preview_path"] + "/page")
    assert page.status_code == 200, page.text
    assert "playsinline" in page.text
    assert "download=1" in page.text
    assert "Lip sync" in page.text or "lip sync" in page.text
    played = client.get(minted["preview_path"])
    assert played.status_code == 200
    assert played.headers["content-type"].startswith("video/mp4")
    assert played.headers["accept-ranges"] == "bytes"
    ranged = client.get(minted["preview_path"], headers={"Range": "bytes=0-31"})
    assert ranged.status_code == 206
    assert ranged.content == played.content[:32]
    downloaded = client.get(minted["preview_path"] + "?download=1")
    assert "attachment" in downloaded.headers["content-disposition"].lower()
    rejected = client.get("/api/nova/creative/owner-review/not-a-token/page")
    assert rejected.status_code == 403


def test_customer_workflow_keeps_presenter_preview_honest():
    from app.core.nova.creative_studio.production_platform import (
        enterprise_production_snapshot,
        production_platform_status,
        review_project_preview,
        save_project_script,
        save_project_storyboard,
    )
    from app.core.nova.creative_studio import studio_checkout

    project = create_workspace_project(
        "org-a:owner",
        division="commercial",
        title="Customer commercial",
        duration_seconds=30,
    )
    assert project["duration_seconds"] == 30
    assert project["presenter_commercial_complete"] is False
    saved = save_project_script("org-a:owner", project["id"], "Welcome to AMICOR. Business work stays clear.")
    assert saved["script"].startswith("Welcome to AMICOR")
    board = save_project_storyboard(
        "org-a:owner",
        project["id"],
        ["Welcome to AMICOR.", "Business work stays clear."],
    )
    assert len(board["storyboard"]) == 2
    assert "presenter blocked" in board["storyboard"][0]["camera"]
    assert board["script"].startswith("Welcome to AMICOR")
    board["assets"] = [{"id": "preview"}]
    from app.core.nova.creative_studio import production_platform

    with production_platform._LOCK:
        production_platform._load_locked()
        production_platform._PROJECTS[project["id"]]["assets"] = [{"id": "preview", "kind": "video"}]
        production_platform._persist_locked()
    reviewed = review_project_preview("org-a:owner", project["id"], decision="approve_preview")
    assert reviewed["status"] == "preview_approved"
    assert reviewed["publish_ready"] is False
    assert reviewed["presenter_commercial_complete"] is False
    revised = review_project_preview("org-a:owner", project["id"], decision="request_revision")
    assert revised["revision"] == 2
    assert revised["status"] == "revision_requested"
    status = production_platform_status()
    assert status["presenter_generation"]["presenter_generation_available"] is False
    assert status["presenter_generation"]["preview_is_completed_presenter_commercial"] is False
    studio_checkout._ORDERS["order-sim"] = {
        "id": "order-sim",
        "owner_id": "owner",
        "project_id": project["id"],
        "status": "paid",
        "payment_status": "paid",
        "payment_mode": "simulated",
    }
    try:
        snapshot = enterprise_production_snapshot("org-a:owner")
        assert snapshot["customer_orders"][0]["order_id"] == "order-sim"
        assert snapshot["customer_orders"][0]["counts_as_revenue"] is False
        assert snapshot["actual_revenue_usd"] == 0.0
        assert snapshot["pricing"]["customer_price_usd"] == 49.0
        assert snapshot["live_payments"] is False
    finally:
        studio_checkout._ORDERS.pop("order-sim", None)


def test_preview_review_requires_a_video_preview():
    from app.core.nova.creative_studio.production_platform import review_project_preview

    project = create_workspace_project("owner-a", division="voice", title="Recording only")
    from app.core.nova.creative_studio import production_platform

    with production_platform._LOCK:
        production_platform._load_locked()
        production_platform._PROJECTS[project["id"]]["assets"] = [{"id": "rec", "kind": "audio"}]
        production_platform._persist_locked()
    with pytest.raises(ValueError, match="video preview"):
        review_project_preview("owner-a", project["id"], decision="approve_preview")


def test_commercial_produce_uses_saved_duration_and_storyboard(monkeypatch):
    from app.core.nova.creative_studio import production_platform

    project = create_workspace_project(
        "owner-a",
        division="commercial",
        title="Saved thirty",
        duration_seconds=30,
    )
    production_platform.save_project_storyboard(
        "owner-a",
        project["id"],
        ["Owners review the private draft.", "Follow-ups stay inside AMICOR."],
    )
    seen = {}

    def fake_beats(duration_seconds, body):
        seen["duration"] = duration_seconds
        seen["scenes"] = body.get("scenes")
        return ["Owners review the private draft.", "Visit getamicor.com."]

    def fake_story(project, body, division="commercial"):
        return {"preview_asset": None, "scenes": body.get("scenes")}

    monkeypatch.setattr(production_platform, "_commercial_beats", fake_beats)
    monkeypatch.setattr(production_platform, "_produce_story_division", fake_story)
    def fake_hold(src, dest, seconds):
        dest.write_bytes(b"held")
        return dest

    monkeypatch.setattr(production_platform, "_hold_media_duration", fake_hold)
    monkeypatch.setattr(production_platform, "_probe_seconds", lambda path: 30.0)
    monkeypatch.setattr(production_platform, "_sha256", lambda path: "abc")
    work = production_platform._project_dir(project["id"])
    (work / "commercial-preview.mp4").write_bytes(b"preview")
    saved = production_platform.get_workspace_project("owner-a", project["id"])
    production_platform._produce_commercial(saved, {})
    assert seen["duration"] == 30
    assert seen["scenes"][0] == "Owners review the private draft."


def test_commercial_duration_rejects_unsupported_length():
    with pytest.raises(ValueError, match="15, 30, or 60"):
        create_workspace_project("owner-a", division="commercial", title="Bad", duration_seconds=20)
