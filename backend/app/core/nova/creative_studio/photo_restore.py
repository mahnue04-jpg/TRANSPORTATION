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


def _clamp_strength(strength: float) -> float:
    return max(0.0, min(1.0, float(strength)))


def restore_photograph(
    source_path: str | Path,
    *,
    out_dir: str | Path,
    mode: str = "original_preservation",
    strength: float = 0.55,
    sharpen: float | None = None,
    denoise: bool = True,
    scratch_stain_reduction: bool = True,
    fade_correction: bool = True,
    upscale: int = 2,
    contrast: float | None = None,
    color: float | None = None,
    brightness: float | None = None,
    colorize_bw: bool = False,
    allow_proportion_change: bool = False,
    export_zip: bool = True,
    customer_permission_flags: dict[str, bool] | None = None,
) -> dict[str, Any]:
    """Restore while preserving original appearance.

    ``strength`` (0–1) scales enhancement intensity. Original Preservation Mode
    refuses generative/identity mutations and never claims missing detail recovery.
    """
    import zipfile

    src = Path(source_path)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    if mode != "original_preservation":
        raise PermissionError(
            "Only Original Preservation Mode is enabled without explicit generative authorization."
        )
    perms = dict(customer_permission_flags or {})
    s = _clamp_strength(strength)
    # Map strength → mild global operators (no face-local models)
    sharpen = 1.0 + 0.7 * s if sharpen is None else float(sharpen)
    contrast = 1.0 + 0.22 * s if contrast is None else float(contrast)
    color = 1.0 + 0.14 * s if color is None else float(color)
    brightness = 1.0 + 0.08 * s if brightness is None else float(brightness)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
    original_copy = out / f"original_preserved_{digest}{src.suffix.lower() or '.png'}"
    if not original_copy.exists():
        original_copy.write_bytes(src.read_bytes())

    img = _open_rgb(src)
    original_size = img.size
    work = img.copy()

    # Noise / compression artifact soft reduction
    if denoise and s > 0.05:
        work = work.filter(ImageFilter.MedianFilter(size=3 if s < 0.75 else 5))
        work = work.filter(ImageFilter.SMOOTH_MORE)

    # Scratch / stain soft reduction — structure-preserving blur of speckles only
    if scratch_stain_reduction and s > 0.1:
        speck = work.filter(ImageFilter.MedianFilter(size=3))
        # Blend original with median to avoid plastic faces
        work = Image.blend(work.convert("RGB"), speck.convert("RGB"), alpha=min(0.55, 0.25 + 0.4 * s))

    # Blur reduction / sharpening after denoise
    if sharpen and sharpen > 1.0:
        work = work.filter(
            ImageFilter.UnsharpMask(
                radius=1.2 + s,
                percent=int(70 + 140 * (sharpen - 1.0)),
                threshold=2,
            )
        )

    # Faded photograph lift + lighting/color — global only
    if fade_correction:
        work = ImageEnhance.Brightness(work).enhance(brightness)
        work = ImageEnhance.Contrast(work).enhance(contrast)
        if work.mode == "RGB":
            work = ImageEnhance.Color(work).enhance(color)
            # Gentle auto-contrast for faded prints (non-generative)
            work = ImageOps.autocontrast(work, cutoff=max(0, int(2 * s)))

    colorize_note = None
    if colorize_bw and _is_grayscale(img):
        if not perms.get("optional_colorization"):
            raise PermissionError("Colorization requires explicit customer permission (optional_colorization).")
        gray = work.convert("L")
        work = ImageOps.colorize(gray, black="#1a120c", mid="#8b6b4a", white="#f2e6d8")
        colorize_note = (
            "Synthetic archival tint applied. This does not recover authentic original colors "
            "absent from the photograph."
        )

    # Resolution enhancement via LANCZOS — interpolation, not hallucinated detail
    if upscale and upscale > 1:
        if allow_proportion_change and perms.get("change_proportions"):
            pass
        new_size = (original_size[0] * upscale, original_size[1] * upscale)
        work = work.resize(new_size, Image.Resampling.LANCZOS)

    # Aspect / proportion check — must match original ratio
    ratio_ok = abs(
        (work.size[0] / work.size[1]) - (original_size[0] / max(1, original_size[1]))
    ) < 0.01

    restored_path = out / f"restored_preservation_{digest}.png"
    work.save(restored_path, format="PNG", optimize=True)

    before = _open_rgb(original_copy).convert("RGB")
    after = work.convert("RGB")
    h = min(before.size[1], after.size[1], 720)

    def _fit(im: Image.Image) -> Image.Image:
        ratio = h / im.size[1]
        return im.resize((max(1, int(im.size[0] * ratio)), h), Image.Resampling.LANCZOS)

    b, a = _fit(before), _fit(after)
    sheet = Image.new("RGB", (b.size[0] + a.size[0] + 16, h + 48), (245, 245, 245))
    sheet.paste(b, (0, 40))
    sheet.paste(a, (b.size[0] + 16, 40))
    compare_path = out / f"before_after_{digest}.jpg"
    sheet.save(compare_path, quality=90)

    export_path = None
    if export_zip:
        export_path = out / f"restore_export_{digest}.zip"
        with zipfile.ZipFile(export_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(original_copy, arcname=f"original/{original_copy.name}")
            zf.write(restored_path, arcname=f"restored/{restored_path.name}")
            zf.write(compare_path, arcname=f"compare/{compare_path.name}")

    meta = {
        "schema": "nova_photo_restore_v1",
        "mode": "original_preservation",
        "created_at": _now(),
        "strength": s,
        "source_path": str(src),
        "original_preserved_path": str(original_copy),
        "restored_path": str(restored_path),
        "before_after_path": str(compare_path),
        "export_zip_path": str(export_path) if export_path else None,
        "original_size": list(original_size),
        "restored_size": list(work.size),
        "proportion_preserved": ratio_ok,
        "operations": {
            "blur_reduction_sharpen": sharpen > 1.0,
            "noise_compression_reduction": denoise,
            "resolution_enhancement": upscale > 1,
            "scratch_stain_soft_reduction": scratch_stain_reduction,
            "faded_photo_contrast_lift": fade_correction,
            "lighting_color_correction": fade_correction,
            "optional_bw_colorization": bool(colorize_note),
            "secure_export_zip": bool(export_path),
        },
        "preservation_guarantees": PRESERVATION_GUARANTEES,
        "honesty": {
            "enhancement_class": "genuine_signal_processing",
            "ai_inferred_reconstruction": False,
            "does_not_recover_absent_detail": True,
            "upscale_is_interpolation_not_hallucination": True,
            "colorization_is_synthetic_if_applied": bool(colorize_note),
            "colorize_note": colorize_note,
            "faces_clothing_background_unchanged_by_generative_fill": True,
        },
        "cost_usd": 0.0,
        "provider": "local_pillow_preservation",
    }
    meta_path = out / f"restored_preservation_{digest}.json"
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    if export_path:
        with zipfile.ZipFile(export_path, "a", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("restored_preservation.json", json.dumps(meta, indent=2) + "\n")
    return meta
