"""CPU talking-cartoon renderer from original layered 2D art.

This is not photoreal image-to-video and not photoreal lip sync. Mouth shapes
follow timed visemes from the narration. No paid provider is called.
"""

from __future__ import annotations

import math
import subprocess
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

FPS = 12
VISEMES = ("rest", "closed", "narrow", "open", "round", "wide")

SCENE_SCRIPTS = {
    15: [
        "Meet the studio cartoon. This scene is an office.",
        "The character speaks with timed mouth shapes.",
        "This ending is a separate stage scene.",
    ],
    30: [
        "The first scene opens in a bright office with a speaking cartoon.",
        "The second scene moves outside, and the gesture changes with the line.",
        "The third scene closes on a stage. This is layered cartoon animation, not a photograph.",
    ],
    60: [
        "Scene one starts in the office. The cartoon presenter introduces the story and keeps the mouth shapes timed to the words.",
        "Scene two moves to the street. The character gestures while the narration continues across the new background.",
        "Scene three returns indoors for the explanation. The mouth closes between phrases and opens on the spoken words.",
        "Scene four ends on the stage. This export is a talking cartoon, not photoreal image to video.",
    ],
}


class TalkingCartoonError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def viseme_for_token(token: str) -> str:
    raw = "".join(ch for ch in token.casefold() if ch.isalpha())
    if not raw:
        return "rest"
    if raw[0] in {"p", "b", "m"}:
        return "closed"
    if raw[0] in {"f", "v"}:
        return "narrow"
    if raw[0] in {"o", "u", "w", "q"} or "oo" in raw:
        return "round"
    if any(ch in raw for ch in "a"):
        return "wide"
    if any(ch in raw for ch in "ei"):
        return "open"
    return "narrow"


def _wav_duration_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        if rate <= 0:
            return 0.0
        return handle.getnframes() / float(rate)


def scene_plan(duration_seconds: int, spoken_seconds: float | None = None) -> list[dict[str, Any]]:
    if duration_seconds not in SCENE_SCRIPTS:
        raise TalkingCartoonError("DURATION_INVALID", "Talking cartoon duration must be 15, 30, or 60 seconds.")
    lines = SCENE_SCRIPTS[duration_seconds]
    spoken = float(duration_seconds if spoken_seconds is None else spoken_seconds)
    if spoken <= 0:
        spoken = float(duration_seconds)
    spoken = min(spoken, float(duration_seconds))
    weights = [max(1, len(str(line).split())) for line in lines]
    total = sum(weights)
    scenes = []
    cursor = 0.0
    for index, line in enumerate(lines):
        start = cursor
        if index == len(lines) - 1:
            end = float(duration_seconds)
        else:
            cursor = round(cursor + spoken * (weights[index] / total), 3)
            end = cursor
        scenes.append(
            {
                "index": index + 1,
                "start": round(start, 3),
                "end": round(end, 3),
                "script": line,
                "background": ("office", "street", "studio", "stage")[index % 4],
                "gesture": ("present", "point", "explain", "close")[index % 4],
            }
        )
    return scenes


def _draw_background(draw: ImageDraw.ImageDraw, name: str, width: int, height: int) -> None:
    if name == "street":
        draw.rectangle((0, 0, width, height), fill=(126, 184, 214))
        draw.rectangle((0, int(height * 0.62), width, height), fill=(92, 96, 104))
        draw.rectangle((40, int(height * 0.28), 220, int(height * 0.62)), fill=(214, 168, 112))
        draw.rectangle((width - 260, int(height * 0.22), width - 48, int(height * 0.62)), fill=(176, 92, 78))
    elif name == "studio":
        draw.rectangle((0, 0, width, height), fill=(46, 62, 84))
        draw.rectangle((0, int(height * 0.7), width, height), fill=(32, 42, 58))
        draw.ellipse((width * 0.18, 40, width * 0.82, 220), fill=(78, 104, 138))
    elif name == "stage":
        draw.rectangle((0, 0, width, height), fill=(62, 28, 48))
        draw.polygon([(0, height), (width * 0.2, height * 0.55), (width * 0.8, height * 0.55), (width, height)], fill=(120, 48, 72))
        draw.rectangle((0, int(height * 0.78), width, height), fill=(84, 36, 54))
    else:
        draw.rectangle((0, 0, width, height), fill=(232, 214, 186))
        draw.rectangle((0, int(height * 0.68), width, height), fill=(166, 124, 84))
        draw.rectangle((48, 70, 250, 250), fill=(120, 168, 196))
        draw.rectangle((width - 280, 90, width - 60, 280), fill=(96, 78, 64))


