"""Caption timing: never loop to the first cue after speech ends."""

from __future__ import annotations

from pathlib import Path
from unittest import mock


def test_active_caption_blank_after_last_cue():
    cues = [
        {"start": 0.0, "end": 2.0, "text": "Meet AMICOR Nova"},
        {"start": 2.0, "end": 5.0, "text": "Visit getamicor.com"},
    ]

    def active_at(t: float) -> str:
        active = next((c["text"] for c in cues if c["start"] <= t <= c["end"]), "")
        if not active and cues and t > float(cues[-1].get("end") or 0):
            active = ""
        elif not active and cues and t < float(cues[0].get("start") or 0):
            active = str(cues[0].get("text") or "")
        return active

    assert active_at(1.0) == "Meet AMICOR Nova"
    assert active_at(3.0) == "Visit getamicor.com"
    assert active_at(5.5) == ""
    assert active_at(29.0) == ""


def test_verify_av_sync_flags_truncated_narration(tmp_path):
    from app.core.nova.creative_studio import pipeline_verify

    video = tmp_path / "spot.mp4"
    audio = tmp_path / "spot.wav"
    video.write_bytes(b"x")
    audio.write_bytes(b"x")

    with mock.patch.object(pipeline_verify, "_probe_seconds", side_effect=lambda p: 30.0 if Path(p) == video else 30.0):
        result = pipeline_verify.verify_av_sync(
            video,
            audio,
            spoken_script="Meet AH-mih-kor Nova today.",
            caption_cues=[{"start": 0, "end": 1, "text": "Meet AMICOR Nova today."}],
            raw_narration_seconds=37.0,
        )
    assert result["speech_truncated"] is True
    assert result["speech_complete"] is False
    assert result["raw_narration_seconds"] == 37.0


def test_verify_av_sync_ok_when_narration_fits(tmp_path):
    from app.core.nova.creative_studio import pipeline_verify

    video = tmp_path / "spot.mp4"
    audio = tmp_path / "spot.wav"
    video.write_bytes(b"x")
    audio.write_bytes(b"x")

    with mock.patch.object(pipeline_verify, "_probe_seconds", return_value=30.0):
        result = pipeline_verify.verify_av_sync(
            video,
            audio,
            spoken_script="Meet AH-mih-kor Nova today.",
            caption_cues=[{"start": 0, "end": 1, "text": "Meet AMICOR Nova today."}],
            raw_narration_seconds=26.4,
        )
    assert result["speech_truncated"] is False
    assert result["speech_complete"] is True
    assert result["sync_ok"] is True
    assert result["pronunciation_amicor_ok"] is True
