"""Local short-drama render path — no paid LIVE providers.

Uses ``drama.parse_plan`` for cast/dialogue validation and character profile
continuity. Voices come from free ``edge-tts`` (not OpenAI). Motion is
illustrated local animation assembled with system/imageio ffmpeg.

Never claims provider lip-sync or paid Kling/fal/D-ID/Runway media.
"""

from __future__ import annotations

import asyncio
import json
import math
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.drama import parse_plan, srt_time, wrap_caption

EDGE_VOICE_MAP = {
    "alloy": "en-US-JennyNeural",
    "ash": "en-US-GuyNeural",
    "ballad": "en-GB-SoniaNeural",
    "coral": "en-US-AriaNeural",
    "echo": "en-US-DavisNeural",
    "fable": "en-GB-RyanNeural",
    "nova": "en-US-JennyNeural",
    "onyx": "en-US-ChristopherNeural",
    "sage": "en-US-EmmaNeural",
    "shimmer": "en-US-AriaNeural",
}

CHARACTER_COLORS = {
    0: {"skin": (198, 142, 104), "hair": (28, 18, 14), "suit": (210, 190, 160), "accent": (255, 220, 140)},
    1: {"skin": (170, 120, 90), "hair": (20, 16, 14), "suit": (36, 36, 44), "accent": (140, 180, 220)},
}


class LocalDramaError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _ffmpeg() -> str:
    path = subprocess.run(["which", "ffmpeg"], capture_output=True, text=True, check=False)
    if path.returncode == 0 and path.stdout.strip():
        return path.stdout.strip()
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as exc:  # pragma: no cover
        raise LocalDramaError("FFMPEG_UNAVAILABLE", f"Local ffmpeg unavailable: {exc}") from exc


def _run(cmd: list[str], *, timeout: int = 180) -> None:
    run = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    if run.returncode != 0:
        detail = (run.stderr or run.stdout or "ffmpeg failed").strip().splitlines()
        raise LocalDramaError("FFMPEG_FAILED", (detail[-1] if detail else "ffmpeg failed")[:400])


def save_character_profiles(plan: dict[str, Any], dest: Path) -> Path:
    """Persist reusable cast profiles for later episodes."""
    profiles = {
        "schema": "nova_local_drama_character_profiles_v1",
        "setting_seed": plan["setting"],
        "characters": [
            {
                "name": row["name"],
                "description": row["description"],
                "voice": row["voice"],
                "edge_voice": EDGE_VOICE_MAP.get(row["voice"], "en-US-JennyNeural"),
                "palette_index": index,
            }
            for index, row in enumerate(plan["characters"])
        ],
        "paid_provider_charges": False,
        "render_mode": "local_drama_illustrated",
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(profiles, indent=2) + "\n", encoding="utf-8")
    return dest


