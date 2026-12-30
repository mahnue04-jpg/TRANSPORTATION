"""Timed puppet-keyframe encoder evidence. Not photoreal, not Magical Forest."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.nova.creative_studio.director_motion import (
    MOTION_VISIBLE_CAST,
    assemble_talking_clip,
    draw_motion_frame,
    extras_overlay_text,
    motion_probe_frames,
    visible_cast,
)


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required")
def test_motion_clip_frames_change_and_are_not_black(tmp_path: Path):
    output = tmp_path / "motion.mp4"
    encoded = assemble_talking_clip(
        work=tmp_path / "encode",
        output=output,
        seconds=1.2,
        width=320,
        height=560,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Harbor Lamp Co motion probe",
        characters=[{"name": "Lina Reed", "color": (196, 132, 72)}],
        captions=[(0.0, 0.6, "Harbor Lamp Co lights the evening walk."), (0.6, 1.2, "Visit harborlamp.example")],
        dialogue=["Harbor Lamp Co lights the evening walk."],
        cta="Visit harborlamp.example — fictional brand, not a live offer",
        fps=8,
    )
    assert output.is_file()
    assert encoded["render_mode"] == "illustrated_puppet_keyframes"
    assert encoded["genuine_photoreal_motion"] is False
    assert encoded["lip_sync"] is False
    assert encoded["video"]["width"] == 320
    assert encoded["audio"] is not None
    assert abs(float(encoded["duration_seconds"]) - 1.2) <= 0.15
    evidence = motion_probe_frames(output, [0.1, 0.55, 1.0], tmp_path / "frames")
    assert evidence["unique_frames"] >= 2
    assert evidence["stuck_frame"] is False
    assert evidence["black_frame"] is False
    assert evidence["human_av_review"] == "NOT_RUN"


def test_draw_motion_frame_caps_visible_cast():
    characters = [{"name": f"Cast {i}", "color": (80, 120, 160)} for i in range(80)]
    frame = draw_motion_frame(
        width=320,
        height=180,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Harbor Lamp Co",
        caption="Evening glow",
        characters=characters,
        t=0.4,
        duration=2.0,
        shot_index=0,
        shot_count=2,
        fade=1.0,
        mouth=0.4,
    )
    assert frame.size == (320, 180)
    shown, extras = visible_cast(characters)
    assert len(shown) == MOTION_VISIBLE_CAST
    assert extras == 74
    assert len(characters) == 80
    assert extras_overlay_text(74, width=320) == "+74 more planned"
    assert extras_overlay_text(74, width=540) == "+74 more planned"
    assert extras_overlay_text(74, width=960) == "+74 more planned, not dropped"
    social = draw_motion_frame(
        width=540,
        height=960,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Harbor Lamp Co",
        caption="Evening glow",
        characters=characters,
        t=0.4,
        duration=2.0,
        shot_index=0,
        shot_count=2,
        fade=1.0,
        mouth=0.4,
    )
    assert social.size == (540, 960)


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required")
def test_music_video_beats_measure_fitted_pcm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import wave

    from app.core.nova.creative_studio.director_library import write_fictional_product_still
    from app.core.nova.creative_studio.director_motion import local_beat_times

    still = tmp_path / "platform.png"
    write_fictional_product_still(still, kind="lamp", title="Copper Rail Trio")
    imported = tmp_path / "score-32.wav"
    with wave.open(str(imported), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(4)
        handle.setframerate(24000)
        handle.writeframes(b"\x00\x00\x00\x40" * 48000)
    measured: list[Path] = []
    original = local_beat_times

    def capture(wav, seconds, **kwargs):
        measured.append(Path(wav))
        return original(wav, seconds, **kwargs)

    monkeypatch.setattr("app.core.nova.creative_studio.director_motion.local_beat_times", capture)
    output = tmp_path / "music.mp4"
    encoded = assemble_talking_clip(
        work=tmp_path / "encode",
        output=output,
        seconds=2.0,
        width=320,
        height=180,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Copper Rail Trio",
        characters=[],
        captions=[(0.0, 2.0, "Last platform waltz")],
        dialogue=[],
        skip_speech=True,
        imported_still=still,
        imported_audio=imported,
        fps=8,
    )
    assert measured
    with wave.open(str(measured[0]), "rb") as handle:
        assert handle.getsampwidth() == 2
    assert encoded.get("beat_cuts") is True


@pytest.mark.skipif(not __import__("shutil").which("ffmpeg"), reason="ffmpeg required")
def test_music_video_beats_follow_score_not_narration_mix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import wave

    from app.core.nova.creative_studio.director_library import write_fictional_product_still
    from app.core.nova.creative_studio.director_media import write_score_wav
    from app.core.nova.creative_studio.director_motion import local_beat_times

    still = tmp_path / "platform.png"
    write_fictional_product_still(still, kind="lamp", title="Copper Rail Trio")
    score = tmp_path / "score.wav"
    write_score_wav(score, seconds=2.0, mood="warm", genre="cinematic")
    narration = tmp_path / "narration.wav"
    write_score_wav(narration, seconds=2.0, mood="bright", genre="cinematic")
    measured: list[Path] = []
    original = local_beat_times

    def capture(wav, seconds, **kwargs):
        measured.append(Path(wav))
        return original(wav, seconds, **kwargs)

    monkeypatch.setattr("app.core.nova.creative_studio.director_motion.local_beat_times", capture)
    output = tmp_path / "music.mp4"
    encoded = assemble_talking_clip(
        work=tmp_path / "encode",
        output=output,
        seconds=2.0,
        width=320,
        height=180,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Copper Rail Trio",
        characters=[],
        captions=[(0.0, 2.0, "Last platform waltz")],
        dialogue=[],
        skip_speech=True,
        imported_still=still,
        imported_audio=score,
        imported_narration=narration,
        fps=8,
    )
    assert measured
    assert measured[0].name == "beat-score.wav"
    with wave.open(str(measured[0]), "rb") as handle:
        assert handle.getsampwidth() == 2
    assert encoded.get("beat_cuts") is True
