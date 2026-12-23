#!/usr/bin/env python3
"""Composite the paid 30-second Crystal platform take into a product commercial.

Uses only existing footage, local narration, and captured product screens.
Does not call paid generation services.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import time
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(os.environ.get("CRYSTAL30_ROOT", "/opt/cursor/artifacts/crystal-30s-continuous"))
SRC = ROOT / "recovered" / "motion-raw.mp4"
SCREENS = ROOT / "screens"
VOICE = Path(os.environ.get("CRYSTAL30_VOICE", str(ROOT / "voice-v5")))
LOGO = Path("/agent/repos/TRANSPORTATION/assets/branding/amicor-official-source.png")
OUT_DIR = ROOT / "deliver"
WORK = Path(os.environ.get("CRYSTAL30_WORK", "/tmp/crystal-30s-compose"))
MATTE_DIR = ROOT / "mattes"
PLATE_PATH = ROOT / "stage-plate.png"
CACHE_DIR = ROOT / "cache"
PLACEMENT_VERSION = "smooth-v6"
LOCAL_CACHE = WORK / "local-cache"
CARD_VERSION = "cards-v3"
COMPOSITE_VERSION = "composite-v3"
LABEL_STRIP_VERSION = "label-strip-v1"
ORDER_PATH = Path(os.environ["CRYSTAL30_ORDER_PATH"]) if os.environ.get("CRYSTAL30_ORDER_PATH") else None
SAFE_LINE_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
DEFAULT_PRODUCTS = ("personal", "business", "growth", "operations", "work", "studio")
ORDER_SPOKEN: dict[str, str] = {}

# Measured empty-screen interiors on the 720x1280 paid take.
DISPLAYS = {
    "A": (39, 162, 204, 489),
    "B": (517, 162, 682, 489),
    "C": (225, 90, 496, 239),
}
LABELS = {
    "A": (48, 508, 200, 542),
    "B": (530, 508, 690, 542),
    "C": (268, 256, 460, 292),
}

# Revised owner script. Starts follow Crystal's existing gestures.
# Captions keep brand spelling. Speech uses the approved pronunciations.
LINES = [
    ("intro", 0.12, "Meet AMICOR."),
    ("personal", 1.42, "VoiceLedger Pro Personal tracks income, expenses, and mileage."),
    ("business", 5.72, "VoiceLedger Pro Business manages company finances and tax reserves."),
    ("growth", 10.64, "Growth Agent plans your marketing."),
    ("operations", 13.52, "Operations Agent prepares tasks for your review."),
    ("work", 17.42, "Work & Revenue tracks business opportunities."),
    ("studio", 20.78, "Creative Studio plans your productions."),
    ("close", 24.12, "Explore AMICOR at getamicor.com."),
]

# Tight screenshot regions so product names and working controls stay readable
# after they are scaled onto the platform displays.
CROPS = {
    "vl_income": (40, 472, 268, 608),
    "vl_expense": (278, 472, 506, 608),
    "vl_pair": (36, 468, 512, 612),
    "vl_tax": (708, 474, 992, 608),
    "vl_mileage": (800, 798, 1236, 972),
    "vl_profile": (800, 1636, 1240, 1796),
    "growth_head": (80, 168, 1140, 305),
    "growth_audit": (78, 168, 482, 230),
    "growth_price": (88, 800, 390, 940),
    "growth_month": (500, 800, 960, 945),
    "growth_buy": (84, 426, 374, 512),
    "growth_buy_month": (374, 426, 746, 512),
    "ops_title": (30, 180, 700, 340),
    "ops_open": (46, 404, 258, 468),
    "ops_research": (28, 500, 448, 760),
    "ops_plan": (52, 1112, 248, 1196),
    "work_title": (204, 52, 452, 78),
    "work_col1": (22, 1688, 190, 1796),
    "work_col2": (200, 1688, 368, 1796),
    "work_col3": (376, 1688, 546, 1796),
    "work_pipe_wide": (16, 1684, 560, 1796),
    "studio_head": (198, 14, 648, 80),
    "studio_scripts": (432, 154, 592, 176),
    "studio_walk": (176, 636, 444, 672),
    "studio_build": (180, 882, 496, 940),
    "studio_player": (176, 1052, 560, 1088),
    "studio_player_ui": (180, 1208, 736, 1372),
    "studio_steps": (48, 742, 620, 860),
}

WRITTEN_WORDS = {
    "intro": 2,
    "personal": 8,
    "business": 9,
    "growth": 5,
    "operations": 7,
    "work": 6,
    "studio": 5,
    "close": 4,
}
# Close is spoken as "Explore AH-mih-kor at get AH-mih-kor dot com."
SPOKEN_WORDS = dict(WRITTEN_WORDS)
SPOKEN_WORDS["close"] = 7


def font(size: int) -> ImageFont.FreeTypeFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def scale_to_width(src: Image.Image, width: int) -> Image.Image:
    sw, sh = src.size
    height = max(1, int(sh * (width / sw)))
    return src.resize((width, height), Image.Resampling.LANCZOS)


def fit_width(src: Image.Image, size: tuple[int, int]) -> Image.Image:
    tw, th = size
    resized = scale_to_width(src, tw)
    canvas = Image.new("RGB", (tw, th), (8, 16, 28))
    if resized.size[1] >= th:
        canvas.paste(resized.crop((0, 0, tw, th)), (0, 0))
    else:
        canvas.paste(resized, (0, 0))
    return canvas


def shot_for(name: str) -> Path:
    return {
        "personal": SCREENS / "voiceledger-personal.png",
        "business": SCREENS / "voiceledger-business.png",
        "growth": SCREENS / "growth-site.png",
        "operations": SCREENS / "operations-site.png",
        "work": SCREENS / "work-revenue.png",
        "studio": SCREENS / "creative-studio.png",
    }[name]


def title_for(name: str) -> str:
    return {
        "personal": "VoiceLedger Pro Personal",
        "business": "VoiceLedger Pro Business",
        "growth": "Growth Agent",
        "operations": "Operations Agent",
        "work": "Work & Revenue",
        "studio": "Creative Studio",
    }[name]


def settings_shot(name: str) -> Image.Image:
    path = SCREENS / (
        "voiceledger-personal-settings.png" if name == "personal" else "voiceledger-business-settings.png"
    )
    return Image.open(path).convert("RGB")


def make_card(name: str, size: tuple[int, int]) -> Image.Image:
    w, h = size
    card = Image.new("RGB", (w, h), (8, 16, 28))
    draw = ImageDraw.Draw(card)
    tall = h > 220
    title = title_for(name)
    title_font = font(15 if w < 220 else 16)
    probe = ImageDraw.Draw(Image.new("RGB", (w, 8)))
    one_line = probe.textlength(title, font=title_font) <= w - 8
    banner_h = (36 if tall else 24) if one_line else (52 if tall else 40)
    draw.rectangle((0, 0, w, banner_h), fill=(10, 42, 58))
    words = title.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if draw.textlength(trial, font=title_font) <= w - 8:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    line_h = 16 if w < 220 else 18
    y = 3 if len(lines) > 1 else max(2, (banner_h - line_h) // 2)
    for line in lines[:3]:
        tw = draw.textlength(line, font=title_font)
        draw.text((max(3, (w - tw) / 2), y), line, fill=(236, 248, 250), font=title_font)
        y += line_h

    body_top = banner_h + 2
    body_h = h - body_top - 2
    shot = Image.open(shot_for(name)).convert("RGB")
    gap = 3
    inner_w = w - 8

    def fitted_crop(image: Image.Image, box: tuple[int, int, int, int]) -> Image.Image:
        x0, y0, x1, y1 = box
        width, height = image.size
        if x0 < 0 or y0 < 0 or x1 > width or y1 > height or x1 <= x0 or y1 <= y0:
            # Recovered screens can differ from the original crop map. Keep the
            # authentic interface visible instead of painting empty regions.
            return fit_width(image, (inner_w, max(1, int(inner_w * height / max(width, 1)))))
        return image.crop(box)

    def paint(regions: list[tuple[Image.Image, tuple[int, int, int, int]]]) -> None:
        pieces = [scale_to_width(fitted_crop(image, box), inner_w) for image, box in regions]
        total = sum(piece.size[1] for piece in pieces) + gap * (len(pieces) - 1)
        if total > body_h:
            # The center display is short. Keep the authentic panels at full
            # width so product names and amounts stay readable.
            factor = body_h / total
            pieces = [
                piece.resize((inner_w, max(1, int(piece.size[1] * factor))), Image.Resampling.LANCZOS)
                for piece in pieces
            ]
            total = sum(piece.size[1] for piece in pieces) + gap * (len(pieces) - 1)
        cursor = body_top
        extra = max(0, body_h - total)
        gap_extra = 0
        if extra and len(pieces) > 1 and extra <= 28:
            gap_extra = extra // (len(pieces) - 1)
            extra -= gap_extra * (len(pieces) - 1)
        for index, piece in enumerate(pieces):
            if index == len(pieces) - 1 and extra:
                fill = piece.getpixel((2, piece.size[1] - 2))
                panel = Image.new("RGB", (inner_w, piece.size[1] + extra), fill)
                panel.paste(piece, (0, 0))
                piece = panel
            card.paste(piece, (4, cursor))
            cursor += piece.size[1] + gap + (gap_extra if index < len(pieces) - 1 else 0)

    if name == "personal":
        if tall:
            paint([
                (shot, CROPS["vl_income"]),
                (shot, CROPS["vl_expense"]),
                (shot, CROPS["vl_mileage"]),
                (settings_shot(name), CROPS["vl_profile"]),
            ])
        else:
            paint([(shot, CROPS["vl_pair"]), (shot, CROPS["vl_mileage"])])
    elif name == "business":
        if tall:
            paint([
                (shot, CROPS["vl_income"]),
                (shot, CROPS["vl_tax"]),
                (settings_shot(name), CROPS["vl_profile"]),
            ])
        else:
            paint([(shot, CROPS["vl_pair"]), (shot, CROPS["vl_tax"])])
    elif name == "growth":
        if tall:
            paint([
                (shot, CROPS["growth_audit"]),
                (shot, CROPS["growth_price"]),
                (shot, CROPS["growth_month"]),
                (shot, CROPS["growth_buy"]),
                (shot, CROPS["growth_buy_month"]),
            ])
        else:
            paint([(shot, CROPS["growth_head"]), (shot, CROPS["growth_buy"]), (shot, CROPS["growth_buy_month"])])
    elif name == "operations":
        if tall:
            paint([
                (shot, CROPS["ops_title"]),
                (shot, CROPS["ops_open"]),
                (shot, CROPS["ops_research"]),
                (shot, CROPS["ops_plan"]),
            ])
        else:
            paint([(shot, CROPS["ops_title"]), (shot, CROPS["ops_research"])])
    elif name == "work":
        if tall:
            paint([
                (shot, CROPS["work_title"]),
                (shot, CROPS["work_col1"]),
                (shot, CROPS["work_col2"]),
                (shot, CROPS["work_col3"]),
            ])
        else:
            paint([(shot, CROPS["work_title"]), (shot, CROPS["work_pipe_wide"])])
    else:
        if tall:
            paint([
                (shot, CROPS["studio_head"]),
                (shot, CROPS["studio_scripts"]),
                (shot, CROPS["studio_walk"]),
                (shot, CROPS["studio_build"]),
                (shot, CROPS["studio_player"]),
                (shot, CROPS["studio_player_ui"]),
            ])
        else:
            paint([
                (shot, CROPS["studio_scripts"]),
                (shot, CROPS["studio_walk"]),
                (shot, CROPS["studio_build"]),
                (shot, CROPS["studio_player_ui"]),
            ])
    return card


def official_logo() -> Image.Image:
    logo = Image.open(LOGO).convert("RGBA")
    alpha = np.array(logo)[:, :, 3]
    ys, xs = np.where(alpha > 8)
    if len(xs):
        logo = logo.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))
    return logo


def make_logo_card(size: tuple[int, int]) -> Image.Image:
    w, h = size
    card = Image.new("RGB", (w, h), (0, 0, 0))
    logo = official_logo()
    url_band = 36 if h < 220 else 46
    logo.thumbnail((w - 16, h - url_band - 12), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", logo.size, (0, 0, 0, 255))
    canvas.alpha_composite(logo)
    rgb = canvas.convert("RGB")
    x = (w - rgb.size[0]) // 2
    y = max(4, (h - url_band - rgb.size[1]) // 2)
    card.paste(rgb, (x, y))
    draw = ImageDraw.Draw(card)
    url_font = font(22 if w > 200 else 15)
    text = "getamicor.com"
    tw = draw.textlength(text, font=url_font)
    # Keep the full URL, including descenders, inside the card.
    text_box = draw.textbbox((0, 0), text, font=url_font)
    text_h = text_box[3] - text_box[1]
    text_y = h - text_h - 6
    draw.text(((w - tw) / 2, text_y), text, fill=(186, 230, 120), font=url_font)
    return card


ORDER_PRODUCTS: list[str] | None = None
ORDER_CLOSE = True


def close_start() -> float:
    for name, start, _text in LINES:
        if name == "close":
            return float(start)
    # Customer orders name lines line1..lineN. The closing scene is the last line
    # unless the order marks itself as a non-final pass.
    if ORDER_PATH is not None and LINES:
        if not ORDER_CLOSE:
            return 10_000.0
        return float(LINES[-1][1])
    return 24.12


def products_mentioned(text: str) -> list[str]:
    lowered = str(text or "").lower()
    found = []
    checks = (
        ("personal", "voiceledger pro personal"),
        ("business", "voiceledger pro business"),
        ("growth", "growth agent"),
        ("operations", "operations agent"),
        ("work", "work and revenue"),
        ("work", "work & revenue"),
        ("studio", "creative studio"),
    )
    for name, needle in checks:
        if needle in lowered and name not in found:
            found.append(name)
    return found


def word_count(text: str) -> int:
    return len([part for part in text.replace("&", " and ").split() if part])


def product_for_time(t: float) -> dict[str, str]:
    """Keep every display filled. Put the spoken product on the addressed display and the large center screen."""
    close_at = close_start()
    if ORDER_PATH is not None:
        # Customer orders follow the submitted script timing, including all six products.
        selected = [name for name in (ORDER_PRODUCTS or list(DEFAULT_PRODUCTS)) if name in set(DEFAULT_PRODUCTS)]
        if not selected:
            selected = list(DEFAULT_PRODUCTS)
        if t >= close_at:
            return {"A": "logo", "B": "logo", "C": "logo"}
        active = LINES[0][2] if LINES else ""
        for _name, start, text in LINES:
            if t + 0.001 >= float(start):
                active = text
        mentioned = [name for name in products_mentioned(active) if name in selected]
        if mentioned:
            primary = mentioned[0]
            others = [name for name in selected if name != primary] or selected
            return {"A": others[0], "B": others[1 % len(others)], "C": primary}
        slot = int(max(0.0, t) // 4.0) % len(selected)
        primary = selected[slot]
        secondary = selected[(slot + 1) % len(selected)]
        tertiary = selected[(slot + 2) % len(selected)]
        return {"A": primary, "B": secondary, "C": tertiary}
    if t < 1.42:
        return {"A": "personal", "B": "business", "C": "growth"}
    if t < 5.72:
        return {"A": "personal", "B": "business", "C": "personal"}
    if t < 10.64:
        return {"A": "personal", "B": "business", "C": "business"}
    if t < 13.52:
        return {"A": "growth", "B": "operations", "C": "growth"}
    if t < 17.42:
        return {"A": "operations", "B": "growth", "C": "operations"}
    if t < 20.78:
        return {"A": "studio", "B": "work", "C": "work"}
    if t < close_at:
        return {"A": "studio", "B": "operations", "C": "studio"}
    return {"A": "logo", "B": "logo", "C": "logo"}


def apply_customer_order() -> None:
    """Optional isolated customer order overrides for script lines and products."""
    global LINES, ORDER_PRODUCTS, COMPOSITE_VERSION, ORDER_SPOKEN, ORDER_CLOSE
    if ORDER_PATH is None or not ORDER_PATH.exists():
        return
    payload = json.loads(ORDER_PATH.read_text(encoding="utf-8"))
    ORDER_CLOSE = payload.get("close", True) is not False
    products = payload.get("products")
    if isinstance(products, list) and products:
        cleaned = [str(item) for item in products]
        # Keep the approved display timing when the customer selected the default set.
        ORDER_PRODUCTS = cleaned
    lines = payload.get("lines")
    if isinstance(lines, list) and lines:
        rebuilt = []
        spoken = {}
        for row in lines:
            name = str(row["name"])
            if not SAFE_LINE_NAME.fullmatch(name):
                raise SystemExit(f"unsafe line name: {name}")
            rebuilt.append((name, float(row["start"]), str(row["text"])))
            spoken[name] = str(row.get("spoken") or row["text"])
        LINES = rebuilt
        ORDER_SPOKEN = spoken
    # Force composite invalidation when a customer order is attached.
    order_token = hashlib.sha256(ORDER_PATH.read_bytes()).hexdigest()[:12]
    COMPOSITE_VERSION = f"{COMPOSITE_VERSION}:order-{order_token}"


def trim_wav(src: Path, dest: Path) -> float:
    with wave.open(str(src), "rb") as handle:
        sr = handle.getframerate()
        channels = handle.getnchannels()
        frames = handle.readframes(handle.getnframes())
    samples = np.frombuffer(frames, dtype=np.int16)
    if channels > 1:
        samples = samples.reshape(-1, channels)[:, 0]
    win = max(1, int(0.02 * sr))
    usable = len(samples) - (len(samples) % win)
    rms = np.sqrt(np.mean(samples[:usable].reshape(-1, win).astype(np.float32) ** 2, axis=1))
    voiced = np.where(rms > 180)[0]
    if len(voiced) == 0:
        raise SystemExit(f"no speech in {src}")
    pad = int(0.04 * sr)
    start = max(0, int(voiced[0] * win) - pad)
    end = min(len(samples), int((voiced[-1] + 1) * win) + pad)
    clipped = samples[start:end]
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(clipped.astype(np.int16).tobytes())
    return len(clipped) / sr


def voiced_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        sr = handle.getframerate()
        samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
    win = max(1, int(0.02 * sr))
    usable = len(samples) - (len(samples) % win)
    rms = np.sqrt(np.mean(samples[:usable].reshape(-1, win).astype(np.float32) ** 2, axis=1))
    voiced = np.where(rms > 180)[0]
    if len(voiced) == 0:
        raise SystemExit(f"no speech in {path}")
    return float((voiced[-1] - voiced[0] + 1) * win / sr)


def prepare_voice() -> dict[str, float]:
    trimmed = WORK / "voice"
    trimmed.mkdir(parents=True, exist_ok=True)
    durations = {}
    for name, _start, _text in LINES:
        if not SAFE_LINE_NAME.fullmatch(name):
            raise SystemExit(f"unsafe line name: {name}")
        durations[name] = trim_wav(VOICE / f"{name}.wav", trimmed / f"{name}.wav")
    return durations


DURATIONS: dict[str, float] | None = None


def caption_for_time(t: float) -> str:
    assert DURATIONS is not None
    # Customer and review orders hold each caption until the next line so a
    # longer product beat does not go blank after the spoken line ends.
    if ORDER_PATH is not None:
        active = ""
        for index, (_name, start, text) in enumerate(LINES):
            next_start = float(LINES[index + 1][1]) if index + 1 < len(LINES) else 10_000.0
            if float(start) <= t < next_start:
                return text
        return active
    for name, start, text in LINES:
        if start <= t <= start + DURATIONS[name]:
            return text
    return ""


def card_stamp() -> str:
    parts = [CARD_VERSION, cache_stamp()]
    for path in sorted(SCREENS.glob("*.png")):
        stat = path.stat()
        parts.append(f"{path.name}:{stat.st_size}:{int(stat.st_mtime)}")
    logo = LOGO.stat()
    parts.append(f"logo:{logo.st_size}:{int(logo.st_mtime)}")
    return "|".join(parts)


def build_cards() -> dict[str, dict[str, np.ndarray]]:
    preview = WORK / "cards"
    preview.mkdir(parents=True, exist_ok=True)
    stamp_path = preview / "VERSION"
    names = ("personal", "business", "growth", "operations", "work", "studio", "logo")
    if stamp_path.exists() and stamp_path.read_text(encoding="utf-8").strip() == card_stamp():
        cached: dict[str, dict[str, np.ndarray]] = {key: {} for key in DISPLAYS}
        complete = True
        for key in DISPLAYS:
            for name in names:
                image = cv2.imread(str(preview / f"{key}-{name}.png"))
                if image is None:
                    complete = False
                    break
                cached[key][name] = image
            if not complete:
                break
        if complete:
            print("cards: reused cache", flush=True)
            return cached
    cards: dict[str, dict[str, np.ndarray]] = {key: {} for key in DISPLAYS}
    for key, (x0, y0, x1, y1) in DISPLAYS.items():
        size = (x1 - x0, y1 - y0)
        for name in ("personal", "business", "growth", "operations", "work", "studio"):
            cards[key][name] = cv2.cvtColor(np.array(make_card(name, size)), cv2.COLOR_RGB2BGR)
        cards[key]["logo"] = cv2.cvtColor(np.array(make_logo_card(size)), cv2.COLOR_RGB2BGR)
    for key in DISPLAYS:
        for name, image in cards[key].items():
            cv2.imwrite(str(preview / f"{key}-{name}.png"), image)
    stamp_path.write_text(card_stamp() + "\n", encoding="utf-8")
    print("cards: rebuilt", flush=True)
    return cards


def skin_mask(frame: np.ndarray) -> np.ndarray:
    ycrcb = cv2.cvtColor(frame, cv2.COLOR_BGR2YCrCb)
    luma, cr, cb = cv2.split(ycrcb)
    skin = ((cr > 135) & (cr < 180) & (cb > 85) & (cb < 135) & (luma > 40)).astype(np.uint8)
    return cv2.morphologyEx(skin, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))


def head_x(frame: np.ndarray) -> float:
    skin = skin_mask(frame)
    ys, xs = np.where((skin > 0) & (np.arange(frame.shape[0])[:, None] < 700))
    if len(xs) < 20:
        return 360.0
    return float(np.median(xs))


def read_frames() -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(SRC))
    frames: list[np.ndarray] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    expected_frames = int(os.environ.get("CRYSTAL_EXPECTED_FRAMES", "721"))
    if len(frames) != expected_frames:
        raise SystemExit(f"expected {expected_frames} source frames, found {len(frames)}")
    return frames


MATTE_VERSION = "shoes-v2"
MATTE_STAMP = MATTE_DIR / "VERSION"


def cache_stamp() -> str:
    source = SRC.stat()
    return f"{MATTE_VERSION}:{source.st_size}:{int(source.st_mtime)}"


def cache_is_current() -> bool:
    return MATTE_STAMP.exists() and MATTE_STAMP.read_text(encoding="utf-8").strip() == cache_stamp()


def write_cache_stamp() -> None:
    MATTE_DIR.mkdir(parents=True, exist_ok=True)
    MATTE_STAMP.write_text(cache_stamp() + "\n", encoding="utf-8")


def build_plate(frames: list[np.ndarray]) -> np.ndarray:
    plate_stamp = PLATE_PATH.with_suffix(".stamp")
    if PLATE_PATH.exists() and plate_stamp.exists() and plate_stamp.read_text(encoding="utf-8").strip() == cache_stamp():
        plate = cv2.imread(str(PLATE_PATH))
        if plate is not None:
            return plate
    heads = np.array([head_x(frame) for frame in frames])
    left = [i for i, value in enumerate(heads) if value < 180]
    right = [i for i, value in enumerate(heads) if value > 500]
    side = [i for i, value in enumerate(heads) if value < 170 or value > 540]
    if len(left) < 8 or len(right) < 8 or len(side) < 8:
        raise SystemExit("not enough opposite-side frames to build the stage plate")
    plate = np.zeros_like(frames[0])
    right_stack = np.stack([frames[i] for i in right[::2]], axis=0)
    left_stack = np.stack([frames[i] for i in left[::2]], axis=0)
    side_stack = np.stack([frames[i] for i in side], axis=0)
    plate[:, :280] = np.median(right_stack[:, :, :280], axis=0).astype(np.uint8)
    plate[:, 440:] = np.median(left_stack[:, :, 440:], axis=0).astype(np.uint8)
    plate[:, 280:440] = np.median(side_stack[:, :, 280:440], axis=0).astype(np.uint8)
    # Remove the placeholder display labels from the empty stage.
    mask = np.zeros(plate.shape[:2], dtype=np.uint8)
    for x0, y0, x1, y1 in LABELS.values():
        mask[y0:y1, x0:x1] = 255
    plate = cv2.inpaint(plate, mask, 4, cv2.INPAINT_TELEA)
    PLATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(PLATE_PATH), plate)
    PLATE_PATH.with_suffix(".stamp").write_text(cache_stamp() + "\n", encoding="utf-8")
    return plate


def clean_floor_matte(mask: np.ndarray, frame: np.ndarray | None = None, plate: np.ndarray | None = None) -> np.ndarray:
    """Drop floor pixels the matte kept. Leave shoes that differ from the plate."""
    cleaned = mask.copy()
    if frame is None or plate is None:
        return cleaned
    diff = np.mean(np.abs(frame.astype(np.int16) - plate.astype(np.int16)), axis=2)
    floor_like = (diff < 12) & (np.arange(cleaned.shape[0])[:, None] > 980)
    cleaned[floor_like] = 0
    return cleaned


def recover_shoes(frame: np.ndarray, mask: np.ndarray, plate: np.ndarray) -> np.ndarray:
    """Restore heels and soles that the floor cleanup or GrabCut dropped."""
    diff = np.mean(np.abs(frame.astype(np.int16) - plate.astype(np.int16)), axis=2)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    candidate = ((diff > 16) | (gray < 22)).astype(np.uint8) * 255
    candidate[:900, :] = 0
    seed = mask.copy()
    seed[:900, :] = 0
    ys, xs = np.where(seed > 0)
    if len(xs) == 0:
        return mask
    grown = cv2.dilate(seed, np.ones((9, 9), np.uint8), iterations=6)
    keep = candidate.copy()
    keep[grown == 0] = 0
    x0 = max(0, int(xs.min()) - 28)
    x1 = min(mask.shape[1] - 1, int(xs.max()) + 28)
    keep[:, :x0] = 0
    keep[:, x1 + 1 :] = 0
    recovered = mask.copy()
    recovered[keep > 0] = 255
    recovered = cv2.morphologyEx(recovered, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return recovered


def crystal_matte(frame: np.ndarray, plate: np.ndarray) -> np.ndarray:
    height, width = frame.shape[:2]
    skin = skin_mask(frame)
    ys, xs = np.where(skin > 0)
    if len(xs) < 20:
        return np.zeros((height, width), dtype=np.uint8)
    prior = cv2.dilate(skin, np.ones((31, 31), np.uint8), iterations=1)
    x0 = max(0, int(xs.min()) - 36)
    x1 = min(width - 1, int(xs.max()) + 36)
    y0 = max(0, int(ys.min()) - 78)
    y1 = min(height - 1, 1235)
    prior[y0:y1, x0:x1] = 1
    mask = np.full((height, width), cv2.GC_BGD, np.uint8)
    mask[prior > 0] = cv2.GC_PR_FGD
    mask[skin > 0] = cv2.GC_FGD
    mask[:8, :] = cv2.GC_BGD
    mask[-8:, :] = cv2.GC_BGD
    mask[:, :8] = cv2.GC_BGD
    mask[:, -8:] = cv2.GC_BGD
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    cv2.grabCut(frame, mask, None, bgd, fgd, 3, cv2.GC_INIT_WITH_MASK)
    person = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    allow = cv2.dilate(prior, np.ones((25, 25), np.uint8))
    person[allow == 0] = 0
    diff = np.mean(np.abs(frame.astype(np.int16) - plate.astype(np.int16)), axis=2)
    gray = cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY)
    platform = (gray > 40) & (np.arange(height)[:, None] > 860)
    person[platform & (diff < 18)] = 0
    person = clean_floor_matte(person, frame, plate)
    person = recover_shoes(frame, person, plate)
    person = cv2.morphologyEx(person, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(person, 8)
    keep = np.zeros_like(person)
    skin_near = cv2.dilate(skin, np.ones((25, 25), np.uint8))
    for index in range(1, count):
        if stats[index, cv2.CC_STAT_AREA] > 180 and np.any(skin_near[labels == index]):
            keep[labels == index] = 255
    inverse = cv2.bitwise_not(keep)
    hole_count, hole_labels, hole_stats, _ = cv2.connectedComponentsWithStats(inverse, 4)
    border = set(
        np.unique(np.concatenate([hole_labels[0], hole_labels[-1], hole_labels[:, 0], hole_labels[:, -1]])).tolist()
    )
    for index in range(1, hole_count):
        if index not in border and hole_stats[index, cv2.CC_STAT_AREA] < 2500:
            keep[hole_labels == index] = 255
    return keep


def matte_path(index: int) -> Path:
    return MATTE_DIR / f"frame-{index:03d}.png"


def local_matte_dir() -> Path:
    """Keep a local copy of mattes. The artifact store is too slow for repeat reads."""
    local = LOCAL_CACHE / "mattes"
    stamp_path = local / "VERSION"
    local.mkdir(parents=True, exist_ok=True)
    if stamp_path.exists() and stamp_path.read_text(encoding="utf-8").strip() == cache_stamp():
        if all((local / f"frame-{index:03d}.png").exists() for index in range(721)):
            return local
    for index in range(721):
        source = matte_path(index)
        if source.exists():
            (local / f"frame-{index:03d}.png").write_bytes(source.read_bytes())
    stamp_path.write_text(cache_stamp() + "\n", encoding="utf-8")
    print("mattes: copied to local cache", flush=True)
    return local


def load_or_build_mattes(frames: list[np.ndarray], plate: np.ndarray) -> list[np.ndarray]:
    MATTE_DIR.mkdir(parents=True, exist_ok=True)
    mattes: list[np.ndarray] = []
    current = cache_is_current() and all(matte_path(index).exists() for index in range(len(frames)))
    if current:
        source_dir = local_matte_dir()
        for index in range(len(frames)):
            matte = cv2.imread(str(source_dir / f"frame-{index:03d}.png"), cv2.IMREAD_GRAYSCALE)
            if matte is None:
                raise SystemExit(f"could not read matte frame {index}")
            mattes.append(matte)
        print(f"mattes: reused {len(mattes)} cached frames", flush=True)
        return mattes
    # Existing mattes can be repaired in place. Rebuild only a missing frame.
    for index, frame in enumerate(frames):
        path = matte_path(index)
        if path.exists():
            matte = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
            if matte is None:
                raise SystemExit(f"could not read matte {path}")
        else:
            matte = crystal_matte(frame, plate)
            cv2.imwrite(str(path), matte)
            if index % 24 == 0:
                print(f"matte {index}/{len(frames)}", flush=True)
        cleaned = clean_floor_matte(matte, frame, plate)
        cleaned = recover_shoes(frame, cleaned, plate)
        if not np.array_equal(cleaned, matte):
            matte = cleaned
            cv2.imwrite(str(path), matte)
        mattes.append(matte)
    write_cache_stamp()
    print("mattes: repaired or rebuilt", flush=True)
    return mattes


# Original placeholder labels, measured on the recovered take.
# Glyphs inside these boxes must not travel with Crystal's matte.
LABEL_GLYPH_BOXES = {
    "A": (78, 511, 165, 539),
    "B": (556, 511, 642, 539),
    "C": (317, 261, 403, 289),
}
_LABEL_GLYPHS: np.ndarray | None = None


def label_glyph_reference(frame: np.ndarray, plate: np.ndarray) -> np.ndarray:
    """Mark the original Display A/B/C placeholder strokes on an uncovered frame."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    plate_gray = cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY)
    sat = frame.max(axis=2).astype(np.int16) - frame.min(axis=2).astype(np.int16)
    glyph = np.zeros(gray.shape, dtype=np.uint8)
    for x0, y0, x1, y1 in LABEL_GLYPH_BOXES.values():
        region = (
            ((gray[y0:y1, x0:x1].astype(np.int16) - plate_gray[y0:y1, x0:x1].astype(np.int16)) > 14)
            & (sat[y0:y1, x0:x1] < 40)
            & (gray[y0:y1, x0:x1] > 55)
        )
        glyph[y0:y1, x0:x1] = np.where(region, 255, 0).astype(np.uint8)
    return cv2.dilate(glyph, np.ones((5, 5), np.uint8))