def load_character_profiles(path: Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "nova_local_drama_character_profiles_v1":
        raise LocalDramaError("INVALID_PROFILES", "Character profile file is not a Nova local drama profile.")
    if not isinstance(data.get("characters"), list) or len(data["characters"]) != 2:
        raise LocalDramaError("INVALID_PROFILES", "Expected exactly two reusable characters.")
    return data


def plan_from_profiles(profiles: dict[str, Any], *, setting: str, dialogue: str) -> dict[str, Any]:
    """Build a drama plan that reuses saved character names/voices/descriptions."""
    payload = {
        "setting": setting,
        "characters": [
            {"name": c["name"], "description": c["description"], "voice": c["voice"]}
            for c in profiles["characters"]
        ],
        "dialogue": dialogue,
    }
    return parse_plan(payload)


async def _edge_tts_line(text: str, voice: str, dest: Path) -> None:
    import edge_tts

    await edge_tts.Communicate(text, voice).save(str(dest))


def _espeak_line(text: str, dest_wav: Path, *, male: bool) -> None:
    import shutil

    binary = shutil.which("espeak-ng") or shutil.which("espeak")
    if not binary:
        raise LocalDramaError("LOCAL_VOICE_FAILED", "espeak-ng unavailable for local drama voice fallback.")
    voice = "en-gb" if male else "en-us"
    pitch = "35" if male else "55"
    run = subprocess.run(
        [binary, "-w", str(dest_wav), "-s", "150", "-p", pitch, "-v", voice, text[:1800]],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if run.returncode != 0 or not dest_wav.is_file() or dest_wav.stat().st_size < 44:
        raise LocalDramaError("LOCAL_VOICE_FAILED", (run.stderr or "espeak failed")[:400])


def synthesize_line_audio(text: str, studio_voice: str, dest: Path) -> dict[str, Any]:
    edge_voice = EDGE_VOICE_MAP.get(studio_voice, "en-US-JennyNeural")
    dest.parent.mkdir(parents=True, exist_ok=True)
    male = studio_voice in {"ash", "echo", "fable", "onyx"}
    candidates = [edge_voice]
    for alt in ("en-US-JennyNeural", "en-US-GuyNeural", "en-US-AriaNeural", "en-US-ChristopherNeural"):
        if alt not in candidates:
            candidates.append(alt)
    last_error: Exception | None = None
    for candidate in candidates:
        try:
            asyncio.run(_edge_tts_line(text, candidate, dest))
            if dest.is_file() and dest.stat().st_size >= 200:
                return {
                    "engine": "edge-tts",
                    "studio_voice": studio_voice,
                    "edge_voice": candidate,
                    "paid_provider_charges": False,
                }
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            dest.unlink(missing_ok=True)
    wav = dest.with_suffix(".wav")
    _espeak_line(text, wav, male=male)
    # Convert for callers that open dest as mp3/generic audio via ffmpeg.
    _run([_ffmpeg(), "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-q:a", "6", str(dest)])
    return {
        "engine": "espeak-ng",
        "studio_voice": studio_voice,
        "edge_voice": edge_voice,
        "fallback_from": type(last_error).__name__ if last_error else None,
        "paid_provider_charges": False,
    }


def _draw_dialogue_frame(
    *,
    width: int,
    height: int,
    t: float,
    duration: float,
    speaker: str,
    listener: str,
    caption: str,
    speaker_index: int,
    setting_label: str,
    camera_angle: str = "two_shot",
):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (width, height), (18, 22, 38))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        blend = y / max(1, height - 1)
        draw.line(
            [(0, y), (width, y)],
            fill=(int(18 + 20 * blend), int(22 + 18 * blend), int(38 + 30 * blend)),
        )
    # Soft lobby lights
    draw.ellipse((width * 0.55, -40, width * 1.15, height * 0.35), fill=(48, 42, 28))
    draw.rectangle((0, int(height * 0.72), width, height), fill=(30, 28, 40))

    phase = t * math.pi * 2 / 0.55
    bob = abs(math.sin(phase)) * 14
    sway = int(10 * math.sin(t * 1.7))
    # Local camera grammar: two-shot, speaker close-up, listener reaction.
    # Still local procedural — not photoreal performance.
    if camera_angle == "speaker_closeup":
        speaker_x = int(width * 0.52 + sway * 0.4)
        listener_x = None
        scale_speaker, scale_listener = 1.35, 1.0
    elif camera_angle == "listener_reaction":
        speaker_x = None
        listener_x = int(width * 0.48 - sway * 0.3)
        scale_speaker, scale_listener = 1.0, 1.25
    else:
        speaker_x = int(width * (0.35 if speaker_index == 0 else 0.65) + sway)
        listener_x = int(width * (0.65 if speaker_index == 0 else 0.35) - sway * 0.6)
        scale_speaker, scale_listener = 1.0, 1.0
    # Subtle camera-pan feel via moving light wash
    draw.ellipse(
        (width * 0.45 + sway * 2, -50, width * 1.2 + sway * 2, height * 0.38),
        fill=(56, 48, 30),
    )

    def draw_person(cx: int, colors: dict, talking: bool, scale: float = 1.0) -> None:
        base_y = int(height * 0.78 - (bob if talking else bob * 0.35))
        skin, hair, suit = colors["skin"], colors["hair"], colors["suit"]
        s = max(0.85, min(1.5, scale))
        hip = (cx, base_y - int(150 * s))
        stride = math.sin(phase) if talking else math.sin(phase * 0.5) * 0.35
        left_foot = (cx - int(18 * s) - int(16 * stride), base_y)
        right_foot = (cx + int(18 * s) + int(16 * stride), base_y)
        draw.line([hip, (cx - int(18 * s), base_y - int(40 * s)), left_foot], fill=suit, width=max(10, int(14 * s)))
        draw.line([hip, (cx + int(18 * s), base_y - int(40 * s)), right_foot], fill=suit, width=max(10, int(14 * s)))
        draw.rounded_rectangle(
            (cx - int(40 * s), base_y - int(280 * s), cx + int(40 * s), base_y - int(150 * s)),
            radius=max(14, int(22 * s)),
            fill=suit,
        )
        head = (cx, base_y - int(320 * s))
        hr = int(32 * s)
        draw.ellipse((head[0] - hr, head[1] - int(38 * s), head[0] + hr, head[1] + int(34 * s)), fill=skin)
        draw.ellipse((head[0] - int(36 * s), head[1] - int(50 * s), head[0] + int(36 * s), head[1] - int(4 * s)), fill=hair)
        # Eyes + brow reaction
        eye_y = head[1] - int(6 * s)
        draw.ellipse((head[0] - int(14 * s), eye_y - int(5 * s), head[0] - int(4 * s), eye_y + int(5 * s)), fill=(30, 24, 20))
        draw.ellipse((head[0] + int(4 * s), eye_y - int(5 * s), head[0] + int(14 * s), eye_y + int(5 * s)), fill=(30, 24, 20))
        if not talking:
            # Listening reaction: slight brow raise / head tilt cue via accent arc
            draw.arc(
                (head[0] - int(18 * s), head[1] - int(28 * s), head[0] + int(18 * s), head[1] - int(8 * s)),
                start=200,
                end=340,
                fill=colors.get("accent", (200, 200, 210)),
                width=2,
            )
        mouth_open = 4 + int(12 * abs(math.sin(t * 12))) if talking else 2
        draw.ellipse(
            (head[0] - int(10 * s), head[1] + int(10 * s), head[0] + int(10 * s), head[1] + int(10 * s) + mouth_open),
            fill=(90, 40, 50),
        )
        if talking:
            hand = (cx + int(55 * s), base_y - int(240 * s) - int(18 * abs(math.sin(phase))))
            draw.line([(cx + int(20 * s), base_y - int(250 * s)), hand], fill=suit, width=max(8, int(12 * s)))
            draw.ellipse((hand[0] - int(10 * s), hand[1] - int(10 * s), hand[0] + int(10 * s), hand[1] + int(10 * s)), fill=skin)

    if speaker_x is not None:
        draw_person(speaker_x, CHARACTER_COLORS[speaker_index % 2], True, scale_speaker)
    if listener_x is not None:
        draw_person(listener_x, CHARACTER_COLORS[(speaker_index + 1) % 2], False, scale_listener)

    font_path = Path(__file__).parent / "fonts" / "DejaVuSans.ttf"
    try:
        title = ImageFont.truetype(str(font_path), 22) if font_path.is_file() else ImageFont.load_default()
        body = ImageFont.truetype(str(font_path), 18) if font_path.is_file() else ImageFont.load_default()
    except Exception:
        title = ImageFont.load_default()
        body = ImageFont.load_default()
    draw.text((20, 18), "LOCAL DRAMA — procedural / not provider cinematic", font=body, fill=(255, 210, 128))
    draw.text((20, 46), setting_label[:54], font=title, fill=(255, 255, 255))
    angle_label = {
        "two_shot": "two-shot",
        "speaker_closeup": "speaker close-up",
        "listener_reaction": "listener reaction",
    }.get(camera_angle, camera_angle)
    draw.text(
        (20, 78),
        f"{speaker} speaking · {listener} listens · {angle_label}",
        font=body,
        fill=(200, 220, 255),
    )

    caption_lines = wrap_caption(caption, body, width - 48)
    box_top = height - 40 - 28 * max(1, len(caption_lines))
    draw.rounded_rectangle((12, box_top, width - 12, height - 16), radius=10, fill=(8, 12, 22))
    y = box_top + 10
    for line in caption_lines:
        draw.text((24, y), line, font=body, fill=(255, 255, 255))
        y += 26
    return image


def render_local_drama_episode(
    *,
    plan: dict[str, Any],
    output_mp4: Path,
    profiles_path: Path | None = None,
    width: int = 720,
    height: int = 1280,
    fps: int = 12,
    episode_label: str = "pilot",
) -> dict[str, Any]:
    """Render one illustrated dialogue episode with local voices."""
    if profiles_path is not None:
        save_character_profiles(plan, profiles_path)

    ffmpeg = _ffmpeg()
    output_mp4 = Path(output_mp4)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    cast = {row["name"]: index for index, row in enumerate(plan["characters"])}
    timeline: list[dict[str, Any]] = []
    captions: list[str] = []
    offset = 0.0

    with tempfile.TemporaryDirectory(prefix="nova-local-drama-") as tmp_name:
        tmp = Path(tmp_name)
        segments: list[Path] = []
        for index, line in enumerate(plan["lines"], 1):
            audio_mp3 = tmp / f"{index}.mp3"
            voice_meta = synthesize_line_audio(line["text"], line["voice"], audio_mp3)
            wav = tmp / f"{index}.wav"
            _run([ffmpeg, "-y", "-i", str(audio_mp3), "-ar", "24000", "-ac", "1", str(wav)])
            with wave.open(str(wav)) as recording:
                duration = recording.getnframes() / recording.getframerate() + 0.35
            duration = max(2.2, min(duration, 8.0))
            speaker = line["speaker"]
            listener = next(name for name in cast if name != speaker)
            frames = max(int(duration * fps), 2)
            frame_dir = tmp / f"frames-{index}"
            frame_dir.mkdir()
            for frame_i in range(frames):
                t = frame_i / fps
                # Cycle camera angles mid-line for TV-style coverage (local only).
                progress = t / max(0.1, duration)
                if progress < 0.28:
                    camera_angle = "two_shot"
                elif progress < 0.62:
                    camera_angle = "speaker_closeup"
                elif progress < 0.82:
                    camera_angle = "listener_reaction"
                else:
                    camera_angle = "two_shot"
                img = _draw_dialogue_frame(
                    width=width,
                    height=height,
                    t=t,
                    duration=duration,
                    speaker=speaker,
                    listener=listener,
                    caption=f"{speaker}: {line['text']}",
                    speaker_index=cast[speaker],
                    setting_label=plan["setting"],
                    camera_angle=camera_angle,
                )
                img.save(frame_dir / f"{frame_i:05d}.jpg", quality=78)
                img.close()
            silent = tmp / f"{index}-silent.mp4"
            _run(
                [
                    ffmpeg,
                    "-y",
                    "-framerate",
                    str(fps),
                    "-i",
                    str(frame_dir / "%05d.jpg"),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-pix_fmt",
                    "yuv420p",
                    "-t",
                    f"{duration:.3f}",
                    "-an",
                    str(silent),
                ]
            )
            segment = tmp / f"{index}.mp4"
            _run(
                [
                    ffmpeg,
                    "-y",
                    "-i",
                    str(silent),
                    "-i",
                    str(wav),
                    "-filter_complex",
                    f"[1:a]apad=pad_dur=0.25,atrim=0:{duration:.3f}[a]",
                    "-map",
                    "0:v:0",
                    "-map",
                    "[a]",
                    "-c:v",
                    "copy",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "128k",
                    "-shortest",
                    "-movflags",
                    "+faststart",
                    str(segment),
                ]
            )
            segments.append(segment)
            caption = f"{speaker}: {line['text']}"
            captions.append(f"{index}\n{srt_time(offset)} --> {srt_time(offset + duration)}\n{caption}\n")
            timeline.append(
                {
                    "speaker": speaker,
                    "text": line["text"],
                    "start": round(offset, 3),
                    "end": round(offset + duration, 3),
                    "voice_meta": voice_meta,
                }
            )
            offset += duration

        manifest = tmp / "segments.txt"
        manifest.write_text("".join(f"file '{path}'\n" for path in segments), encoding="utf-8")
        staged = tmp / "joined.mp4"
        _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(manifest), "-c", "copy", str(staged)])
        # End card credits
        credit = tmp / "credits.png"
        from PIL import Image, ImageDraw, ImageFont

        card = Image.new("RGB", (width, height), (8, 10, 18))
        draw = ImageDraw.Draw(card)
        font_path = Path(__file__).parent / "fonts" / "DejaVuSans.ttf"
        font = ImageFont.truetype(str(font_path), 28) if font_path.is_file() else ImageFont.load_default()
        draw.text((40, height // 2 - 40), f"Episode: {episode_label}", fill=(255, 255, 255), font=font)
        draw.text((40, height // 2), "Local synthetic drama — not paid provider media", fill=(255, 210, 128), font=font)
        card.save(credit)
        credit_clip = tmp / "credits.mp4"
        _run(
            [
                ffmpeg,
                "-y",
                "-loop",
                "1",
                "-i",
                str(credit),
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=24000:cl=mono",
                "-t",
                "2.5",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(credit_clip),
            ]
        )
        final_list = tmp / "final.txt"
        final_list.write_text(f"file '{staged}'\nfile '{credit_clip}'\n", encoding="utf-8")
        _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(final_list), "-c", "copy", "-movflags", "+faststart", str(output_mp4)])

    srt_path = output_mp4.with_suffix(".srt")
    srt_path.write_text("\n".join(captions), encoding="utf-8")
    if not output_mp4.is_file() or output_mp4.stat().st_size < 1024:
        raise LocalDramaError("RENDER_EMPTY", "Local drama MP4 was empty.")
    return {
        "status": "GENERATED",
        "path": str(output_mp4),
        "subtitle_path": str(srt_path),
        "duration_seconds": round(offset + 2.5, 3),
        "timeline": timeline,
        "render_mode": "local_drama_illustrated",
        "production_quality_class": "local_procedural",
        "realistic_human_performance": False,
        "provider_cinematic": False,
        "quality_state": "PREVIEW_ONLY",
        "paid_provider_charges": False,
        "lip_sync_verified": False,
        "episode_label": episode_label,
        "character_names": [c["name"] for c in plan["characters"]],
        "profiles_path": str(profiles_path) if profiles_path else None,
        "camera_coverage": ["two_shot", "speaker_closeup", "listener_reaction"],
        "honesty_label": "LOCAL_SYNTHETIC — illustrated dialogue motion with angle cutaways; not Kling/fal/D-ID/Runway",
    }
