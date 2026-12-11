#!/usr/bin/env python3
"""Render a full ~30s AMICOR walking commercial with natural neural narration.

Zero paid spend. LIVE providers stay off. Uses prepared Genova studio plate.
Does not reuse the short 15s wav — synthesizes fresh edge-tts for full coverage.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "evidence" / "creative_studio" / "productions"
GENOVA_DIR = ROOT / "evidence" / "creative_studio" / "genova"
PLATE = GENOVA_DIR / "genova_presenter_plate_720x1280.png"

# Natural commercial VO sized to land ~28–30s after edge-tts rate fit.
FULL_30S_SCRIPT = (
    "Meet AMICOR Nova — one trusted workspace for freight, creative, and growth. "
    "Busywork piles up fast for owners, and it steals focus from work that matters. "
    "Nova helps organize requests, follow-ups, documents, and next steps, with drafts you review first. "
    "Plan the work, prove the quality, and deliver with owner control. "
    "Keep ownership with you at every step. "
    "Visit getamicor.com to explore AMICOR Nova today."
)


def _build_consistent_genova_plate(path: Path) -> None:
    """Stable 720x1280 Genova plate (same silhouette for entire commercial)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    w, h = 720, 1280
    img = Image.new("RGB", (w, h), (16, 32, 54))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        b = y / max(1, h - 1)
        draw.line([(0, y), (w, y)], fill=(int(16 + 20 * b), int(32 + 34 * b), int(54 + 26 * b)))
    # Soft key light behind upper torso / face
    draw.ellipse((int(w * 0.10), int(h * 0.04), int(w * 0.90), int(h * 0.42)), fill=(42, 78, 118))
    draw.ellipse((int(w * 0.22), int(h * 0.08), int(w * 0.78), int(h * 0.34)), fill=(54, 94, 136))
    draw.rectangle((0, int(h * 0.80), w, h), fill=(20, 36, 54))

    cx = w // 2
    skin = (204, 156, 118)
    skin_shadow = (176, 126, 94)
    hair = (36, 24, 18)
    blazer = (30, 82, 138)
    blazer_dark = (20, 56, 98)
    shirt = (240, 244, 248)
    pants = (28, 40, 62)
    shoes = (22, 22, 26)

    # Consistent standing pose — wider legs than stick figure for silhouette stability
    hip_y = int(h * 0.64)
    base_y = int(h * 0.92)
    draw.rounded_rectangle((cx - 34, hip_y, cx - 8, base_y - 10), radius=10, fill=pants)
    draw.rounded_rectangle((cx + 8, hip_y, cx + 34, base_y - 10), radius=10, fill=pants)
    draw.ellipse((cx - 48, base_y - 16, cx - 12, base_y + 6), fill=shoes)
    draw.ellipse((cx + 12, base_y - 16, cx + 48, base_y + 6), fill=shoes)

    # Torso / blazer
    draw.rounded_rectangle((cx - 86, int(h * 0.40), cx + 86, hip_y + 12), radius=40, fill=blazer)
    draw.rectangle((cx - 24, int(h * 0.44), cx + 24, int(h * 0.58)), fill=shirt)
    draw.polygon(
        [(cx - 20, int(h * 0.44)), (cx - 78, hip_y), (cx - 56, hip_y), (cx - 8, int(h * 0.50))],
        fill=blazer_dark,
    )
    draw.polygon(
        [(cx + 20, int(h * 0.44)), (cx + 78, hip_y), (cx + 56, hip_y), (cx + 8, int(h * 0.50))],
        fill=blazer_dark,
    )

    # Arms (slight outward for walk plate)
    draw.line([(cx - 70, int(h * 0.48)), (cx - 110, int(h * 0.62))], fill=blazer, width=16)
    draw.line([(cx + 70, int(h * 0.48)), (cx + 110, int(h * 0.62))], fill=blazer, width=16)
    draw.ellipse((cx - 128, int(h * 0.58), cx - 96, int(h * 0.66)), fill=skin)
    draw.ellipse((cx + 96, int(h * 0.58), cx + 128, int(h * 0.66)), fill=skin)

    # Face in upper third; mouth near ~0.38 for phoneme overlay
    face_cx, face_cy = cx, int(h * 0.30)
    head_r = 58
    draw.ellipse(
        (face_cx - head_r - 8, face_cy - head_r - 18, face_cx + head_r + 8, face_cy + 20),
        fill=hair,
    )
    draw.ellipse((face_cx - head_r, face_cy - head_r + 4, face_cx + head_r, face_cy + head_r - 4), fill=skin)
    # Soft jaw shadow for depth consistency
    draw.ellipse((face_cx - 36, face_cy + 18, face_cx + 36, face_cy + 42), fill=skin_shadow)
    # Eyes + closed-mouth baseline (engine opens mouth via overlay)
    draw.ellipse((face_cx - 22, face_cy - 8, face_cx - 10, face_cy + 4), fill=(24, 20, 18))
    draw.ellipse((face_cx + 10, face_cy - 8, face_cx + 22, face_cy + 4), fill=(24, 20, 18))
    mouth_y = int(h * 0.38)
    draw.rounded_rectangle((face_cx - 16, mouth_y - 3, face_cx + 16, mouth_y + 5), radius=4, fill=(150, 70, 70))

    # Neck
    draw.rectangle((cx - 14, face_cy + head_r - 10, cx + 14, int(h * 0.42)), fill=skin)

    # Honesty footer burned into plate file metadata via caption strip
    draw.rectangle((0, h - 36, w, h), fill=(10, 18, 28))
    draw.text((24, h - 28), "PREPARED STUDIO PLATE · local walk-illusion · not paid photoreal", fill=(200, 210, 220))

    img.save(path, format="PNG")
    img.close()