def _mouth(draw: ImageDraw.ImageDraw, cx: int, cy: int, viseme: str) -> None:
    if viseme == "closed":
        draw.line((cx - 16, cy, cx + 16, cy), fill=(92, 36, 42), width=4)
    elif viseme == "narrow":
        draw.ellipse((cx - 14, cy - 4, cx + 14, cy + 6), fill=(92, 36, 42))
    elif viseme == "round":
        draw.ellipse((cx - 10, cy - 12, cx + 10, cy + 12), fill=(72, 24, 32))
    elif viseme == "wide":
        draw.ellipse((cx - 20, cy - 10, cx + 20, cy + 12), fill=(72, 24, 32))
    elif viseme == "open":
        draw.ellipse((cx - 12, cy - 14, cx + 12, cy + 14), fill=(72, 24, 32))
    else:
        draw.arc((cx - 16, cy - 8, cx + 16, cy + 10), 20, 160, fill=(92, 36, 42), width=3)


def render_cartoon_frame(
    *,
    width: int,
    height: int,
    background: str,
    gesture: str,
    viseme: str,
    blink: bool,
) -> Image.Image:
    image = Image.new("RGB", (width, height), (20, 24, 32))
    draw = ImageDraw.Draw(image)
    _draw_background(draw, background, width, height)
    cx = width // 2
    base = int(height * 0.78)
    draw.ellipse((cx - 70, base - 210, cx + 70, base - 70), fill=(232, 188, 142))
    draw.pieslice((cx - 78, base - 230, cx + 78, base - 120), 180, 360, fill=(48, 36, 32))
    eye_y = base - 150
    if blink:
        draw.line((cx - 28, eye_y, cx - 10, eye_y), fill=(32, 28, 28), width=3)
        draw.line((cx + 10, eye_y, cx + 28, eye_y), fill=(32, 28, 28), width=3)
    else:
        draw.ellipse((cx - 30, eye_y - 8, cx - 12, eye_y + 8), fill=(32, 28, 28))
        draw.ellipse((cx + 12, eye_y - 8, cx + 30, eye_y + 8), fill=(32, 28, 28))
    _mouth(draw, cx, base - 112, viseme)
    draw.rectangle((cx - 46, base - 78, cx + 46, base + 40), fill=(46, 92, 140))
    arm_y = base - 40
    if gesture == "point":
        draw.line((cx + 40, arm_y, cx + 120, arm_y - 50), fill=(232, 188, 142), width=16)
    elif gesture == "explain":
        draw.line((cx - 40, arm_y, cx - 110, arm_y - 20), fill=(232, 188, 142), width=16)
        draw.line((cx + 40, arm_y, cx + 110, arm_y - 20), fill=(232, 188, 142), width=16)
    elif gesture == "close":
        draw.line((cx - 36, arm_y, cx - 70, arm_y + 50), fill=(232, 188, 142), width=16)
        draw.line((cx + 36, arm_y, cx + 70, arm_y + 50), fill=(232, 188, 142), width=16)
    else:
        draw.line((cx + 40, arm_y, cx + 108, arm_y + 10), fill=(232, 188, 142), width=16)
    draw.rectangle((cx - 28, base + 40, cx - 8, base + 120), fill=(36, 42, 54))
    draw.rectangle((cx + 8, base + 40, cx + 28, base + 120), fill=(36, 42, 54))
    return image


def _wav_rms(path: Path, frame_count: int) -> list[float]:
    with wave.open(str(path), "rb") as handle:
        rate = handle.getframerate()
        frames = handle.readframes(handle.getnframes())
        width = handle.getsampwidth()
    if width != 2:
        return [0.0] * frame_count
    samples = memoryview(frames).cast("h")
    out = []
    for index in range(frame_count):
        start = int(index * rate / FPS)
        end = int((index + 1) * rate / FPS)
        chunk = samples[start:end]
        if not chunk:
            out.append(0.0)
            continue
        mean = sum(int(sample) * int(sample) for sample in chunk) / len(chunk)
        out.append(min(1.0, math.sqrt(mean) / 8000.0))
    return out


def viseme_timeline(
    scenes: list[dict[str, Any]],
    *,
    frame_count: int,
    rms: list[float],
    spoken_seconds: float | None = None,
) -> list[str]:
    words: list[str] = []
    for scene in scenes:
        words.extend(str(scene["script"]).split())
    spoken = float(spoken_seconds) if spoken_seconds is not None else 0.0
    if spoken <= 0 and scenes:
        spoken = float(scenes[-1]["end"])
    timeline = []
    for index in range(frame_count):
        t = index / FPS
        energy = rms[index] if index < len(rms) else 0.0
        if energy < 0.05 or not words or spoken <= 0 or t >= spoken:
            timeline.append("rest")
            continue
        word = words[min(len(words) - 1, int((t / spoken) * len(words)))]
        timeline.append(viseme_for_token(word))
    return timeline


