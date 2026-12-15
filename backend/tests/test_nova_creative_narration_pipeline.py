"""End-to-end narration pipeline: spoken audio must match selected presenter script."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.creative_studio.service import CreativeStudioError, CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.core.nova.creative_studio.walking_presenter import (
    choose_walking_commercial_script,
    normalize_script_for_compare,
    reject_legacy_override,
    script_from_scenes,
    spoken_matches_selected_script,
    synthesize_female_narration,
)


LEGACY_SCENES = [
    {
        "index": 1,
        "voiceover_text": "Meet AMICOR Nova, your AI operations workspace.",
        "subtitle_text": "Meet AMICOR Nova, your AI operations workspace.",
    },
    {
        "index": 2,
        "voiceover_text": "Busywork piles up fast for small business owners — and it steals focus from real work.",
        "subtitle_text": "Busywork piles up fast for small business owners — and it steals focus from real work.",
    },
]

AMICOR_AI_SCRIPT = (
    "Meet AMICOR AI, your selected presenter script for the walking commercial. "
    "Nova prepares drafts you can review first. "
    "Visit getamicor.com to explore AMICOR Nova."
)


def test_spoken_matches_selected_rejects_legacy_operations_agent_pitch():
    legacy = script_from_scenes(LEGACY_SCENES)
    assert spoken_matches_selected_script(legacy, AMICOR_AI_SCRIPT) is False
    assert reject_legacy_override(legacy, AMICOR_AI_SCRIPT) == "LEGACY_STORYBOARD_OVERRIDE"
    phonetic = AMICOR_AI_SCRIPT.replace("AMICOR", "AH-mih-kor")
    assert spoken_matches_selected_script(phonetic, AMICOR_AI_SCRIPT) is True
    assert reject_legacy_override(phonetic, AMICOR_AI_SCRIPT) is None


def test_choose_script_never_lets_legacy_scenes_beat_amicor_ai():
    text, source = choose_walking_commercial_script(script=AMICOR_AI_SCRIPT, scenes=LEGACY_SCENES)
    assert source == "presenter_script"
    assert "AMICOR AI" in text
    assert "operations workspace" not in text.lower()
    assert "busywork" not in text.lower()


def test_save_presenter_script_invalidates_mismatched_cached_audio(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-narration",
        {
            "title": "Narration pipeline",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    project_id = project["id"]
    stale = svc._save_text_asset(
        owner_id="owner-narration",
        project_id=project_id,
        kind="audio",
        title="Cached Operations Agent narration",
        content=script_from_scenes(LEGACY_SCENES),
        status="GENERATED",
        metadata={"provider_result": {"engine": "edge-tts"}},
        url="/media/nova-creative/stale-ops-agent.wav",
    )
    svc.save_selected_presenter_script("owner-narration", project_id, AMICOR_AI_SCRIPT)
    refreshed = next(a for a in svc.store.list_assets(project_id, "owner-narration") if a.id == stale.id)
    assert (refreshed.metadata or {}).get("invalidated_by_presenter_script") is True
    assert (refreshed.metadata or {}).get("stale_narration") is True


def test_walking_commercial_rejects_when_spoken_audio_is_legacy_override(monkeypatch, tmp_path):
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")

    legacy = script_from_scenes(LEGACY_SCENES)

    def fake_render_walking_commercial(**kwargs):
        output = Path(kwargs["output_mp4"])
        output.write_bytes(b"\x00" * 2048)
        output.with_suffix(".wav").write_bytes(b"RIFF" + b"\x00" * 64)
        output.with_suffix(".srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nlegacy\n", encoding="utf-8")
        return {
            "duration_seconds": 30.0,
            "script": legacy,
            "selected_script": kwargs.get("script") or "",
            "script_source": "presenter_script",
            "script_trimmed": False,
            "speech_complete": True,
            "visual_mode": "genova_photoreal_plate",
            "illustrated_fallback": False,
            "genova_photoreal_plate": True,
            "narration": {
                "spoken_script": legacy.replace("AMICOR", "AH-mih-kor"),
                "license_status": "GREEN",
                "duration_seconds": 27.0,
            },
            "validation": {"ok": True, "pipeline_ok": True, "duration_seconds": 30.0, "checks": {}},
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

    monkeypatch.setattr(
        "app.core.nova.creative_studio.walking_presenter.render_walking_commercial",
        fake_render_walking_commercial,
    )
    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-narration",
        {
            "title": "Mismatch reject",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    project_id = project["id"]
    svc.generate_storyboard("owner-narration", project_id)
    for scene in svc.store.list_scenes(project_id, "owner-narration"):
        scene.voiceover_text = LEGACY_SCENES[min(max(scene.index - 1, 0), 1)]["voiceover_text"]
        scene.subtitle_text = scene.voiceover_text
        svc.store.save_scene(scene)
    svc.save_selected_presenter_script("owner-narration", project_id, AMICOR_AI_SCRIPT)
    svc.accept_voice_license("owner-narration", project_id, accepted=True, note="test")
    with pytest.raises(CreativeStudioError) as raised:
        svc.render_walking_commercial_30s("owner-narration", project_id)
    assert raised.value.code == "LEGACY_STORYBOARD_OVERRIDE"


def test_walking_commercial_uses_selected_amicor_ai_script(monkeypatch, tmp_path):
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
            "script_source": "presenter_script",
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
            "validation": {"ok": True, "pipeline_ok": True, "duration_seconds": 30.0, "checks": {}},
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

    monkeypatch.setattr(
        "app.core.nova.creative_studio.walking_presenter.render_walking_commercial",
        fake_render_walking_commercial,
    )
    svc = CreativeStudioService(CreativeStudioStore())
    project = svc.create_project(
        "owner-narration",
        {
            "title": "Selected AI script",
            "project_type": "short_video",
            "platform": "TikTok",
            "duration_target": 30,
        },
    )
    project_id = project["id"]
    svc.generate_storyboard("owner-narration", project_id)
    for scene in svc.store.list_scenes(project_id, "owner-narration"):
        scene.voiceover_text = LEGACY_SCENES[min(max(scene.index - 1, 0), 1)]["voiceover_text"]
        scene.subtitle_text = scene.voiceover_text
        svc.store.save_scene(scene)
    svc.save_selected_presenter_script("owner-narration", project_id, AMICOR_AI_SCRIPT)
    svc.accept_voice_license("owner-narration", project_id, accepted=True, note="test")
    rendered = svc.render_walking_commercial_30s("owner-narration", project_id)
    assert "AMICOR AI" in str(captured.get("script") or "")
    assert "operations workspace" not in str(captured.get("script") or "").lower()
    assert captured.get("preserve_full_script") is True
    assert rendered["approved_presenter_script_used"] is True
    assert "AMICOR AI" in rendered["script"]
    assert rendered["job"]["id"].startswith("cjob_")


def test_edge_tts_spoken_script_matches_selected_amicor_ai_not_legacy(tmp_path):
    pytest.importorskip("edge_tts")
    dest = tmp_path / "amicor-ai-narration.mp3"
    narration = synthesize_female_narration(AMICOR_AI_SCRIPT, dest)
    spoken = narration["spoken_script"]
    assert Path(narration["wav_path"]).is_file()
    assert Path(narration["wav_path"]).stat().st_size > 200
    assert spoken_matches_selected_script(spoken, AMICOR_AI_SCRIPT) is True
    assert "AH-mih-kor" in spoken
    assert "operations workspace" not in normalize_script_for_compare(spoken)
    assert "busywork" not in normalize_script_for_compare(spoken)
    legacy_spoken = synthesize_female_narration(script_from_scenes(LEGACY_SCENES), tmp_path / "legacy.mp3")[
        "spoken_script"
    ]
    assert spoken_matches_selected_script(legacy_spoken, AMICOR_AI_SCRIPT) is False
    assert reject_legacy_override(legacy_spoken, AMICOR_AI_SCRIPT) == "LEGACY_STORYBOARD_OVERRIDE"
