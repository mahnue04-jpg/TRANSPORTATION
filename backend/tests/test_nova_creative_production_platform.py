"""Shared production platform stays offline, tenant-scoped, and honest."""

from __future__ import annotations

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
