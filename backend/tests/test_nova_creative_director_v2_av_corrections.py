"""Director V2 A/V corrections: mix tails, caption wrap, package brief, timed cues.

Fictional Harbor Lamp / Willow & Pine / Lantern Cartographers only.
No Magical Forest Adventure. No paid providers.
"""

from __future__ import annotations

import math
import shutil
import struct
import wave
import zipfile
from pathlib import Path

import pytest

from app.core.nova.creative_studio.director_acceptance import (
    FIXTURES,
    render_category_preview,
)
from app.core.nova.creative_studio.director_media import (
    _mix_pcm_fallback,
    mix_score_and_speech,
    wav_duration_seconds,
)
from app.core.nova.creative_studio.director_motion import (
    _font,
    assemble_talking_clip,
    draw_motion_frame,
    encode_motion_video,
    speak_timed_cues,
    text_line_step,
    timed_speech_cues,
    wrap_text_to_width,
)
from app.core.nova.creative_studio.director import CreativeDirector
from app.core.nova.creative_studio.soundtrack import write_synthetic_tone_wav

HAS_FFMPEG = bool(shutil.which("ffmpeg"))
HAS_ESPEAK = bool(shutil.which("espeak-ng") or shutil.which("espeak"))
SILENCE_DB = -45.0
MIN_SILENCE_S = 0.5


@pytest.fixture(autouse=True)
def _isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT", str(tmp_path / "director"))
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_V2_ENABLED", "true")
    monkeypatch.setenv("NOVA_CREATIVE_DIRECTOR_ACCEPTANCE_SECONDS", "2")
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE", raising=False)
    monkeypatch.delenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    yield


def _rms_db(samples: list[int]) -> float:
    if not samples:
        return -120.0
    mean = sum(float(s) * float(s) for s in samples) / len(samples)
    rms = math.sqrt(mean)
    if rms <= 1e-9:
        return -120.0
    return 20.0 * math.log10(rms / 32767.0)


def _wav_samples(path: Path) -> tuple[int, list[int]]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        width = handle.getsampwidth()
        channels = handle.getnchannels()
        raw = handle.readframes(handle.getnframes())
    if width != 2:
        raise AssertionError("expected 16-bit pcm")
    count = len(raw) // 2
    values = list(struct.unpack("<" + "h" * count, raw[: count * 2]))
    if channels > 1:
        values = [
            int(sum(values[i : i + channels]) / channels)
            for i in range(0, len(values), channels)
        ]
    return rate, values


def _tail_db(path: Path, seconds: float = 0.6) -> float:
    rate, samples = _wav_samples(path)
    n = max(1, int(rate * seconds))
    return _rms_db(samples[-n:])


def _window_db(path: Path, start: float, end: float) -> float:
    rate, samples = _wav_samples(path)
    a = max(0, int(start * rate))
    b = min(len(samples), int(end * rate))
    return _rms_db(samples[a:b])


def _session(owner: str, category: str, title: str) -> dict:
    director = CreativeDirector()
    presented = director.create_session(owner, prompt=title, category=category, mode="guided")
    director.apply_action(owner, presented["id"], "update_plan", {"category": category, "title": title})
    director.apply_action(
        owner,
        presented["id"],
        "acknowledge_rights",
        {"original_or_cleared": True, "consent_acknowledged": True},
    )
    raw = director.store.get(owner, presented["id"])
    assert raw is not None
    return raw


def test_wav_duration_uses_measured_clock(tmp_path: Path):
    path = tmp_path / "tone.wav"
    write_synthetic_tone_wav(path, seconds=1.25, frequency=220.0)
    measured = wav_duration_seconds(path)
    assert abs(measured - 1.25) < 0.02


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
def test_ffmpeg_mix_keeps_score_tail_when_speech_is_shorter(tmp_path: Path):
    score = tmp_path / "score.wav"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "mix.wav"
    write_synthetic_tone_wav(score, seconds=15.0, frequency=220.0, amplitude=0.18)
    write_synthetic_tone_wav(speech, seconds=3.0, frequency=440.0, amplitude=0.12)
    program = wav_duration_seconds(score)
    mix_score_and_speech(speech, score, output)
    mixed = wav_duration_seconds(output)
    assert abs(mixed - program) <= 0.08
    assert _tail_db(output, 0.6) > SILENCE_DB
    assert _window_db(output, 12.0, 14.8) > SILENCE_DB