def strip_label_glyphs(
    frame: np.ndarray,
    mask: np.ndarray,
    plate: np.ndarray,
    reference: np.ndarray,
    uncovered: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Keep placeholder label strokes on the clean plate instead of Crystal's matte."""
    cleaned = frame.copy()
    cleaned_mask = mask.copy()
    # Match the uncovered source stroke. A shirt or hand covering the label
    # does not match that stroke, so those pixels stay with Crystal.
    stroke_distance = np.mean(np.abs(frame.astype(np.int16) - uncovered.astype(np.int16)), axis=2)
    plate_distance = np.mean(np.abs(frame.astype(np.int16) - plate.astype(np.int16)), axis=2)
    skin = skin_mask(frame) > 0
    visible = (reference > 0) & (stroke_distance < 28) & (plate_distance > 14) & (~skin)
    cleaned[visible] = plate[visible]
    cleaned_mask[visible] = 0
    return cleaned, cleaned_mask


def display_overlap(mask: np.ndarray, dx: int) -> int:
    """Count presenter pixels inside the displays after a horizontal shift."""
    total = 0
    width = mask.shape[1]
    for x0, y0, x1, y1 in DISPLAYS.values():
        src0 = x0 - dx
        src1 = x1 - dx
        left = max(0, src0)
        right = min(width, src1)
        if right <= left:
            continue
        total += int((mask[y0:y1, left:right] > 0).sum())
    return total


def shift_mask(mask: np.ndarray, dx: int) -> np.ndarray:
    shifted = np.zeros_like(mask)
    width = mask.shape[1]
    if dx == 0:
        return mask.copy()
    if dx > 0:
        shifted[:, dx:] = mask[:, : width - dx]
    else:
        shifted[:, : width + dx] = mask[:, -dx:]
    return shifted


def clearing_shift(mask: np.ndarray) -> int | None:
    ys, xs = np.where(mask > 0)
    if len(xs) == 0 or display_overlap(mask, 0) == 0:
        return 0
    best = None
    for dx in range(-240, 241):
        if int(xs.min()) + dx < 4 or int(xs.max()) + dx > 715:
            continue
        if display_overlap(mask, dx) == 0:
            if best is None or abs(dx) < abs(best):
                best = dx
    return best


def foot_anchor(mask: np.ndarray) -> tuple[int, int]:
    ys, xs = np.where(mask > 0)
    foot_y = int(ys.max())
    foot_x = int(np.median(xs[ys >= foot_y - 8]))
    return foot_x, foot_y


def scale_mask_about_feet(mask: np.ndarray, scale: float) -> np.ndarray:
    if scale >= 0.999:
        return mask
    foot_x, foot_y = foot_anchor(mask)
    matrix = cv2.getRotationMatrix2D((foot_x, foot_y), 0, scale)
    return cv2.warpAffine(mask, matrix, (mask.shape[1], mask.shape[0]), flags=cv2.INTER_NEAREST, borderValue=0)


def scale_about_feet(frame: np.ndarray, mask: np.ndarray, scale: float) -> tuple[np.ndarray, np.ndarray]:
    if scale >= 0.999:
        return frame, mask
    foot_x, foot_y = foot_anchor(mask)
    matrix = cv2.getRotationMatrix2D((foot_x, foot_y), 0, scale)
    warped = cv2.warpAffine(frame, matrix, (frame.shape[1], frame.shape[0]), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0))
    warped_mask = cv2.warpAffine(mask, matrix, (mask.shape[1], mask.shape[0]), flags=cv2.INTER_NEAREST, borderValue=0)
    return warped, warped_mask


