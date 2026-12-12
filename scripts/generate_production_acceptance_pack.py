#!/usr/bin/env python3
"""Zero-cost production acceptance pack: voice, sync prep, photo, image, timelines."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.nova.creative_studio.brand_pronunciation import (  # noqa: E402
    recovered_commercial_script,
)
from app.core.nova.creative_studio.flags import creative_guardrails  # noqa: E402
from app.core.nova.creative_studio.image_studio import (  # noqa: E402
    capability_matrix_for_ui,
    high_resolution_export,
    local_background_replace,
    local_brand_poster,
    local_image_expand,
)
from app.core.nova.creative_studio.master_narration import create_master_narration  # noqa: E402
from app.core.nova.creative_studio.photo_restore import restore_photograph  # noqa: E402
from app.core.nova.creative_studio.production_acceptance import run_timeline_acceptance  # noqa: E402
from app.core.nova.creative_studio.script_alignment import verify_script_words  # noqa: E402
from app.core.nova.creative_studio.studio_checkout import (  # noqa: E402
    FakeStudioStripeClient,
    checkout_readiness,
    complete_test_checkout,
    create_studio_checkout_order,
    reset_studio_orders_for_tests,
    set_studio_stripe_override,
)
from app.core.nova.creative_studio.sync_proof_package import prepare_sync_proof_packages  # noqa: E402
from app.core.nova.creative_studio.voice_engine import (  # noqa: E402
    recovered_default_profile,
    save_voice_profile,
)


def main() -> int:
    out = ROOT / "evidence" / "creative_studio" / "acceptance_pack"
    out.mkdir(parents=True, exist_ok=True)

    profile = recovered_default_profile()
    save_voice_profile(profile)

    # Priority 1 — both pronunciation continuous narrations (owner must pick)
    voice_rows = []
    for variant in ("am_ih_core", "ah_mih_kor"):
        narr = create_master_narration(
            job_id=f"accept_full_{variant}",
            display_script=recovered_commercial_script(),
            voice_catalog_id="edge_jenny",
            speaking_rate="+8%",
            pronunciation_variant_id=variant,
            out_dir=out / "voice",
        )
        align = verify_script_words(
            display_script=recovered_commercial_script(),
            spoken_transcript=narr["spoken_script"],
            word_timestamps=narr["word_timestamps"],
        )
        voice_rows.append({"variant": variant, "narration": narr, "alignment": align})

    # Priority 2 — sync proof packages (no paid submit)
    sync_packages = [
        prepare_sync_proof_packages(out_dir=out / "sync_proof", pronunciation_variant_id=v)
        for v in ("am_ih_core", "ah_mih_kor")
    ]

    # Priority 3 — damaged photo restore with strength
    photo_src = out / "damaged_sample.jpg"
    img = Image.new("RGB", (360, 270), (110, 100, 90))
    d = ImageDraw.Draw(img)
    d.ellipse((120, 60, 240, 180), fill=(185, 150, 130))
    d.line((20, 40, 340, 50), fill=(220, 220, 220), width=2)  # scratch
    d.ellipse((40, 200, 80, 240), fill=(60, 40, 30))  # stain
    img = ImageEnhanceBrightness(img)
    img = img.filter(ImageFilter.GaussianBlur(2.2))
    img.save(photo_src, quality=35)
    restore = restore_photograph(photo_src, out_dir=out / "photo", strength=0.65, upscale=2)

    # Priority 4 — image studio local workflows
    poster = local_brand_poster(title="Acceptance Pack", subtitle="Local Image Studio", out_dir=out / "image")
    # White-bg product-like card for remove/replace
    card = Image.new("RGB", (400, 300), (255, 255, 255))
    cd = ImageDraw.Draw(card)
    cd.rectangle((120, 80, 280, 220), fill=(28, 75, 115))
    card_path = out / "image" / "white_bg_product.png"
    card.save(card_path)
    bg_rep = local_background_replace(card_path, out_dir=out / "image")
    expand = local_image_expand(card_path, out_dir=out / "image", pad_px=48)
    hires = high_resolution_export(poster["output_path"], out_dir=out / "image", scale=2)

    # Priority 5 — timeline acceptance + Stripe TEST simulation
    timelines = run_timeline_acceptance(
        durations=[15, 30, 60, 90],
        pronunciation_variant_id="am_ih_core",
        out_dir=out / "timelines",
    )
    checkout = checkout_readiness()
    stripe_test: dict = {"attempted": False, "live": False, "readiness": checkout}
    reset_studio_orders_for_tests()
    set_studio_stripe_override(FakeStudioStripeClient())
    try:
        started = create_studio_checkout_order(
            owner_id="acceptance-pack-owner",
            project_id="acceptance-pack-project",
            success_url="https://example.invalid/success",
            cancel_url="https://example.invalid/cancel",
            estimated_render_cost_usd=0.0,
        )
        paid = complete_test_checkout(started["order"]["id"], owner_id="acceptance-pack-owner")
        stripe_test = {
            "attempted": True,
            "live": False,
            "order_id": started["order"]["id"],
            "started_status": started["order"].get("status"),
            "paid_status": paid.get("status") if isinstance(paid, dict) else None,
            "job_status": paid.get("job_status") if isinstance(paid, dict) else None,
            "branded_as": started["order"].get("branded_as"),
            "readiness": checkout,
        }
    except Exception as exc:  # noqa: BLE001
        stripe_test = {"attempted": True, "live": False, "error": str(exc), "readiness": checkout}
    finally:
        set_studio_stripe_override(None)
        reset_studio_orders_for_tests()

    guards = creative_guardrails()
    manifest = {
        "schema": "nova_production_acceptance_pack_v1",
        "voice_profile_preserved": profile.as_dict(),
        "pronunciation_auditions": voice_rows,
        "sync_proof_packages": [
            {
                "variant": p["pronunciation_variant_id"],
                "proofs": p["proofs"],
                "paid_submit": p["paid_submit"],
                "package_path": p["package_path"],
            }
            for p in sync_packages
        ],
        "photo_restore": restore,
        "image_studio": {
            "capabilities": capability_matrix_for_ui(),
            "poster": poster,
            "background_replace": bg_rep,
            "expand": expand,
            "hires": hires,
        },
        "timelines": timelines,
        "stripe_test": stripe_test,
        "guards": {
            "LIVE_STRIPE_BLOCKED": guards.get("LIVE_STRIPE_BLOCKED"),
            "VOICE_PROVIDER_LIVE_ENABLED": guards.get("VOICE_PROVIDER_LIVE_ENABLED"),
            "VIDEO_PROVIDER_LIVE_ENABLED": guards.get("VIDEO_PROVIDER_LIVE_ENABLED"),
            "IMAGE_PROVIDER_LIVE_ENABLED": guards.get("IMAGE_PROVIDER_LIVE_ENABLED"),
        },
        "commercially_ready": False,
        "full_commercial_blocked_until_narration_approved": True,
        "paid_spend_usd": 0.0,
    }
    path = out / "ACCEPTANCE_MANIFEST.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "manifest": str(path), "timelines_passed": timelines.get("all_passed")}, indent=2))
    return 0


def ImageEnhanceBrightness(img: Image.Image) -> Image.Image:
    from PIL import ImageEnhance

    return ImageEnhance.Brightness(img).enhance(0.85)


if __name__ == "__main__":
    raise SystemExit(main())
