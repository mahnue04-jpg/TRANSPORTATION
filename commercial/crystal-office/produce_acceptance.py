#!/usr/bin/env python3
"""Short Crystal office acceptance sample from the recovered existing take.

Preserves the approved 30-second and 60-second masters. Does not call paid
generation. Release STOP remains active.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import wave
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from rembg import new_session, remove

REPO = Path(__file__).resolve().parents[2]
MOTION = REPO / "commercial/crystal-assets/recovered/motion-raw.mp4"
SCREENS = REPO / "commercial/crystal-assets/screens"
LOGO = REPO / "assets/branding/amicor-official-source.png"
MASTER_30 = REPO / "commercial/crystal-30s/deliver/crystal-product-commercial-30s.mp4"
MASTER_60 = REPO / "commercial/crystal-60s/deliver/crystal-product-commercial-60s.mp4"
MASTER_30_SHA = "727d10f7e884afdb260b29492e352caaa7162a6a3ba0f1e33f0c2250047ff976"
MASTER_60_SHA = "2f39298c33161e4e61d040727ddb52f35d2015819d3e3bf268c04d64acee6f9f"
MOTION_SHA = "130d0eaad23bcc81df51a3ac6c7566825bfb2152185e79a5a2ac681c40b876e5"
OUT_DIR = Path(os.environ.get("CRYSTAL_OFFICE_OUT", "/opt/cursor/artifacts"))
WORK = Path(os.environ.get("CRYSTAL_OFFICE_WORK", "/tmp/crystal-office-acceptance"))
WAV2LIP = Path("/tmp/wav2lip/Wav2Lip")
FPS = 24
WIDTH = 720
HEIGHT = 1280
SECONDS = 12.0
FRAMES = int(round(SECONDS * FPS))
# Crystal is standing and facing the camera from 18 seconds. Earlier frames
# still show her walking in from the left and looking aside.
# She looks up at the display from about 20.0s to 23.0s, so spoken lines
# stay on the facing windows: intro before 20s, product line after 23.2s.
MOTION_START = 18.0
LINE_RATES = {
    "intro": "+16%",
    "personal": "+20%",
    "close": "-8%",
}
DISPLAYS = {
    "A": (39, 162, 204, 489),
    "B": (517, 162, 682, 489),
    "C": (225, 90, 496, 239),
}
LINES = [
    ("intro", 0.40, "Meet AMICOR.", "Meet Ahmihcore."),
    (
        "personal",
        5.25,
        "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
        "VoiceLedger Pro Personal tracks income, expenses, and mileage.",
    ),
    (
        "close",
        8.85,
        "Explore AMICOR at getamicor.com.",
        "Explore Ahmihcore at get Ahmihcore dot com.",
    ),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assert_masters() -> None:
    checks = {
        MASTER_30: MASTER_30_SHA,
        MASTER_60: MASTER_60_SHA,
        MOTION: MOTION_SHA,
    }
    for path, expected in checks.items():
        actual = sha256(path)
        if actual != expected:
            raise SystemExit(f"master changed: {path} {actual}")


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", size)


def office_plate() -> np.ndarray:
    image = Image.new("RGB", (WIDTH, HEIGHT), (234, 241, 246))
    draw = ImageDraw.Draw(image)
    for y in range(0, 986):
        t = y / 986
        draw.line((0, y, WIDTH, y), fill=(int(226 + 12 * t), int(236 + 6 * t), int(244 - 2 * t)))
    # High daylight windows stay visible above and beside the product monitors.
    for box in ((24, 22, 200, 148), (520, 22, 696, 148), (86, 508, 634, 900)):
        x0, y0, x1, y1 = box
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0)
            draw.line((x0, y, x1, y), fill=(int(132 + 80 * t), int(184 + 36 * t), int(220 - 8 * t)))
        draw.rectangle(box, outline=(250, 252, 253), width=8)
        draw.line(((x0 + x1) // 2, y0, (x0 + x1) // 2, y1), fill=(250, 252, 253), width=6)
        if y1 - y0 > 180:
            draw.line((x0, (y0 + y1) // 2, x1, (y0 + y1) // 2), fill=(250, 252, 253), width=6)
    draw.rectangle((118, 812, 176, 900), fill=(226, 234, 238))
    draw.rectangle((196, 768, 274, 900), fill=(232, 238, 242))
    draw.rectangle((318, 790, 378, 900), fill=(220, 230, 236))
    draw.rectangle((430, 752, 522, 900), fill=(228, 236, 240))
    draw.rectangle((548, 824, 612, 900), fill=(216, 228, 234))
    # Low office furniture stays behind Crystal and below the displays.
    draw.rectangle((28, 918, 168, 986), fill=(214, 206, 194))
    draw.rectangle((40, 900, 156, 922), fill=(196, 188, 176))
    draw.ellipse((612, 868, 668, 924), fill=(86, 132, 92))
    draw.rectangle((632, 918, 648, 986), fill=(120, 92, 68))
    for y in range(986, HEIGHT):
        t = (y - 986) / (HEIGHT - 986)
        draw.line((0, y, WIDTH, y), fill=(int(216 - 16 * t), int(198 - 14 * t), int(170 - 10 * t)))
    draw.rectangle((0, 972, WIDTH, 992), fill=(236, 234, 228))
    draw.line((0, 972, WIDTH, 972), fill=(214, 216, 214), width=2)
    image = Image.blend(image, Image.new("RGB", (WIDTH, HEIGHT), (255, 255, 255)), 0.05)
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def load_compose():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "compose_commercial",
        REPO / "commercial/crystal-30s/compose_commercial.py",
    )
    compose = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(compose)
    if compose.DISPLAYS != DISPLAYS:
        raise SystemExit("office sample displays drifted from the approved commercial layout")
    return compose


def load_cards() -> dict[str, dict[str, np.ndarray]]:
    os.environ["CRYSTAL30_ROOT"] = str(WORK / "compose-root")
    root = WORK / "compose-root"
    (root / "screens").mkdir(parents=True, exist_ok=True)
    for screen in SCREENS.glob("*.png"):
        target = root / "screens" / screen.name
        target.write_bytes(screen.read_bytes())
    compose = load_compose()
    cards: dict[str, dict[str, np.ndarray]] = {key: {} for key in DISPLAYS}
    for key, (x0, y0, x1, y1) in DISPLAYS.items():
        size = (x1 - x0, y1 - y0)
        for name in ("personal", "business", "growth"):
            cards[key][name] = cv2.cvtColor(np.array(compose.make_card(name, size)), cv2.COLOR_RGB2BGR)
        cards[key]["logo"] = cv2.cvtColor(np.array(logo_card(size)), cv2.COLOR_RGB2BGR)
    return cards


def official_logo() -> Image.Image:
    logo = Image.open(LOGO).convert("RGBA")
    alpha = np.array(logo)[:, :, 3]
    ys, xs = np.where(alpha > 20)
    if len(xs) == 0:
        raise SystemExit("official AMICOR logo has no visible pixels")
    return logo.crop((int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1))


def logo_card(size: tuple[int, int]) -> Image.Image:
    width, height = size
    # The official wordmark is navy, so it is placed on a light card.
    card = Image.new("RGBA", size, (246, 249, 251, 255))
    logo = official_logo()
    logo.thumbnail((width - 16, height - 40), Image.Resampling.LANCZOS)
    card.alpha_composite(logo, ((width - logo.size[0]) // 2, max(6, (height - 32 - logo.size[1]) // 2)))
    draw = ImageDraw.Draw(card)
    url_font = font(14 if width < 200 else 22)
    text = "getamicor.com"
    text_width = draw.textlength(text, font=url_font)
    draw.text(((width - text_width) / 2, height - 28), text, fill=(16, 78, 112), font=url_font)
    return card.convert("RGB")


def products_for_time(t: float) -> dict[str, str]:
    if t >= 8.70:
        return {"A": "logo", "B": "logo", "C": "logo"}
    if t >= 2.20:
        return {"A": "personal", "B": "business", "C": "personal"}
    return {"A": "personal", "B": "business", "C": "growth"}


def draw_monitor(frame: np.ndarray, key: str, card: np.ndarray) -> None:
    x0, y0, x1, y1 = DISPLAYS[key]
    cv2.rectangle(frame, (x0 - 8, y0 - 8), (x1 + 8, y1 + 8), (48, 52, 58), thickness=-1)
    cv2.rectangle(frame, (x0 - 8, y0 - 8), (x1 + 8, y1 + 8), (28, 32, 36), thickness=2)
    frame[y0:y1, x0:x1] = card


def matte_frame(session, frame_bgr: np.ndarray) -> np.ndarray:
    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    cut = remove(Image.fromarray(rgb), session=session)
    alpha = np.array(cut)[:, :, 3]
    return alpha


def composite(
    compose,
    plate: np.ndarray,
    frame: np.ndarray,
    alpha: np.ndarray,
    cards,
    t: float,
    scale: float,
    dx: int,
) -> np.ndarray:
    canvas = plate.copy()
    assignment = products_for_time(t)
    for key in DISPLAYS:
        draw_monitor(canvas, key, cards[key][assignment[key]])
    # Draw the contact shadow on the office first, then paste Crystal once.
    # A second paste would blend her feathered edge over pixels that already contain her.
    _warped, warped_mask = compose.scale_about_feet(frame, alpha, scale)
    shifted = compose.shift_mask(warped_mask, dx)
    ys, xs = np.where(shifted > 40)
    if len(xs):
        foot_y = int(ys.max())
        foot_x = int(np.median(xs[ys >= foot_y - 8]))
        shadow = canvas.copy()
        cv2.ellipse(shadow, (foot_x, min(HEIGHT - 8, foot_y + 4)), (78, 12), 0, 0, 360, (150, 138, 120), -1)
        canvas = cv2.addWeighted(shadow, 0.18, canvas, 0.82, 0)
    placed, _shifted = compose.paste_placed(canvas, frame, alpha, scale, dx)
    return placed


def read_motion(limit: int) -> list[np.ndarray]:
    capture = cv2.VideoCapture(str(MOTION))
    start = int(round(MOTION_START * FPS))
    for _ in range(start):
        ok, _frame = capture.read()
        if not ok:
            capture.release()
            raise SystemExit("motion take ended before the facing segment")
    frames = []
    while len(frames) < limit:
        ok, frame = capture.read()
        if not ok:
            break
        frames.append(frame)
    capture.release()
    if len(frames) < limit:
        raise SystemExit(f"motion take ended early at {len(frames)} frames")
    return frames


async def synthesize(text: str, dest: Path, rate: str) -> None:
    import edge_tts

    await edge_tts.Communicate(text, "en-US-JennyNeural", rate=rate).save(str(dest))


def trim_wav(src: Path, dest: Path) -> float:
    with wave.open(str(src), "rb") as handle:
        sr = handle.getframerate()
        samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
    win = max(1, int(0.02 * sr))
    usable = len(samples) - (len(samples) % win)
    rms = np.sqrt(np.mean(samples[:usable].reshape(-1, win).astype(np.float32) ** 2, axis=1))
    voiced = np.where(rms > 180)[0]
    if len(voiced) == 0:
        raise SystemExit(f"no speech in {src}")
    start = max(0, int(voiced[0] * win) - int(0.04 * sr))
    end = min(len(samples), int((voiced[-1] + 1) * win) + int(0.06 * sr))
    clipped = samples[start:end]
    with wave.open(str(dest), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(clipped.tobytes())
    return len(clipped) / sr


def build_narration(path: Path) -> dict:
    voice_dir = WORK / "voice"
    voice_dir.mkdir(parents=True, exist_ok=True)
    report = []
    sr = 48000
    bed = np.zeros(int(round(SECONDS * sr)), dtype=np.int16)
    previous_end = 0.0
    for name, start, caption, spoken in LINES:
        mp3 = voice_dir / f"{name}.mp3"
        raw = voice_dir / f"{name}-raw.wav"
        trimmed = voice_dir / f"{name}.wav"
        asyncio.run(synthesize(spoken, mp3, LINE_RATES[name]))
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(sr), str(raw)],
            check=True,
        )
        duration = trim_wav(raw, trimmed)
        if start < previous_end + 0.18:
            raise SystemExit(f"{name} starts before the previous line finishes")
        with wave.open(str(trimmed), "rb") as handle:
            samples = np.frombuffer(handle.readframes(handle.getnframes()), dtype=np.int16)
        offset = int(round(start * sr))
        end = offset + len(samples)
        if end > len(bed):
            raise SystemExit(f"{name} overruns the acceptance sample")
        bed[offset:end] = samples
        previous_end = start + duration
        spoken_words = 2 if name == "intro" else (8 if name == "personal" else 7)
        report.append(
            {
                "name": name,
                "start": start,
                "caption": caption,
                "spoken": spoken,
                "seconds": round(duration, 3),
                "spoken_wpm": round(spoken_words / duration * 60, 1),
            }
        )
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sr)
        handle.writeframes(bed.tobytes())
    spoken_words = 2 + 8 + 7
    voiced = sum(item["seconds"] for item in report)
    return {
        "rate": LINE_RATES,
        "lines": report,
        "spoken_words": spoken_words,
        "voiced_seconds": round(voiced, 3),
        "spoken_wpm": round(spoken_words / voiced * 60, 1),
        "pronunciation_source": "Narration was synthesized as Ahmihcore. Owner listening is still required to confirm AH-mih-kor and getamicor.com.",
    }


def caption_for_time(t: float, speech: dict | None = None) -> str:
    windows = []
    if speech:
        for line in speech["lines"]:
            windows.append((line["start"], line["start"] + line["seconds"] + 0.18, line["caption"]))
    else:
        for index, (_name, start, caption, _spoken) in enumerate(LINES):
            end = LINES[index + 1][1] if index + 1 < len(LINES) else SECONDS
            windows.append((start, end, caption))
    active = ""
    for start, end, caption in windows:
        if start <= t < end:
            active = caption
    return active


def draw_caption(frame: np.ndarray, caption: str) -> np.ndarray:
    if not caption:
        return frame
    overlay = frame.copy()
    cv2.rectangle(overlay, (28, 1216), (692, 1270), (18, 28, 36), thickness=-1)
    frame = cv2.addWeighted(overlay, 0.88, frame, 0.12, 0)
    pil = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil)
    cap_font = font(20)
    words = caption.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if draw.textlength(trial, font=cap_font) <= 630:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    y = 1222 if len(lines) == 1 else 1218
    for line in lines[:2]:
        tw = draw.textlength(line, font=cap_font)
        draw.text(((WIDTH - tw) / 2, y), line, fill=(245, 248, 250), font=cap_font)
        y += 22
    return cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)


def write_video(frames: list[np.ndarray], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-movflags",
        "+faststart",
        str(dest),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE)
    assert process.stdin is not None
    for frame in frames:
        process.stdin.write(frame.tobytes())
    process.stdin.close()
    if process.wait() != 0:
        raise SystemExit("failed to write acceptance video")


def lipsync(video: Path, audio: Path, dest: Path) -> None:
    if not (WAV2LIP / "inference.py").is_file():
        raise SystemExit("local Wav2Lip is not installed")
    # Crystal's face is small in the full-body frame. Upscale before local
    # Wav2Lip so the mouth region has more pixels, then restore delivery size.
    upscaled = WORK / "office-silent-up.mp4"
    synced_up = WORK / "office-synced-up.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(video),
            "-vf",
            "scale=1080:1920",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(upscaled),
        ],
        check=True,
    )
    # Wav2Lip reuses temp/face_boxes.npz when it exists. A cache from the
    # 720x1280 commercial would mouth the wrong region on this 1080x1920 clip.
    (WAV2LIP / "temp" / "face_boxes.npz").unlink(missing_ok=True)
    subprocess.run(
        [
            "python3",
            "inference.py",
            "--checkpoint_path",
            "checkpoints/wav2lip_gan.pth",
            "--face",
            str(upscaled),
            "--audio",
            str(audio),
            "--outfile",
            str(synced_up),
            "--pads",
            "0",
            "16",
            "0",
            "0",
            "--face_det_batch_size",
            "2",
            "--wav2lip_batch_size",
            "4",
        ],
        check=True,
        cwd=WAV2LIP,
        timeout=1200,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(synced_up),
            "-vf",
            "scale=720:1280",
            "-an",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        check=True,
    )


def main() -> None:
    assert_masters()
    WORK.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    plate = office_plate()
    cv2.imwrite(str(WORK / "office-plate.png"), plate)
    os.environ["CRYSTAL30_ROOT"] = str(WORK / "compose-root")
    compose = load_compose()
    cards = load_cards()
    source = read_motion(FRAMES)
    matte_dir = WORK / "mattes"
    matte_dir.mkdir(parents=True, exist_ok=True)
    stamp = f"{MOTION_SHA}:{MOTION_START:.3f}:{FRAMES}"
    stamp_path = matte_dir / "stamp.txt"
    if not stamp_path.exists() or stamp_path.read_text(encoding="utf-8").strip() != stamp:
        for stale in matte_dir.glob("frame-*.png"):
            stale.unlink()
        stamp_path.write_text(stamp + "\n", encoding="utf-8")
    session = None
    mattes = []
    for index, frame in enumerate(source):
        matte_path = matte_dir / f"frame-{index:03d}.png"
        if matte_path.exists():
            alpha = cv2.imread(str(matte_path), cv2.IMREAD_GRAYSCALE)
            if alpha is None:
                raise SystemExit(f"could not read {matte_path}")
        else:
            if session is None:
                session = new_session("u2net_human_seg")
            alpha = matte_frame(session, frame)
            cv2.imwrite(str(matte_path), alpha)
        mattes.append(alpha)
        if index % 24 == 0:
            print(f"matte {index}/{FRAMES}", flush=True)
    # Keep Crystal at her original size and position. Clearing the pointing
    # hand would shrink her to about 78 percent and lift her off the floor.
    # The hand passes in front of the lower Personal card; the product title stays readable.
    placements = [(1.0, 0) for _frame in source]
    composed = []
    overlap_frames = 0
    for index, (frame, alpha, (scale, dx)) in enumerate(zip(source, mattes, placements)):
        composed.append(composite(compose, plate, frame, alpha, cards, index / FPS, scale, dx))
        if compose.display_overlap(alpha, 0):
            overlap_frames += 1
        if index % 24 == 0:
            print(f"composite {index}/{FRAMES} scale={scale:.2f} dx={dx}", flush=True)
    silent = WORK / "office-silent.mp4"
    write_video(composed, silent)
    narration = WORK / "narration.wav"
    speech = build_narration(narration)
    synced = WORK / "office-synced.mp4"
    lipsync(silent, narration, synced)
    capture = cv2.VideoCapture(str(synced))
    finished = []
    index = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        if frame.shape[1] != WIDTH or frame.shape[0] != HEIGHT:
            frame = cv2.resize(frame, (WIDTH, HEIGHT))
        finished.append(draw_caption(frame, caption_for_time(index / FPS, speech)))
        index += 1
    capture.release()
    if not finished:
        raise SystemExit("lip sync produced no frames")
    while len(finished) < FRAMES:
        finished.append(finished[-1].copy())
    captioned = WORK / "office-captioned.mp4"
    write_video(finished, captioned)
    final = OUT_DIR / "crystal-office-acceptance.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(captioned),
            "-i",
            str(narration),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-shortest",
            "-movflags",
            "+faststart",
            str(final),
        ],
        check=True,
    )
    assert_masters()
    summary = {
        "output": str(final),
        "sha256": sha256(final),
        "seconds": SECONDS,
        "frames": len(finished),
        "paid_generation": False,
        "masters_preserved": True,
        "release_stop": True,
        "speech": speech,
        "setting": "bright modern daylight office",
        "presenter": "Crystal, original appearance and navy professional attire",
        "motion_start_seconds": MOTION_START,
        "logo": "assets/branding/amicor-official-source.png on a light card",
        "placement": {
            "shift_min": min(dx for _scale, dx in placements),
            "shift_max": max(dx for _scale, dx in placements),
            "scale_min": min(scale for scale, _dx in placements),
            "display_overlap_frames": overlap_frames,
            "note": "Crystal stays at original scale. Her pointing hand passes in front of the lower Personal card.",
        },
    }
    (OUT_DIR / "crystal-office-acceptance.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    repo_deliver = REPO / "commercial/crystal-office/deliver"
    repo_deliver.mkdir(parents=True, exist_ok=True)
    (repo_deliver / "crystal-office-acceptance.mp4").write_bytes(final.read_bytes())
    (repo_deliver / "acceptance-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
