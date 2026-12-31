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
    mix_score_and_speech,
    probe_media,
    sha256_file,
    write_score_wav,
)
from app.core.nova.creative_studio.director_performance import (
    ENVIRONMENTS,
    build_shot_plan,
    ease_in_out,
    grounded_walk,
    insert_reaction_pauses,
    mouth_from_word_timing,
    overlay_shot_edits,
    shot_at,
    voice_for_index,
)
from app.core.nova.creative_studio.director_protect import assert_fixture_is_original

MOTION_VISIBLE_CAST = 6
MIN_CAST_BAND = 36
_DEFAULT_CAST = [{"name": "Cast", "color": (80, 120, 160)}]
_HEADING_FIRST = frozenset(
    {
        "note",
        "tip",
        "warning",
        "hint",
        "remember",
        "try",
        "step",
        "scene",
        "shot",
        "chapter",
        "act",
        "rule",
        "lesson",
        "end",
        "start",
        "intro",
        "outro",
        "title",
        "credits",
        "time",
        "http",
        "https",
    }
)
_NAME_PARTICLES = frozenset(
    {"de", "da", "van", "von", "der", "den", "di", "del", "della", "of", "the", "y", "la", "le", "du", "st", "saint", "bin", "ibn", "al"}
)
_SPEAKER_SPLIT_RE = re.compile(r"^(?P<name>[^:]{1,80}?)\s*:\s+(?P<line>.+)$")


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
    characters: list[dict[str, Any]] | None = None,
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
        aligned: list[tuple[float, float, str]] = []
        for (start, end, caption), line in zip(caption_rows, spoken):
            cap_speaker, cap_line = parse_spoken_caption(caption, characters)
            line_speaker, spoken_line = parse_spoken_caption(line, characters)
            speaker = line_speaker or cap_speaker
            text = spoken_line or cap_line or str(line).strip()
            aligned.append((start, end, format_spoken_caption(speaker, text)))
        return aligned
    if spoken:
        width = duration / len(spoken)
        rows: list[tuple[float, float, str]] = []
        for index, line in enumerate(spoken):
            start = index * width
            end = duration if index == len(spoken) - 1 else (index + 1) * width
            speaker, spoken_line = parse_spoken_caption(line, characters)
            rows.append((start, end, format_spoken_caption(speaker, spoken_line or line)))
        return rows
    return caption_rows


def extras_overlay_text(extras: int, *, width: int) -> str:
    """Width-safe extras line. Never appended to the shot line (vertical frames clip that)."""
    if extras <= 0:
        return ""
    if int(width) < 640:
        return f"+{extras} more planned"
    return f"+{extras} more planned, not dropped"


def _remainder_after_folded_prefix(text: str, prefix: str) -> str | None:
    """Drop a case-insensitive name plus colon using original-string indices.

    ß/ss and other casefold expansions change character counts, so this walks
    source glyphs until the folded prefix equals the folded name. Length-only
    matching would treat same-length names such as Lina Reed and Theo Reed as
    interchangeable.
    """
    source = str(text or "")
    name = str(prefix or "").casefold()
    if not name:
        return None
    origin = 0
    consumed = ""
    while origin < len(source) and consumed != name:
        trial = consumed + source[origin].casefold()
        origin += 1
        if trial == name:
            consumed = trial
            break
        if not name.startswith(trial):
            return None
        consumed = trial
    if consumed != name:
        return None
    while origin < len(source) and source[origin].isspace():
        origin += 1
    if origin >= len(source) or source[origin] != ":":
        return None
    origin += 1
    while origin < len(source) and source[origin].isspace():
        origin += 1
    rest = source[origin:]
    return rest


def _speaker_from_cast_prefix(raw: str, characters: list[dict[str, Any]] | None) -> tuple[str | None, str]:
    """Match a known cast name even when it is longer than the regex allows."""
    text = " ".join(str(raw or "").split())
    best: tuple[str, str] | None = None
    for character in characters or []:
        name = " ".join(str(character.get("name") or "").split())
        if not name:
            continue
        rest = _remainder_after_folded_prefix(text, name)
        if rest is not None and (best is None or len(name) > len(best[0])):
            best = (name, rest)
    if best:
        return best
    return None, text


def _looks_like_person_name(prefix: str) -> bool:
    """Accept proper names, titles, particles, and accents. Reject headings."""
    words = [part for part in re.split(r"[\s.]+", str(prefix or "").strip()) if part]
    if not words or len(words) > 8:
        return False
    name_words = 0
    for word in words:
        core = word.strip("'-")
        if not core or not core[0].isalpha():
            return False
        folded = core.casefold()
        if folded in _NAME_PARTICLES:
            continue
        if folded in _HEADING_FIRST:
            return False
        if core[0].isupper():
            name_words += 1
            continue
        return False
    return name_words >= 1


def parse_spoken_caption(text: str, characters: list[dict[str, Any]] | None = None) -> tuple[str | None, str]:
    """Split 'Name: line' captions. Instructional colons stay unattributed."""
    raw = " ".join(str(text or "").split())
    named, rest = _speaker_from_cast_prefix(raw, characters)
    if named:
        return named, rest
    match = _SPEAKER_SPLIT_RE.match(raw)
    if not match:
        return None, raw
    speaker = match.group("name").strip()
    line = match.group("line").strip()
    if not speaker or not line or ":" in speaker:
        return None, raw
    if _looks_like_person_name(speaker):
        return speaker[:80], line
    return None, raw


def voice_kind_label(speech: dict[str, Any] | None) -> str:
    """Label recorded vocals, synthetic narration, or instrumental-only mixes. Never singing."""
    payload = speech or {}
    if payload.get("engine") == "imported_audio":
        return "imported_recorded"
    if payload.get("ok"):
        return "synthetic_narration"
    return "instrumental_only"


def format_spoken_caption(speaker: str | None, line: str) -> str:
    spoken = " ".join(str(line or "").split())
    name = " ".join(str(speaker or "").split())
    if name and spoken:
        remainder = _remainder_after_folded_prefix(spoken, name)
        if remainder is not None:
            spoken = remainder
        if spoken:
            return f"{name}: {spoken}"
        return f"{name}:"
    if name:
        return f"{name}:"
    return spoken


def attributed_dialogue(captions: list[str], characters: list[dict[str, Any]] | None) -> list[str]:
    """Assign each caption to a cast member. Never invent a missing speaker."""
    cast = list(characters or [])
    rows: list[str] = []
    for index, text in enumerate(captions or []):
        speaker, line = parse_spoken_caption(text, cast)
        if speaker:
            rows.append(format_spoken_caption(speaker, line))
            continue
        if not line:
            continue
        if not cast:
            rows.append(line)
            continue
        name = str(cast[index % len(cast)].get("name") or "").strip()
        rows.append(format_spoken_caption(name or None, line))
    return rows


def speaker_index_for_caption(caption: str, characters: list[dict[str, Any]]) -> int | None:
    speaker, _line = parse_spoken_caption(caption, characters)
    if not speaker:
        return None
    wanted = speaker.casefold()
    for index, character in enumerate(characters):
        name = str(character.get("name") or "").strip()
        if name and name.casefold() == wanted:
            return index
    return None


def clamp_overlay_bars(height: int, title_bar: int, caption_bar: int, *, min_cast: int = MIN_CAST_BAND) -> tuple[int, int]:
    """Shrink overlays so a cast band remains. Never expand bodies into painted bars."""
    frame_h = max(1, int(height))
    title = max(0, int(title_bar))
    caption = max(0, int(caption_bar))
    available = max(0, frame_h - 16)
    if title + caption + min_cast <= available:
        return title, caption
    budget = max(0, available - min_cast)
    total = title + caption
    if total <= 0:
        return 0, 0
    title_share = int(round(budget * (title / total)))
    return title_share, budget - title_share


def puppet_extent(scale: int) -> tuple[int, int, int, int]:
    """Bounding box relative to (cx, cy): left, top, right, bottom including feet."""
    half = int(scale) + 8
    top = int(2.28 * scale)
    bottom = int(0.58 * scale)
    return (-half, -top, half, bottom)


def safe_cast_slots(
    count: int,
    *,
    width: int,
    height: int,
    title_bar: int,
    caption_bar: int,
    relative_heights: list[float] | None = None,
) -> list[dict[str, Any]]:
    """Non-overlapping lanes with visible heads and feet. Size-aware for up to six."""
    n = max(1, min(int(count), MOTION_VISIBLE_CAST))
    title_bar, caption_bar = clamp_overlay_bars(height, title_bar, caption_bar)
    usable_top = max(8, int(title_bar) + 6)
    usable_bottom = min(int(height) - 8, int(height) - max(8, int(caption_bar)) - 6)
    if usable_bottom - usable_top < MIN_CAST_BAND:
        usable_top = max(0, min(usable_top, (int(height) - MIN_CAST_BAND) // 2))
        usable_bottom = min(int(height), usable_top + MIN_CAST_BAND)
    usable_h = max(36, usable_bottom - usable_top)
    usable_left = 10
    usable_right = int(width) - 10
    usable_w = max(40, usable_right - usable_left)
    if n <= 3:
        rows, cols = 1, n
    elif n == 4:
        rows, cols = 2, 2
    else:
        rows, cols = 2, 3
    slot_w = usable_w / float(cols)
    row_gap = 10 if rows > 1 else 0
    slot_h = (usable_h - row_gap * (rows - 1)) / float(rows)
    heights = list(relative_heights or [])
    while len(heights) < n:
        heights.append(1.0)
    slots: list[dict[str, Any]] = []
    for index in range(n):
        row = index // cols
        col = index % cols
        row_count = min(cols, n - row * cols)
        cx = int(usable_left + ((col + 0.5) / max(1, row_count)) * (row_count * slot_w))
        relative = max(0.55, min(1.35, float(heights[index] or 1.0)))
        vertical_fit = 0.24 if rows > 1 else 0.34
        max_scale = min(slot_w * 0.28, slot_h * vertical_fit) * relative
        scale = max(8, int(max_scale))
        left, top, right, bottom = puppet_extent(scale)
        band_top = usable_top + row * (slot_h + row_gap)
        cy = int(band_top + slot_h * 0.72)
        cy = min(usable_bottom - bottom, max(usable_top - top, cy))
        cx = min(usable_right - right, max(usable_left - left, cx))
        slots.append(
            {
                "index": index,
                "cx": cx,
                "cy": cy,
                "scale": scale,
                "row": row,
                "col": col,
                "box": (cx + left, cy + top, cx + right, cy + bottom),
            }
        )
    for _pass in range(6):
        moved = False
        for i, slot in enumerate(slots):
            l, t, r, b = slot["box"]
            for other in slots[:i]:
                ol, ot, oright, ob = other["box"]
                overlap_x = min(r, oright) - max(l, ol)
                overlap_y = min(b, ob) - max(t, ot)
                if overlap_x > 2 and overlap_y > 2:
                    if slot["row"] != other["row"]:
                        shift_y = max(4, overlap_y)
                        if slot["cy"] >= other["cy"]:
                            slot["cy"] += shift_y
                        else:
                            slot["cy"] -= shift_y
                    else:
                        shift = max(4, overlap_x)
                        if slot["cx"] >= other["cx"]:
                            slot["cx"] += shift
                        else:
                            slot["cx"] -= shift
                    left, top, right, bottom = puppet_extent(slot["scale"])
                    slot["cx"] = min(usable_right - right, max(usable_left - left, slot["cx"]))
                    slot["cy"] = min(usable_bottom - bottom, max(usable_top - top, slot["cy"]))
                    slot["box"] = (slot["cx"] + left, slot["cy"] + top, slot["cx"] + right, slot["cy"] + bottom)
                    l, t, r, b = slot["box"]
                    moved = True
        if not moved:
            break
    return slots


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


def _number_height(value: Any, fallback: float = 1.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(fallback)
    if number <= 0:
        return float(fallback)
    return max(0.55, min(1.35, number))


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


def speak_dialogue(lines: list[str], dest: Path, *, seconds: float, voice: str | None = None) -> dict[str, Any]:
    """Local espeak-ng dialogue bed. Silence is never labeled as narration or singing."""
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
    chosen = str(voice or "en-us").strip() or "en-us"
    run = subprocess.run(
        [binary, "-w", str(dest), "-s", "145", "-v", chosen, text],
        check=False,
        capture_output=True,
        text=True,
        timeout=max(30, int(seconds) + 20),
    )
    if (run.returncode != 0 or not dest.is_file() or dest.stat().st_size < 44) and chosen != "en-us":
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
    characters: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Place original fictional voice cues on the scene/shot clock.

    Out-of-order cues are sorted by start. Gaps stay silent on purpose so the
    musical bed can continue. Distinct espeak voices are TTS variants, not singing.
    Not phoneme lip sync.
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    binary = shutil.which("espeak-ng") or shutil.which("espeak")
    if not binary:
        return {
            "ok": False,
            "engine": None,
            "path": None,
            "narration": False,
            "missing_capability": "espeak-ng",
            "reason": "espeak-ng is not installed. Local synthetic narration is unavailable. Silence was not labeled as singing or recorded vocals.",
            "lip_sync": False,
            "phoneme_accurate": False,
            "paid_provider_charges": False,
        }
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
        speaker_i = speaker_index_for_caption(text, list(characters or []))
        spoken = speak_dialogue(
            [text],
            clip,
            seconds=max(0.4, end - start),
            voice=voice_for_index(speaker_i if speaker_i is not None else index),
        )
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
        "phoneme_accurate": False,
        "mouth_cues": "timed_scene_windows",
        "cues": placed,
        "missing_capability": None if any_ok else "espeak-ng",
        "reason": None if any_ok else "local synthetic narration failed; silence was not labeled as singing or recorded vocals",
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


def _draw_prop(
    draw: ImageDraw.ImageDraw,
    *,
    kind: str,
    width: int,
    ground_y: int,
    t: float,
    pan: int,
    cam_y: int,
) -> None:
    if kind == "lamp":
        _draw_lamp(draw, width=width, ground_y=ground_y, t=t, pan=pan, cam_y=cam_y)
        return
    px = int(width * 0.16) + pan
    py = ground_y + cam_y
    if kind == "buoy":
        draw.ellipse((px - 14, py - 46, px + 14, py - 10), fill=(188, 72, 64))
        draw.rectangle((px - 4, py - 10, px + 4, py + 8), fill=(220, 216, 200))
        return
    if kind == "crate":
        draw.rectangle((px - 22, py - 28, px + 22, py + 6), fill=(120, 84, 48))
        draw.line((px - 22, py - 12, px + 22, py - 12), fill=(88, 60, 32), width=2)
        return
    draw.polygon([(px, py - 70), (px + 28, py), (px - 28, py)], fill=(36, 72, 48))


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
    action: str = "idle",
    expression: str = "neutral",
    gaze: int = 0,
) -> None:
    chosen = str(action or "idle")
    gait = grounded_walk(t) if chosen == "walk" else None
    bob = int(gait["bob"]) if gait else (2 if chosen == "talk" else 0)
    if chosen == "react":
        bob -= 2
    lean = int(5 * facing) if chosen in {"gesture", "talk"} else (int(-4 * facing) if chosen == "react" else 0)
    if chosen == "walk" and gait:
        lean += int(3 * gait["arm"])
    body_top = cy - int(scale * 1.55) + bob
    body_bot = cy + int(scale * 0.15) + bob
    x0 = cx - scale + lean
    x1 = cx + scale + lean
    draw.ellipse((x0, body_top, x1, body_bot), fill=color)
    head_r = int(scale * 0.58)
    hx = cx + lean + int(gaze)
    hy = body_top - int(head_r * 0.15)
    draw.ellipse((hx - head_r, hy - head_r, hx + head_r, hy + head_r), fill=color)
    eye_y = hy - int(head_r * 0.15)
    blink_period = 3.6 if expression == "alert" else 4.4
    blink = 1 if (t * 1.7 + (0.9 if chosen == "listen" else 0)) % blink_period > 0.14 else 0.12
    brow = -2 if expression == "concern" else (2 if expression == "bright" else 0)
    for side in (-1, 1):
        ex = hx + int(side * head_r * 0.32) + int(gaze * 0.3)
        er = max(2, int(head_r * 0.16))
        draw.ellipse((ex - er, eye_y - int(er * blink), ex + er, eye_y + int(er * blink)), fill=(250, 248, 242))
        draw.ellipse((ex - 2, eye_y - 2 + brow, ex + 2, eye_y + 2 + brow), fill=(20, 18, 16))
    mouth_h = max(2, int(head_r * 0.22 * (0.25 + mouth)))
    if chosen == "listen":
        mouth_h = max(2, int(mouth_h * 0.45))
    my = hy + int(head_r * 0.28)
    draw.ellipse((hx - int(head_r * 0.28), my, hx + int(head_r * 0.28), my + mouth_h), fill=(40, 24, 28))
    arm_y = cy - int(scale * 0.7) + bob
    gesture = 1.05 if chosen in {"gesture", "talk"} or interacting else (0.55 if chosen == "listen" else 0.7)
    arm_wave = gait["arm"] if gait else (0.35 * math.sin(t * 5.2) if chosen in {"gesture", "talk"} else 0.0)
    draw.line((cx + lean, arm_y, cx + lean + facing * int(scale * gesture), arm_y + int(16 * arm_wave)), fill=color, width=max(4, scale // 5))
    draw.line((cx + lean, arm_y, cx + lean - facing * int(scale * 0.55), arm_y + int(10 * -arm_wave)), fill=color, width=max(4, scale // 5))
    foot_y = body_bot + int(scale * 0.35)
    left_dx = int(gait["left_dx"]) if gait else 0
    right_dx = int(gait["right_dx"]) if gait else 0
    draw.line((cx + lean - int(scale * 0.25), body_bot, cx + lean - int(scale * 0.4) + left_dx, foot_y), fill=color, width=max(5, scale // 4))
    draw.line((cx + lean + int(scale * 0.25), body_bot, cx + lean + int(scale * 0.4) + right_dx, foot_y), fill=color, width=max(5, scale // 4))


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
    shot: dict[str, Any] | None = None,
) -> Image.Image:
    env_name = str((shot or {}).get("environment") or "")
    env = ENVIRONMENTS.get(env_name) or {}
    sky_a, sky_b = env.get("sky") or palette
    kind = str((shot or {}).get("kind") or "medium")
    beat = str((shot or {}).get("story_beat") or "")
    start = float((shot or {}).get("start") or 0.0)
    end = float((shot or {}).get("end") or duration)
    local = max(0.0, float(t) - start)
    progress = ease_in_out(local / max(0.2, end - start))
    drift = 0.35 + 0.45 * progress
    image = Image.new("RGB", (width, height), _blend(sky_a, sky_b, drift))
    draw = ImageDraw.Draw(image)
    speaker_i = (shot or {}).get("speaker_index")
    if speaker_i is None:
        speaker_i = speaker_index_for_caption(caption, list(characters or []))
    target_bias = 0
    if kind in {"close", "medium"} and speaker_i is not None:
        target_bias = int((float(speaker_i) - 2.5) * 10)
    pan = int(16 * (progress - 0.5) + target_bias * 0.35) if kind != "reaction" else int(6 * (progress - 0.5))
    cam_y = int(-6 * progress) if kind == "close" else int(4 * (progress - 0.5))
    cast, extras = visible_cast(characters)
    n = max(1, len(cast))
    caption_speaker = speaker_index_for_caption(caption, cast) if speaker_i is None else speaker_i
    draw_cast = list(cast)
    draw_indices = list(range(n))
    if kind == "close" and caption_speaker is not None:
        neighbor = (shot or {}).get("listener_index")
        draw_indices = [caption_speaker] + ([int(neighbor)] if neighbor is not None and neighbor != caption_speaker else [])
        draw_cast = [cast[i] for i in draw_indices if 0 <= i < n]
    elif kind == "reaction":
        listener = (shot or {}).get("listener_index")
        if listener is None and caption_speaker is not None and n > 1:
            listener = (int(caption_speaker) + 1) % n
        if listener is not None and 0 <= int(listener) < n:
            draw_indices = [int(listener)]
            draw_cast = [cast[int(listener)]]
    relative = [_number_height(character.get("relative_height"), 1.0) for character in draw_cast]
    shown = max(1, len(draw_cast))
    margin = max(14, width // 36)
    usable = max(40, width - margin * 2 - 4)
    title_font = _font(max(15, min(28, height // 22)))
    shot_font = _font(max(12, height // 30))
    extras_font = _font(max(12, height // 32))
    cap_font = _font(max(13, min(24, height // 24)))
    cta_font = _font(max(12, min(20, height // 28)))
    title_rows = 2 if height >= 320 else 1
    shot_rows = 2 if height >= 400 else 1
    cap_rows = 2 if height >= 320 else 1
    cta_rows = 2 if height >= 400 else 1
    title_lines = wrap_text_to_width(draw, title, title_font, usable, title_rows)
    kind_label = f"{kind} · {beat}" if beat else kind
    shot_lines = wrap_text_to_width(
        draw,
        f"Shot {shot_index + 1}/{shot_count} · {kind_label} · original puppet keyframes",
        shot_font,
        usable,
        shot_rows,
    )
    extras_line = extras_overlay_text(extras, width=width)
    extras_lines = wrap_text_to_width(draw, extras_line, extras_font, usable, 1) if extras_line else []
    title_h = text_line_step(draw, title_font, minimum=max(18, height // 28))
    shot_h = text_line_step(draw, shot_font, minimum=max(16, height // 32))
    extras_h = text_line_step(draw, extras_font, minimum=max(16, height // 36))
    bar_h = 10 + len(title_lines) * title_h + len(shot_lines) * shot_h + len(extras_lines) * extras_h + 10
    bar_h = max(bar_h, min(64, max(24, height // 8)))
    cap_lines = wrap_text_to_width(draw, caption, cap_font, usable, cap_rows)
    cta_lines = wrap_text_to_width(draw, cta, cta_font, usable, cta_rows) if cta else []
    cap_line_h = text_line_step(draw, cap_font, minimum=max(18, height // 30))
    cap_h = 10 + (len(cap_lines) + len(cta_lines)) * cap_line_h + 8
    cap_top = max(bar_h + 8, height - cap_h)
    caption_bar = height - cap_top
    bar_h, caption_bar = clamp_overlay_bars(height, bar_h, caption_bar)
    cap_top = height - caption_bar
    slots = safe_cast_slots(shown, width=width, height=height, title_bar=bar_h, caption_bar=caption_bar, relative_heights=relative)
    sun_x = int(width * (0.18 + 0.55 * progress)) + pan
    sun_y = int(height * (0.16 if kind != "close" else 0.12)) + cam_y
    sun_r = max(16, min(width, height) // (12 if kind == "wide" else 16))
    draw.ellipse((sun_x - sun_r, sun_y - sun_r, sun_x + sun_r, sun_y + sun_r), fill=(244, 213, 141))
    ground_y = int(height * (0.78 if kind == "close" else 0.72)) + cam_y
    ground = env.get("ground") or _blend(sky_a, (42, 38, 34), 0.55)
    draw.rectangle((0, ground_y, width, height), fill=ground)
    tree_count = 3 if kind == "close" else 5
    for i in range(tree_count):
        bx = int((i * width / max(1, tree_count) + pan * 0.25 + shot_index * 28) % (width + 80)) - 40
        draw.polygon(
            [(bx, ground_y), (bx + 36, ground_y - 70 - (i % 3) * 12), (bx + 72, ground_y)],
            fill=_blend(sky_b, (30, 48, 40), 0.4),
        )
    for local_i, character in enumerate(draw_cast):
        color = _rgb(character.get("color"), (80, 120, 160))
        slot = slots[local_i]
        source_index = draw_indices[local_i] if local_i < len(draw_indices) else local_i
        # Keep bodies in their lanes. Background may pan; overlapping travel is refused.
        cx = int(slot["cx"])
        cy = int(slot["cy"])
        scale = int(slot["scale"])
        facing = 1 if (caption_speaker is not None and source_index < caption_speaker) else -1
        speaking = caption_speaker == source_index if caption_speaker is not None else source_index == shot_index % n
        action = "talk" if speaking else str((shot or {}).get("action") or "idle")
        if not speaking and kind == "reaction":
            action = "react"
        elif not speaking and kind == "wide":
            action = "walk"
        elif not speaking and speaking is False:
            action = "listen" if caption_speaker is not None else action
        gaze = 0
        if caption_speaker is not None and source_index != caption_speaker:
            gaze = 4 if source_index < caption_speaker else -4
        expression = "bright" if speaking else ("concern" if action == "react" else "alert" if action == "listen" else "neutral")
        _draw_character(
            draw,
            cx=cx,
            cy=cy,
            scale=scale,
            color=color,
            t=t + source_index * 0.19,
            mouth=mouth if speaking else mouth * 0.12,
            facing=facing,
            interacting=speaking and shown >= 2,
            action=action,
            expression=expression,
            gaze=gaze,
        )
        name = str(character.get("name") or f"Cast {source_index + 1}")[:16]
        name_y = min(height - caption_bar - 14, cy + int(scale * 0.52))
        draw.text((max(8, cx - scale), name_y), name, fill=(250, 248, 242), font=_font(max(11, height // 34)))
    prop = str(env.get("prop") or "")
    if prop:
        _draw_prop(draw, kind=prop, width=width, ground_y=ground_y, t=t, pan=pan, cam_y=cam_y)
    elif re.search(r"\blamp\b", title, flags=re.IGNORECASE):
        _draw_lamp(draw, width=width, ground_y=ground_y, t=t, pan=pan, cam_y=cam_y)
    draw.rectangle((0, 0, width, bar_h), fill=(16, 14, 12))
    y = 8
    for line in title_lines:
        if y + title_h > bar_h:
            break
        draw.text((margin, y), line, fill=(250, 248, 242), font=title_font)
        y += title_h
    for line in shot_lines:
        if y + shot_h > bar_h:
            break
        draw.text((margin, y), line, fill=(230, 220, 200), font=shot_font)
        y += shot_h
    for line in extras_lines:
        if y + extras_h > bar_h:
            break
        draw.text((margin, y), line, fill=(244, 213, 141), font=extras_font)
        y += extras_h
    draw.rectangle((0, cap_top, width, height), fill=(16, 14, 12))
    y = cap_top + 6
    for line in cap_lines:
        if y + cap_line_h > height:
            break
        draw.text((margin, y), line, fill=(250, 248, 242), font=cap_font)
        y += cap_line_h
    for line in cta_lines:
        if y + cap_line_h > height:
            break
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
    shot_plan: list[dict[str, Any]] | None = None,
    word_timing: list[dict[str, Any]] | None = None,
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
    plan = list(shot_plan) if shot_plan else build_shot_plan(duration=duration, captions=captions, characters=characters, title=title)
    shots = max(1, len(plan) or _shot_count(duration))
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
    rms_series = _rms_mouth_series(audio_path, fps=rate, frame_count=frames)
    used_word_timing = False
    with log_path.open("wb") as log_handle:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_handle)
        assert proc.stdin is not None
        try:
            for index in range(frames):
                t = index / rate
                current = shot_at(plan, t) or {}
                shot_index = max(0, int(current.get("index") or 1) - 1)
                span = max(0.2, float(current.get("end") or duration) - float(current.get("start") or 0.0))
                local = t - float(current.get("start") or 0.0)
                fade = 1.0
                edge = min(0.28, span * 0.16)
                if local < edge:
                    fade = local / edge
                elif local > span - edge:
                    fade = max(0.0, (span - local) / edge)
                # Never deliver a full-black frame at shot or chapter opens.
                fade = max(0.58, min(1.0, fade))
                speaking = bool(str(current.get("caption") or _caption_at(captions, t, "")).strip())
                fallback_mouth = rms_series[index] if rms_series and index < len(rms_series) else (
                    (0.35 + 0.65 * abs(math.sin(t * 17.0))) if speaking else 0.08 + 0.08 * abs(math.sin(t * 3.0))
                )
                mouth, timed_mouth = mouth_from_word_timing(t, word_timing, fallback_mouth)
                used_word_timing = used_word_timing or timed_mouth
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
                    shot=current,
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
            "phoneme_accurate": bool(used_word_timing),
            "mouth_cues": "owner_word_timing" if used_word_timing else (
                "rms_energy" if rms_series else "timed_caption_windows_and_oscillation"
            ),
            "illustrated_original": True,
            "paid_provider_charges": False,
            "shot_count": shots,
            "shot_plan": plan,
            "singing": "BLOCKED",
            "true_lip_sync": False,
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
    word_timing: list[dict[str, Any]] | None = None,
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
                speaking = any(cap_start <= t < cap_end and str(_text or "").strip() for cap_start, cap_end, _text in captions)
                if envelope is not None:
                    energy = envelope[index] if index < len(envelope) else 0.0
                    fallback_mouth = (0.22 + 0.78 * energy) if speaking else 0.06 + 0.12 * energy
                else:
                    fallback_mouth = (0.35 + 0.65 * abs(math.sin(t * 17.0))) if speaking else 0.08 + 0.08 * abs(math.sin(t * 3.0))
                mouth, _timed_mouth = mouth_from_word_timing(t, word_timing, fallback_mouth)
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
            "phoneme_accurate": bool(word_timing),
            "true_lip_sync": False,
            "mouth_cues": (
                "owner_word_timing"
                if word_timing
                else (
                    "caption_windows_and_local_rms_approximate"
                    if envelope is not None
                    else "timed_caption_windows_and_oscillation"
                )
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
    word_timing: list[dict[str, Any]] | None = None,
    shot_plan: list[dict[str, Any]] | None = None,
    reaction_pauses: dict[int, float] | None = None,
) -> dict[str, Any]:
    work.mkdir(parents=True, exist_ok=True)
    for character in characters or []:
        assigned = character.get("image_path") or character.get("asset_path")
        if assigned and not Path(str(assigned)).is_file():
            from app.core.nova.creative_studio.director import DirectorError

            name = str(character.get("name") or "Character").strip() or "Character"
            raise DirectorError(
                "ASSET_MISSING",
                f"{name} assigned artwork is missing. No generic substitute was drawn.",
                http_status=409,
            )
    score = work / "score.wav"
    if imported_audio is not None and imported_audio.is_file():
        score = ensure_pcm_wav(imported_audio, work / "imported-score.wav")
    else:
        write_score_wav(score, seconds=seconds, mood=mood, genre=genre)
    timed = insert_reaction_pauses(
        timed_speech_cues(list(captions or []), list(dialogue or []), seconds, characters=characters),
        after=reaction_pauses,
    )
    generated = build_shot_plan(
        duration=seconds,
        captions=timed,
        characters=characters,
        title=title,
    )
    plan = overlay_shot_edits(shot_plan, generated) if shot_plan else generated
    speech = {"ok": False}
    if imported_narration is not None and imported_narration.is_file():
        narration = ensure_pcm_wav(imported_narration, work / "imported-narration.wav")
        speech = {
            "ok": True,
            "path": str(narration),
            "narration": True,
            "engine": "imported_audio",
            "voice_kind": "imported_recorded",
            "singing": False,
        }
    elif not skip_speech:
        speech = speak_timed_cues(timed, work / "speech.wav", seconds=seconds, characters=characters)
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
        encoded["lip_sync"] = False
        encoded["phoneme_accurate"] = False
        encoded["caption_source"] = "timed_speech_cues"
        encoded["voice_kind"] = voice_kind_label(speech)
        encoded["timed_cues"] = [{"start": start, "end": end, "text": text} for start, end, text in timed]
        encoded["shot_plan"] = plan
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
            caption_fallback=(timed[0][2] if timed else title),
            captions=timed,
            characters=characters,
            audio_path=audio,
            cta=cta,
            fps=fps,
            imported_still=imported_still,
            imported_background=imported_background,
            imported_characters=imported_characters,
            character_rig=character_rig,
            beat_times=beats,
            word_timing=word_timing,
        )
        encoded["narration"] = bool(speech.get("narration"))
        encoded["narration_engine"] = speech.get("engine") or ("imported_audio" if imported_audio is not None else None)
        encoded["audio_mix"] = "imported_track" if imported_audio is not None else ("ducked_score_plus_speech" if speech.get("ok") else "original_score_only")
        encoded["quality_class"] = "user_imported"
        encoded["render_mode"] = "imported_still_composite"
        encoded["dialogue_lines"] = list(dialogue)
        encoded["genuine_photoreal_motion"] = False
        encoded["lip_sync"] = False
        encoded["phoneme_accurate"] = bool(word_timing)
        encoded["true_lip_sync"] = False
        encoded["caption_source"] = "timed_speech_cues"
        encoded["missing_capability"] = None if speech.get("ok") or skip_speech else (speech.get("missing_capability") or speech.get("reason") or "local_tts_unavailable")
        encoded["voice_kind"] = voice_kind_label(speech)
        encoded["mouth_cues"] = "owner_word_timing" if word_timing else (encoded.get("mouth_cues") or "timed_caption_windows_and_oscillation")
        encoded["timed_cues"] = [{"start": start, "end": end, "text": text} for start, end, text in timed]
        encoded["shot_plan"] = plan
        return encoded
    encoded = encode_motion_video(
        output=output,
        seconds=seconds,
        width=width,
        height=height,
        palette=palette,
        title=title,
        characters=characters,
        captions=timed,
        audio_path=audio,
        cta=cta,
        fps=fps,
        replace=True,
        shot_plan=plan,
        word_timing=word_timing,
    )
    encoded["narration"] = bool(speech.get("narration"))
    encoded["narration_engine"] = speech.get("engine")
    encoded["audio_mix"] = "ducked_score_plus_speech" if speech.get("ok") else "original_score_only"
    encoded["dialogue_lines"] = list(dialogue)
    encoded["quality_class"] = quality_class
    encoded["lip_sync"] = False
    encoded["phoneme_accurate"] = bool(word_timing)
    encoded["true_lip_sync"] = False
    encoded["singing"] = "BLOCKED"
    encoded["caption_source"] = "timed_speech_cues"
    encoded["shot_plan"] = plan
    encoded["missing_capability"] = None if speech.get("ok") or skip_speech else (speech.get("missing_capability") or speech.get("reason") or "local_tts_unavailable")
    encoded["speech_ok"] = bool(speech.get("ok"))
    encoded["voice_kind"] = voice_kind_label(speech)
    encoded["timed_cues"] = [{"start": start, "end": end, "text": text} for start, end, text in timed]
    encoded["shot_plan"] = plan
    if word_timing:
        encoded["mouth_cues"] = "owner_word_timing"
        encoded["voice_kind"] = (encoded.get("voice_kind") or "imported_recorded") + "; visemes from owner word timing, not live alignment"
    return encoded