def main() -> int:
    from app.core.nova.creative_studio.walking_presenter import (
        render_walking_commercial_30s,
        validate_presenter_mp4,
    )

    GENOVA_DIR.mkdir(parents=True, exist_ok=True)
    _build_consistent_genova_plate(PLATE)

    dest = OUT_DIR / "C_amicor_commercial_30s.mp4"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    result = render_walking_commercial_30s(
        output_mp4=dest,
        script=FULL_30S_SCRIPT,
        presenter_image=PLATE,
        license_status="AMBER",
        # Intentionally omit approved_narration_path so full neural VO is synthesized.
    )
    probe = validate_presenter_mp4(dest, min_seconds=28.0, max_seconds=32.0)

    # Copy sidecar wav/srt if produced beside mp4
    for ext in (".wav", ".srt"):
        sibling = dest.with_suffix(ext)
        alt = Path(str(result.get("wav_path" if ext == ".wav" else "subtitle_path") or ""))
        if alt.is_file() and alt.resolve() != sibling.resolve():
            shutil.copy2(alt, sibling)

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "script": FULL_30S_SCRIPT,
        "word_count": len(FULL_30S_SCRIPT.split()),
        "plate": str(PLATE.relative_to(ROOT)),
        "output": str(dest.relative_to(ROOT)),
        "visual_mode": result.get("visual_mode"),
        "render_mode": result.get("render_mode"),
        "duration_seconds": result.get("duration_seconds"),
        "narration": {
            k: result.get("narration", {}).get(k) if isinstance(result.get("narration"), dict) else result.get(k)
            for k in (
                "engine",
                "duration_seconds",
                "speech_rate_used",
                "voice",
                "paid_provider_charges",
            )
        },
        "lip_sync": result.get("lip_sync"),
        "visible_end_card": result.get("visible_end_card"),
        "paid_provider_charges": result.get("paid_provider_charges"),
        "validation": probe,
        "honesty": (
            "Prepared studio Genova plate + local walk-illusion + full neural edge-tts narration. "
            "Not Kling/fal/D-ID photoreal."
        ),
    }
    # Flatten narration fields from top-level result keys when present
    for key in ("speech_rate_used", "audio_path", "subtitle_path", "wav_path"):
        if result.get(key) is not None:
            summary[key] = result.get(key)
    if isinstance(result.get("narration"), dict):
        summary["narration"] = {
            k: result["narration"].get(k)
            for k in (
                "engine",
                "duration_seconds",
                "speech_rate_used",
                "voice",
                "paid_provider_charges",
                "rate",
            )
            if k in result["narration"] or result["narration"].get(k) is not None
        }

    out_json = OUT_DIR / "C_amicor_full30_render.json"
    out_json.write_text(json.dumps(summary, indent=2, default=str) + "\n")
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