def placement_for(frame: np.ndarray, mask: np.ndarray) -> tuple[float, int]:
    """Keep Crystal visible and clear of the displays. Scale only when a shift cannot."""
    dx = clearing_shift(mask)
    if dx is not None:
        return 1.0, dx
    for step in range(1, 26):
        scale = 1.0 - step * 0.01
        _warped, scaled_mask = scale_about_feet(frame, mask, scale)
        dx = clearing_shift(scaled_mask)
        if dx is not None:
            return scale, dx
    raise SystemExit("could not place Crystal clear of the product displays")


def clearing_shifts(mask: np.ndarray) -> list[int]:
    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        return [0]
    options = []
    for dx in range(-240, 241):
        if int(xs.min()) + dx < 4 or int(xs.max()) + dx > 715:
            continue
        if display_overlap(mask, dx) == 0:
            options.append(dx)
    return options


def nearest_clearing_shift(mask: np.ndarray, prev_dx: int) -> int | None:
    """Return the clearing shift closest to the previous frame, without scanning every offset."""
    ys, xs = np.where(mask > 0)
    if len(xs) == 0:
        return 0
    xmin = int(xs.min())
    xmax = int(xs.max())

    def clears(dx: int) -> bool:
        return -240 <= dx <= 240 and xmin + dx >= 4 and xmax + dx <= 715 and display_overlap(mask, dx) == 0

    # Allowed shifts span -240..240, so a previous shift near one edge can be
    # 480 pixels from a valid shift at the other edge.
    for delta in range(0, 481):
        candidates = [prev_dx] if delta == 0 else [prev_dx - delta, prev_dx + delta]
        valid = [dx for dx in candidates if clears(dx)]
        if valid:
            return min(valid, key=lambda value: (abs(value - prev_dx), abs(value)))
    return None