def synthesize_cartoon_narration(script: str, dest: Path) -> dict[str, Any]:
    """Free edge-tts narration. Commercial voice clearance stays AMBER."""
    import asyncio

    dest.parent.mkdir(parents=True, exist_ok=True)

    async def _synthesize() -> None:
        try:
            import edge_tts
        except ImportError as exc:
            raise TalkingCartoonError("NARRATION_ENGINE_MISSING", "edge-tts is not installed.") from exc
        communicate = edge_tts.Communicate(script, "en-US-JennyNeural", rate="+0%")
        await communicate.save(str(dest))

    try:
        asyncio.run(_synthesize())
    except TalkingCartoonError:
        raise
    except Exception as exc:
        raise TalkingCartoonError("NARRATION_FAILED", f"Cartoon narration failed: {exc}"[:300]) from exc
    wav = dest.with_suffix(".wav")
    converted = subprocess.run(
        ["ffmpeg", "-y", "-i", str(dest), "-ac", "1", "-ar", "24000", str(wav)],
        capture_output=True,
        text=True,
    )
    if converted.returncode != 0 or not wav.is_file():
        raise TalkingCartoonError("NARRATION_FAILED", "Cartoon narration could not be converted.")
    return {
        "engine": "edge-tts",
        "voice": "en-US-JennyNeural",
        "wav_path": str(wav),
        "paid_provider_charges": False,
        "license_status": "AMBER",
        "commercial_use": "edge-tts package license is LGPL-3.0-only AND MIT. Microsoft neural voice commercial redistribution stays AMBER.",
    }


def render_talking_cartoon(
    *,
    output: Path,
    duration_seconds: int,
    narration_wav: Path,
    width: int = 1280,
    height: int = 720,
    cancel_check: Any = None,
) -> dict[str, Any]:
    spoken = _wav_duration_seconds(narration_wav)
    scenes = scene_plan(duration_seconds, spoken_seconds=spoken)
    frame_count = duration_seconds * FPS
    rms = _wav_rms(narration_wav, frame_count)
    visemes = viseme_timeline(scenes, frame_count=frame_count, rms=rms, spoken_seconds=spoken)
    frame_dir = output.parent / f"{output.stem}-frames"
    frame_dir.mkdir(parents=True, exist_ok=True)
    try:
        for index in range(frame_count):
            if cancel_check and cancel_check():
                raise TalkingCartoonError("CANCELLED", "Talking cartoon cancelled.")
            t = index / FPS
            scene = next((row for row in scenes if row["start"] <= t < row["end"]), scenes[-1])
            frame = render_cartoon_frame(
                width=width,
                height=height,
                background=str(scene["background"]),
                gesture=str(scene["gesture"]),
                viseme=visemes[index],
                blink=index % 28 == 0,
            )
            frame.save(frame_dir / f"frame-{index:04d}.png")
        cmd = [
            "ffmpeg", "-y",
            "-framerate", str(FPS),
            "-i", str(frame_dir / "frame-%04d.png"),
            "-i", str(narration_wav),
            "-filter_complex", "[1:a]apad[a]",
            "-map", "0:v", "-map", "[a]",
            "-t", str(duration_seconds),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
            "-c:a", "aac",
            "-movflags", "+faststart",
            str(output),
        ]
        rendered = subprocess.run(cmd, capture_output=True, text=True)
        if rendered.returncode != 0 or not output.is_file():
            raise TalkingCartoonError("ENCODE_FAILED", "Talking cartoon could not be encoded.")
    finally:
        for frame in frame_dir.glob("*.png"):
            frame.unlink(missing_ok=True)
        try:
            frame_dir.rmdir()
        except OSError:
            pass
    used = sorted(set(visemes))
    return {
        "duration_seconds": duration_seconds,
        "fps": FPS,
        "frame_count": frame_count,
        "scene_count": len(scenes),
        "scenes": scenes,
        "visemes_used": used,
        "generation_class": "talking_cartoon_2d",
        "photoreal_image_to_video": False,
        "photoreal_lip_sync": False,
        "cartoon_viseme_animation": True,
        "genuine_animation": True,
        "paid_provider_charges": False,
    }
