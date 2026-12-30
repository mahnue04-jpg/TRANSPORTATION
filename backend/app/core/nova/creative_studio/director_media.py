"""Local original illustrated media helpers for Director V2.

PIL artwork and ffmpeg assembly only. No paid providers, no private media,
no Magical Forest Adventure assets, no copyrighted reconstruction.
"""

from __future__ import annotations

import array
import hashlib
import json
import math
import shutil
import struct
import subprocess
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from app.core.nova.creative_studio.director_protect import assert_fixture_is_original
from app.core.nova.creative_studio.soundtrack import SoundtrackError, write_original_score, write_synthetic_tone_wav

FONT_PATH = Path(__file__).resolve().parent / "fonts" / "DejaVuSans.ttf"
MAX_SCORE_SECONDS = 120.0
SEAM_REPAIR_VERSION = 2
AUDIO_MIX_VERSION = 2


class DirectorMediaError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _ffmpeg() -> str:
    from app.core.nova.creative_studio.soundtrack import _ffmpeg as soundtrack_ffmpeg

    return soundtrack_ffmpeg()


def _ffprobe() -> str | None:
    return shutil.which("ffprobe")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_font(size: int) -> ImageFont.ImageFont:
    if FONT_PATH.is_file():
        return ImageFont.truetype(str(FONT_PATH), size=size)
    return ImageFont.load_default()


