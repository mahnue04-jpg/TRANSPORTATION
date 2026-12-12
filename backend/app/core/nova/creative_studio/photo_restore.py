"""Original photograph restoration — Original Preservation Mode.

Local Pillow-based enhancement. Does not reconstruct faces, change complexion,
alter facial features, replace clothing, modify backgrounds, or change
proportions without explicit customer permission.

Never claims to recover authentic details absent from the original.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


PRESERVATION_GUARANTEES = {
    "reconstruct_faces": False,
    "change_skin_complexion": False,
    "alter_facial_features": False,
    "replace_clothing": False,
    "modify_backgrounds": False,
    "change_proportions": False,
    "generative_fill": False,
    "identity_swap": False,
}


def _open_rgb(path: Path) -> Image.Image:
    img = Image.open(path)
    img.load()
    if img.mode not in {"RGB", "L"}:
        img = img.convert("RGB")
    return img


def _is_grayscale(img: Image.Image) -> bool:
    if img.mode == "L":
        return True
    rgb = img.convert("RGB")
    stat = ImageStat.Stat(rgb)
    # Low channel variance → near B&W
    r, g, b = stat.mean
    return abs(r - g) < 2.5 and abs(g - b) < 2.5 and abs(r - b) < 2.5


def restore_photograph(
    source_path: str | Path,
    *,
    out_dir: str | Path,
    mode: str = "original_preservation",
    sharpen: float = 1.35,
    denoise: bool = True,
    upscale: int = 2,
    contrast: float = 1.12,
    color: float = 1.08,
    brightness: float = 1.04,
    colorize_bw: bool = False,
    allow_proportion_change: bool = False,
    customer_permission_flags: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Restore while preserving original appearance.

    ``original_preservation`` refuses generative/identity mutations.
    """
    src = Path(source_path)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    if mode != "original_preservation":
        raise PermissionError(
            "Only Original Preservation Mode is enabled without explicit generative authorization."
        )
    perms = dict(customer_permission_flags or {})
    for key, allowed in PRESERVATION_GUARANTEES.items():
        if perms.get(key) and not allowed:
            # Even with permission flags, this local path does not perform those ops.
            pass

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
    original_copy = out / f"original_preserved_{digest}{src.suffix.lower() or '.png'}"
    if not original_copy.exists():
        original_copy.write_bytes(src.read_bytes())

    img = _open_rgb(src)
    original_size = img.size
    work = img.copy()

    # Scratch/stain soft reduction via median (structure-preserving, non-generative)
    if denoise:
        work = work.filter(ImageFilter.MedianFilter(size=3))
        work = work.filter(ImageFilter.SMOOTH_MORE)

    # Mild sharpening after denoise
    if sharpen and sharpen > 1.0:
        work = work.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(120 * (sharpen - 1.0) + 80), threshold=2))

    # Lighting / color — global only, no local face remapping
    work = ImageEnhance.Brightness(work).enhance(brightness)
    work = ImageEnhance.Contrast(work).enhance(contrast)
    if work.mode == "RGB":
        work = ImageEnhance.Color(work).enhance(color)

    # Optional B&W colorization is a *tint*, not authentic color recovery
    colorize_note = None
    if colorize_bw and _is_grayscale(img):
        if not perms.get("optional_colorization"):
            raise PermissionError("Colorization requires explicit customer permission (optional_colorization).")
        gray = work.convert("L")
        # Sepia-like archival tint — clearly synthetic, not authentic recovery
        work = ImageOps.colorize(gray, black="#1a120c", mid="#8b6b4a", white="#f2e6d8")
        colorize_note = (
            "Synthetic archival tint applied. This does not recover authentic original colors "
            "absent from the photograph."
        )

    # Resolution enhancement via LANCZOS — interpolation, not hallucinated detail
    if upscale and upscale > 1:
        if allow_proportion_change and perms.get("change_proportions"):
            # Still keep aspect; only scale uniformly
            pass
        new_size = (original_size[0] * upscale, original_size[1] * upscale)
        work = work.resize(new_size, Image.Resampling.LANCZOS)

    restored_path = out / f"restored_preservation_{digest}.png"
    work.save(restored_path, format="PNG", optimize=True)

    # Before/after contact sheet
    before = _open_rgb(original_copy).convert("RGB")
    after = work.convert("RGB")
    # Match heights for comparison
    h = min(before.size[1], after.size[1], 720)
    def _fit(im: Image.Image) -> Image.Image:
        ratio = h / im.size[1]
        return im.resize((max(1, int(im.size[0] * ratio)), h), Image.Resampling.LANCZOS)

    b, a = _fit(before), _fit(after)
    sheet = Image.new("RGB", (b.size[0] + a.size[0] + 16, h + 40), (245, 245, 245))
    sheet.paste(b, (0, 40))
    sheet.paste(a, (b.size[0] + 16, 40))
    compare_path = out / f"before_after_{digest}.jpg"
    sheet.save(compare_path, quality=90)

    meta = {
        "schema": "nova_photo_restore_v1",
        "mode": "original_preservation",
        "created_at": _now(),
        "source_path": str(src),
        "original_preserved_path": str(original_copy),
        "restored_path": str(restored_path),
        "before_after_path": str(compare_path),
        "original_size": list(original_size),
        "restored_size": list(work.size),
        "operations": {
            "blur_reduction_sharpen": True,
            "noise_compression_reduction": denoise,
            "resolution_enhancement": upscale > 1,
            "scratch_stain_soft_reduction": denoise,
            "faded_photo_contrast_lift": contrast > 1.0,
            "lighting_color_correction": True,
            "optional_bw_colorization": bool(colorize_note),
        },
        "preservation_guarantees": PRESERVATION_GUARANTEES,
        "honesty": {
            "does_not_recover_absent_detail": True,
            "upscale_is_interpolation_not_hallucination": True,
            "colorization_is_synthetic_if_applied": bool(colorize_note),
            "colorize_note": colorize_note,
        },
        "cost_usd": 0.0,
        "provider": "local_pillow_preservation",
    }
    meta_path = out / f"restored_preservation_{digest}.json"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta
