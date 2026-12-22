"""Scene composition, camera, captions, mix, encode, and validation."""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from commercial.production.assets import LOGO, PRODUCT_ORDER, PRODUCTS, load_screen
from commercial.production.phonemes import dialogue_timeline, viseme_at
from commercial.production.presenter import PRESENTER_ID, draw_presenter
from commercial.production.tools import ensure_tool_path

WIDTH = 720
HEIGHT = 1280
FPS = 24
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


class ComposeError(RuntimeError):
    pass


def _font(size: int) -> ImageFont.ImageFont:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


# Top regions keep the product name and primary controls large enough to read
# after the tall page capture is placed on the commercial stage.
READABLE_TOP = {
    "personal": 980,
    "business": 980,
    "growth": 820,
    "operations": 760,
    "work": 720,
    "studio": 860,
}


def _fit(image: Image.Image, size: tuple[int, int], product: str) -> Image.Image:
    target_w, target_h = size
    top = min(image.size[1], READABLE_TOP.get(product, 800))
    source = image.crop((0, 0, image.size[0], top))
    scale = target_w / source.size[0]
    resized = source.resize((target_w, max(1, int(source.size[1] * scale))), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", size, (8, 16, 28))
    canvas.paste(resized.crop((0, 0, target_w, min(target_h, resized.size[1]))), (0, 0))
    return canvas


def wrap_caption(text: str, width: int = 28) -> list[str]:
    words = str(text or "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if len(trial) <= width:
            current = trial
            continue
        if current:
            lines.append(current)
        current = word
    if current:
        lines.append(current)
    return lines[:3] or [""]


def active_line(lines: list[dict], moment: float) -> dict:
    current = lines[0]
    for line in lines:
        if float(line["start"]) <= moment:
            current = line
        else:
            break
    return current


def product_for_moment(lines: list[dict], moment: float) -> str:
    line = active_line(lines, moment)
    product = str(line.get("product") or "")
    if product in PRODUCTS:
        return product
    index = min(len(PRODUCT_ORDER) - 1, int(moment / 30.0 * len(PRODUCT_ORDER)))
    return PRODUCT_ORDER[index]


def render_stage_frame(
    lines: list[dict],
    moment: float,
    duration: float,
    size: tuple[int, int],
    *,
    style_label: str,
    style: str = "realistic_human",
    require_presenter: bool = False,
) -> Image.Image:
    from commercial.production.stage import (
        draw_caption,
        draw_closing_brand,
        draw_display,
        draw_platform,
        fitted_display_height,
        load_presenter_image,
        paste_presenter,
        presenter_hold,
        studio_background,
    )

    width, height = size
    frame = studio_background(size)
    product = product_for_moment(lines, moment)
    display_left = int(width * 0.05)
    display_right = int(width * 0.95)
    display_top = int(height * 0.055)
    display_bottom = min(int(height * 0.60), display_top + fitted_display_height(product, display_right - display_left))
    display = (display_left, display_top, display_right, display_bottom)
    platform_top = display[3] + int(height * 0.02)
    draw_platform(frame, top=platform_top)
    draw_display(frame, product, display)
    if require_presenter:
        try:
            paste_presenter(frame, load_presenter_image(style, moment), platform_top)
        except (OSError, RuntimeError, FileNotFoundError) as exc:
            raise ComposeError(str(exc)) from exc
    else:
        presenter_hold(frame, style_label, top=platform_top + int(height * 0.06))
    line = active_line(lines, moment)
    if moment >= duration - 3.2:
        draw_closing_brand(frame)
    else:
        draw_caption(frame, str(line.get("text") or ""))
    return frame


def render_frame(
    lines: list[dict],
    timelines: dict[str, list],
    moment: float,
    duration: float,
    size: tuple[int, int],
    style: str = "internal_avery",
) -> Image.Image:
    if style != "internal_avery":
        from commercial.production.styles import STYLES

        return render_stage_frame(
            lines,
            moment,
            duration,
            size,
            style_label=STYLES[style]["label"],
            style=style,
            require_presenter=True,
        )
    width, height = size
    scale = width / WIDTH
    frame = Image.new("RGB", size, (10, 22, 38))
    draw = ImageDraw.Draw(frame)
    draw.rectangle((0, int(height * 0.72), width, height), fill=(16, 32, 48))
    product = product_for_moment(lines, moment)
    screen = _fit(load_screen(product), (int(340 * scale), int(560 * scale)), product)
    panel_x = int(width * 0.48)
    panel_y = int(height * 0.08)
    frame.paste(screen, (panel_x, panel_y))
    draw.rectangle((panel_x - 4, panel_y - 28, panel_x + screen.size[0] + 4, panel_y + screen.size[1] + 4), outline=(120, 196, 220), width=3)
    draw.text((panel_x, panel_y - 26), PRODUCTS[product]["title"], fill=(232, 244, 250), font=_font(max(12, int(18 * scale))))

    line = active_line(lines, moment)
    speaking = float(line["start"]) <= moment <= float(line["start"]) + float(line["duration"])
    viseme = viseme_at(timelines.get(line["name"], []), moment) if speaking else "closed"
    closing = moment >= duration - 3.2
    gesture = "wave" if moment < 1.6 or closing else "present"
    expression = "smile" if closing or moment < 1.6 else "emphasis"
    walk_x = int(width * 0.24 + math_walk(moment) * 16 * scale)
    draw_presenter(
        frame,
        moment=moment,
        origin=(walk_x, int(height * 0.58)),
        viseme=viseme,
        expression=expression,
        gesture=gesture,
        scale=1.35 * scale,
    )

    caption_lines = wrap_caption(str(line.get("text") or ""))
    draw.rectangle((int(24 * scale), int(height * 0.78), width - int(24 * scale), int(height * 0.90)), fill=(6, 12, 22))
    caption_font = _font(max(14, int(22 * scale)))
    for index, caption_line in enumerate(caption_lines):
        draw.text((int(36 * scale), int(height * (0.795 + index * 0.032))), caption_line, fill=(255, 255, 255), font=caption_font)

    if closing:
        logo = Image.open(LOGO).convert("RGBA")
        logo.thumbnail((int(220 * scale), int(80 * scale)), Image.Resampling.LANCZOS)
        frame.paste(logo, ((width - logo.size[0]) // 2, int(height * 0.90)), logo)
        draw.text((int(width * 0.28), int(height * 0.955)), "getamicor.com", fill=(180, 230, 245), font=_font(max(14, int(22 * scale))))
    return apply_camera(frame, moment, duration)


def math_walk(moment: float) -> float:
    import math

    return math.sin(moment * 0.7)


def apply_camera(frame: Image.Image, moment: float, duration: float) -> Image.Image:
    width, height = frame.size
    progress = 0.0 if duration <= 0 else min(1.0, moment / duration)
    zoom = 1.0 + 0.05 * progress
    crop_w = max(2, int(width / zoom))
    crop_h = max(2, int(height / zoom))
    left = int((width - crop_w) * (0.35 + 0.3 * progress))
    top = int((height - crop_h) * 0.45)
    cropped = frame.crop((left, top, left + crop_w, top + crop_h))
    return cropped.resize((width, height), Image.Resampling.LANCZOS)


def mix_narration(lines: list[dict], voice_dir: Path, dest: Path, duration: float) -> None:
    sample_rate = 48000
    total = int(duration * sample_rate)
    mix = np.zeros(total, dtype=np.int16)
    for line in lines:
        path = voice_dir / f"{line['name']}.wav"
        with wave.open(str(path), "rb") as handle:
            if handle.getnchannels() != 1 or handle.getframerate() != sample_rate:
                raise ComposeError(f"{path.name} must be 48 kHz mono")
            samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
        start = int(float(line["start"]) * sample_rate)
        end = start + len(samples)
        if start >= total or end > total:
            raise ComposeError(f"{line['name']} narration extends past the commercial")
        mix[start:end] = samples
    peak = int(np.max(np.abs(mix.astype(np.int32)))) if mix.size else 0
    if peak > 0:
        target = int(0.89 * 32767)
        if peak > target:
            mix = (mix.astype(np.int32) * target // peak).astype(np.int16)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(mix.tobytes())


def encode_commercial(frames, audio: Path, dest: Path, fps: int, size: tuple[int, int]) -> None:
    ensure_tool_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    width, height = size
    command = [
        "ffmpeg",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-i",
        str(audio),
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        "-movflags",
        "+faststart",
        str(dest),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert process.stdin is not None
    try:
        wrote = False
        for frame in frames:
            wrote = True
            process.stdin.write(frame.convert("RGB").tobytes())
        if not wrote:
            raise ComposeError("commercial render produced no frames")
        process.stdin.close()
        stderr = process.stderr.read() if process.stderr else b""
        code = process.wait(timeout=180)
    except Exception:
        process.kill()
        raise
    if code != 0:
        raise ComposeError(stderr.decode("utf-8", "replace")[-800:])


def validate_commercial(path: Path, *, duration: float, products: list[str]) -> dict:
    if not path.is_file() or path.stat().st_size <= 0:
        raise ComposeError("commercial file is missing")
    ensure_tool_path()
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name", "-of", "json", str(path)],
        text=True,
    )
    payload = json.loads(probe)
    streams = payload.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    measured = float((payload.get("format") or {}).get("duration") or 0)
    if video is None or video.get("codec_name") != "h264":
        raise ComposeError("commercial video is not H.264")
    if audio is None or audio.get("codec_name") != "aac":
        raise ComposeError("commercial audio is not AAC")
    if abs(measured - duration) > 1.25:
        raise ComposeError(f"commercial duration {measured:.2f}s is outside the target")
    if sorted(products) != sorted(PRODUCT_ORDER):
        raise ComposeError("commercial did not include all six products")
    return {"duration_seconds": measured, "video_codec": "h264", "audio_codec": "aac", "products": products}


def build_timelines(lines: list[dict]) -> dict[str, list]:
    return {
        line["name"]: dialogue_timeline(str(line.get("spoken") or line["text"]), float(line["start"]), float(line["duration"]))
        for line in lines
    }


def presenter_id() -> str:
    return PRESENTER_ID