def draw_original_scene(
    path: Path,
    *,
    width: int,
    height: int,
    palette: tuple[tuple[int, int, int], tuple[int, int, int]],
    title: str,
    subtitle: str,
    characters: list[dict[str, Any]] | None = None,
    badge: str = "",
) -> Path:
    assert_fixture_is_original(title, subtitle, badge, json.dumps(characters or []))
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (width, height), palette[0])
    draw = ImageDraw.Draw(image)
    for y in range(height):
        mix = y / max(1, height - 1)
        color = tuple(int(palette[0][i] * (1 - mix) + palette[1][i] * mix) for i in range(3))
        draw.line((0, y, width, y), fill=color)
    # Original geometric set pieces — not traced from private artwork.
    draw.ellipse((width * 0.62, -height * 0.12, width * 1.05, height * 0.38), fill=(255, 236, 180))
    draw.rectangle((0, int(height * 0.72), width, height), fill=(52, 48, 42))
    for index, character in enumerate(characters or []):
        cx = int(width * (0.22 + 0.28 * (index % 3)))
        cy = int(height * (0.58 if height >= width else 0.62))
        radius = int(min(width, height) * 0.11)
        fill = tuple(int(v) for v in character.get("color") or (80, 120, 160))
        draw.ellipse((cx - radius, cy - int(radius * 1.6), cx + radius, cy + int(radius * 0.2)), fill=fill)
        draw.ellipse((cx - int(radius * 0.55), cy - int(radius * 2.15), cx + int(radius * 0.55), cy - int(radius * 1.05)), fill=fill)
        name = str(character.get("name") or f"Cast {index + 1}")
        draw.text((cx - radius, cy + int(radius * 0.25)), name[:18], fill=(250, 248, 242), font=load_font(max(14, height // 28)))
    title_font = load_font(max(22, min(width, height) // 16))
    sub_font = load_font(max(16, min(width, height) // 24))
    draw.rectangle((24, 24, width - 24, 24 + max(90, height // 7)), fill=(20, 18, 16, 40)[:3])
    draw.text((36, 32), title[:48], fill=(250, 248, 242), font=title_font)
    draw.text((36, 32 + max(36, height // 18)), subtitle[:64], fill=(230, 220, 200), font=sub_font)
    if badge:
        draw.text((36, height - 48), badge[:40], fill=(250, 248, 242), font=sub_font)
    image.save(path, format="PNG")
    return path


def burn_caption(image_path: Path, output: Path, caption: str, *, cta: str = "") -> Path:
    assert_fixture_is_original(caption, cta)
    image = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(image)
    width, height = image.size
    font = load_font(max(18, height // 22))
    box_top = int(height * 0.78)
    draw.rectangle((0, box_top, width, height), fill=(16, 14, 12))
    draw.text((24, box_top + 10), caption[:90], fill=(250, 248, 242), font=font)
    if cta:
        draw.text((24, box_top + 10 + max(28, height // 20)), cta[:70], fill=(244, 213, 141), font=load_font(max(16, height // 26)))
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="JPEG", quality=92)
    return output


def write_score_wav(path: Path, *, seconds: float, mood: str = "bright", genre: str = "cinematic") -> dict[str, Any]:
    """Write an original score, concatenating 120s beds when duration exceeds the studio max."""
    duration = float(seconds)
    if not math.isfinite(duration) or duration <= 0:
        raise DirectorMediaError("DURATION_INVALID", "Audio duration must be a positive finite number.")
    path.parent.mkdir(parents=True, exist_ok=True)
    remaining = duration
    parts: list[Path] = []
    index = 0
    while remaining > 0.01:
        chunk = min(MAX_SCORE_SECONDS, remaining)
        piece = path.parent / f"{path.stem}-part-{index:02d}.wav"
        try:
            write_original_score(piece, seconds=chunk, mood=mood, genre=genre)
        except SoundtrackError as exc:
            raise DirectorMediaError(exc.code, exc.message) from exc
        parts.append(piece)
        remaining -= chunk
        index += 1
    if len(parts) == 1:
        shutil.copyfile(parts[0], path)
    else:
        concat_wav(parts, path)
    return {
        "ok": True,
        "output_wav": str(path),
        "duration_seconds": duration,
        "original_music_generated": True,
        "sample_library_used": False,
        "paid_provider_charges": False,
        "concatenated_parts": len(parts),
    }


def concat_wav(parts: list[Path], output: Path) -> Path:
    if not parts:
        raise DirectorMediaError("AUDIO_REQUIRED", "No WAV parts to concatenate.")
    frames = bytearray()
    channels = width = rate = None
    for part in parts:
        with wave.open(str(part), "rb") as handle:
            if channels is None:
                channels, width, rate = handle.getnchannels(), handle.getsampwidth(), handle.getframerate()
            elif (handle.getnchannels(), handle.getsampwidth(), handle.getframerate()) != (channels, width, rate):
                raise DirectorMediaError("AUDIO_MISMATCH", "WAV parts must share channel, sample width, and rate.")
            frames.extend(handle.readframes(handle.getnframes()))
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), "wb") as handle:
        handle.setnchannels(channels or 1)
        handle.setsampwidth(width or 2)
        handle.setframerate(rate or 24000)
        handle.writeframes(bytes(frames))
    return output


def write_speech_placeholder_wav(path: Path, *, seconds: float, frequency: float = 196.0) -> Path:
    """Audible original placeholder speech bed. Not a cloned or licensed voice."""
    return write_synthetic_tone_wav(path, seconds=seconds, frequency=frequency, amplitude=0.12)


def probe_media(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise DirectorMediaError("MEDIA_MISSING", f"Media file is missing: {path.name}")
    probe = _ffprobe()
    payload: dict[str, Any] = {
        "path": str(path),
        "name": path.name,
        "size_bytes": path.stat().st_size,
        "sha256": sha256_file(path),
    }
    if not probe:
        payload["probe"] = "ffprobe_unavailable"
        return payload
    result = subprocess.run(
        [
            probe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        raise DirectorMediaError("PROBE_FAILED", result.stderr.strip() or "ffprobe failed")
    data = json.loads(result.stdout or "{}")
    streams = data.get("streams") or []
    video = next((row for row in streams if row.get("codec_type") == "video"), None)
    audio = next((row for row in streams if row.get("codec_type") == "audio"), None)
    payload.update(
        {
            "duration_seconds": float((data.get("format") or {}).get("duration") or 0.0),
            "format_name": (data.get("format") or {}).get("format_name"),
            "video": {
                "codec": (video or {}).get("codec_name"),
                "width": (video or {}).get("width"),
                "height": (video or {}).get("height"),
                "avg_frame_rate": (video or {}).get("avg_frame_rate"),
                "duration": float((video or {}).get("duration") or 0.0),
                "nb_frames": (video or {}).get("nb_frames"),
            }
            if video
            else None,
            "audio": {
                "codec": (audio or {}).get("codec_name"),
                "channels": (audio or {}).get("channels"),
                "sample_rate": (audio or {}).get("sample_rate"),
                "duration": float((audio or {}).get("duration") or 0.0),
            }
            if audio
            else None,
        }
    )
    return payload


def encode_still_video(
    *,
    image_path: Path,
    audio_path: Path | None,
    output: Path,
    seconds: float,
    width: int,
    height: int,
    fps: int = 12,
    replace: bool = False,
) -> dict[str, Any]:
    if output.exists():
        if replace:
            output.unlink()
        else:
            raise DirectorMediaError("EXPORT_EXISTS", "Director exports are immutable; use a new output path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    duration = float(seconds)
    if not math.isfinite(duration) or duration <= 0:
        raise DirectorMediaError("DURATION_INVALID", "Video duration must be positive.")
    ffmpeg = _ffmpeg()
    cmd = [
        ffmpeg,
        "-y",
        "-loop",
        "1",
        "-framerate",
        str(fps),
        "-i",
        str(image_path),
    ]
    if audio_path is not None:
        cmd.extend(["-i", str(audio_path)])
    cmd.extend(
        [
            "-t",
            f"{duration:.3f}",
            "-vf",
            (
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps},format=yuv420p"
            ),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    )
    if audio_path is not None:
        cmd.extend(["-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k", "-shortest"])
    else:
        cmd.extend(["-an"])
    cmd.append(str(output))
    result = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=max(90, int(duration) + 60))
    if result.returncode != 0 or not output.is_file():
        raise DirectorMediaError("ENCODE_FAILED", (result.stderr or "ffmpeg encode failed")[-800:])
    probe = probe_media(output)
    probe.update(
        {
            "ok": True,
            "render_mode": "ffmpeg_still_with_optional_audio",
            "genuine_photoreal_motion": False,
            "lip_sync": False,
            "preview_only": False,
            "illustrated_original": True,
            "paid_provider_charges": False,
        }
    )
    return probe


def concat_videos(parts: list[Path], output: Path, *, work: Path, replace: bool = False) -> dict[str, Any]:
    if output.exists():
        if replace:
            output.unlink()
        else:
            raise DirectorMediaError("EXPORT_EXISTS", "Director exports are immutable; use a new output path.")
    if not parts:
        raise DirectorMediaError("SEGMENTS_REQUIRED", "Long-form join needs at least one verified segment.")
    for part in parts:
        if not part.is_file() or part.stat().st_size < 32:
            raise DirectorMediaError("SEGMENT_CORRUPT", f"Missing or corrupt segment: {part.name}")
    work.mkdir(parents=True, exist_ok=True)
    listing = work / "concat.txt"
    listing.write_text("".join(f"file '{part.resolve()}'\n" for part in parts), encoding="utf-8")
    ffmpeg = _ffmpeg()
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-c",
            "copy",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if result.returncode != 0 or not output.is_file():
        # Re-encode join when stream copy fails.
        result = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(output),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=300,
        )
    if result.returncode != 0 or not output.is_file():
        raise DirectorMediaError("JOIN_FAILED", (result.stderr or "ffmpeg concat failed")[-800:])
    return probe_media(output)


def _keyframe_times(path: Path) -> list[float]:
    ffprobe = _ffprobe()
    if not ffprobe:
        return []
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-skip_frame",
            "nokey",
            "-select_streams",
            "v",
            "-show_entries",
            "frame=pts_time",
            "-of",
            "csv=p=0",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=60,
    )
    times: list[float] = []
    for line in result.stdout.splitlines():
        token = line.strip().split(",")[0].strip()
        if not token:
            continue
        try:
            times.append(float(token))
        except ValueError:
            continue
    return times


def _stream_fps(path: Path) -> int:
    """Read the part's own frame rate. Never assume 8 fps for short movie chapters."""
    try:
        video = (probe_media(path).get("video") or {}) if path.is_file() else {}
    except DirectorMediaError:
        video = {}
    raw = str(video.get("avg_frame_rate") or "").strip()
    fps = 0.0
    if "/" in raw:
        num, den = raw.split("/", 1)
        try:
            denom = float(den)
            fps = float(num) / denom if denom else 0.0
        except ValueError:
            fps = 0.0
    elif raw:
        try:
            fps = float(raw)
        except ValueError:
            fps = 0.0
    if not math.isfinite(fps) or fps < 1:
        return 8
    return max(6, min(12, int(round(fps))))


def _video_track_timescale(path: Path) -> int:
    """Keep a rewritten GOP on the source chapter clock so concat cannot stretch time."""
    ffprobe = _ffprobe()
    if not ffprobe or not path.is_file():
        return 10240
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=time_base",
            "-of",
            "csv=p=0",
            str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    raw = (result.stdout or "").strip().split(",")[0].strip()
    if "/" in raw:
        numerator, denominator = raw.split("/", 1)
        try:
            if float(numerator) == 1.0:
                scale = int(float(denominator))
                if scale > 0:
                    return scale
        except ValueError:
            pass
    return 10240


def _opening_frame_is_black(path: Path, work: Path) -> bool:
    """True only when the chapter opens on a full-black frame."""
    frame = work / f"{path.stem}-open-check.png"
    result = subprocess.run(
        [_ffmpeg(), "-y", "-i", str(path), "-frames:v", "1", str(frame)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0 or not frame.is_file():
        return False
    image = Image.open(frame).convert("RGB")
    pixels = list(image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata())
    if not pixels:
        return False
    dark = sum(1 for red, green, blue in pixels if red < 12 and green < 12 and blue < 12)
    return (dark / len(pixels)) >= 0.98


def repair_chapter_open_seams(parts: list[Path], output: Path, *, work: Path, replace: bool = False) -> dict[str, Any]:
    """Replace a later chapter's opening full-black frame with a hold of the next live frame.

    Re-encodes only the opening GOP of chapters after the first. Audio is copied
    on the same clock so duration stays aligned. Not a full long-form re-render.
    Live openers stay untouched. The rewritten GOP keeps the source timescale so
    the joined MP4 stays on the planned duration.
    """
    if len(parts) < 2:
        return concat_videos(parts, output, work=work, replace=replace)
    ffmpeg = _ffmpeg()
    work.mkdir(parents=True, exist_ok=True)
    repaired: list[Path] = []
    for index, part in enumerate(parts):
        if index == 0 or not _opening_frame_is_black(part, work):
            repaired.append(part)
            continue
        fps = _stream_fps(part)
        frame_dur = 1.0 / float(fps)
        keys = _keyframe_times(part)
        gop_end = keys[1] if len(keys) > 1 else 1.0
        if gop_end <= frame_dur:
            repaired.append(part)
            continue
        timescale = _video_track_timescale(part)
        head = work / f"open-{index:02d}.mp4"
        tail = work / f"rest-{index:02d}.mp4"
        joined_part = work / f"repaired-{index:02d}.mp4"
        head_run = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-i",
                str(part),
                "-filter_complex",
                f"[0:v]select='gte(n,1)',setpts=PTS-STARTPTS,tpad=start_mode=clone:start_duration={frame_dur:.3f}[v]",
                "-map",
                "[v]",
                "-map",
                "0:a?",
                "-t",
                f"{gop_end:.3f}",
                "-r",
                str(fps),
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-g",
                str(fps),
                "-keyint_min",
                str(fps),
                "-video_track_timescale",
                str(timescale),
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-b:a",
                "128k",
                str(head),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if head_run.returncode != 0 or not head.is_file():
            raise DirectorMediaError("SEAM_REPAIR_FAILED", (head_run.stderr or "opening GOP rewrite failed")[-800:])
        tail_run = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-ss",
                f"{gop_end:.3f}",
                "-i",
                str(part),
                "-c",
                "copy",
                str(tail),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if tail_run.returncode != 0 or not tail.is_file():
            raise DirectorMediaError("SEAM_REPAIR_FAILED", (tail_run.stderr or "chapter tail copy failed")[-800:])
        concat_videos([head, tail], joined_part, work=work / f"join-{index:02d}", replace=True)
        original_seconds = float(probe_media(part).get("duration_seconds") or 0.0)
        repaired_seconds = float(probe_media(joined_part).get("duration_seconds") or 0.0)
        if original_seconds <= 0 or abs(repaired_seconds - original_seconds) > 0.35:
            raise DirectorMediaError(
                "SEAM_REPAIR_DURATION",
                f"{part.name} seam repair changed duration from {original_seconds} to {repaired_seconds}.",
            )
        repaired.append(joined_part)
    joined = concat_videos(repaired, output, work=work / "final", replace=replace)
    planned = sum(float(probe_media(part).get("duration_seconds") or 0.0) for part in parts)
    actual = float(joined.get("duration_seconds") or 0.0)
    if planned > 0 and abs(actual - planned) > 0.75:
        raise DirectorMediaError(
            "JOIN_DURATION",
            f"Joined duration {actual} drifted from chapter total {planned}.",
        )
    return joined


def ensure_pcm_wav(source: Path, output: Path, *, sample_rate: int = 24000) -> Path:
    """Decode imported audio to a PCM WAV the mixer can measure. ffmpeg only."""
    if not source.is_file():
        raise DirectorMediaError("AUDIO_REQUIRED", "Original score WAV is required.")
    if source.suffix.lower() == ".wav":
        try:
            with wave.open(str(source), "rb") as handle:
                if handle.getsampwidth() == 2 and handle.getnframes() > 0:
                    return source
        except wave.Error:
            pass
    output.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg()
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            "-ar",
            str(int(sample_rate)),
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if result.returncode != 0 or not output.is_file():
        raise DirectorMediaError("AUDIO_PAD_FAILED", (result.stderr or "ffmpeg audio decode failed")[-400:])
    return output


def wav_duration_seconds(path: Path) -> float:
    """Measured WAV clock from the file itself. Never a hardcoded program length."""
    if not path.is_file():
        return 0.0
    with wave.open(str(path), "rb") as handle:
        rate = float(handle.getframerate() or 0.0)
        frames = float(handle.getnframes() or 0.0)
    if rate <= 0.0:
        return 0.0
    return frames / rate


def fit_wav_duration(source: Path, output: Path, *, seconds: float) -> Path:
    """Pad or trim a WAV to an exact local duration. No paid provider."""
    duration = float(seconds)
    output.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg()
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source),
            "-af",
            f"apad=whole_dur={duration:.3f}",
            "-t",
            f"{duration:.3f}",
            "-ar",
            "24000",
            "-ac",
            "1",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if result.returncode != 0 or not output.is_file():
        raise DirectorMediaError("AUDIO_PAD_FAILED", (result.stderr or "ffmpeg pad failed")[-400:])
    return output


def loop_wav_duration(source: Path, output: Path, *, seconds: float) -> Path:
    """Repeat a short original bed so a chapter keeps audible score for its full clock."""
    duration = float(seconds)
    output.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg = _ffmpeg()
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-stream_loop",
            "-1",
            "-i",
            str(source),
            "-t",
            f"{duration:.3f}",
            "-ar",
            "24000",
            "-ac",
            "1",
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=max(90, int(duration) + 30),
    )
    if result.returncode != 0 or not output.is_file():
        raise DirectorMediaError("AUDIO_LOOP_FAILED", (result.stderr or "ffmpeg loop failed")[-400:])
    return output


def mix_score_and_speech(speech: Path, score: Path, output: Path) -> Path:
    """Duck original score under local speech for the measured score clock.

    Speech is padded to the score duration *before* asplit/sidechain so a shorter
    voice bed cannot truncate the musical tail. Isolated original files only.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    if not score.is_file():
        raise DirectorMediaError("AUDIO_REQUIRED", "Original score WAV is required.")
    program = wav_duration_seconds(score)
    if program <= 0.0:
        shutil.copyfile(score, output)
        return output
    if not speech.is_file() or speech.stat().st_size < 44:
        shutil.copyfile(score, output)
        return output
    ffmpeg = _ffmpeg()
    clock = f"{program:.6f}"
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(score),
            "-i",
            str(speech),
            "-filter_complex",
            (
                f"[1:a]aresample=24000,aformat=sample_fmts=s16:channel_layouts=mono,"
                f"apad=whole_dur={clock},atrim=0:{clock},asetpts=PTS-STARTPTS[sp];"
                f"[0:a]aresample=24000,aformat=sample_fmts=s16:channel_layouts=mono,"
                f"apad=whole_dur={clock},atrim=0:{clock},asetpts=PTS-STARTPTS[sc];"
                "[sp]asplit[voice][scan];"
                "[sc][scan]sidechaincompress=threshold=0.05:ratio=6:attack=20:release=180:makeup=2[ducked];"
                "[ducked][voice]amix=inputs=2:duration=first:dropout_transition=0,alimiter=limit=0.95[a]"
            ),
            "-map",
            "[a]",
            "-t",
            clock,
            str(output),
        ],
        check=False,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if result.returncode == 0 and output.is_file() and output.stat().st_size > 44:
        mixed_clock = wav_duration_seconds(output)
        if abs(mixed_clock - program) <= 0.12:
            return output
    return _mix_pcm_fallback(speech, score, output)


def _pcm_mono_s16(raw: bytes, *, channels: int, width: int, rate: int, target_rate: int) -> array.array:
    """Convert arbitrary PCM to mono s16 at the score sample rate. Zero-fill happens at mix time."""
    if width == 1:
        samples_u8 = list(raw)
        values = [int((sample - 128) * 256) for sample in samples_u8]
    elif width == 2:
        count = len(raw) // 2
        values = list(struct.unpack("<" + "h" * count, raw[: count * 2]))
    else:
        return array.array("h")
    ch = max(1, int(channels or 1))
    if ch > 1:
        values = [
            int(sum(values[index : index + ch]) / ch)
            for index in range(0, len(values) - ch + 1, ch)
        ]
    if rate != target_rate and rate > 0 and target_rate > 0 and values:
        src_len = len(values)
        dst_len = max(1, int(round(src_len * float(target_rate) / float(rate))))
        resampled: list[int] = []
        for index in range(dst_len):
            pos = index * (src_len - 1) / max(1, dst_len - 1)
            left = int(pos)
            right = min(src_len - 1, left + 1)
            frac = pos - left
            resampled.append(int(values[left] * (1.0 - frac) + values[right] * frac))
        values = resampled
    return array.array("h", (max(-32767, min(32767, int(sample))) for sample in values))


def _mix_pcm_fallback(speech: Path, score: Path, output: Path) -> Path:
    """Full score duration. Zero-fill missing voice. Duck only while voice is active."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(score), "rb") as handle:
        channels, width, rate = handle.getnchannels(), handle.getsampwidth(), handle.getframerate()
        music = handle.readframes(handle.getnframes())
    if width != 2:
        shutil.copyfile(score, output)
        return output
    music_arr = _pcm_mono_s16(music, channels=channels, width=width, rate=rate, target_rate=rate)
    voice_arr = array.array("h")
    if speech.is_file() and speech.stat().st_size >= 44:
        with wave.open(str(speech), "rb") as handle:
            voice_arr = _pcm_mono_s16(
                handle.readframes(handle.getnframes()),
                channels=handle.getnchannels(),
                width=handle.getsampwidth(),
                rate=handle.getframerate(),
                target_rate=rate,
            )
    n = len(music_arr)
    mixed = array.array("h")
    voice_len = len(voice_arr)
    for index in range(n):
        voice = voice_arr[index] if index < voice_len else 0
        music_sample = music_arr[index]
        duck = 0.22 if abs(voice) / 32768.0 > 0.04 else 1.0
        sample = int(music_sample * duck + voice * 0.92)
        mixed.append(max(-32767, min(32767, sample)))
    with wave.open(str(output), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(mixed.tobytes())
    return output


def wav_peak_ratio(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        frames = handle.readframes(handle.getnframes())
        width = handle.getsampwidth()
    if width != 2 or not frames:
        return 0.0
    count = len(frames) // 2
    samples = struct.unpack("<" + "h" * count, frames[: count * 2])
    peak = max(abs(sample) for sample in samples) if samples else 0
    return peak / 32767.0


def write_srt(path: Path, lines: list[tuple[float, float, str]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    chunks = []
    for index, (start, end, text) in enumerate(lines, start=1):
        assert_fixture_is_original(text)
        chunks.append(f"{index}\n{_ts(start)} --> {_ts(end)}\n{text}\n")
    path.write_text("\n".join(chunks), encoding="utf-8")
    return path


def _ts(seconds: float) -> str:
    total = max(0.0, float(seconds))
    hours = int(total // 3600)
    minutes = int((total % 3600) // 60)
    secs = total % 60
    return f"{hours:02d}:{minutes:02d}:{secs:06.3f}".replace(".", ",")


def write_zip(output: Path, files: dict[str, Path], *, replace: bool = False) -> dict[str, Any]:
    import zipfile

    if output.exists():
        if replace:
            output.unlink()
        else:
            raise DirectorMediaError("EXPORT_EXISTS", "Director exports are immutable; use a new output path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, source in files.items():
            if not source.is_file():
                raise DirectorMediaError("PACKAGE_MISSING", f"Package member missing: {name}")
            archive.write(source, arcname=name)
    return {"ok": True, "path": str(output), "sha256": sha256_file(output), "size_bytes": output.stat().st_size, "members": sorted(files)}
