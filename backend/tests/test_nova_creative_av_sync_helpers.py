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


def _ffmpeg_bin() -> str:
    import shutil

    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def _media_duration_seconds(path: Path) -> float:
    import re
    import subprocess

    probe = subprocess.run(
        [_ffmpeg_bin(), "-i", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr or "")
    assert match, probe.stderr
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def test_mux_preserves_full_audio_when_video_is_shorter(tmp_path: Path):
    import subprocess

    ffmpeg = _ffmpeg_bin()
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
    assert _media_duration_seconds(muxed) >= 2.3
