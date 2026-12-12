#!/usr/bin/env python3
"""Generate free edge-tts pronunciation + narration audition samples (no paid providers)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.nova.creative_studio.brand_pronunciation import (  # noqa: E402
    recovered_commercial_script,
    recovered_settings,
)
from app.core.nova.creative_studio.lipsync_strategy import strategy_report  # noqa: E402
from app.core.nova.creative_studio.master_narration import create_master_narration  # noqa: E402
from app.core.nova.creative_studio.voice_engine import (  # noqa: E402
    provider_evaluation,
    save_voice_profile,
    synthesize_preview,
    recovered_default_profile,
)


def main() -> int:
    out = ROOT / "evidence" / "creative_studio" / "voice_auditions"
    out.mkdir(parents=True, exist_ok=True)

    brand_line = "AMICOR Nova. Visit getamicor.com."
    samples = []

    for variant in ("am_ih_core", "ah_mih_kor"):
        for voice_id, rate in (
            ("edge_jenny", "+8%"),
            ("edge_aria", "+8%"),
            ("edge_guy", "+8%"),
            ("edge_jenny", "+0%"),
        ):
            stem = f"brand_{variant}_{voice_id}_{rate.replace('%', 'pct').replace('+', 'p')}"
            meta = synthesize_preview(
                text=brand_line,
                voice_catalog_id=voice_id,
                speaking_rate=rate,
                pronunciation_variant_id=variant,
                out_dir=out,
                filename_stem=stem,
            )
            samples.append(meta)

    # Short complete narration samples (both pronunciations, recovered Jenny +8%)
    narrations = []
    for variant in ("am_ih_core", "ah_mih_kor"):
        job = create_master_narration(
            job_id=f"audition_{variant}",
            display_script=recovered_commercial_script(),
            voice_catalog_id="edge_jenny",
            speaking_rate="+8%",
            pronunciation_variant_id=variant,
            out_dir=out,
        )
        narrations.append(job)

    # Short 8s-ish sync-proof narration segment (voice only — video not generated)
    short_script = (
        "Meet AMICOR Nova — your trusted AI workspace. "
        "Visit getamicor.com to explore AMICOR Nova today."
    )
    short_proofs = []
    for variant in ("am_ih_core", "ah_mih_kor"):
        job = create_master_narration(
            job_id=f"short_proof_{variant}",
            display_script=short_script,
            voice_catalog_id="edge_jenny",
            speaking_rate="+8%",
            pronunciation_variant_id=variant,
            out_dir=out,
        )
        short_proofs.append(job)

    profile = recovered_default_profile()
    save_voice_profile(profile)

    manifest = {
        "schema": "nova_voice_audition_manifest_v1",
        "cost_usd": 0.0,
        "paid_providers_used": False,
        "live_stripe": "disabled",
        "brand_line": brand_line,
        "brand_samples": samples,
        "full_narration_samples": narrations,
        "short_sync_proof_narration_only": short_proofs,
        "recovered_settings": recovered_settings(),
        "voice_provider_evaluation": provider_evaluation(),
        "lipsync_strategy": strategy_report(),
        "owner_actions_required": [
            "Listen to brand pronunciation samples for both AM ih core and AH-mih-kor",
            "Approve one pronunciation variant via Creative Studio or explicit owner message",
            "Approve Jenny +8% (recovered) or pick another free voice profile",
            "Approve short narration before any paid Genova lipsync proof",
            "Authorize Option A ($0.014) or Option B (standing I2V + lipsync) spend explicitly",
        ],
        "proposed_short_sync_proof": strategy_report()["short_proof"],
        "spending_request": {
            "authorized_automatically": False,
            "prior_combined_spend_usd": 2.9462,
            "remaining_of_prior_8_usd_budget_approx": 5.0538,
            "new_request_items": [
                {
                    "id": "short_sync_proof_option_A",
                    "description": "Kling lipsync on existing Genova still using approved short narration",
                    "estimated_usd": 0.014,
                },
                {
                    "id": "short_sync_proof_option_B",
                    "description": "Short standing I2V (~8s @ $0.07/s) + Kling lipsync",
                    "estimated_usd": 0.574,
                    "breakdown": {"standing_i2v_8s": 0.56, "lipsync": 0.014},
                },
            ],
            "full_30s_commercial": "NOT REQUESTED — blocked until short proof passes owner review",
        },
    }
    path = out / "AUDITION_MANIFEST.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"ok": True, "manifest": str(path), "sample_count": len(samples), "narration_count": len(narrations)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