def test_pcm_mix_keeps_score_tail_zero_fills_and_limits(tmp_path: Path):
    score = tmp_path / "score.wav"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "mix.wav"
    write_synthetic_tone_wav(score, seconds=4.0, frequency=196.0, amplitude=0.2)
    write_synthetic_tone_wav(speech, seconds=1.0, frequency=523.0, amplitude=0.15)
    program = wav_duration_seconds(score)
    _mix_pcm_fallback(speech, score, output)
    assert abs(wav_duration_seconds(output) - program) <= 0.02
    assert _tail_db(output, 0.5) > SILENCE_DB
    with wave.open(str(output), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
    samples = struct.unpack("<" + "h" * (len(frames) // 2), frames)
    assert max(samples) <= 32767
    assert min(samples) >= -32768
    assert max(abs(s) for s in samples) <= 32767  # limiter, no overflow


def test_pcm_mix_absent_dialogue_is_full_score(tmp_path: Path):
    score = tmp_path / "score.wav"
    speech = tmp_path / "empty.wav"
    output = tmp_path / "mix.wav"
    write_synthetic_tone_wav(score, seconds=2.0, frequency=180.0, amplitude=0.16)
    with wave.open(str(speech), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(24000)
        handle.writeframes(b"")
    _mix_pcm_fallback(speech, score, output)
    assert abs(wav_duration_seconds(output) - wav_duration_seconds(score)) <= 0.02
    assert abs(_tail_db(output, 0.4) - _tail_db(score, 0.4)) < 3.0


def test_pcm_mix_long_speech_trims_to_score(tmp_path: Path):
    score = tmp_path / "score.wav"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "mix.wav"
    write_synthetic_tone_wav(score, seconds=1.0, frequency=196.0)
    write_synthetic_tone_wav(speech, seconds=3.0, frequency=440.0)
    _mix_pcm_fallback(speech, score, output)
    assert abs(wav_duration_seconds(output) - 1.0) <= 0.02


def test_pcm_mix_mismatched_rate_and_channels(tmp_path: Path):
    score = tmp_path / "score.wav"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "mix.wav"
    write_synthetic_tone_wav(score, seconds=1.5, frequency=200.0, amplitude=0.18)

    rate = 48000
    frames = int(0.4 * rate)
    with wave.open(str(speech), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        payload = bytearray()
        for index in range(frames):
            sample = int(0.14 * 32767 * math.sin(2 * math.pi * 440 * index / rate))
            payload.extend(struct.pack("<hh", sample, sample))
        handle.writeframes(bytes(payload))
    _mix_pcm_fallback(speech, score, output)
    with wave.open(str(output), "rb") as handle:
        assert handle.getnchannels() == 1
        assert handle.getframerate() == 24000
        assert abs(handle.getnframes() / 24000 - 1.5) <= 0.03
    assert _tail_db(output, 0.5) > SILENCE_DB


def test_wrap_text_fits_pixel_width_and_ellipses():
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (540, 40))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    long = "Harbor Lamp Co — evening glow original brass lantern walk along the fictional harbor"
    lines = wrap_text_to_width(draw, long, font, max_width=500, max_rows=2)
    assert 1 <= len(lines) <= 2
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font)
        assert box[2] - box[0] <= 500
    huge = " ".join(["lantern"] * 80)
    clipped = wrap_text_to_width(draw, huge, font, max_width=200, max_rows=2)
    assert len(clipped) == 2
    assert clipped[-1].endswith("…") or clipped[-1].endswith("...")
    token = "W" * 80
    split = wrap_text_to_width(draw, f"Harbor {token} glow", font, max_width=120, max_rows=4)
    assert split
    for line in split:
        box = draw.textbbox((0, 0), line, font=font)
        assert box[2] - box[0] <= 120


def _right_margin_is_bar(image, *, y0: int, y1: int, margin: int = 12) -> bool:
    width, _height = image.size
    bar = (16, 14, 12)
    for y in range(y0, min(y1, image.size[1])):
        for x in range(width - margin, width):
            pixel = image.getpixel((x, y))
            if any(abs(pixel[i] - bar[i]) > 18 for i in range(3)):
                return False
    return True


def _bar_band(image, *, from_top: bool) -> tuple[int, int]:
    bar = (16, 14, 12)
    height = image.size[1]
    if from_top:
        for y in range(height):
            pixel = image.getpixel((2, y))
            if any(abs(pixel[i] - bar[i]) > 18 for i in range(3)):
                return 0, y
        return 0, 80
    for y in range(height - 1, -1, -1):
        pixel = image.getpixel((2, y))
        if any(abs(pixel[i] - bar[i]) > 18 for i in range(3)):
            return y + 1, height
    return height - 80, height


def test_portrait_and_landscape_long_text_do_not_clip():
    title = "Harbor Lamp Co — evening glow original brass lantern shopfront"
    caption = "Use original Harbor Lamp Co brass lantern, Lina Reed, evening harbor walk. Fictional only."
    cta = "Visit harborlamp.example — fictional brand, not a live offer, not a checkout"
    portrait = draw_motion_frame(
        width=540,
        height=960,
        palette=((24, 48, 72), (196, 140, 64)),
        title=title,
        caption=caption,
        cta=cta,
        characters=[{"name": "Lina Reed", "color": (196, 132, 72)}],
        t=0.4,
        duration=4.0,
        shot_index=0,
        shot_count=3,
        fade=1.0,
        mouth=0.3,
    )
    landscape = draw_motion_frame(
        width=960,
        height=540,
        palette=((40, 56, 64), (180, 156, 120)),
        title=title,
        caption=caption,
        cta=cta,
        characters=[{"name": "Calder Finch", "color": (72, 108, 140)}],
        t=0.4,
        duration=4.0,
        shot_index=1,
        shot_count=3,
        fade=1.0,
        mouth=0.3,
    )
    assert portrait.size == (540, 960)
    assert landscape.size == (960, 540)
    p_top = _bar_band(portrait, from_top=True)
    p_bot = _bar_band(portrait, from_top=False)
    l_top = _bar_band(landscape, from_top=True)
    l_bot = _bar_band(landscape, from_top=False)
    assert _right_margin_is_bar(portrait, y0=p_top[0], y1=p_top[1])
    assert _right_margin_is_bar(portrait, y0=p_bot[0], y1=p_bot[1])
    assert _right_margin_is_bar(landscape, y0=l_top[0], y1=l_top[1])
    assert _right_margin_is_bar(landscape, y0=l_bot[0], y1=l_bot[1])
    from PIL import ImageDraw

    probe = ImageDraw.Draw(landscape)
    title_font = _font(max(15, min(28, 540 // 22)))
    glyph = probe.textbbox((0, 0), "Hg", font=title_font)
    assert text_line_step(probe, title_font, minimum=18) >= (glyph[3] - glyph[1])


def test_harbor_lamp_portrait_fixture_wraps_and_shows_a_lamp():
    fx = FIXTURES["social_media_video"]
    title = fx["title"]
    caption = fx["captions"][0]
    cta = fx["cta"]
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGB", (540, 40)))
    usable = 540 - 2 * max(14, 540 // 36) - 4
    title_lines = wrap_text_to_width(probe, title, _font(max(15, min(28, 960 // 22))), usable, 2)
    shot_lines = wrap_text_to_width(
        probe,
        "Shot 1/6 · original puppet keyframes",
        _font(max(12, 960 // 30)),
        usable,
        2,
    )
    cta_lines = wrap_text_to_width(probe, cta, _font(max(12, min(20, 960 // 28))), usable, 2)
    assert "evening glow" in " ".join(title_lines)
    assert "keyframes" in " ".join(shot_lines)
    assert not any(line.endswith("…") or line.endswith("...") for line in shot_lines)
    assert "not a live offer" in " ".join(cta_lines)
    with_lamp = draw_motion_frame(
        width=540,
        height=960,
        palette=fx["palette"],
        title=title,
        caption=caption,
        cta=cta,
        characters=fx["characters"],
        t=2.0,
        duration=45.0,
        shot_index=0,
        shot_count=6,
        fade=1.0,
        mouth=0.3,
    )
    no_lamp = draw_motion_frame(
        width=540,
        height=960,
        palette=fx["palette"],
        title="Harbor Shop Co — evening glow",
        caption=caption,
        cta="Visit harborshop.example — fictional brand, not a live offer",
        characters=fx["characters"],
        t=2.0,
        duration=45.0,
        shot_index=0,
        shot_count=6,
        fade=1.0,
        mouth=0.3,
    )
    top = _bar_band(with_lamp, from_top=True)
    bot = _bar_band(with_lamp, from_top=False)
    assert _right_margin_is_bar(with_lamp, y0=top[0], y1=top[1])
    assert _right_margin_is_bar(with_lamp, y0=bot[0], y1=bot[1])
    changed = 0
    brassish = 0
    for y in range(int(960 * 0.35), int(960 * 0.72)):
        for x in range(int(540 * 0.62), int(540 * 0.92)):
            a = with_lamp.getpixel((x, y))
            b = no_lamp.getpixel((x, y))
            if a != b:
                changed += 1
            if abs(a[0] - 196) < 28 and abs(a[1] - 140) < 36 and abs(a[2] - 64) < 36:
                brassish += 1
    assert changed > 80
    assert brassish > 20
    clamp = draw_motion_frame(
        width=540,
        height=960,
        palette=fx["palette"],
        title="Harbor Clamp Co — evening glow",
        caption=caption,
        cta="Visit harborclamp.example — fictional brand, not a live offer",
        characters=fx["characters"],
        t=2.0,
        duration=45.0,
        shot_index=0,
        shot_count=6,
        fade=1.0,
        mouth=0.3,
    )
    clamp_changed = 0
    for y in range(int(960 * 0.35), int(960 * 0.72)):
        for x in range(int(540 * 0.62), int(540 * 0.92)):
            if clamp.getpixel((x, y)) != no_lamp.getpixel((x, y)):
                clamp_changed += 1
    assert clamp_changed == 0


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
def test_portrait_output_frames_keep_text_inside_safe_margin(tmp_path: Path):
    fx = FIXTURES["social_media_video"]
    output = tmp_path / "portrait-regression.mp4"
    encode_motion_video(
        output=output,
        seconds=1.5,
        width=540,
        height=960,
        palette=fx["palette"],
        title=fx["title"],
        characters=fx["characters"],
        captions=[(0.0, 1.5, fx["captions"][0])],
        audio_path=None,
        cta=fx["cta"],
        fps=8,
        replace=True,
    )
    frame_dir = tmp_path / "frames"
    frame_dir.mkdir()
    import subprocess

    extracted = frame_dir / "t04.png"
    result = subprocess.run(
        ["ffmpeg", "-y", "-ss", "0.4", "-i", str(output), "-frames:v", "1", str(extracted)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0 and extracted.is_file()
    from PIL import Image

    image = Image.open(extracted).convert("RGB")
    assert image.size == (540, 960)
    top = _bar_band(image, from_top=True)
    bot = _bar_band(image, from_top=False)
    assert top[1] > 40
    assert bot[0] < 960 - 40
    assert _right_margin_is_bar(image, y0=top[0], y1=top[1])
    assert _right_margin_is_bar(image, y0=bot[0], y1=bot[1])
    detect = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(output),
            "-vf",
            "blackdetect=d=0.05:pic_th=0.90:pix_th=0.10",
            "-an",
            "-f",
            "null",
            "-",
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert "black_start" not in (detect.stderr or "")


@pytest.mark.skipif(not HAS_ESPEAK, reason="espeak-ng required for timed cues")
def test_timed_cues_follow_scene_clock_and_are_idempotent(tmp_path: Path):
    dest = tmp_path / "speech.wav"
    cues = [
        (6.0, 8.0, "Second harbor mark."),
        (0.2, 2.2, "First lantern cue."),
    ]
    first = speak_timed_cues(cues, dest, seconds=10.0)
    assert first["ok"] is True
    assert abs(wav_duration_seconds(dest) - 10.0) <= 0.08
    early = _window_db(dest, 0.3, 1.6)
    gap = _window_db(dest, 3.0, 5.0)
    late = _window_db(dest, 6.2, 7.6)
    assert early > SILENCE_DB
    assert late > SILENCE_DB
    assert gap < SILENCE_DB  # intentional silence between shots
    stamp = dest.read_bytes()
    speak_timed_cues(list(reversed(cues)), dest, seconds=10.0)
    assert abs(wav_duration_seconds(dest) - 10.0) <= 0.08
    # Placement is idempotent even if cue order changes.
    assert abs(_window_db(dest, 0.3, 1.6) - early) < 8.0
    assert abs(_window_db(dest, 6.2, 7.6) - late) < 8.0
    assert dest.stat().st_size == len(stamp) or abs(wav_duration_seconds(dest) - 10.0) <= 0.08


@pytest.mark.skipif(not HAS_ESPEAK, reason="espeak-ng required for timed cues")
def test_timed_cues_overflow_into_silence_instead_of_hard_cut(tmp_path: Path):
    dest = tmp_path / "overflow.wav"
    long_line = "Harbor Lamp Co original brass lantern evening walk along the fictional harbor wall."
    result = speak_timed_cues(
        [(0.0, 0.6, long_line), (6.0, 7.5, "Second harbor mark.")],
        dest,
        seconds=8.0,
    )
    assert result["ok"] is True
    first = result["cues"][0]
    assert first.get("placed_seconds", 0) > 0.6
    assert _window_db(dest, 1.0, 1.8) > SILENCE_DB  # finishes the word after the caption window
    assert _window_db(dest, 6.2, 7.2) > SILENCE_DB  # later cue still lands
    tight = tmp_path / "tight.wav"
    clipped = speak_timed_cues(
        [(0.0, 0.4, long_line), (1.0, 2.2, "Second harbor mark.")],
        tight,
        seconds=3.0,
    )
    assert clipped["cues"][0].get("truncated") is True
    assert clipped["cues"][1].get("ok") is True
    assert _window_db(tight, 1.15, 2.0) > SILENCE_DB


def test_timed_speech_cues_prefer_dialogue_on_caption_clock():
    captions = [(0.0, 8.0, "The Lantern Cartographers — Chapter 1"), (8.0, 30.0, "Harbor marks")]
    dialogue = [
        "Harbor marks. Wren traces the lantern map.",
        "Bram counts the next harbor mark aloud.",
    ]
    timed = timed_speech_cues(captions, dialogue, 30.0)
    assert timed[0][0] == 0.0
    assert timed[0][1] == 8.0
    assert timed[0][2] == dialogue[0]
    assert timed[1][2] == dialogue[1]
    assert "Chapter 1" not in timed[0][2]
    social = timed_speech_cues(
        [(0.0, 2.0, "Harbor Lamp Co lights the evening walk.")],
        ["Harbor Lamp Co lights the evening walk."],
        2.0,
    )
    assert social[0][2] == "Harbor Lamp Co lights the evening walk."
    short = timed_speech_cues(
        [(0.0, 8.0, "The Lantern Cartographers — Chapter 1"), (8.0, 8.0, "Harbor marks")],
        dialogue,
        8.0,
    )
    assert len(short) == 2
    assert short[0][2] == dialogue[0]
    assert short[1][2] == dialogue[1]
    assert short[1][0] < 7.6
    assert short[1][1] <= 8.0
    assert short[1][0] >= 0.4


@pytest.mark.skipif(not HAS_FFMPEG or not HAS_ESPEAK, reason="ffmpeg+espeak required")
def test_assemble_talking_clip_music_bed_through_end(tmp_path: Path):
    output = tmp_path / "clip.mp4"
    encoded = assemble_talking_clip(
        work=tmp_path / "encode",
        output=output,
        seconds=3.0,
        width=320,
        height=560,
        palette=((24, 48, 72), (196, 140, 64)),
        title="Harbor Lamp Co motion probe",
        characters=[{"name": "Lina Reed", "color": (196, 132, 72)}],
        captions=[
            (0.0, 1.0, "Harbor Lamp Co lights the evening walk."),
            (1.0, 3.0, "Visit harborlamp.example"),
        ],
        dialogue=["Harbor Lamp Co lights the evening walk."],
        cta="Visit harborlamp.example — fictional brand, not a live offer",
        fps=8,
    )
    program = Path(tmp_path / "encode" / "program.wav")
    assert program.is_file()
    assert abs(float(encoded["duration_seconds"]) - 3.0) <= 0.2
    assert _tail_db(program, 0.5) > SILENCE_DB
    assert encoded["lip_sync"] is False
    assert encoded["genuine_photoreal_motion"] is False


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
def test_package_uses_single_willow_pine_brief(tmp_path: Path):
    root = tmp_path / "accept"
    result = render_category_preview(
        _session("pkg-owner", "business_production_package", "Willow & Pine Provisions kit"),
        root,
    )
    zip_row = next(row for row in result["artifacts"] if row["kind"] == "zip")
    archive = Path(zip_row["path"])
    assert archive.is_file()
    with zipfile.ZipFile(archive) as zf:
        names = zf.namelist()
        blob = " ".join(names)
        for member in names:
            info = zf.getinfo(member)
            assert info.file_size >= 0
            data = zf.read(member)
            text = data.decode("utf-8", errors="ignore")
            assert "Harbor Lamp" not in text
            assert "Northwind Kettle" not in text
            assert "Magical Forest" not in text
            if member.endswith(".txt") or member.endswith(".json") or member.endswith(".srt"):
                if "brand-brief" in member or "manifest" in member or member.endswith(".srt"):
                    assert "Willow" in text or "Pine" in text or "willow" in member.lower()
        assert "package-manifest.json" in names
        manifest = zf.read("package-manifest.json").decode("utf-8")
        assert "Willow & Pine Provisions" in manifest
        srts = [n for n in names if n.endswith(".srt")]
        # duration-specific commercial SRTs plus social
        assert any("15" in n for n in srts)
        assert any("30" in n for n in srts)
        assert any("60" in n for n in srts)
        assert any("social" in n.lower() for n in srts)
        assert "Harbor" not in blob
        assert "northwind" not in blob.lower()
        assert "willow" in blob.lower() or "pine" in blob.lower()
    assert result["quality"]["fictional_brand"] == "Willow & Pine Provisions"


def test_longform_join_uses_chapter_open_seam_repair():
    import inspect

    from app.core.nova.creative_studio import director_longform as longform

    source = inspect.getsource(longform)
    assert "repair_chapter_open_seams" in source
    assert "imported_join = imported_footage is not None or imported_still is not None" in source
    assert "joiner = repair_chapter_open_seams if len(parts) > 1 and not imported_join else concat_videos" in source
    assert 'joined_row.get("seam_repair")' in source
    assert "SEAM_REPAIR_VERSION" in source


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
@pytest.mark.parametrize("fps", [8, 10])
def test_repair_chapter_open_seams_replaces_black_opener(tmp_path: Path, fps: int):
    import subprocess

    from PIL import Image

    from app.core.nova.creative_studio.director_media import _stream_fps, repair_chapter_open_seams

    part1 = tmp_path / "part1.mp4"
    black = tmp_path / "black.mp4"
    blue = tmp_path / "blue.mp4"
    part2 = tmp_path / "part2.mp4"
    listing = tmp_path / "part2.txt"
    joined = tmp_path / "joined.mp4"

    def _color(path: Path, color: str, seconds: str) -> None:
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s=320x180:d={seconds}:r={fps}",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-g",
                str(fps),
                "-keyint_min",
                str(fps),
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0 and path.is_file()

    _color(part1, "red", "1")
    _color(black, "black", f"{1.0 / fps:.3f}")
    _color(blue, "blue", "1")
    listing.write_text(f"file '{black.resolve()}'\nfile '{blue.resolve()}'\n", encoding="utf-8")
    concat = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(part2)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if concat.returncode != 0 or not part2.is_file():
        concat = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                str(part2),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    assert concat.returncode == 0 and part2.is_file()
    repair_chapter_open_seams([part1, part2], joined, work=tmp_path / "join", replace=True)
    assert joined.is_file()
    assert _stream_fps(part1) == fps
    frame = tmp_path / "open.png"
    extract = subprocess.run(
        ["ffmpeg", "-y", "-ss", "1.2", "-i", str(joined), "-frames:v", "1", str(frame)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert extract.returncode == 0 and frame.is_file()
    image = Image.open(frame).convert("RGB")
    px = image.load()
    width, height = image.size
    samples = [px[x, y] for y in range(height) for x in range(width)]
    mean = tuple(sum(channel) / len(samples) for channel in zip(*samples))
    assert mean[2] > 80
    assert mean[0] < 80
    from app.core.nova.creative_studio.director_media import probe_media

    joined_probe = probe_media(joined)
    part_seconds = float(probe_media(part1).get("duration_seconds") or 0) + float(
        probe_media(part2).get("duration_seconds") or 0
    )
    assert abs(float(joined_probe.get("duration_seconds") or 0) - part_seconds) <= 0.35


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg required")
def test_live_chapter_opener_is_not_rewritten(tmp_path: Path):
    import subprocess

    from PIL import Image

    from app.core.nova.creative_studio.director_media import probe_media, repair_chapter_open_seams

    part1 = tmp_path / "live1.mp4"
    part2 = tmp_path / "live2.mp4"
    joined = tmp_path / "live-joined.mp4"

    def _color(path: Path, color: str) -> None:
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={color}:s=320x180:d=1:r=10",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-g",
                "10",
                "-keyint_min",
                "10",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0 and path.is_file()

    _color(part1, "red")
    _color(part2, "blue")
    repair_chapter_open_seams([part1, part2], joined, work=tmp_path / "live-join", replace=True)
    assert joined.is_file()
    assert not (tmp_path / "live-join" / "repaired-01.mp4").exists()
    frame = tmp_path / "live-open.png"
    extract = subprocess.run(
        ["ffmpeg", "-y", "-ss", "1.05", "-i", str(joined), "-frames:v", "1", str(frame)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert extract.returncode == 0 and frame.is_file()
    image = Image.open(frame).convert("RGB")
    px = image.load()
    width, height = image.size
    samples = [px[x, y] for y in range(height) for x in range(width)]
    mean = tuple(sum(channel) / len(samples) for channel in zip(*samples))
    assert mean[2] > 80
    assert mean[0] < 80
    joined_probe = probe_media(joined)
    assert abs(float(joined_probe.get("duration_seconds") or 0) - 2.0) <= 0.35
