#!/usr/bin/env python3
"""Composite the paid 30-second Crystal platform take into a product commercial.

Uses only existing footage, local narration, and captured product screens.
Does not call paid generation services.
"""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path("/opt/cursor/artifacts/crystal-30s-continuous")
SRC = ROOT / "recovered" / "motion-raw.mp4"
SCREENS = ROOT / "screens"
VOICE = ROOT / "voice-v4"
LOGO = Path("/agent/repos/TRANSPORTATION/assets/branding/amicor-official-source.png")
OUT_DIR = ROOT / "deliver"
WORK = Path("/tmp/crystal-30s-compose")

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

# Starts are placed so spoken phrases follow Crystal's existing gestures.
LINES = [
    ("intro", 0.08, "Welcome to AMICOR."),
    ("personal", 1.42, "VoiceLedger Pro Personal tracks income, expenses, and mileage."),
    ("to_business", 5.12, "Next, VoiceLedger Pro Business."),
    ("business", 7.22, "VoiceLedger Pro Business keeps a separate company ledger and tax reserve."),
    ("growth", 10.86, "Growth Agent audits websites and plans monthly marketing."),
    ("operations", 13.78, "Operations Agent drafts research and tasks, then waits for your review."),
    ("work", 17.62, "Work and Revenue tracks opportunities through one shared pipeline."),
    ("studio", 20.70, "Creative Studio plans scripts and storyboards for each production."),
    ("close", 24.20, "Explore every AMICOR product at getamicor.com."),
    ("hold", 27.00, "Start with every AMICOR product at getamicor.com."),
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


def cover_crop(src: Image.Image, size: tuple[int, int], focus: str = "top") -> Image.Image:
    tw, th = size
    sw, sh = src.size
    scale = max(tw / sw, th / sh)
    nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
    resized = src.resize((nw, nh), Image.Resampling.LANCZOS)
    left = 0 if focus == "left" else max(0, (nw - tw) // 2)
    top = 0 if focus in {"top", "left"} else max(0, (nh - th) // 2)
    return resized.crop((left, top, left + tw, top + th))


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


def paste_fit(card: Image.Image, src: Image.Image, dest: tuple[int, int, int, int]) -> None:
    x, y, w, h = dest
    card.paste(fit_width(src, (w, h)), (x, y))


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

    def paint(regions: list[tuple[Image.Image, tuple[int, int, int, int]]]) -> None:
        pieces = [scale_to_width(image.crop(box), inner_w) for image, box in regions]
        total = sum(piece.size[1] for piece in pieces) + gap * (len(pieces) - 1)
        if total > body_h:
            factor = body_h / total
            pieces = [
                piece.resize((inner_w, max(1, int(piece.size[1] * factor))), Image.Resampling.LANCZOS)
                for piece in pieces
            ]
            total = sum(piece.size[1] for piece in pieces) + gap * (len(pieces) - 1)
        cursor = body_top
        extra = max(0, body_h - total)
        # Spread a small remainder between panels. A large remainder stays under
        # the last panel in that panel's own background, without stretching type.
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


def make_logo_card(size: tuple[int, int]) -> Image.Image:
    w, h = size
    card = Image.new("RGB", (w, h), (0, 0, 0))
    logo = Image.open(LOGO).convert("RGBA")
    logo.thumbnail((w - 12, h - 28), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", logo.size, (0, 0, 0, 255))
    canvas.alpha_composite(logo)
    rgb = canvas.convert("RGB")
    x = (w - rgb.size[0]) // 2
    y = max(2, (h - rgb.size[1]) // 2 - 6)
    card.paste(rgb, (x, y))
    draw = ImageDraw.Draw(card)
    url_font = font(16 if w > 200 else 13)
    text = "getamicor.com"
    tw = draw.textlength(text, font=url_font)
    draw.text(((w - tw) / 2, h - 20), text, fill=(180, 230, 120), font=url_font)
    return card


def product_for_time(t: float) -> dict[str, str]:
    """Keep every display filled. Put the spoken product on the display she addresses and on the large center screen."""
    if t < 1.40:
        return {"A": "personal", "B": "business", "C": "growth"}
    if t < 5.05:
        # She looks at Display A and presents it.
        return {"A": "personal", "B": "business", "C": "personal"}
    if t < 10.75:
        # She walks to Display B and presents the company ledger.
        return {"A": "personal", "B": "business", "C": "business"}
    if t < 13.70:
        # She turns back toward the left. Growth stays large on the center display.
        return {"A": "growth", "B": "operations", "C": "growth"}
    if t < 17.55:
        # She returns to Display A.
        return {"A": "operations", "B": "growth", "C": "operations"}
    if t < 20.60:
        # She faces the camera. Work & Revenue is the large center screen.
        return {"A": "operations", "B": "growth", "C": "work"}
    if t < 24.20:
        # She raises her hand to Display A. Studio is also large on the center screen because her hand covers A.
        return {"A": "studio", "B": "operations", "C": "studio"}
    # She finishes facing camera, with the official logo on the displays beside her.
    return {"A": "logo", "B": "logo", "C": "logo"}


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
    pad = int(0.05 * sr)
    start = max(0, int(voiced[0] * win) - pad)
    end = min(len(samples), int((voiced[-1] + 1) * win) + pad)
    clipped = samples[start:end]
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(clipped.astype(np.int16).tobytes())
    return len(clipped) / sr


def prepare_voice() -> dict[str, float]:
    trimmed = WORK / "voice"
    trimmed.mkdir(parents=True, exist_ok=True)
    durations = {}
    for name, _start, _text in LINES:
        durations[name] = trim_wav(VOICE / f"{name}.wav", trimmed / f"{name}.wav")
    return durations


DURATIONS: dict[str, float] | None = None


def caption_for_time(t: float) -> str:
    assert DURATIONS is not None
    for name, start, text in LINES:
        if start <= t <= start + DURATIONS[name]:
            return text
    if t >= 29.4:
        return "getamicor.com"
    return ""


def build_cards() -> dict[str, dict[str, np.ndarray]]:
    cards: dict[str, dict[str, np.ndarray]] = {key: {} for key in DISPLAYS}
    for key, (x0, y0, x1, y1) in DISPLAYS.items():
        size = (x1 - x0, y1 - y0)
        for name in ("personal", "business", "growth", "operations", "work", "studio"):
            cards[key][name] = cv2.cvtColor(np.array(make_card(name, size)), cv2.COLOR_RGB2BGR)
        cards[key]["logo"] = cv2.cvtColor(np.array(make_logo_card(size)), cv2.COLOR_RGB2BGR)
    preview = WORK / "cards"
    preview.mkdir(parents=True, exist_ok=True)
    for key in DISPLAYS:
        for name, image in cards[key].items():
            cv2.imwrite(str(preview / f"{key}-{name}.png"), image)
    return cards


def load_clean_plate() -> np.ndarray:
    cap = cv2.VideoCapture(str(SRC))
    cap.set(cv2.CAP_PROP_POS_FRAMES, 12)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise SystemExit("could not read clean plate frame")
    return frame


def paint_labels(frame: np.ndarray, clean: np.ndarray) -> None:
    mask = np.zeros(frame.shape[:2], dtype=np.uint8)
    for x0, y0, x1, y1 in LABELS.values():
        ref = clean[y0:y1, x0:x1]
        roi = frame[y0:y1, x0:x1]
        gray = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)
        diff = np.mean(np.abs(roi.astype(np.int16) - ref.astype(np.int16)), axis=2)
        # Glyphs are lighter than the wall. Leave Crystal untouched if she crosses the band.
        glyphs = (gray > 42) & (diff < 18)
        glyphs = cv2.dilate(glyphs.astype(np.uint8), np.ones((3, 3), np.uint8), iterations=1)
        mask[y0:y1, x0:x1] = np.maximum(mask[y0:y1, x0:x1], glyphs * 255)
    if mask.any():
        frame[:] = cv2.inpaint(frame, mask, 3, cv2.INPAINT_TELEA)


def composite_frame(
    frame: np.ndarray,
    clean: np.ndarray,
    t: float,
    cards: dict[str, dict[str, np.ndarray]],
) -> np.ndarray:
    out = frame.copy()
    paint_labels(out, clean)
    assignment = product_for_time(t)
    for key, (x0, y0, x1, y1) in DISPLAYS.items():
        card = cards[key][assignment[key]]
        roi = out[y0:y1, x0:x1]
        src = frame[y0:y1, x0:x1]
        ref = clean[y0:y1, x0:x1]
        diff = np.mean(np.abs(src.astype(np.int16) - ref.astype(np.int16)), axis=2)
        gray = cv2.cvtColor(src, cv2.COLOR_BGR2GRAY).astype(np.float32)
        mean = cv2.blur(gray, (5, 5))
        mean2 = cv2.blur(gray * gray, (5, 5))
        std = np.sqrt(np.maximum(mean2 - mean * mean, 0))
        # Empty screens are flat, dark, and unchanged from the clean plate.
        # Dark hair can match the screen color, so keep textured edges and filled hair interiors.
        screen_like = (diff < 20) & (gray < 34) & (std < 1.35)
        presenter = (~screen_like).astype(np.uint8)
        presenter = cv2.dilate(presenter, np.ones((3, 3), np.uint8), iterations=1)
        # Seal small gaps inside dark hair so the screenshot cannot punch through.
        presenter = cv2.morphologyEx(presenter, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        presenter = presenter.astype(bool)
        # Fill hair interiors that are enclosed by the presenter silhouette.
        screen_u8 = (~presenter).astype(np.uint8)
        _count, labels = cv2.connectedComponents(screen_u8, connectivity=4)
        border = np.unique(
            np.concatenate(
                [labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]]
            )
        )
        enclosed = screen_u8.astype(bool) & ~np.isin(labels, border)
        presenter = presenter | enclosed
        replace = ~presenter
        roi[replace] = card[replace]
        out[y0:y1, x0:x1] = roi
    if t >= 24.20:
        logo = Image.open(LOGO).convert("RGBA")
        logo.thumbnail((168, 72), Image.Resampling.LANCZOS)
        plate = Image.new("RGBA", (logo.size[0] + 16, logo.size[1] + 28), (0, 0, 0, 230))
        plate.paste(logo, (8, 6), logo)
        draw = ImageDraw.Draw(plate)
        draw.text((10, logo.size[1] + 8), "getamicor.com", fill=(186, 230, 120, 255), font=font(14))
        plate_bgr = cv2.cvtColor(np.array(plate.convert("RGB")), cv2.COLOR_RGB2BGR)
        ph, pw = plate_bgr.shape[:2]
        px, py = 720 - pw - 18, 1088
        out[py : py + ph, px : px + pw] = plate_bgr
    caption = caption_for_time(t)
    if caption:
        overlay = out.copy()
        cv2.rectangle(overlay, (24, 1188), (696, 1256), (8, 14, 22), thickness=-1)
        out = cv2.addWeighted(overlay, 0.82, out, 0.18, 0)
        pil = Image.fromarray(cv2.cvtColor(out, cv2.COLOR_BGR2RGB))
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
        out = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    return out


def build_narration(path: Path, duration: float = 30.041667) -> None:
    sr = 48000
    total = int(round(duration * sr))
    bed = np.zeros(total, dtype=np.int16)
    for name, start, _text in LINES:
        raw = subprocess.check_output(
            ["ffmpeg", "-v", "error", "-i", str(WORK / "voice" / f"{name}.wav"), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
        )
        samples = np.frombuffer(raw, dtype=np.int16)
        offset = int(round(start * sr))
        end = offset + len(samples)
        if end > total:
            raise SystemExit(f"{name} overruns commercial at {end / sr:.3f}s")
        bed[offset:end] = samples
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(bed.tobytes())


def main() -> None:
    global DURATIONS
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    DURATIONS = prepare_voice()
    cards = build_cards()
    clean = load_clean_plate()
    cap = cv2.VideoCapture(str(SRC))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    source_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 721)
    narration = OUT_DIR / "narration-30s.wav"
    build_narration(narration, source_frames / fps)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    silent = WORK / "composited-silent.mp4"
    writer = cv2.VideoWriter(str(silent), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    index = 0
    preview_times = {0.4, 2.2, 4.0, 6.2, 9.4, 11.4, 12.4, 15.2, 19.0, 22.2, 26.0, 29.2}
    saved = set()
    unfilled = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        t = index / fps
        composed = composite_frame(frame, clean, t, cards)
        writer.write(composed)
        if index % 24 == 0:
            for key, (x0, y0, x1, y1) in DISPLAYS.items():
                roi = composed[y0:y1, x0:x1]
                dark = float(np.mean(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) < 22))
                if dark > 0.45:
                    unfilled.append((round(t, 2), key, round(dark, 3)))
        for mark in preview_times:
            if mark not in saved and abs(t - mark) < (0.5 / fps):
                cv2.imwrite(str(OUT_DIR / f"preview-{mark:.1f}.png"), composed)
                saved.add(mark)
        index += 1
    cap.release()
    writer.release()

    final = OUT_DIR / "crystal-product-commercial-30s.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-i", str(silent), "-i", str(narration),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(final),
        ]
    )
    probe = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(final)],
        text=True,
    ).strip()
    summary = {
        "output": str(final),
        "duration_seconds": float(probe),
        "frames": index,
        "fps": fps,
        "paid_generation": False,
        "displays": DISPLAYS,
        "durations": DURATIONS,
        "unfilled_samples": unfilled[:20],
        "lines": [{"name": n, "start": s, "text": t} for n, s, t in LINES],
    }
    (OUT_DIR / "compose-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
