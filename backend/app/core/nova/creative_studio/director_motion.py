"""Original illustrated puppet-keyframe encoder for Director V2.

Timed multi-shot 2D motion: walk cycles, pose/expression changes, camera
pan, shot transitions, RMS mouth cues, and burned captions. Not photoreal
and not phoneme-accurate lip sync. No paid generation and no Magical Forest
assets.
"""

from __future__ import annotations

import array
import math
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageStat

from app.core.nova.creative_studio.director_media import (
    DirectorMediaError,
    _ffmpeg,
    _pcm_mono_s16,
    ensure_pcm_wav,
    fit_wav_duration,
    loop_wav_duration,
    mix_score_and_speech,
    probe_media,
    sha256_file,
    write_score_wav,
)
from app.core.nova.creative_studio.director_protect import assert_fixture_is_original

MOTION_VISIBLE_CAST = 6
_DEFAULT_CAST = [{"name": "Cast", "color": (80, 120, 160)}]


def visible_cast(characters: list[dict[str, Any]] | None, *, planned_count: int | None = None) -> tuple[list[dict[str, Any]], int]:
    """Paint at most six characters. extras is from the full planned list, not a pre-truncated preview list."""
    source = list(characters) if characters else list(_DEFAULT_CAST)
    cast = source[:MOTION_VISIBLE_CAST]
    total = int(planned_count) if planned_count is not None else (len(characters) if characters else 0)
    extras = max(0, total - len(cast))
    return cast, extras


def wrap_text_to_width(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_width: int,
    max_rows: int,
) -> list[str]:
    """Pixel-measured wrap. Ellipsis only when rows are exhausted.

    Oversized tokens are split so no returned line exceeds max_width.
    """
    raw = " ".join(str(text or "").split())
    if not raw or max_rows <= 0 or max_width <= 8:
        return []

    def _width(value: str) -> int:
        if not value:
            return 0
        box = draw.textbbox((0, 0), value, font=font)
        return int(box[2] - box[0])

    def _chunks(word: str) -> list[str]:
        if _width(word) <= max_width:
            return [word]
        parts: list[str] = []
        buf = ""
        for char in word:
            trial = buf + char
            if buf and _width(trial) > max_width:
                parts.append(buf)
                buf = char
            else:
                buf = trial
        if buf:
            parts.append(buf)
        return parts or [word[:1]]

    tokens: list[str] = []
    for word in raw.split(" "):
        tokens.extend(_chunks(word))
    lines: list[str] = []
    current = ""
    remaining = False
    for index, word in enumerate(tokens):
        candidate = word if not current else f"{current} {word}"
        if _width(candidate) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
            current = word
        if len(lines) >= max_rows:
            remaining = index < len(tokens) - 1 or bool(current)
            current = ""
            break
    if current and len(lines) < max_rows:
        lines.append(current)
    elif current:
        remaining = True
    lines = [line for line in lines if line][:max_rows]
    if remaining and lines:
        last = lines[-1].rstrip()
        ellipsis = "…"
        while last and _width(last + ellipsis) > max_width:
            last = last[:-1].rstrip()
        lines[-1] = (last + ellipsis) if last else ellipsis
    return lines


def text_line_step(draw: ImageDraw.ImageDraw, font: ImageFont.ImageFont, *, minimum: int = 14) -> int:
    """Line advance at least the measured glyph height plus a 4px gap."""
    box = draw.textbbox((0, 0), "Hg", font=font)
    return max(minimum, int(box[3] - box[1]) + 4)


def timed_speech_cues(
    captions: list[tuple[float, float, str]],
    dialogue: list[str],
    seconds: float,
) -> list[tuple[float, float, str]]:
    """Prefer spoken dialogue on the caption/scene clock when both are present.

    Degenerate windows (start at or past program end, or shorter than 0.4s)
    are dropped so a short 8s movie preview still speaks every line.
    """
    spoken = [str(line).strip() for line in (dialogue or []) if str(line).strip()]
    duration = max(0.2, float(seconds))
    min_span = min(0.4, duration / max(2, len(spoken) or 1))

    def _window(start: float, end: float) -> tuple[float, float] | None:
        start_at = max(0.0, min(duration, float(start)))
        end_at = max(start_at, min(duration, float(end)))
        if end_at - start_at < min_span or start_at >= duration - 0.05:
            return None
        return start_at, end_at

    caption_rows: list[tuple[float, float, str]] = []
    for start, end, text in captions or []:
        if not str(text).strip():
            continue
        window = _window(start, end)
        if window is None:
            continue
        caption_rows.append((window[0], window[1], str(text).strip()))
    if spoken and caption_rows and len(spoken) == len(caption_rows):
        return [(start, end, line) for (start, end, _caption), line in zip(caption_rows, spoken)]
    if spoken:
        width = duration / len(spoken)
        rows: list[tuple[float, float, str]] = []
        for index, line in enumerate(spoken):
            start = index * width
            end = duration if index == len(spoken) - 1 else (index + 1) * width
            rows.append((start, end, line))
        return rows
    return caption_rows


def extras_overlay_text(extras: int, *, width: int) -> str:
    """Width-safe extras line. Never appended to the shot line (vertical frames clip that)."""
    if extras <= 0:
        return ""
    if int(width) < 640:
        return f"+{extras} more planned"
    return f"+{extras} more planned, not dropped"