def smooth_placements(frames: list[np.ndarray], mattes: list[np.ndarray]) -> list[tuple[float, int]]:
    """Keep Crystal clear of the displays without jumping between adjacent frames."""
    chosen: list[tuple[float, int]] = []
    prev_scale = 1.0
    prev_dx = 0
    for frame, mask in zip(frames, mattes):
        best: tuple[float, float, int] | None = None
        for step in range(0, 26):
            scale = 1.0 - step * 0.01
            scaled_mask = scale_mask_about_feet(mask, scale)
            dx = nearest_clearing_shift(scaled_mask, prev_dx)
            if dx is None:
                continue
            # Prefer a continuous move. A small scale change is cheaper than a sideways jump.
            cost = abs(dx - prev_dx) + 90.0 * abs(scale - prev_scale) + 0.05 * abs(dx)
            if best is None or cost < best[0]:
                best = (cost, scale, dx)
            if abs(dx - prev_dx) <= 8 and scale + 0.001 >= prev_scale:
                best = (cost, scale, dx)
                break
        if best is None:
            raise SystemExit("could not place Crystal clear of the product displays")
        _cost, scale, dx = best
        chosen.append((scale, dx))
        prev_scale = scale
        prev_dx = dx
        if len(chosen) % 60 == 0:
            print(f"placement {len(chosen)}/{len(frames)}", flush=True)
    return chosen


