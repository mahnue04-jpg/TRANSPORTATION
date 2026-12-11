"""Regression tests for Creative Studio A/V synchronization engine."""

from __future__ import annotations

import math
import struct
import subprocess
import wave
from pathlib import Path

import pytest

from app.core.nova.creative_studio.av_sync_pipeline import (
    AVSyncError,
    TimedCaption,
    assemble_synced_scenes,
    build_master_narration,
    captions_from_timeline,
    detect_equal_stream_durations,
    estimate_relipsync_cost_usd,
    hybrid_scene_clip,
    measure_speech_bounds,
    write_srt,
)


def _write_tone_wav(path: Path, *, seconds: float, freq: float = 440.0, sr: int = 24000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = int(sr * seconds)
    frames = []
    for index in range(n):
        # Speech-like burst for first 60%, silence after — exercises silence-tail logic.
        if index < int(n * 0.6):
            sample = int(12000 * math.sin(2 * math.pi * freq * (index / sr)))
        else:
            sample = 0
        frames.append(struct.pack("<h", sample))
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(b"".join(frames))


def _write_color_mp4(path: Path, *, seconds: float = 5.0, color: str = "blue") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostdin",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=720x1280:d={seconds:.2f}:r=30",
            "-f",
            "lavfi",
            "-i",
            f"sine=f=880:d={seconds:.2f}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(path),
        ],
        check=True,
        capture_output=True,
    )


def test_measure_speech_bounds_finds_silence_tail(tmp_path: Path) -> None:
    wav = tmp_path / "line.wav"
    _write_tone_wav(wav, seconds=2.0)
    bounds = measure_speech_bounds(wav, silence_db=-40)
    assert bounds.duration_seconds == pytest.approx(2.0, abs=0.05)
    assert bounds.speech_end < 1.5
    assert bounds.silence_tail_seconds > 0.4


def test_captions_follow_speech_not_fixed_slots() -> None:
    segments = [
        {"start": 0.0, "end": 5.0, "speech_start": 0.2, "speech_end": 1.8},
        {"start": 5.0, "end": 10.0, "speech_start": 5.3, "speech_end": 7.0},
    ]
    captions = captions_from_timeline(["One", "Two"], segments)
    assert captions[0].end < 2.1
    assert captions[1].start >= 5.3
    assert (captions[0].end - captions[0].start) < 4.5


def test_write_srt_roundtrip(tmp_path: Path) -> None:
    path = write_srt(
        [TimedCaption(1, 0.2, 1.5, "Meet AMICOR Nova"), TimedCaption(2, 5.1, 6.4, "Plan the work")],
        tmp_path / "cues.srt",
    )
    text = path.read_text(encoding="utf-8")
    assert "Meet AMICOR Nova" in text
    assert "00:00:00,200 --> 00:00:01,500" in text
    assert "00:00:05,000 -->" not in text  # must not force fixed 5s slots


def test_master_narration_builds_timeline(tmp_path: Path) -> None:
    parts = []
    for index in range(3):
        wav = tmp_path / f"p{index}.wav"
        _write_tone_wav(wav, seconds=0.8, freq=300 + index * 40)
        parts.append(wav)
    master = build_master_narration(parts, tmp_path / "master.wav", gap_seconds=0.2)
    assert master["duration_seconds"] == pytest.approx(0.8 * 3 + 0.2 * 2, abs=0.15)
    assert len(master["segments"]) == 3
    assert master["segments"][1]["start"] > master["segments"][0]["end"]


def test_hybrid_scene_aligns_av_and_limits_lipsync_window(tmp_path: Path) -> None:
    lipsync = tmp_path / "lipsync.mp4"
    motion = tmp_path / "motion.mp4"
    narration = tmp_path / "narration.wav"
    _write_color_mp4(lipsync, seconds=5.0, color="red")
    _write_color_mp4(motion, seconds=5.0, color="green")
    _write_tone_wav(narration, seconds=2.0)
    out = tmp_path / "scene.mp4"
    result = hybrid_scene_clip(
        lipsync_mp4=lipsync,
        motion_mp4=motion,
        narration_wav=narration,
        output_mp4=out,
        target_seconds=5.0,
        speech_pad_seconds=0.15,
    )
    assert result["aligned"] is True
    assert result["lipsync_until"] < 2.5
    assert abs(result["stream_durations"]["video"] - result["stream_durations"]["audio"]) <= 0.08
    assert abs(result["stream_durations"]["video"] - 5.0) <= 0.12


def test_assemble_rejects_misaligned_scene(tmp_path: Path) -> None:
    # Intentionally mismatched A/V durations.
    bad = tmp_path / "bad.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=720x1280:d=5:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=f=440:d=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(bad),
        ],
        check=True,
        capture_output=True,
    )
    good = tmp_path / "good.mp4"
    _write_color_mp4(good, seconds=5.0)
    with pytest.raises(AVSyncError):
        assemble_synced_scenes([bad, good], tmp_path / "out.mp4", crossfade_seconds=0.0)


def test_assemble_synced_scenes_hard_cut(tmp_path: Path) -> None:
    clips = []
    for index in range(3):
        path = tmp_path / f"c{index}.mp4"
        _write_color_mp4(path, seconds=1.0, color=["red", "green", "blue"][index])
        clips.append(path)
    outcome = assemble_synced_scenes(
        clips,
        tmp_path / "final.mp4",
        width=720,
        height=1280,
        fps=30,
        crossfade_seconds=0.0,
    )
    assert outcome["scene_count"] == 3
    assert outcome["duration_seconds"] == pytest.approx(3.0, abs=0.2)


def test_relipsync_quote_is_prepare_only() -> None:
    quote = estimate_relipsync_cost_usd(shot_count=6, seconds_per_shot=5, unit_price=0.014)
    assert quote["provider_request_submitted"] is False
    assert quote["estimated_total_usd"] == pytest.approx(0.42)


def test_detect_equal_stream_durations(tmp_path: Path) -> None:
    video = tmp_path / "v.mp4"
    _write_color_mp4(video, seconds=2.0)
    # Same file probed as both — helper compares two paths; use identical copies.
    copy = tmp_path / "a.mp4"
    copy.write_bytes(video.read_bytes())
    # Function compares duration of two media paths; for stream equality use hybrid result.
    result = detect_equal_stream_durations(video, copy, tolerance=0.1)
    assert result["aligned"] is True
