"""Regression: walking commercial must prefer latest presenter_script over storyboard."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.models import CreativeScene
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.creative_studio.walking_presenter import script_from_scenes


STORYBOARD_OPENER = "Meet AMICOR Nova, your AI operations workspace"
PRESENTER_OPENER = "Meet AMICOR AI, your intelligent business workspace"


def _seed_project_with_divergent_scripts(svc: CreativeStudioService, owner: str) -> tuple[str, str]:
    project = svc.create_project(
        owner,
        {
            "title": "Script precedence commercial",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    project_id = project["id"]
    # Storyboard scenes carry the older Nova opener.
    svc.store.save_scene(
        CreativeScene(
            id="scene_old_1",
            project_id=project_id,
            owner_id=owner,
            index=0,
            heading="Hook",
            description="Presenter",
            visual_prompt="Presenter on set",
            voiceover_text=f"{STORYBOARD_OPENER} for everyday business work.",
            subtitle_text=f"{STORYBOARD_OPENER} for everyday business work.",
            duration_seconds=5,
            status="GENERATED",
        )
    )
    svc.store.save_scene(
        CreativeScene(
            id="scene_old_2",
            project_id=project_id,
            owner_id=owner,
            index=1,
            heading="CTA",
            description="End card",
            visual_prompt="End card",
            voiceover_text="Visit getamicor.com to explore AMICOR Nova today.",
            subtitle_text="Visit getamicor.com to explore AMICOR Nova today.",
            duration_seconds=5,
            status="GENERATED",
        )
    )
    # Older then newer presenter scripts — latest must win.
    svc._save_text_asset(
        owner_id=owner,
        project_id=project_id,
        kind="presenter_script",
        title="Older presenter script",
        content=f"{STORYBOARD_OPENER} for everyday business work. Visit getamicor.com.",
        status="GENERATED",
        metadata={"talking_presenter": True},
        url=None,
    )
    latest = svc._save_text_asset(
        owner_id=owner,
        project_id=project_id,
        kind="presenter_script",
        title="Latest approved presenter script",
        content=(
            f"{PRESENTER_OPENER} for owners who need clarity. "
            "Organize requests, follow-ups, and drafts you can review first. "
            "Visit getamicor.com slash nova-today to explore AMICOR AI today."
        ),
        status="GENERATED",
        metadata={"talking_presenter": True, "approved": True},
        url=None,
    )
    return project_id, latest.id


def test_resolve_prefers_latest_presenter_script_over_storyboard(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    svc = CreativeStudioService(CreativeStudioStore())
    project_id, latest_id = _seed_project_with_divergent_scripts(svc, "owner-script")
    scenes = svc.store.list_scenes(project_id, "owner-script")
    storyboard = script_from_scenes([s.as_dict() for s in scenes])
    assert STORYBOARD_OPENER in storyboard
    assert PRESENTER_OPENER not in storyboard

    selected = svc._resolve_walking_commercial_script("owner-script", project_id, scenes)
    assert selected["script_source"] == "presenter_script"
    assert selected["approved_presenter_script_used"] is True
    assert selected["storyboard_script_diverged"] is True
    assert selected["script_asset_id"] == latest_id
    assert selected["script"].startswith(PRESENTER_OPENER)
    assert STORYBOARD_OPENER not in selected["script"]


def test_walking_assemble_uses_presenter_script_for_audio_and_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    svc = CreativeStudioService(CreativeStudioStore())
    project_id, latest_id = _seed_project_with_divergent_scripts(svc, "owner-assemble")

    captured: dict = {}

    def fake_render(*, output_mp4: Path, script: str | None = None, **_kwargs):
        captured["script"] = script
        output_mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42")
        output_mp4.with_suffix(".wav").write_bytes(b"RIFF")
        output_mp4.with_suffix(".srt").write_text(
            "1\n00:00:00,000 --> 00:00:01,000\nMeet AMICOR AI\n",
            encoding="utf-8",
        )
        return {
            "script": script,
            "duration_seconds": 30.0,
            "validation": {
                "ok": True,
                "pipeline_verify": {
                    "speech_complete": True,
                    "speech_truncated": False,
                    "sync_ok": True,
                    "captions_ok": True,
                },
            },
            "pipeline_verify": {
                "speech_complete": True,
                "speech_truncated": False,
                "sync_ok": True,
                "captions_ok": True,
            },
            "narration": {"engine": "edge-tts", "paid_provider_charges": False},
            "visual_mode": "genova_photoreal_plate",
            "illustrated_fallback": False,
            "genova_photoreal_plate": True,
            "license_status": "AMBER",
            "lip_sync": True,
            "paid_motion_blocker": None,
        }

    monkeypatch.setattr(
        "app.core.nova.creative_studio.walking_presenter.render_walking_commercial",
        fake_render,
    )
    monkeypatch.setattr(
        CreativeStudioService,
        "create_owner_preview_link",
        lambda self, *_a, **_k: {
            "preview_path": "/api/nova/creative/owner-preview/redacted",
            "expires_in": 3600,
        },
    )

    rendered = svc.render_walking_commercial_30s("owner-assemble", project_id)
    assert captured["script"].startswith(PRESENTER_OPENER)
    assert STORYBOARD_OPENER not in captured["script"]
    assert rendered["script_source"] == "presenter_script"
    assert rendered["approved_presenter_script_used"] is True
    assert rendered["storyboard_script_diverged"] is True
    assert rendered["script_asset_id"] == latest_id
    assert rendered["script"].startswith(PRESENTER_OPENER)
    assert rendered["speech_complete"] is True
    assert rendered["speech_truncated"] is False
    assert rendered["asset"]["content"].startswith(PRESENTER_OPENER)
    assert rendered["audio"]["content"].startswith(PRESENTER_OPENER)
    assert rendered["asset"]["metadata"]["script_source"] == "presenter_script"
    assert rendered["audio"]["metadata"]["script_source"] == "presenter_script"
    kinds = [a.kind for a in svc.store.list_assets(project_id, "owner-assemble")]
    assert kinds.count("presenter_script") == 2
    assert "audio" in kinds and "video" in kinds
    assert "redacted" in str(rendered.get("owner_preview") or {})


def test_resolve_falls_back_to_storyboard_without_presenter_script(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-fallback",
        {
            "title": "Fallback",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    svc.store.save_scene(
        CreativeScene(
            id="scene_fb_1",
            project_id=project["id"],
            owner_id="owner-fallback",
            index=0,
            heading="Hook",
            description="Presenter",
            visual_prompt="Presenter on set",
            voiceover_text=f"{STORYBOARD_OPENER} for everyday business work.",
            subtitle_text=f"{STORYBOARD_OPENER} for everyday business work.",
            duration_seconds=5,
            status="GENERATED",
        )
    )
    selected = svc._resolve_walking_commercial_script(
        "owner-fallback",
        project["id"],
        svc.store.list_scenes(project["id"], "owner-fallback"),
    )
    assert selected["script_source"] == "storyboard_scenes"
    assert selected["approved_presenter_script_used"] is False
    assert selected["script"].startswith(STORYBOARD_OPENER)