def placement_stamp() -> str:
    return f"{PLACEMENT_VERSION}:{cache_stamp()}"


def load_or_build_placements(frames: list[np.ndarray], mattes: list[np.ndarray]) -> list[tuple[float, int]]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / "placements.json"
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("stamp") == placement_stamp() and len(payload.get("placements", [])) == len(frames):
            print("placements: reused cache", flush=True)
            return [(float(scale), int(dx)) for scale, dx in payload["placements"]]
    placements = smooth_placements(frames, mattes)
    path.write_text(
        json.dumps({"stamp": placement_stamp(), "placements": placements}, indent=2),
        encoding="utf-8",
    )
    print("placements: rebuilt", flush=True)
    return placements


def file_fingerprint(path: Path) -> str:
    """Content hash so identical voice assets keep the composite cache warm."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return f"{path.stat().st_size}:{digest}"


def caption_stamp() -> str:
    """Caption timing is burned into the silent composite, so narration changes must invalidate it."""
    parts = [COMPOSITE_VERSION]
    for name, start, text in LINES:
        source = VOICE / f"{name}.wav"
        duration = "" if DURATIONS is None else f"{DURATIONS[name]:.3f}"
        parts.append(f"{name}:{start}:{text}:{file_fingerprint(source)}:{duration}")
    return "|".join(parts)


def composite_stamp(placements: list[tuple[float, int]]) -> str:
    return f"{COMPOSITE_VERSION}:{placement_stamp()}:{card_stamp()}:{caption_stamp()}:{len(placements)}"


def paste_placed(
    plate: np.ndarray,
    frame: np.ndarray,
    mask: np.ndarray,
    scale: float,
    dx: int,
) -> tuple[np.ndarray, np.ndarray]:
    warped, warped_mask = scale_about_feet(frame, mask, scale)
    height, width = mask.shape
    out = plate.copy()
    shifted = shift_mask(warped_mask, dx)
    source = np.zeros_like(warped)
    if dx == 0:
        source = warped
    elif dx > 0:
        source[:, dx:] = warped[:, : width - dx]
    else:
        source[:, : width + dx] = warped[:, -dx:]
    # Feather only inside Crystal's silhouette. Pixels outside the matte stay on the plate.
    alpha = cv2.GaussianBlur(shifted, (5, 5), 0).astype(np.float32) / 255.0
    alpha = np.minimum(alpha, (shifted > 0).astype(np.float32))
    alpha = alpha[:, :, None]
    blended = source.astype(np.float32) * alpha + out.astype(np.float32) * (1.0 - alpha)
    out = np.clip(blended, 0, 255).astype(np.uint8)
    return out, shifted


def draw_caption(frame: np.ndarray, caption: str) -> np.ndarray:
    if not caption:
        return frame
    overlay = frame.copy()
    cv2.rectangle(overlay, (24, 1188), (696, 1256), (8, 14, 22), thickness=-1)
    frame = cv2.addWeighted(overlay, 0.82, frame, 0.18, 0)
    pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)
    cap_font = font(22)
    words = caption.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if draw.textlength(trial, font=cap_font) <= 640:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    y = 1196
    for line in lines[:2]:
        tw = draw.textlength(line, font=cap_font)
        draw.text(((720 - tw) / 2, y), line, fill=(245, 248, 250), font=cap_font)
        y += 26
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def draw_close_url(frame: np.ndarray) -> np.ndarray:
    pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)
    banner = (70, 1124, 650, 1180)
    draw.rounded_rectangle(banner, radius=12, fill=(6, 16, 24))
    url_font = font(36)
    text = "getamicor.com"
    tw = draw.textlength(text, font=url_font)
    draw.text(((720 - tw) / 2, 1132), text, fill=(186, 230, 120), font=url_font)
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def composite_frame(
    frame: np.ndarray,
    plate: np.ndarray,
    mask: np.ndarray,
    scale: float,
    dx: int,
    t: float,
    cards: dict[str, dict[str, np.ndarray]],
) -> tuple[np.ndarray, int]:
    out, shifted = paste_placed(plate, frame, mask, scale, dx)
    assignment = product_for_time(t)
    overlap = 0
    for key, (x0, y0, x1, y1) in DISPLAYS.items():
        card = cards[key][assignment[key]]
        roi = out[y0:y1, x0:x1]
        presenter = shifted[y0:y1, x0:x1] > 0
        overlap += int(presenter.sum())
        # Product screens stay fully visible. A residual presenter pixel is
        # counted for QA and left visible so a bad shift cannot hide the defect.
        roi[~presenter] = card[~presenter]
        out[y0:y1, x0:x1] = roi
    if t >= close_start():
        out = draw_close_url(out)
    out = draw_caption(out, caption_for_time(t))
    return out, overlap


def build_narration(path: Path, duration: float = 30.041667) -> None:
    sr = 48000
    total = int(round(duration * sr))
    bed = np.zeros(total, dtype=np.int16)
    previous_end = 0.0
    for name, start, _text in LINES:
        if start < previous_end - 0.01:
            raise SystemExit(f"{name} overlaps the previous line")
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(WORK / "voice" / f"{name}.wav"), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
        )
        samples = np.frombuffer(raw, dtype=np.int16)
        offset = int(round(start * sr))
        end = offset + len(samples)
        if end > total:
            raise SystemExit(f"{name} overruns commercial at {end / sr:.3f}s")
        bed[offset:end] = samples
        previous_end = start + (DURATIONS[name] if DURATIONS else 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".partial")
    with wave.open(str(temp), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(bed.tobytes())
    temp.replace(path)


def speech_report() -> dict:
    lines = []
    written_words = 0
    spoken_words = 0
    voiced_sum = 0.0
    for name, start, text in LINES:
        voiced = voiced_seconds(VOICE / f"{name}.wav")
        if ORDER_PATH is not None or name not in WRITTEN_WORDS:
            written = word_count(text)
            spoken = word_count(ORDER_SPOKEN.get(name, text))
        else:
            written = WRITTEN_WORDS[name]
            spoken = SPOKEN_WORDS[name]
        lines.append(
            {
                "name": name,
                "start": start,
                "caption": text,
                "voiced_seconds": round(voiced, 3),
                "written_words": written,
                "spoken_words": spoken,
                "written_wpm": round(written / voiced * 60, 1),
                "spoken_wpm": round(spoken / voiced * 60, 1),
            }
        )
        written_words += written
        spoken_words += spoken
        voiced_sum += voiced
    return {
        "written_words": written_words,
        "spoken_words": spoken_words,
        "voiced_seconds": round(voiced_sum, 3),
        "written_wpm": round(written_words / voiced_sum * 60, 1),
        "spoken_wpm": round(spoken_words / voiced_sum * 60, 1),
        "lines": lines,
        "pronunciation": {
            "AMICOR": "AH-mih-kor",
            "getamicor.com": "get AH-mih-kor dot com",
        },
    }


def stage(name: str, started: float) -> float:
    elapsed = time.perf_counter() - started
    print(f"stage {name}: {elapsed:.2f}s", flush=True)
    return time.perf_counter()


def strip_labels(frames: list[np.ndarray], mattes: list[np.ndarray], plate: np.ndarray) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Frame 0 shows uncovered placeholder labels. Strip those strokes from Crystal's matte."""
    reference = label_glyph_reference(frames[0], plate)
    cleaned_frames = []
    cleaned_mattes = []
    for frame, mask in zip(frames, mattes):
        cleaned, cleaned_mask = strip_label_glyphs(frame, mask, plate, reference, frames[0])
        cleaned_frames.append(cleaned)
        cleaned_mattes.append(cleaned_mask)
    return cleaned_frames, cleaned_mattes