_FONT_CACHE: dict[tuple[str, int], ImageFont.ImageFont] = {}


def motion_fps(*, duration_seconds: float) -> int:
    raw = str(os.getenv("NOVA_CREATIVE_DIRECTOR_MOTION_FPS") or "").strip()
    if raw:
        try:
            return max(6, min(12, int(raw)))
        except ValueError:
            pass
    return 8 if float(duration_seconds) >= 20 else 10


def _font(size: int) -> ImageFont.ImageFont:
    key = ("dejavu", size)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    for candidate in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ):
        path = Path(candidate)
        if path.is_file():
            font = ImageFont.truetype(str(path), size)
            _FONT_CACHE[key] = font
            return font
    font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _rgb(value: Any, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return (max(0, min(255, int(value[0]))), max(0, min(255, int(value[1]))), max(0, min(255, int(value[2]))))
        except (TypeError, ValueError):
            return fallback
    return fallback


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def speak_dialogue(lines: list[str], dest: Path, *, seconds: float) -> dict[str, Any]:
    """Local espeak-ng dialogue bed. Silence is never labeled as narration."""
    assert_fixture_is_original(*lines)
    binary = shutil.which("espeak-ng") or shutil.which("espeak")
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = " ".join(str(line or "").strip() for line in lines if str(line or "").strip())[:1800]
    if not binary or not text:
        return {
            "ok": False,
            "engine": None,
            "path": None,
            "narration": False,
            "reason": "espeak-ng unavailable or empty dialogue",
            "paid_provider_charges": False,
        }
    run = subprocess.run(
        [binary, "-w", str(dest), "-s", "145", "-v", "en-us", text],
        check=False,
        capture_output=True,
        text=True,
        timeout=max(30, int(seconds) + 20),
    )
    if run.returncode != 0 or not dest.is_file() or dest.stat().st_size < 44:
        return {
            "ok": False,
            "engine": Path(binary).name,
            "path": None,
            "narration": False,
            "reason": (run.stderr or "espeak failed")[:240],
            "paid_provider_charges": False,
        }
    return {
        "ok": True,
        "engine": Path(binary).name,
        "path": str(dest),
        "narration": True,
        "license": "GPL-3.0-or-later",
        "lip_sync": False,
        "mouth_cues": "rms_and_timed_windows",
        "paid_provider_charges": False,
    }


def speak_timed_cues(
    cues: list[tuple[float, float, str]],
    dest: Path,
    *,
    seconds: float,
    rate: int = 24000,
) -> dict[str, Any]:
    """Place original fictional voice cues on the scene/shot clock.

    Out-of-order cues are sorted by start. Gaps stay silent on purpose so the
    musical bed can continue. Not phoneme lip sync.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    duration = max(0.2, float(seconds))
    total = max(1, int(duration * rate))
    bed = array.array("h", [0] * total)
    placed: list[dict[str, Any]] = []
    ordered = sorted(
        (
            (max(0.0, float(start)), max(float(start) + 0.05, float(end)), str(text or "").strip())
            for start, end, text in cues
        ),
        key=lambda row: row[0],
    )
    for index, (start, end, text) in enumerate(ordered):
        if not text:
            placed.append({"start": start, "end": end, "text": "", "silence": True})
            continue
        assert_fixture_is_original(text)
        clip = dest.parent / f"{dest.stem}-cue-{len(placed):02d}.wav"
        spoken = speak_dialogue([text], clip, seconds=max(0.4, end - start))
        if not spoken.get("ok") or not spoken.get("path"):
            placed.append({"start": start, "end": end, "text": text, "ok": False})
            continue
        with wave.open(str(spoken["path"]), "rb") as handle:
            samples = array.array(
                "h",
                _pcm_mono_s16(
                    handle.readframes(handle.getnframes()),
                    channels=handle.getnchannels(),
                    width=handle.getsampwidth(),
                    rate=handle.getframerate(),
                    target_rate=rate,
                ),
            )
        next_start = ordered[index + 1][0] if index + 1 < len(ordered) else duration
        i0 = min(total, max(0, int(start * rate)))
        i_limit = min(total, max(i0 + 1, int(min(duration, next_start) * rate)))
        available = max(1, i_limit - i0)
        truncated = len(samples) > available
        if truncated:
            fade = min(max(1, int(0.04 * rate)), available)
            chunk = array.array("h", samples[:available])
            for offset in range(fade):
                gain = offset / float(fade)
                chunk[-(offset + 1)] = int(chunk[-(offset + 1)] * gain)
            samples = chunk
        bed[i0 : i0 + len(samples)] = samples
        placed.append(
            {
                "start": start,
                "end": end,
                "text": text,
                "ok": True,
                "offset_seconds": i0 / float(rate),
                "placed_seconds": len(samples) / float(rate),
                "truncated": truncated,
                "silence": False,
            }
        )
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bed.tobytes())
    any_ok = any(row.get("ok") for row in placed)
    return {
        "ok": any_ok,
        "engine": "espeak-ng" if any_ok else None,
        "path": str(dest) if dest.is_file() else None,
        "narration": any_ok,
        "license": "GPL-3.0-or-later",
        "lip_sync": False,
        "mouth_cues": "timed_scene_windows",
        "cues": placed,
        "paid_provider_charges": False,
    }


def _shot_count(duration: float) -> int:
    if duration < 4:
        return 2
    if duration < 12:
        return 3
    if duration < 40:
        return 5
    if duration < 90:
        return 8
    if duration < 160:
        return 12
    return 16


def _draw_lamp(
    draw: ImageDraw.ImageDraw,
    *,
    width: int,
    ground_y: int,
    t: float,
    pan: int,
    cam_y: int,
) -> None:
    """Original geometric brass lantern — not photoreal, not a traced asset."""
    sway = int(6 * math.sin(t * 1.1))
    lx = int(width * 0.78) + pan + sway
    ly = ground_y - int(width * 0.02) + cam_y
    pole_h = max(70, width // 6)
    brass = (196, 140, 64)
    dark = (92, 62, 28)
    glow = (244, 213, 141)
    draw.rectangle((lx - 4, ly - pole_h, lx + 4, ly + 8), fill=dark)
    bowl_top = ly - pole_h - 28
    draw.polygon(
        [(lx - 22, bowl_top + 36), (lx - 16, bowl_top), (lx + 16, bowl_top), (lx + 22, bowl_top + 36)],
        fill=brass,
    )
    draw.ellipse((lx - 18, bowl_top + 10, lx + 18, bowl_top + 40), fill=glow)
    draw.arc((lx - 20, bowl_top - 18, lx + 20, bowl_top + 10), 200, 340, fill=brass, width=4)
    draw.rectangle((lx - 8, bowl_top - 6, lx + 8, bowl_top + 4), fill=dark)


def _draw_character(
    draw: ImageDraw.ImageDraw,
    *,
    cx: int,
    cy: int,
    scale: int,
    color: tuple[int, int, int],
    t: float,
    mouth: float,
    facing: int,
    interacting: bool,
) -> None:
    walk = math.sin(t * 8.0)
    bob = int(4 * math.sin(t * 8.0))
    lean = int(6 * facing * math.sin(t * 1.3))
    body_top = cy - int(scale * 1.55) + bob
    body_bot = cy + int(scale * 0.15) + bob
    x0 = cx - scale + lean
    x1 = cx + scale + lean
    draw.ellipse((x0, body_top, x1, body_bot), fill=color)
    head_r = int(scale * 0.58)
    hx = cx + lean
    hy = body_top - int(head_r * 0.15)
    draw.ellipse((hx - head_r, hy - head_r, hx + head_r, hy + head_r), fill=color)
    eye_y = hy - int(head_r * 0.15)
    blink = 1 if (t * 1.7) % 4.2 > 0.16 else 0.15
    for side in (-1, 1):
        ex = hx + int(side * head_r * 0.32)
        er = max(2, int(head_r * 0.16))
        draw.ellipse((ex - er, eye_y - int(er * blink), ex + er, eye_y + int(er * blink)), fill=(250, 248, 242))
        draw.ellipse((ex - 2, eye_y - 2, ex + 2, eye_y + 2), fill=(20, 18, 16))
    mouth_h = max(2, int(head_r * 0.22 * (0.25 + mouth)))
    my = hy + int(head_r * 0.28)
    draw.ellipse((hx - int(head_r * 0.28), my, hx + int(head_r * 0.28), my + mouth_h), fill=(40, 24, 28))
    arm_y = cy - int(scale * 0.7) + bob
    reach = int(scale * (0.95 if interacting else 0.7))
    draw.line((cx + lean, arm_y, cx + lean + facing * reach, arm_y + int(18 * walk)), fill=color, width=max(4, scale // 5))
    draw.line((cx + lean, arm_y, cx + lean - facing * int(scale * 0.55), arm_y + int(12 * -walk)), fill=color, width=max(4, scale // 5))
    foot_y = body_bot + int(scale * 0.35)
    draw.line((cx + lean - int(scale * 0.25), body_bot, cx + lean - int(scale * 0.4) + int(10 * walk), foot_y), fill=color, width=max(5, scale // 4))
    draw.line((cx + lean + int(scale * 0.25), body_bot, cx + lean + int(scale * 0.4) - int(10 * walk), foot_y), fill=color, width=max(5, scale // 4))


def draw_motion_frame(
    *,
    width: int,
    height: int,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
    title: str,
    caption: str,
    characters: list[dict[str, Any]],
    t: float,
    duration: float,
    shot_index: int,
    shot_count: int,
    fade: float,
    mouth: float,
    cta: str = "",
) -> Image.Image:
    sky_a, sky_b = palette
    drift = 0.5 + 0.5 * math.sin((t / max(duration, 0.1)) * math.pi + shot_index)
    image = Image.new("RGB", (width, height), _blend(sky_a, sky_b, drift))
    draw = ImageDraw.Draw(image)
    pan = int(22 * math.sin(t * 0.45 + shot_index))
    cam_y = int(10 * math.sin(t * 0.31 + shot_index * 0.7))
    sun_x = int(width * (0.15 + 0.7 * (t / max(duration, 0.1)))) + pan
    sun_y = int(height * 0.18) + cam_y
    sun_r = max(18, min(width, height) // 14)
    draw.ellipse((sun_x - sun_r, sun_y - sun_r, sun_x + sun_r, sun_y + sun_r), fill=(244, 213, 141))
    ground_y = int(height * 0.72) + cam_y
    draw.rectangle((0, ground_y, width, height), fill=_blend(sky_a, (42, 38, 34), 0.55))
    for i in range(5):
        bx = int((i * width / 5 + pan * 0.4 + shot_index * 40) % (width + 80)) - 40
        draw.polygon(
            [(bx, ground_y), (bx + 36, ground_y - 70 - (i % 3) * 12), (bx + 72, ground_y)],
            fill=_blend(sky_b, (30, 48, 40), 0.4),
        )
    cast, extras = visible_cast(characters)
    n = max(1, len(cast))
    interacting = n >= 2 and (shot_index % 2 == 1)
    for index, character in enumerate(cast):
        color = _rgb(character.get("color"), (80, 120, 160))
        lane = (index + 1) / (n + 1)
        travel = math.sin(t * 0.7 + index) * 0.08
        cx = int(width * (lane + travel)) + pan
        if interacting and index == 0:
            cx += int(18 * math.sin(t * 2.1))
        if interacting and index == 1:
            cx -= int(18 * math.sin(t * 2.1))
        cy = ground_y - int(height * 0.04) + cam_y
        scale = int(min(width, height) * (0.09 if height > width else 0.11))
        facing = 1 if travel >= 0 else -1
        _draw_character(
            draw,
            cx=cx,
            cy=cy,
            scale=scale,
            color=color,
            t=t + index * 0.37,
            mouth=mouth if index == shot_index % n else mouth * 0.25,
            facing=facing,
            interacting=interacting,
        )
        name = str(character.get("name") or f"Cast {index + 1}")[:16]
        draw.text((cx - scale, cy + int(scale * 0.55)), name, fill=(250, 248, 242), font=_font(max(12, height // 32)))
    if re.search(r"\blamp\b", title, flags=re.IGNORECASE):
        _draw_lamp(draw, width=width, ground_y=ground_y, t=t, pan=pan, cam_y=cam_y)
    margin = max(14, width // 36)
    usable = max(40, width - margin * 2 - 4)
    title_font = _font(max(15, min(28, height // 22)))
    shot_font = _font(max(12, height // 30))
    extras_font = _font(max(12, height // 32))
    cap_font = _font(max(13, min(24, height // 24)))
    cta_font = _font(max(12, min(20, height // 28)))
    title_lines = wrap_text_to_width(draw, title, title_font, usable, 2)
    shot_lines = wrap_text_to_width(
        draw,
        f"Shot {shot_index + 1}/{shot_count} · original puppet keyframes",
        shot_font,
        usable,
        2,
    )
    extras_line = extras_overlay_text(extras, width=width)
    extras_lines = wrap_text_to_width(draw, extras_line, extras_font, usable, 1) if extras_line else []
    title_h = text_line_step(draw, title_font, minimum=max(18, height // 28))
    shot_h = text_line_step(draw, shot_font, minimum=max(16, height // 32))
    extras_h = text_line_step(draw, extras_font, minimum=max(16, height // 36))
    bar_h = 10 + len(title_lines) * title_h + len(shot_lines) * shot_h + len(extras_lines) * extras_h + 10
    bar_h = max(bar_h, 64)
    draw.rectangle((0, 0, width, bar_h), fill=(16, 14, 12))
    y = 8
    for line in title_lines:
        draw.text((margin, y), line, fill=(250, 248, 242), font=title_font)
        y += title_h
    for line in shot_lines:
        draw.text((margin, y), line, fill=(230, 220, 200), font=shot_font)
        y += shot_h
    for line in extras_lines:
        draw.text((margin, y), line, fill=(244, 213, 141), font=extras_font)
        y += extras_h
    cap_lines = wrap_text_to_width(draw, caption, cap_font, usable, 2)
    cta_lines = wrap_text_to_width(draw, cta, cta_font, usable, 2) if cta else []
    cap_line_h = text_line_step(draw, cap_font, minimum=max(18, height // 30))
    cap_h = 10 + (len(cap_lines) + len(cta_lines)) * cap_line_h + 8
    cap_top = max(bar_h + 8, height - cap_h)
    draw.rectangle((0, cap_top, width, height), fill=(16, 14, 12))
    y = cap_top + 6
    for line in cap_lines:
        draw.text((margin, y), line, fill=(250, 248, 242), font=cap_font)
        y += cap_line_h
    for line in cta_lines:
        draw.text((margin, y), line, fill=(244, 213, 141), font=cta_font)
        y += cap_line_h
    if fade < 0.999:
        overlay = Image.new("RGB", (width, height), (8, 8, 8))
        image = Image.blend(overlay, image, max(0.0, min(1.0, fade)))
    return image


def _caption_at(captions: list[tuple[float, float, str]], t: float, fallback: str) -> str:
    for start, end, text in captions:
        if start <= t < end:
            return text
    return fallback


def encode_motion_video(
    *,
    output: Path,
    seconds: float,
    width: int,
    height: int,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
    title: str,
    characters: list[dict[str, Any]],
    captions: list[tuple[float, float, str]],
    audio_path: Path | None,
    cta: str = "",
    fps: int | None = None,
    replace: bool = False,
) -> dict[str, Any]:
    assert_fixture_is_original(title, cta, *(row[2] for row in captions))
    if output.exists():
        if replace:
            output.unlink()
        else:
            raise DirectorMediaError("EXPORT_EXISTS", "Director exports are immutable; use a new output path.")
    duration = float(seconds)
    if not math.isfinite(duration) or duration <= 0:
        raise DirectorMediaError("DURATION_INVALID", "Video duration must be positive.")
    width = max(320, int(width) - int(width) % 2)
    height = max(240, int(height) - int(height) % 2)
    rate = int(fps or motion_fps(duration_seconds=duration))
    shots = _shot_count(duration)
    shot_len = duration / shots
    output.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg()
    cmd = [
        ffmpeg,
        "-y",
        "-thread_queue_size",
        "512",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(rate),
        "-i",
        "-",
    ]
    if audio_path is not None:
        cmd.extend(["-thread_queue_size", "512", "-i", str(audio_path)])
    cmd.extend(
        [
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-g",
            str(rate),
            "-keyint_min",
            str(rate),
            "-movflags",
            "+faststart",
        ]
    )
    if audio_path is not None:
        cmd.extend(["-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k"])
    else:
        cmd.extend(["-an"])
    cmd.append(str(output))
    frames = max(1, int(round(duration * rate)))
    log_path = output.with_suffix(".ffmpeg.log")
    fallback = captions[0][2] if captions else title
    with log_path.open("wb") as log_handle:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_handle)
        assert proc.stdin is not None
        try:
            for index in range(frames):
                t = index / rate
                shot_index = min(shots - 1, int(t / shot_len)) if shot_len > 0 else 0
                local = t - shot_index * shot_len
                fade = 1.0
                edge = min(0.35, shot_len * 0.18)
                if local < edge:
                    fade = local / edge
                elif local > shot_len - edge:
                    fade = max(0.0, (shot_len - local) / edge)
                # Never deliver a full-black frame at shot or chapter opens.
                fade = max(0.55, min(1.0, fade))
                speaking = False
                for start, end, _text in captions:
                    if start <= t < end:
                        speaking = True
                        break
                mouth = (0.35 + 0.65 * abs(math.sin(t * 17.0))) if speaking else 0.08 + 0.08 * abs(math.sin(t * 3.0))
                frame = draw_motion_frame(
                    width=width,
                    height=height,
                    palette=palette,
                    title=title,
                    caption=_caption_at(captions, t, fallback),
                    characters=characters,
                    t=t,
                    duration=duration,
                    shot_index=shot_index,
                    shot_count=shots,
                    fade=fade,
                    mouth=mouth,
                    cta=cta,
                )
                try:
                    proc.stdin.write(frame.tobytes())
                except BrokenPipeError as exc:
                    raise DirectorMediaError("ENCODE_FAILED", "ffmpeg closed the frame pipe early") from exc
            proc.stdin.close()
            proc.wait(timeout=max(90, int(duration * 4) + 90))
        except Exception:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
            raise
    if proc.returncode != 0 or not output.is_file():
        detail = log_path.read_text(encoding="utf-8", errors="replace")[-800:] if log_path.is_file() else ""
        raise DirectorMediaError("ENCODE_FAILED", detail or "ffmpeg motion encode failed")
    try:
        log_path.unlink()
    except OSError:
        pass
    probe = probe_media(output)
    probe.update(
        {
            "ok": True,
            "render_mode": "illustrated_puppet_keyframes",
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "mouth_cues": "timed_caption_windows_and_oscillation",
            "illustrated_original": True,
            "paid_provider_charges": False,
            "shot_count": shots,
            "fps": rate,
        }
    )
    return probe


def _rms_mouth_series(wav: Path | None, *, fps: int, frame_count: int) -> list[float] | None:
    """Per-frame RMS 0-1 from a local WAV. Approximate energy, not phonemes."""
    if wav is None or not Path(wav).is_file() or frame_count <= 0 or fps <= 0:
        return None
    try:
        with wave.open(str(wav), "rb") as handle:
            channels = max(1, handle.getnchannels())
            width = handle.getsampwidth()
            rate = handle.getframerate() or 24000
            frames = handle.readframes(handle.getnframes())
    except Exception:
        return None
    if width != 2 or not frames:
        return None
    sample_count = len(frames) // 2
    values = array.array("h")
    values.frombytes(frames[: sample_count * 2])
    if channels > 1:
        mono = [
            sum(values[pos : pos + channels]) / channels
            for pos in range(0, len(values) - channels + 1, channels)
        ]
    else:
        mono = list(values)
    if not mono:
        return None
    hop = max(1, int(rate / fps))
    series: list[float] = []
    peak = 1.0
    for index in range(frame_count):
        start = min(len(mono) - 1, index * hop)
        end = min(len(mono), start + hop)
        chunk = mono[start:end] or [0.0]
        rms = math.sqrt(sum(sample * sample for sample in chunk) / len(chunk))
        series.append(rms)
        if rms > peak:
            peak = rms
    if peak <= 1e-6:
        return [0.0] * frame_count
    return [min(1.0, value / peak) for value in series]


def local_beat_times(wav: Path, seconds: float, *, min_cuts: int = 3, max_cuts: int = 8) -> list[float]:
    """Approximate RMS peaks for music-video cuts. Not a licensed beat grid."""
    duration = max(0.4, float(seconds))
    count = max(min_cuts, min(max_cuts, int(duration // 2.5) or min_cuts))
    fallback = [round(duration * index / count, 3) for index in range(count)]
    try:
        with wave.open(str(wav), "rb") as handle:
            channels = max(1, handle.getnchannels())
            width = handle.getsampwidth()
            rate = handle.getframerate() or 24000
            frames = handle.readframes(handle.getnframes())
    except Exception:
        return fallback
    if width != 2 or not frames:
        return fallback
    sample_count = len(frames) // 2
    values = array.array("h")
    values.frombytes(frames[: sample_count * 2])
    hop = max(1, int(rate * 0.12))
    window = max(hop, int(rate * 0.24))
    energies: list[tuple[float, float]] = []
    index = 0
    while index + window < len(values):
        chunk = values[index : index + window]
        if channels > 1:
            mono = [
                sum(chunk[pos : pos + channels]) / channels
                for pos in range(0, len(chunk) - channels + 1, channels)
            ]
        else:
            mono = list(chunk)
        if mono:
            rms = math.sqrt(sum(sample * sample for sample in mono) / len(mono))
            energies.append((index / float(rate * channels), rms))
        index += hop
        if energies and energies[-1][0] >= duration:
            break
    if len(energies) < 4:
        return fallback
    mean = sum(item[1] for item in energies) / len(energies)
    peaks: list[float] = [0.0]
    for stamp, energy in energies:
        if stamp < 0.45:
            continue
        if energy > mean * 1.28 and stamp - peaks[-1] >= 0.75:
            peaks.append(round(stamp, 3))
        if len(peaks) >= max_cuts:
            break
    if len(peaks) < min_cuts:
        return fallback
    return peaks[:max_cuts]


def encode_imported_still_motion(
    *,
    work: Path,
    output: Path,
    seconds: float,
    width: int,
    height: int,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
    title: str,
    caption_fallback: str,
    captions: list[tuple[float, float, str]],
    characters: list[dict[str, Any]],
    audio_path: Path | None,
    cta: str = "",
    fps: int | None = None,
    imported_still: Path | None = None,
    imported_background: Path | None = None,
    imported_characters: list[Path] | None = None,
    character_rig: Path | dict[str, Any] | None = None,
    beat_times: list[float] | None = None,
) -> dict[str, Any]:
    """Per-shot imported still composite with wrap and optional illustrated rig overlay.

    Not photoreal. Mouth motion follows timed caption windows, not phonemes.
    """
    from app.core.nova.creative_studio.director_library import draw_imported_frame, parse_character_rig

    assert_fixture_is_original(title, cta, caption_fallback)
    if output.exists():
        output.unlink()
    duration = float(seconds)
    if not math.isfinite(duration) or duration <= 0:
        raise DirectorMediaError("DURATION_INVALID", "Video duration must be positive.")
    width = max(320, int(width) - int(width) % 2)
    height = max(240, int(height) - int(height) % 2)
    rate = int(fps or motion_fps(duration_seconds=duration))
    beats = [float(item) for item in (beat_times or []) if float(item) >= 0]
    shots = max(2, len(beats) if beats else _shot_count(duration))
    shot_len = duration / shots
    work.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)

    def _open(path: Path | None) -> Image.Image | None:
        if path is None or not path.is_file():
            return None
        return Image.open(path).convert("RGB")

    product_img = _open(imported_still)
    background_img = _open(imported_background)
    extra_imgs = [_open(path) for path in (imported_characters or [])]
    extra_imgs = [image for image in extra_imgs if image is not None]
    rig = None
    if character_rig is not None:
        try:
            rig = parse_character_rig(character_rig)
        except Exception:
            rig = None
    ffmpeg = _ffmpeg()
    cmd = [
        ffmpeg,
        "-y",
        "-thread_queue_size",
        "512",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(rate),
        "-i",
        "-",
    ]
    if audio_path is not None:
        cmd.extend(["-thread_queue_size", "512", "-i", str(audio_path)])
    cmd.extend(
        [
            "-t",
            f"{duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-g",
            str(rate),
            "-keyint_min",
            str(rate),
            "-movflags",
            "+faststart",
        ]
    )
    if audio_path is not None:
        cmd.extend(["-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k"])
    else:
        cmd.extend(["-an"])
    cmd.append(str(output))
    frames = max(1, int(round(duration * rate)))
    envelope = _rms_mouth_series(audio_path, fps=rate, frame_count=frames)
    log_path = output.with_suffix(".ffmpeg.log")
    poster = work / "imported-poster.png"
    with log_path.open("wb") as log_handle:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_handle)
        assert proc.stdin is not None
        try:
            for index in range(frames):
                t = index / rate
                if beats:
                    shot_index = 0
                    for mark_index, mark in enumerate(beats):
                        if t >= mark:
                            shot_index = mark_index
                    shot_index = min(shot_index, shots - 1)
                    start = beats[shot_index]
                    end = beats[shot_index + 1] if shot_index + 1 < len(beats) else duration
                    local_len = max(0.2, end - start)
                    local = t - start
                else:
                    shot_index = min(shots - 1, int(t / shot_len) if shot_len > 0 else 0)
                    local = t - shot_index * shot_len
                    local_len = shot_len
                fade = 1.0
                edge = min(0.35, local_len * 0.18)
                if local < edge:
                    fade = local / edge
                elif local > local_len - edge:
                    fade = max(0.0, (local_len - local) / edge)
                fade = max(0.55, min(1.0, fade))
                speaking = any(cap_start <= t < cap_end for cap_start, cap_end, _text in captions)
                if envelope is not None:
                    energy = envelope[index] if index < len(envelope) else 0.0
                    mouth = (0.22 + 0.78 * energy) if speaking else 0.06 + 0.12 * energy
                else:
                    mouth = (0.35 + 0.65 * abs(math.sin(t * 17.0))) if speaking else 0.08 + 0.08 * abs(math.sin(t * 3.0))
                caption = _caption_at(captions, t, caption_fallback)
                frame = draw_imported_frame(
                    width=width,
                    height=height,
                    title=title,
                    caption=caption,
                    cta=cta,
                    product=product_img,
                    background=background_img,
                    character_stills=extra_imgs,
                    palette=palette,
                    shot_index=shot_index,
                    shot_count=shots,
                    t=t,
                    mouth=mouth,
                    rig=rig,
                    characters=characters,
                )
                if index == 0:
                    frame.save(poster, format="PNG")
                if fade < 0.999:
                    overlay = Image.new("RGB", (width, height), (8, 8, 8))
                    frame = Image.blend(overlay, frame, fade)
                try:
                    proc.stdin.write(frame.tobytes())
                except BrokenPipeError as exc:
                    raise DirectorMediaError("ENCODE_FAILED", "ffmpeg closed the imported-frame pipe early") from exc
            proc.stdin.close()
            proc.wait(timeout=max(90, int(duration * 12) + 120))
        except Exception:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            proc.kill()
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
            raise
    if proc.returncode != 0 or not output.is_file():
        detail = log_path.read_text(encoding="utf-8", errors="replace")[-800:] if log_path.is_file() else ""
        raise DirectorMediaError("ENCODE_FAILED", detail or "ffmpeg imported still motion encode failed")
    try:
        log_path.unlink()
    except OSError:
        pass
    probe = probe_media(output)
    probe.update(
        {
            "ok": True,
            "render_mode": "imported_still_composite",
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "mouth_cues": (
                "caption_windows_and_local_rms_approximate"
                if envelope is not None
                else "timed_caption_windows_and_oscillation"
            ),
            "illustrated_original": True,
            "paid_provider_charges": False,
            "shot_count": shots,
            "fps": rate,
            "rig_applied": bool(rig),
            "beat_cuts": bool(beats),
        }
    )
    return probe


def extract_frame(video: Path, dest: Path, *, seconds: float) -> Path:
    ffmpeg = _ffmpeg()
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-ss",
            f"{float(seconds):.3f}",
            "-i",
            str(video),
            "-frames:v",
            "1",
            "-update",
            "1",
            str(dest),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0 or not dest.is_file() or dest.stat().st_size < 32:
        raise DirectorMediaError("FRAME_EXTRACT_FAILED", (result.stderr or "frame extract failed")[-400:])
    return dest


def motion_probe_frames(video: Path, times: list[float], work: Path) -> dict[str, Any]:
    duration = float(probe_media(video).get("duration_seconds") or 0.0)
    hashes: list[str] = []
    luma: list[float] = []
    paths: list[str] = []
    used: list[float] = []
    for stamp in times:
        if duration > 0:
            stamp = min(max(0.05, float(stamp)), max(0.05, duration * 0.92))
        if used and abs(stamp - used[-1]) < 0.05:
            continue
        dest = work / f"frame-{int(round(float(stamp) * 100)):05d}.png"
        try:
            extract_frame(video, dest, seconds=stamp)
        except DirectorMediaError:
            continue
        hashes.append(sha256_file(dest))
        image = Image.open(dest).convert("L")
        luma.append(float(ImageStat.Stat(image).mean[0]))
        paths.append(str(dest))
        used.append(stamp)
    if not hashes:
        raise DirectorMediaError("FRAME_EXTRACT_FAILED", "No probe frames could be decoded.")
    unique = len(set(hashes))
    return {
        "times": used or times,
        "sha256": hashes,
        "mean_luma": luma,
        "unique_frames": unique,
        "stuck_frame": unique <= 1,
        "black_frame": any(value < 8.0 for value in luma),
        "paths": paths,
        "human_av_review": "NOT_RUN",
        "automatic_only": True,
    }


def assemble_talking_clip(
    *,
    work: Path,
    output: Path,
    seconds: float,
    width: int,
    height: int,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
    title: str,
    characters: list[dict[str, Any]],
    captions: list[tuple[float, float, str]],
    dialogue: list[str],
    cta: str = "",
    mood: str = "bright",
    genre: str = "cinematic",
    fps: int | None = None,
    imported_still: Path | None = None,
    imported_audio: Path | None = None,
    imported_footage: Path | None = None,
    imported_narration: Path | None = None,
    imported_background: Path | None = None,
    imported_characters: list[Path] | None = None,
    character_rig: Path | None = None,
    skip_speech: bool = False,
    quality_class: str = "draft_placeholder",
) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    score = work / "score.wav"
    if imported_audio is not None and imported_audio.is_file():
        decoded = ensure_pcm_wav(imported_audio, work / "imported-score.wav")
        score = loop_wav_duration(decoded, work / "imported-score-loop.wav", seconds=seconds)
    else:
        write_score_wav(score, seconds=seconds, mood=mood, genre=genre)
    timed = timed_speech_cues(list(captions or []), list(dialogue or []), seconds)
    speech = {"ok": False}
    if imported_narration is not None and imported_narration.is_file():
        narration = ensure_pcm_wav(imported_narration, work / "imported-narration.wav")
        speech = {"ok": True, "path": str(narration), "narration": True, "engine": "imported_audio"}
    elif not skip_speech:
        speech = speak_timed_cues(timed, work / "speech.wav", seconds=seconds)
    mixed = work / "mix.wav"
    padded = work / "program.wav"
    if speech.get("ok") and speech.get("path"):
        mix_score_and_speech(Path(str(speech["path"])), score, mixed)
        audio = fit_wav_duration(mixed, padded, seconds=seconds)
    else:
        audio = fit_wav_duration(score, padded, seconds=seconds)
    if imported_footage is not None and not imported_footage.is_file():
        from app.core.nova.creative_studio.director import DirectorError

        raise DirectorError(
            "MEDIA_UNUSABLE",
            "The imported footage is missing or unreadable. Import a replacement, then start preview again.",
            http_status=409,
        )
    if imported_still is not None and not imported_still.is_file():
        from app.core.nova.creative_studio.director import DirectorError

        raise DirectorError(
            "MEDIA_UNUSABLE",
            "The imported still is missing or unreadable. Import a replacement, then start preview again.",
            http_status=409,
        )
    if imported_narration is not None and not imported_narration.is_file():
        from app.core.nova.creative_studio.director import DirectorError

        raise DirectorError(
            "MEDIA_UNUSABLE",
            "The imported narration is missing or unreadable. Import a replacement, then start preview again.",
            http_status=409,
        )
    if imported_audio is not None and not imported_audio.is_file():
        from app.core.nova.creative_studio.director import DirectorError

        raise DirectorError(
            "MEDIA_UNUSABLE",
            "The imported audio is missing or unreadable. Import a replacement, then start preview again.",
            http_status=409,
        )
    if imported_footage is not None and imported_footage.is_file():
        from app.core.nova.creative_studio.director_library import encode_imported_footage

        encoded = encode_imported_footage(
            footage=imported_footage,
            audio_path=audio,
            output=output,
            seconds=seconds,
            width=width,
            height=height,
        )
        encoded["narration"] = bool(speech.get("narration"))
        encoded["narration_engine"] = speech.get("engine") or "imported_audio"
        encoded["audio_mix"] = "imported_track" if imported_audio is not None else ("ducked_score_plus_speech" if speech.get("ok") else "original_score_only")
        encoded["quality_class"] = "user_imported"
        encoded["dialogue_lines"] = list(dialogue)
        return encoded
    if imported_still is not None and imported_still.is_file():
        beats = None
        if skip_speech and imported_audio is not None and imported_audio.is_file():
            beat_wav = audio
            if speech.get("ok") and speech.get("path"):
                beat_wav = fit_wav_duration(score, work / "beat-score.wav", seconds=seconds)
            beats = local_beat_times(
                beat_wav,
                seconds,
                max_cuts=min(24, max(8, int(seconds // 3) or 8)),
            )
        encoded = encode_imported_still_motion(
            work=work,
            output=output,
            seconds=seconds,
            width=width,
            height=height,
            palette=palette,
            title=title,
            caption_fallback=(captions[0][2] if captions else title),
            captions=captions,
            characters=characters,
            audio_path=audio,
            cta=cta,
            fps=fps,
            imported_still=imported_still,
            imported_background=imported_background,
            imported_characters=imported_characters,
            character_rig=character_rig,
            beat_times=beats,
        )
        encoded["narration"] = bool(speech.get("narration"))
        encoded["narration_engine"] = speech.get("engine") or ("imported_audio" if imported_audio is not None else None)
        encoded["audio_mix"] = "imported_track" if imported_audio is not None else ("ducked_score_plus_speech" if speech.get("ok") else "original_score_only")
        encoded["quality_class"] = "user_imported"
        encoded["render_mode"] = "imported_still_composite"
        encoded["dialogue_lines"] = list(dialogue)
        encoded["genuine_photoreal_motion"] = False
        encoded["lip_sync"] = False
        encoded["mouth_cues"] = encoded.get("mouth_cues") or "timed_caption_windows_and_oscillation"
        return encoded
    encoded = encode_motion_video(
        output=output,
        seconds=seconds,
        width=width,
        height=height,
        palette=palette,
        title=title,
        characters=characters,
        captions=captions,
        audio_path=audio,
        cta=cta,
        fps=fps,
        replace=True,
    )
    encoded["narration"] = bool(speech.get("narration"))
    encoded["narration_engine"] = speech.get("engine")
    encoded["audio_mix"] = "ducked_score_plus_speech" if speech.get("ok") else "original_score_only"
    encoded["dialogue_lines"] = list(dialogue)
    encoded["quality_class"] = quality_class
    return encoded
