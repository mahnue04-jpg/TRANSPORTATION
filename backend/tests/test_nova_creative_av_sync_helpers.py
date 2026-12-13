"""Unit tests for Creative Studio A/V sync and caption branding helpers."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.service import (
    _ensure_complete_spoken_sentences,
    _mux_video_with_full_narration,
)
from app.core.nova.creative_studio.walking_presenter import (
    caption_script,
    canonical_spoken_script,
)


def test_spoken_and_caption_scripts_split_pronunciation():
    raw = "Meet AMICOR Nova today."
    spoken = canonical_spoken_script(raw)
    assert "AH-mih-kor" in spoken
    assert "AMICOR" not in spoken
    assert caption_script(spoken) == "Meet AMICOR Nova today."


def test_ensure_complete_spoken_sentences_adds_terminal_period():
    assert _ensure_complete_spoken_sentences("Hello AMICOR world").endswith(".")
    assert _ensure_complete_spoken_sentences("Ready!") == "Ready!"


def test_mux_preserves_full_audio_when_video_is_shorter(tmp_path: Path):
    import subprocess

    ffmpeg = "ffmpeg"
    video = tmp_path / "short.mp4"
    audio = tmp_path / "long.wav"
    muxed = tmp_path / "muxed.mp4"
    # 1s black video, 2.5s sine audio — mux must keep full narration.
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=320x240:d=1",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2.5",
            str(audio),
        ],
        check=True,
        capture_output=True,
    )
    _mux_video_with_full_narration(
        ffmpeg=ffmpeg,
        video_path=video,
        audio_path=audio,
        muxed_path=muxed,
    )
    assert muxed.is_file() and muxed.stat().st_size > 1024
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(muxed),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    duration = float(probe.stdout.strip())
    assert duration >= 2.3
