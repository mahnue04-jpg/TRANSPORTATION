"""Issue #700: plate-walk illusion removed; metadata must not certify genuine motion."""

from __future__ import annotations

from pathlib import Path

import pytest


def test_illustrated_preview_has_no_artificial_walk_or_background_shake():
    pytest.importorskip("PIL")
    from PIL import ImageChops

    from app.core.nova.creative_studio.walking_presenter import _draw_walking_frame

    width, height = 180, 320
    frame_a = _draw_walking_frame(
        width=width,
        height=height,
        t=0.0,
        duration=5.0,
        mouth=0.0,
        caption_line="",
        presenter_plate=None,
    )
    frame_b = _draw_walking_frame(
        width=width,
        height=height,
        t=0.55,
        duration=5.0,
        mouth=1.0,
        caption_line="",
        presenter_plate=None,
    )
    body_a = frame_a.crop((0, 90, width, height - 40))
    body_b = frame_b.crop((0, 90, width, height - 40))
    diff = ImageChops.difference(body_a, body_b)
    assert diff.getbbox() is None, "Illustrated preview must stay still (no fake walk or background shake)"
    assert frame_a.info.get("visual_mode") == "illustrated_fallback"
    frame_a.close()
    frame_b.close()
    body_a.close()
    body_b.close()


def test_local_fallbacks_do_not_pan_or_zoom_the_background():
    from pathlib import Path

    service = (Path(__file__).resolve().parents[1] / "app/core/nova/creative_studio/service.py").read_text(encoding="utf-8")
    offline = (Path(__file__).resolve().parents[1] / "app/core/nova/creative_studio/offline_commercial.py").read_text(encoding="utf-8")
    walking = (Path(__file__).resolve().parents[1] / "app/core/nova/creative_studio/walking_presenter.py").read_text(encoding="utf-8")
    ui = (Path(__file__).resolve().parents[1] / "static/nova-creative/creative.js").read_text(encoding="utf-8")
    assert "zoompan=" not in service
    assert "static_still_hold_preview" in service
    assert "Slow horizontal pan" not in offline
    assert "illustrated_walk_preview" not in walking
    assert "walking talking commercial" not in ui
    assert "Walking presenter proof ready" not in ui


def test_static_plate_has_no_walk_offsets_or_mouth_overlay():
    pytest.importorskip("PIL")
    from PIL import Image, ImageChops

    from app.core.nova.creative_studio.walking_presenter import _draw_walking_frame

    width, height = 180, 320
    plate = Image.new("RGB", (width, height), (40, 90, 140))
    # Distinct face/mouth region so any ellipse overlay would change pixels.
    for y in range(40, 70):
        for x in range(70, 110):
            plate.putpixel((x, y), (190, 140, 110))

    frame_a = _draw_walking_frame(
        width=width,
        height=height,
        t=0.0,
        duration=5.0,
        mouth=0.0,
        caption_line="",
        presenter_plate=plate,
        mouth_y_ratio=0.15,
    )
    frame_b = _draw_walking_frame(
        width=width,
        height=height,
        t=0.55,
        duration=5.0,
        mouth=1.0,
        caption_line="",
        presenter_plate=plate,
        mouth_y_ratio=0.15,
    )
    # Crop away brand strip / progress bar / CTA chrome — compare plate body only.
    body_a = frame_a.crop((0, 90, width, height - 40))
    body_b = frame_b.crop((0, 90, width, height - 40))
    diff = ImageChops.difference(body_a, body_b)
    assert diff.getbbox() is None, "Photoreal plate frames must stay static (no walk/mouth illusion)"
    assert frame_a.info.get("visual_mode") == "genova_photoreal_plate"
    plate.close()
    frame_a.close()
    frame_b.close()
    body_a.close()
    body_b.close()


def test_render_metadata_rejects_genuine_motion_claims(tmp_path, monkeypatch):
    pytest.importorskip("edge_tts")
    pytest.importorskip("PIL")

    from app.core.nova.creative_studio.walking_presenter import render_walking_presenter

    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(tmp_path))
    out = tmp_path / "preview.mp4"
    rendered = render_walking_presenter(
        output_mp4=out,
        script="Meet AMICOR Nova for everyday business work.",
        target_seconds=5.0,
    )
    assert out.is_file()
    assert rendered["true_ai_motion_synthesis"] is False
    assert rendered["full_body_walking"] is False
    assert rendered["lip_sync"] is False
    assert rendered["narration"]["lip_sync"] is False
    assert rendered["narration"]["lip_sync_method"] == "none_preview_only"
    assert rendered["speech_complete"] is bool(rendered["pipeline_verify"]["speech_complete"]) and not bool(
        rendered["pipeline_verify"]["speech_truncated"]
    )
    assert rendered["preview_only"] is True
    assert rendered["background_stable"] is True
    assert rendered["artificial_walk_removed"] is True
    assert rendered["acceptance_gate_genuine_walking"] == "FAIL"
    assert rendered["motion_engine"] in {
        "static_presenter_plate_preview",
        "illustrated_stick_figure_preview",
    }
    assert "Kling" in (rendered.get("paid_motion_blocker") or "")
    assert Path(rendered["subtitle_path"]).is_file()


def test_validation_uses_bundled_ffmpeg_when_ffprobe_is_absent(tmp_path, monkeypatch):
    import shutil
    import subprocess

    import imageio_ffmpeg

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    dest = tmp_path / "clip.mp4"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "color=c=black:s=160x160:r=12",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=24000",
            "-t", "1.2", "-c:v", "libx264", "-c:a", "aac", str(dest),
        ],
        check=True,
        capture_output=True,
    )
    real_which = shutil.which

    def which(name, *args, **kwargs):
        if name == "ffprobe":
            return None
        return real_which(name, *args, **kwargs)

    monkeypatch.setattr(shutil, "which", which)
    from app.core.nova.creative_studio.walking_presenter import validate_presenter_mp4

    result = validate_presenter_mp4(dest, min_seconds=1.0, max_seconds=2.0)
    assert result["checks"]["video_h264"] is True
    assert result["checks"]["audio_aac"] is True
    assert result["checks"]["has_audio"] is True
    assert result["duration_seconds"] >= 1.0


def test_guardrails_declare_preview_only_and_sales_blocked():
    from app.core.nova.creative_studio.flags import creative_guardrails

    g = creative_guardrails()
    assert g["DISPLAY_NAME"] == "AMICOR Creative Studio"
    assert g["GENUINE_MOTION_AVAILABLE_WITHOUT_SPEND"] is False
    assert g["FREE_WALKING_ASSEMBLE_IS_PREVIEW_ONLY"] is True
    assert g["CREATIVE_STUDIO_SALES_ENABLED"] is False
    labels = g["CAPABILITY_LABELS"]
    assert labels["local_walking_assemble_15_30_60"]["genuine_photoreal_motion"] is False
    assert labels["music_soundtrack_hiphop_sfx_mix"]["implemented"] is False
    assert labels["paid_photoreal_motion_kling_did"]["required_for_genuine_walking_acceptance"] is True
