"""Generative AI Image Studio facade for Creative Studio.

Text-to-image / image-to-image / edit capabilities are catalogued and routed
through existing gated providers. Local safe operations run without LIVE flags.
Paid OpenAI/fal generation requires owner LIVE enablement + spend approval.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageFilter

from .flags import creative_guardrails, image_provider_configured, image_provider_live_enabled


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


CAPABILITIES = [
    {"id": "text_to_image", "label": "Text-to-image", "local": False, "gated": True},
    {"id": "image_to_image", "label": "Image-to-image", "local": False, "gated": True},
    {"id": "product_photography", "label": "Product photography", "local": False, "gated": True},
    {"id": "business_ads", "label": "Business advertisements", "local": False, "gated": True},
    {"id": "social_graphics", "label": "Social media graphics", "local": True, "gated": False},
    {"id": "posters_flyers", "label": "Posters, flyers and banners", "local": True, "gated": False},
    {"id": "background_removal", "label": "Background removal", "local": True, "gated": False, "quality": "simple_threshold"},
    {"id": "object_removal", "label": "Object removal", "local": False, "gated": True},
    {"id": "image_expansion", "label": "Image expansion / outpaint", "local": False, "gated": True},
    {"id": "brand_consistency", "label": "Brand consistency overlays", "local": True, "gated": False},
    {"id": "hires_export", "label": "High-resolution exports", "local": True, "gated": False},
]


def studio_status() -> dict[str, Any]:
    guards = creative_guardrails()
    return {
        "schema": "nova_image_studio_status_v1",
        "capabilities": CAPABILITIES,
        "image_provider_configured": image_provider_configured(),
        "image_provider_live_enabled": image_provider_live_enabled(),
        "live_stripe_blocked": bool(guards.get("LIVE_STRIPE_BLOCKED")),
        "paid_generation_authorized": False,
        "note": "Paid text-to-image requires NOVA_CREATIVE_IMAGE_LIVE_ENABLED and owner spend approval.",
    }


def estimate_generation_cost(*, capability: str = "text_to_image") -> dict[str, Any]:
    # Honest placeholder estimates — not a live price probe
    table = {
        "text_to_image": 0.04,
        "image_to_image": 0.04,
        "product_photography": 0.08,
        "business_ads": 0.08,
        "object_removal": 0.06,
        "image_expansion": 0.08,
    }
    return {
        "capability": capability,
        "estimated_usd": table.get(capability, 0.05),
        "currency": "USD",
        "binding": False,
        "requires_owner_approval": capability not in {
            "social_graphics",
            "posters_flyers",
            "background_removal",
            "brand_consistency",
            "hires_export",
        },
    }


def local_background_remove_simple(
    source_path: str | Path,
    *,
    out_dir: str | Path,
    threshold: int = 245,
) -> dict[str, Any]:
    """Simple near-white background removal — not ML matting."""
    src = Path(source_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGBA")
    pixels = img.getdata()
    new_px = []
    for r, g, b, a in pixels:
        if r >= threshold and g >= threshold and b >= threshold:
            new_px.append((r, g, b, 0))
        else:
            new_px.append((r, g, b, a))
    img.putdata(new_px)
    dest = out / f"{src.stem}_bg_removed.png"
    img.save(dest)
    meta = {
        "schema": "nova_local_bg_remove_v1",
        "created_at": _now(),
        "source_path": str(src),
        "output_path": str(dest),
        "method": "near_white_threshold",
        "threshold": threshold,
        "cost_usd": 0.0,
        "honesty": "Not ML segmentation; best for white/studio backdrops.",
    }
    Path(str(dest) + ".json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def local_brand_poster(
    *,
    title: str,
    subtitle: str,
    out_dir: str | Path,
    size: tuple[int, int] = (1080, 1350),
    brand_primary: str = "#1c4b73",
    brand_accent: str = "#c47b2b",
) -> dict[str, Any]:
    """Local social/poster graphic without paid image models."""
    from PIL import ImageDraw, ImageFont

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, brand_primary)
    draw = ImageDraw.Draw(img)
    # Accent bar
    draw.rectangle([0, size[1] - 160, size[0], size[1]], fill=brand_accent)
    font = ImageFont.load_default()
    draw.text((64, 120), "AMICOR Nova", fill="#ffffff", font=font)
    draw.text((64, 200), title[:80], fill="#ffffff", font=font)
    draw.text((64, 280), subtitle[:120], fill="#d7e6f5", font=font)
    draw.text((64, size[1] - 100), "getamicor.com", fill="#132033", font=font)
    dest = out / "local_brand_poster.png"
    img.save(dest)
    return {
        "schema": "nova_local_brand_poster_v1",
        "created_at": _now(),
        "output_path": str(dest),
        "size": list(size),
        "cost_usd": 0.0,
        "provider": "local_pillow",
    }


def request_gated_generation(payload: dict[str, Any]) -> dict[str, Any]:
    """Refuse paid generation unless LIVE image flag is on — never auto-spend."""
    if not image_provider_live_enabled():
        return {
            "accepted": False,
            "error_code": "IMAGE_PROVIDER_LIVE_DISABLED",
            "message": "Paid image generation is disabled. Enable only with owner authorization.",
            "estimate": estimate_generation_cost(capability=str(payload.get("capability") or "text_to_image")),
            "status": studio_status(),
        }
    if not image_provider_configured():
        return {
            "accepted": False,
            "error_code": "IMAGE_PROVIDER_NOT_CONFIGURED",
            "message": "No image provider credential configured.",
        }
    if not payload.get("owner_spend_authorized"):
        return {
            "accepted": False,
            "error_code": "OWNER_SPEND_REQUIRED",
            "message": "Owner spend authorization required before paid image generation.",
            "estimate": estimate_generation_cost(capability=str(payload.get("capability") or "text_to_image")),
        }
    # Existing service.request_image_generation remains the live path when flags allow.
    return {
        "accepted": False,
        "error_code": "USE_EXISTING_PROJECT_IMAGE_ROUTE",
        "message": (
            "Use the existing project image-generation route after LIVE enablement. "
            "This facade will not submit a second unpaid path."
        ),
        "route": "POST /api/nova/creative/projects/{project_id}/images/generate",
    }


def local_background_replace(
    source_path: str | Path,
    *,
    out_dir: str | Path,
    replacement_color: tuple[int, int, int] = (28, 75, 115),
    threshold: int = 245,
) -> dict[str, Any]:
    """Replace near-white background with a solid brand color (local, non-ML)."""
    src = Path(source_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGBA")
    bg = Image.new("RGBA", img.size, (*replacement_color, 255))
    pixels = img.getdata()
    new_px = []
    for r, g, b, a in pixels:
        if r >= threshold and g >= threshold and b >= threshold:
            new_px.append((0, 0, 0, 0))
        else:
            new_px.append((r, g, b, a))
    img.putdata(new_px)
    composed = Image.alpha_composite(bg, img).convert("RGB")
    dest = out / f"{src.stem}_bg_replaced.png"
    composed.save(dest)
    return {
        "schema": "nova_local_bg_replace_v1",
        "created_at": _now(),
        "output_path": str(dest),
        "method": "near_white_threshold_solid_fill",
        "cost_usd": 0.0,
        "gated_ml_matting": False,
        "honesty": "Not generative background synthesis; solid fill only.",
    }


def local_image_expand(
    source_path: str | Path,
    *,
    out_dir: str | Path,
    pad_px: int = 64,
    fill: tuple[int, int, int] = (244, 247, 251),
) -> dict[str, Any]:
    """Canvas pad expansion — not generative outpainting."""
    src = Path(source_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGB")
    canvas = Image.new("RGB", (img.size[0] + 2 * pad_px, img.size[1] + 2 * pad_px), fill)
    canvas.paste(img, (pad_px, pad_px))
    dest = out / f"{src.stem}_expanded.png"
    canvas.save(dest)
    return {
        "schema": "nova_local_image_expand_v1",
        "created_at": _now(),
        "output_path": str(dest),
        "pad_px": pad_px,
        "cost_usd": 0.0,
        "honesty": "Canvas padding only — not AI outpainting / content-aware expand.",
        "gated_generative_expand": True,
    }


def local_object_soften(
    source_path: str | Path,
    *,
    out_dir: str | Path,
    box: tuple[int, int, int, int],
) -> dict[str, Any]:
    """Soft blur a rectangular region — not true object removal/inpaint."""
    src = Path(source_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGB")
    x0, y0, x1, y1 = box
    region = img.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(radius=8))
    img.paste(region, (x0, y0))
    dest = out / f"{src.stem}_region_softened.png"
    img.save(dest)
    return {
        "schema": "nova_local_object_soften_v1",
        "created_at": _now(),
        "output_path": str(dest),
        "box": list(box),
        "cost_usd": 0.0,
        "honesty": "Region blur only — not generative object removal.",
        "gated_true_object_removal": True,
    }


def high_resolution_export(
    source_path: str | Path,
    *,
    out_dir: str | Path,
    scale: int = 2,
    format: str = "png",
) -> dict[str, Any]:
    src = Path(source_path)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(src)
    if scale > 1:
        img = img.resize((img.size[0] * scale, img.size[1] * scale), Image.Resampling.LANCZOS)
    ext = "png" if format.lower() == "png" else "jpg"
    dest = out / f"{src.stem}_hires.{ext}"
    if ext == "png":
        img.save(dest, optimize=True)
    else:
        img.convert("RGB").save(dest, quality=95)
    return {
        "schema": "nova_hires_export_v1",
        "created_at": _now(),
        "output_path": str(dest),
        "size": list(img.size),
        "cost_usd": 0.0,
        "method": "lanczos_interpolation",
    }


def capability_matrix_for_ui() -> dict[str, Any]:
    """Clear local vs gated split for dashboard controls."""
    local = [c for c in CAPABILITIES if not c.get("gated")]
    gated = [c for c in CAPABILITIES if c.get("gated")]
    return {
        "local_available_now": local
        + [
            {"id": "background_replace_solid", "label": "Background replace (solid)", "local": True},
            {"id": "canvas_expand", "label": "Canvas expand (pad)", "local": True},
            {"id": "region_soften", "label": "Region soften (not inpaint)", "local": True},
            {"id": "hires_export_lanczos", "label": "Hi-res export", "local": True},
        ],
        "gated_paid_provider": gated,
        "status": studio_status(),
    }
