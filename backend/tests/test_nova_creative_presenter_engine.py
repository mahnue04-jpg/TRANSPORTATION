"""Continuous presenter planning and offline quality checks. No paid generation."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from app.core.nova.creative_studio.presenter_engine import (
    _probe_fps,
    detect_presenter_capabilities,
    inspect_presenter_quality,
    local_presenter_runtime,
    narration_sync_plan,
    plan_continuous_presenter,
    request_continuous_performance,
)

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")


def _encode(path: Path, *, source: str, seconds: float, audio: str) -> None:
    run = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"{source}:s=160x240:d={seconds}:r=30",
            "-f",
            "lavfi",
            "-i",
            audio,
            "-shortest",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode != 0 or not path.is_file():
        pytest.skip("ffmpeg could not encode the presenter quality fixture")


def test_continuous_plan_supports_fifteen_thirty_and_sixty_without_pose_restart():
    for duration in (15, 30, 60):
        plan = plan_continuous_presenter(duration, narration_seconds=10.818)
        assert plan["duration_seconds"] == duration
        assert plan["pose_restart_allowed"] is False
        assert plan["segment_boundaries_continue_pose"] is True
        assert plan["narration_first"] is True
        assert plan["mouth_closed_during_silence"] is True
        assert plan["generation_ready"] is False
        assert plan["paid_generation"] is False
        assert plan["closing_hold_seconds"] == round(duration - 10.818, 3)
    runtime = local_presenter_runtime()
    assert runtime["paid_provider_allowed"] is False
    assert runtime["local_generation_ready"] is False


def test_continuous_plan_rejects_missing_narration_and_unsupported_duration():
    with pytest.raises(ValueError, match="narration"):
        plan_continuous_presenter(15, narration_seconds=0)
    with pytest.raises(ValueError, match="15, 30, or 60"):
        plan_continuous_presenter(20, narration_seconds=4)


def test_quality_check_flags_held_frames_abrupt_cut_and_long_audio_gap(tmp_path):
    held = tmp_path / "held.mp4"
    cut = tmp_path / "cut.mp4"
    _encode(held, source="color=c=black", seconds=1.0, audio="sine=frequency=440:duration=1.0")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=160x240:d=0.5:r=30",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=160x240:d=0.5:r=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.4",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono:d=1.2",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.4",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v];[2:a][3:a][4:a]concat=n=3:v=0:a=1[a]",
            "-map",
            "[v]",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(cut),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if not cut.is_file():
        pytest.skip("ffmpeg could not encode the cut fixture")

    held_report = inspect_presenter_quality(held)
    assert held_report["held_frame_transitions"] > 0
    assert held_report["repeated_frames_ok"] is False
    assert held_report["lip_sync_verified"] is False

    cut_report = inspect_presenter_quality(cut)
    assert cut_report["abrupt_transitions"]
    assert cut_report["abrupt_transitions_ok"] is False
    assert cut_report["fps"] == 30
    assert cut_report["abrupt_transitions"][0]["time_seconds"] == pytest.approx(0.5, abs=0.05)
    assert cut_report["audio_gaps"]
    assert cut_report["audio_gaps_ok"] is False


def test_quality_check_rejects_silent_audio_and_failed_scan(tmp_path):
    silent = tmp_path / "silent.mp4"
    _encode(silent, source="color=c=gray", seconds=1.2, audio="anullsrc=r=44100:cl=mono:d=1.2")
    silent_report = inspect_presenter_quality(silent)
    assert silent_report["audio_scan_ok"] is True
    assert silent_report["audio_gaps"]
    assert silent_report["audio_gaps_ok"] is False

    missing = inspect_presenter_quality(silent, tmp_path / "missing.wav")
    assert missing["audio_scan_ok"] is False
    assert missing["audio_gaps_ok"] is False


def test_quality_check_allows_closing_hold_and_times_twelve_fps_cuts(tmp_path):
    hold = tmp_path / "hold.mp4"
    twelve = tmp_path / "twelve.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=s=160x240:d=2.0:r=12",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=0.8",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=mono:d=1.2",
            "-filter_complex",
            "[1:a][2:a]concat=n=2:v=0:a=1[a]",
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(hold),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:s=160x240:d=0.5:r=12",
            "-f",
            "lavfi",
            "-i",
            "color=c=white:s=160x240:d=0.5:r=12",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=1.0",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-map",
            "2:a",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(twelve),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if not hold.is_file() or not twelve.is_file():
        pytest.skip("ffmpeg could not encode the hold or 12 fps fixture")

    hold_report = inspect_presenter_quality(hold)
    assert hold_report["audio_scan_ok"] is True
    assert hold_report["audio_gaps"] == []
    assert hold_report["audio_gaps_ok"] is True

    twelve_report = inspect_presenter_quality(twelve)
    assert twelve_report["fps"] == 12
    assert twelve_report["abrupt_transitions"]
    assert twelve_report["abrupt_transitions"][0]["time_seconds"] == pytest.approx(0.5, abs=0.09)


def test_probe_fps_falls_back_to_ffmpeg_when_ffprobe_is_missing(monkeypatch, tmp_path):
    clip = tmp_path / "twelve.mp4"
    run = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=s=160x240:d=1.0:r=12",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if run.returncode != 0 or not clip.is_file():
        pytest.skip("ffmpeg could not encode the fps fallback fixture")

    real_run = subprocess.run

    def fake_run(command, *args, **kwargs):
        if command and command[0] == "ffprobe":
            raise FileNotFoundError("ffprobe")
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(
        "app.core.nova.creative_studio.presenter_engine.subprocess.run",
        fake_run,
    )
    assert _probe_fps(clip) == pytest.approx(12, abs=0.1)


def test_unsupported_presenter_requests_fail_without_paid_credits(tmp_path):
    narration = Path("/opt/cursor/artifacts/crystal-continuous-engine/continuous-narration-15s.wav")
    if not narration.is_file():
        narration = tmp_path / "voice.wav"
        import wave

        with wave.open(str(narration), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(24000)
            handle.writeframes(b"\x00\x00" * 24000)

    capabilities = detect_presenter_capabilities()
    assert capabilities["paid_provider_allowed"] is False
    assert capabilities["local_generation_ready"] is False
    assert capabilities["paid_credits_consumed"] == 0

    for provider in ("kling", "fal", "wav2lip", "latentsync", "musetalk", "liveportrait", "local"):
        result = request_continuous_performance(15, narration_path=narration, provider=provider)
        assert result["accepted"] is False
        assert result["generated"] is False
        assert result["paid_credits_consumed"] == 0
        assert result["network_called"] is False
        assert result["reason"]

    if narration.name == "continuous-narration-15s.wav":
        sync = narration_sync_plan(narration, duration_seconds=15)
        assert sync["audio_scan_ok"] is True
        assert sync["narration_seconds"] == pytest.approx(10.818, abs=0.01)
        assert sync["closing_hold_seconds"] == pytest.approx(4.182, abs=0.01)
        assert sync["mouth_closed_windows"]
        assert sync["lip_sync_verified"] is False


def test_failed_audio_scan_keeps_planned_closing_hold(monkeypatch, tmp_path):
    narration = tmp_path / "voice.wav"
    import wave

    with wave.open(str(narration), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(b"\x00\x00" * 24000 * 4)

    monkeypatch.setattr(
        "app.core.nova.creative_studio.presenter_engine._silence_windows",
        lambda path: (False, []),
    )
    sync = narration_sync_plan(narration, duration_seconds=15)
    assert sync["audio_scan_ok"] is False
    assert sync["silence_windows"] == []
    assert sync["mouth_closed_windows"] == [
        {"start": 4.0, "end": 15.0, "duration": 11.0}
    ]


def test_onnxruntime_is_not_reported_as_an_intel_runtime(monkeypatch):
    real_find = __import__("importlib").util.find_spec

    def fake_find(name, *args, **kwargs):
        if name == "onnxruntime":
            return object()
        if name == "openvino":
            return None
        return real_find(name, *args, **kwargs)

    monkeypatch.setattr(
        "app.core.nova.creative_studio.presenter_engine.importlib.util.find_spec",
        fake_find,
    )
    capabilities = detect_presenter_capabilities()
    assert capabilities["modules"]["onnxruntime"] is True
    assert capabilities["modules"]["openvino"] is False
    assert capabilities["intel_runtime_present"] is False
