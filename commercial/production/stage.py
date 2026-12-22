"""Professional presentation stage for AMICOR product commercials.

The layout follows the approved Crystal presentation concept: a lit studio,
a raised platform, and product displays. Displays are larger than that earlier
layout so the product screens stay readable. No presenter likeness is drawn here.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from commercial.production.assets import LOGO, PRODUCTS, load_screen

WIDTH = 720
HEIGHT = 1280
FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/macos/Inter-Bold.ttf",
    "/usr/share/fonts/truetype/macos/Inter-SemiBold.ttf",
    "/usr/share/fonts/truetype/macos/Inter-Regular.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)

# Readable top regions of the authentic captures, scaled onto the large display.
READABLE_TOP = {
    "personal": 980,
    "business": 980,
    "growth": 820,
    "operations": 760,
    "work": 720,
    "studio": 860,
}


def font(size: int, *, bold: bool = True) -> ImageFont.ImageFont:
    candidates = FONT_CANDIDATES if bold else (
        "/usr/share/fonts/truetype/macos/Inter-Regular.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        *FONT_CANDIDATES,
    )
    for path in candidates:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def studio_background(size: tuple[int, int]) -> Image.Image:
    width, height = size
    yy, xx = np.mgrid[0:height, 0:width]
    nx = xx / max(1, width - 1)
    ny = yy / max(1, height - 1)
    light = np.clip(1.15 - ((nx - 0.28) ** 2) * 1.4 - ((ny - 0.18) ** 2) * 1.8, 0.15, 1.0)
    red = (8 + 22 * light).astype(np.uint8)
    green = (16 + 34 * light).astype(np.uint8)
    blue = (28 + 52 * light).astype(np.uint8)
    return Image.fromarray(np.dstack([red, green, blue]), "RGB")


def fitted_display_height(product: str, width: int) -> int:
    image = load_screen(product)
    top = min(image.size[1], READABLE_TOP.get(product, 800))
    return max(1, int(top * (width / image.size[0])))


def fit_product(product: str, size: tuple[int, int]) -> Image.Image:
    image = load_screen(product)
    target_w, target_h = size
    top = min(image.size[1], READABLE_TOP.get(product, 800))
    source = image.crop((0, 0, image.size[0], top))
    scale = target_w / source.size[0]
    resized = source.resize(
        (target_w, max(1, int(source.size[1] * scale))),
        Image.Resampling.LANCZOS,
    )
    canvas = Image.new("RGB", size, (8, 16, 28))
    canvas.paste(resized.crop((0, 0, target_w, min(target_h, resized.size[1]))), (0, 0))
    return canvas


def draw_platform(frame: Image.Image, top: int | None = None) -> None:
    width, height = frame.size
    overlay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    top = int(height * 0.62) if top is None else top
    draw.polygon(
        [
            (int(width * 0.08), top),
            (int(width * 0.92), top),
            (int(width * 0.98), min(int(height * 0.78), top + int(height * 0.16))),
            (int(width * 0.02), min(int(height * 0.78), top + int(height * 0.16))),
        ],
        fill=(28, 64, 98, 255),
    )
    draw.line((int(width * 0.08), top, int(width * 0.92), top), fill=(120, 196, 220, 180), width=3)
    glow_bottom = min(int(height * 0.78), top + int(height * 0.10))
    draw.ellipse(
        (int(width * 0.22), top + 4, int(width * 0.78), glow_bottom),
        fill=(70, 140, 180, 50),
    )
    composed = Image.alpha_composite(frame.convert("RGBA"), overlay)
    frame.paste(composed.convert("RGB"))


def draw_display(frame: Image.Image, product: str, box: tuple[int, int, int, int]) -> None:
    left, top, right, bottom = box
    screen = fit_product(product, (right - left, bottom - top))
    shadow = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle((left + 8, top + 10, right + 8, bottom + 10), radius=18, fill=(0, 0, 0, 90))
    frame.paste(Image.alpha_composite(frame.convert("RGBA"), shadow).convert("RGB"))
    frame.paste(screen, (left, top))
    draw = ImageDraw.Draw(frame)
    draw.rounded_rectangle((left - 6, top - 6, right + 6, bottom + 6), radius=16, outline=(150, 210, 230), width=3)
    draw.text((left, max(8, top - 34)), PRODUCTS[product]["title"], fill=(236, 246, 250), font=font(max(18, frame.size[0] // 28)))


def wrap_caption(text: str, width: int = 34) -> list[str]:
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


def draw_caption(frame: Image.Image, text: str) -> None:
    width, height = frame.size
    draw = ImageDraw.Draw(frame)
    top = int(height * 0.80)
    bottom = int(height * 0.90)
    draw.rounded_rectangle((28, top, width - 28, bottom), radius=16, fill=(6, 12, 22))
    caption_font = font(max(20, width // 28))
    for index, line in enumerate(wrap_caption(text)):
        draw.text((48, top + 14 + index * int(height * 0.028)), line, fill=(255, 255, 255), font=caption_font)


def draw_closing_brand(frame: Image.Image) -> None:
    width, height = frame.size
    draw = ImageDraw.Draw(frame)
    draw.rounded_rectangle((36, int(height * 0.78), width - 36, height - 28), radius=20, fill=(5, 10, 18))
    logo = Image.open(LOGO).convert("RGBA")
    logo.thumbnail((int(width * 0.72), int(height * 0.10)), Image.Resampling.LANCZOS)
    frame.paste(logo, ((width - logo.size[0]) // 2, int(height * 0.80)), logo)
    label = "getamicor.com"
    label_font = font(max(28, width // 18))
    bbox = draw.textbbox((0, 0), label, font=label_font)
    text_w = bbox[2] - bbox[0]
    draw.text(((width - text_w) // 2, int(height * 0.915)), label, fill=(186, 236, 245), font=label_font)


_VIDEO_DECODERS: dict[tuple[str, int, int], "PresenterVideo"] = {}


def _stream_rotation(stream: dict) -> int:
    tags = stream.get("tags") or {}
    if tags.get("rotate") not in (None, ""):
        return int(round(float(tags["rotate"]))) % 360
    for item in stream.get("side_data_list") or []:
        if item.get("rotation") not in (None, ""):
            # ffprobe reports display-matrix rotation counter-clockwise.
            # The legacy rotate tag is clockwise, so the signs are opposite.
            return (-int(round(float(item["rotation"])))) % 360
    return 0


def close_presenter_videos() -> None:
    for decoder in list(_VIDEO_DECODERS.values()):
        decoder.close()
    _VIDEO_DECODERS.clear()


class PresenterVideo:
    """Decode presenter frames in order with ffmpeg. Seeking MP4 by frame index is not reliable."""

    def __init__(self, path: Path) -> None:
        import json
        import subprocess

        from commercial.production.tools import ensure_tool_path

        ensure_tool_path()
        probe = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,avg_frame_rate:stream_tags=rotate:stream_side_data=rotation",
                "-of",
                "json",
                str(path),
            ],
            text=True,
        )
        stream = (json.loads(probe).get("streams") or [{}])[0]
        self.width = int(stream.get("width") or 0)
        self.height = int(stream.get("height") or 0)
        self.rotation = _stream_rotation(stream)
        rate = str(stream.get("avg_frame_rate") or "24/1")
        numerator, _, denominator = rate.partition("/")
        self.fps = float(numerator) / float(denominator or 1) if float(denominator or 1) else 24.0
        if self.width <= 0 or self.height <= 0 or self.fps <= 0:
            raise RuntimeError("cleared presenter video could not be read")
        self.frame_bytes = self.width * self.height * 3
        self.process = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-noautorotate", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.index = -1
        self.image: Image.Image | None = None

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=10)

    def frame_at(self, moment: float) -> Image.Image:
        target = int(max(0.0, moment) * self.fps)
        if self.image is not None and target <= self.index:
            return self.image
        if self.process.stdout is None:
            raise RuntimeError("cleared presenter video could not be read")
        while self.index < target:
            payload = self.process.stdout.read(self.frame_bytes)
            if len(payload) != self.frame_bytes:
                if self.image is None:
                    raise RuntimeError("cleared presenter video could not be read")
                break
            image = Image.frombytes("RGB", (self.width, self.height), payload)
            if self.rotation:
                image = image.rotate(-self.rotation, expand=True)
            self.image = image.convert("RGBA")
            self.index += 1
        if self.image is None:
            raise RuntimeError("cleared presenter video could not be read")
        return self.image


def load_presenter_image(style: str, moment: float) -> Image.Image:
    from commercial.production.presenter_rights import presenter_media_path

    path = presenter_media_path(style)
    if path is None:
        raise FileNotFoundError("cleared presenter media is missing")
    if path.suffix.lower() == ".png":
        with Image.open(path) as image:
            return image.convert("RGBA")
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    decoder = _VIDEO_DECODERS.get(key)
    if decoder is None or moment < (decoder.index / decoder.fps if decoder.index >= 0 else 0):
        if decoder is not None:
            decoder.close()
        for old_key, old_decoder in list(_VIDEO_DECODERS.items()):
            if old_key[0] == str(path):
                old_decoder.close()
                _VIDEO_DECODERS.pop(old_key, None)
        decoder = PresenterVideo(path)
        _VIDEO_DECODERS[key] = decoder
    return decoder.frame_at(moment)


def paste_presenter(frame: Image.Image, image: Image.Image, platform_top: int) -> None:
    width, height = frame.size
    caption_top = int(height * 0.80)
    max_h = max(40, caption_top - platform_top - 8)
    max_w = int(width * 0.46)
    presenter = image.convert("RGBA")
    presenter.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    x = (width - presenter.size[0]) // 2
    y = platform_top + 6
    if y + presenter.size[1] > caption_top:
        y = max(platform_top, caption_top - presenter.size[1])
    frame.paste(presenter, (x, y), presenter)


def presenter_hold(frame: Image.Image, style_label: str, top: int | None = None) -> None:
    """Mark the presenter position without drawing a stand-in figure."""
    width, height = frame.size
    draw = ImageDraw.Draw(frame)
    draw.text(
        (int(width * 0.16), int(height * 0.66) if top is None else top),
        style_label,
        fill=(220, 234, 242),
        font=font(max(16, width // 36), bold=False),
    )
