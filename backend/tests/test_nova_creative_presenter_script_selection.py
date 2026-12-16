"""Regression: selected presenter scripts must win over older storyboard narration."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.creative_studio.export import export_project_package
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.creative_studio.walking_presenter import (
    choose_walking_commercial_script,
    script_from_scenes,
)


STORYBOARD_SCENES = [
    {
        "index": 1,
        "voiceover_text": "Meet AMICOR NOVA from the older storyboard script.",
        "subtitle_text": "Meet AMICOR NOVA from the older storyboard script.",
    },
    {
        "index": 2,
        "voiceover_text": "This legacy storyboard must never silently override custom narration.",
        "subtitle_text": "This legacy storyboard must never silently override custom narration.",
    },
]

PRESENTER_SCRIPT = (
    "Meet AMICOR AI, your selected presenter script for the walking commercial. "
    "Busywork piles up fast, and Nova prepares drafts you can review first. "
    "Visit getamicor.com to explore AMICOR Nova."
)


def test_choose_walking_commercial_script_prefers_explicit_presenter_script():
    text, source = choose_walking_commercial_script(
        script=PRESENTER_SCRIPT,
        scenes=STORYBOARD_SCENES,
    )
    assert source == "presenter_script"
    assert "AMICOR AI" in text
    assert "older storyboard" not in text.lower()


def test_choose_walking_commercial_script_falls_back_to_storyboard_when_absent():
    text, source = choose_walking_commercial_script(script=None, scenes=STORYBOARD_SCENES)
    assert source == "storyboard"
    assert text == script_from_scenes(STORYBOARD_SCENES)
    assert "older storyboard" in text.lower()


def test_save_and_resolve_selected_presenter_script_beats_storyboard(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")

    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-script",
        {
            "title": "Presenter script selection",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    project_id = project["id"]
    svc.generate_storyboard("owner-script", project_id)

    first = svc.save_selected_presenter_script(
        "owner-script",
        project_id,
        "First draft AMICOR presenter script that should be superseded.",
    )
    latest = svc.save_selected_presenter_script(
        "owner-script",
        project_id,
        PRESENTER_SCRIPT,
        presenter_style="owner-approved AI presenter",
    )
    assert latest.id != first.id

    resolved = svc._resolve_selected_presenter_script("owner-script", project_id)
    assert resolved is not None
    assert resolved["asset_id"] == latest.id
    assert resolved["source"] == "presenter_script"
    assert "AMICOR AI" in resolved["script"]
    assert "First draft" not in resolved["script"]

    detail = svc.get_project("owner-script", project_id)
    assert (detail["project"]["metadata"] or {}).get("approved_presenter_script_asset_id") == latest.id

    assets = detail["assets"]
    selected_flags = [
        bool((asset.get("metadata") or {}).get("selected_for_production"))
        for asset in assets
        if asset.get("kind") == "presenter_script"
    ]
    assert selected_flags.count(True) == 1


def test_walking_commercial_uses_selected_presenter_script_not_storyboard(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")

    captured: dict = {}

    def fake_render_walking_commercial(**kwargs):
        captured.update(kwargs)
        script = kwargs.get("script") or ""
        output = Path(kwargs["output_mp4"])
        output.write_bytes(b"\x00" * 2048)
        output.with_suffix(".wav").write_bytes(b"RIFF" + b"\x00" * 64)
        output.with_suffix(".srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nAMICOR AI\n", encoding="utf-8")
        return {
            "duration_seconds": 30.0,
            "script": script,
            "selected_script": script,
            "script_source": "presenter_script" if script else "storyboard",
            "script_trimmed": False,
            "speech_complete": True,
            "visual_mode": "genova_photoreal_plate",
            "illustrated_fallback": False,
            "genova_photoreal_plate": True,
            "narration": {
                "spoken_script": script.replace("AMICOR", "AH-mih-kor"),
                "license_status": "GREEN",
                "duration_seconds": 27.0,
            },
            "validation": {
                "ok": True,
                "pipeline_ok": True,
                "duration_seconds": 30.0,
                "checks": {},
            },
            "pipeline_ok": True,
            "pipeline_verify": {
                "sync_ok": True,
                "speech_complete": True,
                "pronunciation_amicor_ok": True,
                "captions_ok": True,
            },
            "license_status": "GREEN",
            "lip_sync": True,
            "captions_burned_in": True,
            "render_mode": "local_walking_commercial_30s",
            "paid_motion_blocker": None,
        }

    # Service imports render_walking_commercial inside the method body.
    monkeypatch.setattr(
        "app.core.nova.creative_studio.walking_presenter.render_walking_commercial",
        fake_render_walking_commercial,
    )

    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-script",
        {
            "title": "30s conflict",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    project_id = project["id"]
    svc.generate_storyboard("owner-script", project_id)
    # Overwrite scenes with an intentionally conflicting older storyboard voiceover.
    for scene in svc.store.list_scenes(project_id, "owner-script"):
        scene.voiceover_text = STORYBOARD_SCENES[min(max(scene.index - 1, 0), 1)]["voiceover_text"]
        scene.subtitle_text = scene.voiceover_text
        svc.store.save_scene(scene)
    svc.save_selected_presenter_script("owner-script", project_id, PRESENTER_SCRIPT)
    svc.accept_voice_license("owner-script", project_id, accepted=True, note="test")

    rendered = svc.render_walking_commercial_30s("owner-script", project_id)
    assert captured.get("script") == " ".join(PRESENTER_SCRIPT.split())
    assert captured.get("preserve_full_script") is True
    scenes_passed = captured.get("scenes") or []
    storyboard_joined = script_from_scenes(scenes_passed) if scenes_passed else ""
    assert "older storyboard" in storyboard_joined.lower()
    assert "older storyboard" not in str(captured.get("script") or "").lower()
    assert rendered["script_source"] == "presenter_script"
    assert rendered["script_matches_selected"] is True
    assert rendered["speech_complete"] is True
    assert "AMICOR AI" in rendered["script"]
    assert rendered["asset"]["metadata"]["script_source"] == "presenter_script"
    assert rendered["audio"]["content"] == rendered["script"]
    assert rendered["quality_state"] == "OWNER_REVIEW_READY"
    assert rendered["job"]["id"].startswith("cjob_")


def test_export_blocks_ready_when_storyboard_overrides_selected_presenter_script():
    package = export_project_package(
        {
            "project": {"title": "Conflict", "platform": "TikTok", "status": "ACTIVE", "duration_target": 30},
            "brief": {},
            "brand": {},
            "scenes": STORYBOARD_SCENES,
            "assets": [
                {
                    "id": "ps1",
                    "kind": "presenter_script",
                    "title": "Selected",
                    "status": "GENERATED",
                    "content": PRESENTER_SCRIPT,
                    "metadata": {"selected_for_production": True, "owner_approved": True},
                },
                {
                    "id": "scr",
                    "kind": "script",
                    "title": "Short video full script",
                    "status": "GENERATED",
                    "content": script_from_scenes(STORYBOARD_SCENES),
                },
                {
                    "id": "vid",
                    "kind": "video",
                    "title": "Commercial",
                    "status": "GENERATED",
                    "url": "/media/walk.mp4",
                    "content": script_from_scenes(STORYBOARD_SCENES),
                    "metadata": {
                        "final_promo": True,
                        "render_mode": "local_walking_commercial_30s",
                        "captions_burned_in": True,
                        "audio_present": True,
                        "duration_seconds": 30,
                        "lip_sync": True,
                        "body_lipsync": True,
                        "license_status": "GREEN",
                        "script_source": "storyboard",
                        "script_matches_selected": False,
                        "speech_complete": True,
                        "quality_state": "NEEDS_REPAIR",
                        "pipeline_ok": True,
                        "pipeline_verify": {
                            "sync_ok": True,
                            "speech_complete": True,
                            "pronunciation_amicor_ok": True,
                            "captions_ok": True,
                        },
                        "click_destination": {
                            "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok",
                            "http_status": 200,
                            "verified": True,
                        },
                    },
                },
                {
                    "id": "aud",
                    "kind": "audio",
                    "title": "Narration",
                    "status": "GENERATED",
                    "url": "/media/walk.wav",
                    "content": script_from_scenes(STORYBOARD_SCENES),
                },
            ],
        }
    )["package"]
    social = package["social_media_package"]
    assert package["script"] == PRESENTER_SCRIPT
    assert package["presenter_script"] == PRESENTER_SCRIPT
    assert social["script_aligned"] is False
    assert social["production_ready"] is False
    assert social["commercial_ready_candidate"] is False
    assert social["readiness"]["narration_script"] == "RED"


def test_export_allows_ready_when_selected_presenter_script_is_synced():
    package = export_project_package(
        {
            "project": {"title": "Aligned", "platform": "TikTok", "status": "ACTIVE", "duration_target": 30},
            "brief": {},
            "brand": {},
            "scenes": STORYBOARD_SCENES,
            "assets": [
                {
                    "id": "ps1",
                    "kind": "presenter_script",
                    "title": "Selected",
                    "status": "GENERATED",
                    "content": PRESENTER_SCRIPT,
                    "metadata": {"selected_for_production": True, "owner_approved": True},
                },
                {
                    "id": "vid",
                    "kind": "video",
                    "title": "Commercial",
                    "status": "GENERATED",
                    "url": "/media/walk.mp4",
                    "content": PRESENTER_SCRIPT,
                    "metadata": {
                        "final_promo": True,
                        "render_mode": "local_walking_commercial_30s",
                        "captions_burned_in": True,
                        "audio_present": True,
                        "duration_seconds": 30,
                        "lip_sync": True,
                        "body_lipsync": True,
                        "license_status": "GREEN",
                        "script": PRESENTER_SCRIPT,
                        "script_source": "presenter_script",
                        "script_matches_selected": True,
                        "speech_complete": True,
                        "quality_state": "OWNER_REVIEW_READY",
                        "production_assets_ready": True,
                        "pipeline_ok": True,
                        "pipeline_verify": {
                            "sync_ok": True,
                            "speech_complete": True,
                            "pronunciation_amicor_ok": True,
                            "captions_ok": True,
                        },
                        "click_destination": {
                            "website_field_url": "https://getamicor.com/nova-today/?utm_source=tiktok",
                            "http_status": 200,
                            "verified": True,
                        },
                    },
                },
                {
                    "id": "aud",
                    "kind": "audio",
                    "title": "Narration",
                    "status": "GENERATED",
                    "url": "/media/walk.wav",
                    "content": PRESENTER_SCRIPT,
                },
            ],
        }
    )["package"]
    social = package["social_media_package"]
    assert social["script_aligned"] is True
    assert social["readiness"]["narration_script"] == "GREEN"
    assert social["commercial_ready_candidate"] is True
