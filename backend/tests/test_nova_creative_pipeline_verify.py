"""Unit tests for Creative Studio A/V pipeline verification helper."""

from __future__ import annotations

from pathlib import Path

from app.core.nova.creative_studio.pipeline_verify import verify_av_sync


def test_verify_av_sync_pronunciation_and_speech_flags(monkeypatch, tmp_path: Path):
    video = tmp_path / "clip.mp4"
    audio = tmp_path / "voice.wav"
    video.write_bytes(b"fake")
    audio.write_bytes(b"fake")

    def fake_probe(path):
        name = Path(path).name
        if name == "clip.mp4":
            return 30.0
        if name == "voice.wav":
            return 29.9
        return 0.0

    monkeypatch.setattr(
        "app.core.nova.creative_studio.pipeline_verify._probe_seconds",
        fake_probe,
    )

    ok = verify_av_sync(
        video,
        audio,
        spoken_script="Meet AH-mih-kor Nova for everyday business work.",
        caption_cues=[{"text": "Meet AMICOR Nova", "start": 0, "end": 2}],
    )
    assert ok["video_seconds"] == 30.0
    assert ok["audio_seconds"] == 29.9
    assert abs(ok["delta"] - 0.1) < 1e-9
    assert ok["sync_ok"] is True
    assert ok["speech_complete"] is True
    assert ok["pronunciation_amicor_ok"] is True
    assert ok["captions_ok"] is True

    bad = verify_av_sync(
        video,
        audio,
        spoken_script="Meet AMICOR Nova today",
        caption_cues=[],
    )
    assert bad["speech_complete"] is False
    assert bad["pronunciation_amicor_ok"] is False
    assert bad["captions_ok"] is False


def test_verify_av_sync_rejects_large_delta(monkeypatch, tmp_path: Path):
    video = tmp_path / "a.mp4"
    audio = tmp_path / "b.wav"
    video.write_bytes(b"x")
    audio.write_bytes(b"y")
    monkeypatch.setattr(
        "app.core.nova.creative_studio.pipeline_verify._probe_seconds",
        lambda path: 30.0 if Path(path).suffix == ".mp4" else 28.0,
    )
    result = verify_av_sync(video, audio, spoken_script="Done.", caption_cues=["Done."])
    assert result["sync_ok"] is False
    assert abs(result["delta"] - 2.0) < 1e-9


def test_verify_av_sync_audio_none_uses_video_clock(monkeypatch, tmp_path: Path):
    video = tmp_path / "solo.mp4"
    video.write_bytes(b"z")
    monkeypatch.setattr(
        "app.core.nova.creative_studio.pipeline_verify._probe_seconds",
        lambda path: 15.0,
    )
    result = verify_av_sync(video, None, spoken_script="Hello!", caption_cues=[{"text": "Hello"}])
    assert result["video_seconds"] == 15.0
    assert result["audio_seconds"] == 15.0
    assert result["delta"] == 0.0
    assert result["sync_ok"] is True
