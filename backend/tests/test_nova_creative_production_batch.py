"""Offline Creative Studio production batch: mix, drama identity, export bands, tenant cost."""

from __future__ import annotations

import wave
from array import array
from pathlib import Path

import pytest

from app.core.nova.creative_studio.creative_ops_report import (
    build_creative_production_cost_report,
    clear_creative_ops_reports_for_tests,
    get_creative_ops_report,
    store_creative_ops_report,
)
from app.core.nova.creative_studio.drama import SAMPLE, drama_identity_continuity, parse_plan
from app.core.nova.creative_studio.export import genuine_motion_certified
from app.core.nova.creative_studio.export_validation import validate_duration_export
from app.core.nova.creative_studio.soundtrack import (
    SoundtrackError,
    mix_narration_with_ducked_bed,
    write_synthetic_tone_wav,
)
from app.core.nova.creative_studio.walking_presenter import render_walking_commercial


def test_soundtrack_mix_ducks_synthetic_bed_without_paid_providers(tmp_path):
    narration = tmp_path / "narration.wav"
    write_synthetic_tone_wav(narration, seconds=1.2, frequency=440.0, amplitude=0.35)
    # Carve a quiet lead-in so ducking has speech and non-speech windows.
    with wave.open(str(narration), "rb") as handle:
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
    silence = b"\x00\x00" * int(rate * 0.3)
    with wave.open(str(narration), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(silence + frames)

    mixed = mix_narration_with_ducked_bed(
        narration_wav=narration,
        output_wav=tmp_path / "mixed.wav",
        bed_source="synthetic_test",
        bed_seconds=1.6,
    )
    assert mixed["ok"] is True
    assert mixed["paid_provider_charges"] is False
    assert mixed["original_music_generated"] is False
    assert mixed["ducking_applied"] is True
    assert mixed["commercial_approval"] is False
    assert Path(mixed["output_wav"]).is_file()
    with pytest.raises(SoundtrackError):
        mix_narration_with_ducked_bed(
            narration_wav=narration,
            output_wav=tmp_path / "nan.wav",
            bed_source="synthetic_test",
            bed_seconds=float("nan"),
        )
    with pytest.raises(SoundtrackError):
        mix_narration_with_ducked_bed(
            narration_wav=narration,
            output_wav=tmp_path / "inf.wav",
            bed_source="synthetic_test",
            bed_seconds=float("inf"),
        )
    with pytest.raises(SoundtrackError):
        mix_narration_with_ducked_bed(
            narration_wav=narration,
            output_wav=tmp_path / "blocked.wav",
            bed_source="unknown_library",
        )


def test_drama_identity_continuity_records_stable_keys_and_rejects_voice_drift():
    plan = parse_plan(SAMPLE)
    timeline = [
        {"speaker": "Eli", "voice": "onyx", "text": "Hello", "start": 0.0, "end": 1.0},
        {"speaker": "Maya", "voice": "nova", "text": "Welcome", "start": 1.0, "end": 2.0},
    ]
    ok = drama_identity_continuity(plan, timeline)
    assert ok["identity_continuity_ok"] is True
    assert {row["name"] for row in ok["characters"]} == {"Maya", "Eli"}
    assert all(row.get("identity_key") for row in ok["timeline"])
    drifted = drama_identity_continuity(
        plan,
        [{"speaker": "Eli", "voice": "nova", "text": "Hello", "start": 0.0, "end": 1.0}],
    )
    assert drifted["identity_continuity_ok"] is False
    assert drifted["genuine_motion_certified"] is False
    assert drifted["preview_only"] is True


@pytest.mark.parametrize("band", [15, 30, 60])
def test_duration_export_validation_requires_playable_captioned_audio(band, tmp_path, monkeypatch):
    pytest.importorskip("edge_tts")
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    output = tmp_path / f"preview-{band}.mp4"
    script = {
        15: "Meet AMICOR for everyday business work and review drafts before anything goes out today.",
        30: (
            "Welcome to AMICOR. AMICOR helps everyday business work stay clear and organized. "
            "Walk through research, drafts, and follow-ups you can review first. Visit getamicor.com today."
        ),
        60: (
            "Welcome to AMICOR. AMICOR helps everyday business work stay clear and organized. "
            "Walk through research, drafts, and follow-ups you can review first. "
            "See product benefits with a practical software demonstration for owner review. "
            "Owner control stays in place while AMICOR prepares the next step carefully. "
            "Keep drafts private until you approve them for any later use. "
            "Visit getamicor.com today to review the workspace with confidence."
        ),
    }[band]
    rendered = render_walking_commercial(
        output_mp4=output,
        duration_seconds=band,
        script=script,
        preserve_full_script=True,
    )
    result = validate_duration_export(
        output,
        duration_seconds=band,
        caption_path=output.with_suffix(".srt"),
        metadata=rendered,
    )
    assert result["ok"] is True
    assert result["playable_mp4"] is True
    assert result["audio_present"] is True
    assert result["captions_present"] is True
    assert result["still_preview"] is True
    assert result["genuine_motion"] is False
    assert result["technical_validation"] is True
    assert result["commercial_approval"] is False
    assert genuine_motion_certified(rendered) is False
    forged = dict(rendered)
    forged.update({"true_ai_motion_synthesis": True, "preview_only": False, "lip_sync": True})
    certified_preview = validate_duration_export(
        output,
        duration_seconds=band,
        caption_path=output.with_suffix(".srt"),
        metadata=forged,
    )
    assert certified_preview["commercial_approval"] is False
    assert certified_preview["genuine_motion_certified"] is False


def test_enterprise_cost_report_is_tenant_scoped_and_sandbox_only(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(tmp_path / "ops.json"))
    clear_creative_ops_reports_for_tests()
    store_creative_ops_report("org-a", {"product_id": "creative_studio", "status": "prepare_only"})
    store_creative_ops_report("org-b", {"product_id": "creative_studio", "status": "other-tenant"})
    report_a = build_creative_production_cost_report("org-a", scene_count=6, duration_target=30)
    report_b = build_creative_production_cost_report("org-b", scene_count=6, duration_target=15)
    assert report_a["organization_id"] == "org-a"
    assert report_b["organization_id"] == "org-b"
    assert report_a["tenant_scoped"] is True
    assert report_a["sandbox"] is True
    assert report_a["ops_report_present"] is True
    assert get_creative_ops_report("org-a")["report"]["status"] == "prepare_only"
    assert get_creative_ops_report("org-b")["report"]["status"] == "other-tenant"
    assert report_a["planning_quote"]["paid_render_allowed"] is False
    assert report_a["planning_quote"]["purchasing_enabled"] is False
    assert report_a["genuine_motion_billable_allowed"] is False
    assert report_a["stripe_live_authorized"] is False
    assert report_a["still_preview_is_not_genuine_motion"] is True
    assert report_a["planning_quote"]["estimated_total_usd"] > 0
    clear_creative_ops_reports_for_tests()