def main() -> None:
    global DURATIONS
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--skip-final",
        action="store_true",
        help="Write silent composite and narration only. Do not overwrite the lip-synced commercial.",
    )
    args = parser.parse_args()
    apply_customer_order()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    run_started = time.perf_counter()
    mark = run_started
    DURATIONS = prepare_voice()
    mark = stage("voice", mark)
    cards = build_cards()
    mark = stage("cards", mark)
    frames = read_frames()
    mark = stage("frames", mark)
    plate = build_plate(frames)
    mark = stage("plate", mark)
    mattes = load_or_build_mattes(frames, plate)
    mark = stage("mattes", mark)
    # Placement cache is keyed to the source mattes. Try it before the expensive
    # label strip so a warm composite stamp can skip that work entirely.
    placement_path = CACHE_DIR / "placements.json"
    placements: list[tuple[float, int]] | None = None
    if placement_path.exists():
        payload = json.loads(placement_path.read_text(encoding="utf-8"))
        if payload.get("stamp") == placement_stamp() and len(payload.get("placements", [])) == len(frames):
            placements = [(float(scale), int(dx)) for scale, dx in payload["placements"]]
            print("placements: reused cache", flush=True)
    mark = stage("placement-probe", mark)
    fps = 24.0
    narration = OUT_DIR / "narration-30s.wav"
    build_narration(narration, len(frames) / fps)
    mark = stage("narration", mark)
    silent = WORK / "composited-silent.mp4"
    composite_cache = CACHE_DIR / "composite.stamp"
    preview_times = {0.4, 2.2, 6.2, 7.5, 9.4, 11.4, 13.2, 15.2, 19.0, 22.2, 26.0, 29.2}
    saved = set()
    overlap_frames = []
    products_seen = set()
    reused_composite = False
    if placements is not None:
        stamp = composite_stamp(placements)
        reused_composite = (
            silent.exists()
            and composite_cache.exists()
            and composite_cache.read_text(encoding="utf-8").strip() == stamp
        )
    if reused_composite:
        print("composite: reused silent render", flush=True)
        print("label-strip: skipped (silent composite cache hit)", flush=True)
        previous = OUT_DIR / "compose-summary.json"
        if previous.exists():
            saved_summary = json.loads(previous.read_text(encoding="utf-8"))
            overlap_frames = saved_summary.get("overlap_frames", [])
        for index in range(len(frames)):
            assignment = product_for_time(index / fps)
            products_seen.update(assignment.values())
        mark = stage("label-strip", mark)
        mark = stage("placement", mark)
        mark = stage("composite", mark)
    else:
        frames, mattes = strip_labels(frames, mattes, plate)
        mark = stage("label-strip", mark)
        if placements is None:
            placements = load_or_build_placements(frames, mattes)
        mark = stage("placement", mark)
        assert placements is not None
        stamp = composite_stamp(placements)
        writer = cv2.VideoWriter(str(silent), cv2.VideoWriter_fourcc(*"mp4v"), fps, (720, 1280))
        for index, (frame, mask, (scale, dx)) in enumerate(zip(frames, mattes, placements)):
            t = index / fps
            composed, overlap = composite_frame(frame, plate, mask, scale, dx, t, cards)
            writer.write(composed)
            assignment = product_for_time(t)
            products_seen.update(assignment.values())
            if overlap:
                overlap_frames.append((round(t, 2), overlap, dx))
            for mark_time in preview_times:
                if mark_time not in saved and abs(t - mark_time) < (0.5 / fps):
                    cv2.imwrite(str(OUT_DIR / f"preview-{mark_time:.1f}.png"), composed)
                    saved.add(mark_time)
            if index and index % 120 == 0:
                print(f"composite {index}/{len(frames)}", flush=True)
        writer.release()
        composite_cache.write_text(stamp + "\n", encoding="utf-8")
        print("composite: rendered", flush=True)
        mark = stage("composite", mark)

    assert placements is not None
    final = OUT_DIR / os.environ.get("CRYSTAL_OUTPUT_NAME", "crystal-product-commercial-30s.mp4")
    if args.skip_final:
        print("encode: skipped final commercial overwrite", flush=True)
        probe_target = silent
    else:
        subprocess.check_call(
            [
                "ffmpeg", "-y", "-i", str(silent), "-i", str(narration),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                str(final),
            ]
        )
        probe_target = final
    stage("encode", mark)
    print(f"stage compose-total: {time.perf_counter() - run_started:.2f}s", flush=True)
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(probe_target)],
        text=True,
    ).strip()
    summary = {
        "output": str(final if not args.skip_final else silent),
        "duration_seconds": float(probe),
        "frames": len(frames),
        "fps": fps,
        "paid_generation": False,
        "skip_final": bool(args.skip_final),
        "reused_silent_composite": reused_composite,
        "displays": DISPLAYS,
        "durations": DURATIONS,
        "speech": speech_report(),
        "products_seen": sorted(products_seen),
        "overlap_frames": overlap_frames[:40],
        "overlap_frame_count": len(overlap_frames),
        "shift_min": min(dx for _scale, dx in placements),
        "shift_max": max(dx for _scale, dx in placements),
        "scale_min": min(scale for scale, _dx in placements),
        "lines": [{"name": name, "start": start, "text": text} for name, start, text in LINES],
        "label_strip_version": LABEL_STRIP_VERSION,
    }
    (OUT_DIR / "compose-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
