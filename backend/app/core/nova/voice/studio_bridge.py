"""Bridge shared Grok Voice adapters into Creative Studio workflows.

Preserves owner-approved Jenny Neural +8% as the production default.
Grok is offered as a comparative / alternate provider — prepare-only until spend approval.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.nova.creative_studio.brand_pronunciation import PREFERRED_VARIANT_ID, apply_spoken, caption_text
from app.core.nova.voice.capabilities import capability_matrix
from app.core.nova.voice.flags import stripe_live_blocked
from app.core.nova.voice.grok.realtime import GrokRealtimeSessionFactory
from app.core.nova.voice.grok.stt import GrokSTTProvider
from app.core.nova.voice.grok.tts import GROK_BUILTIN_VOICES, GrokTTSProvider, brand_replace_map_for_amicor
from app.core.nova.voice.pricing import pricing_report
from app.core.nova.voice.registry import list_providers


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


COMPARISON_SCRIPT = (
    "Meet AMICOR Nova — one trusted workspace for freight, creative, and growth. "
    "Visit getamicor.com to explore AMICOR Nova today."
)


def creative_studio_voice_integration_report() -> dict[str, Any]:
    return {
        "schema": "nova_creative_studio_grok_voice_integration_v1",
        "created_at": _now(),
        "default_preserved": {
            "voice": "en-US-JennyNeural",
            "catalog_id": "edge_jenny",
            "speaking_rate": "+8%",
            "pronunciation": PREFERRED_VARIANT_ID,
            "replace_without_comparative_approval": False,
        },
        "grok_role": "alternate_professional_narration_provider_gated",
        "capabilities": capability_matrix(),
        "pricing": pricing_report(),
        "providers": list_providers(),
        "lipsync_compatibility": {
            "audio_format": "wav_or_mp3_speech_length_clip",
            "word_alignment": "grok_tts_with_timestamps_grapheme_or_vosk_asr",
            "caption_sync": "display_script_keeps_AMICOR_spelling",
            "timeline": "master_narration_continuous_no_five_second_cuts",
            "note": "Grok timestamps are grapheme-based; map carefully — do not slice input by char index blindly.",
        },
        "security": {
            "xai_api_key_server_only": True,
            "ephemeral_client_secrets_for_sts": True,
            "live_customer_payments_disabled": stripe_live_blocked(),
            "diagnostic_logging": "development_only",
        },
        "paid_requests_submitted": False,
    }


def prepare_jenny_vs_grok_comparison(*, out_dir: str | Path) -> dict[str, Any]:
    """Generate free Jenny sample + prepare (do not submit) Grok audition payloads."""
    from app.core.nova.creative_studio.brand_pronunciation import approve_variant
    from app.core.nova.creative_studio.script_alignment import analyze_audio_against_script
    from app.core.nova.creative_studio.voice_engine import synthesize_preview

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    approve_variant(PREFERRED_VARIANT_ID, notes="comparison harness")

    jenny = synthesize_preview(
        text=COMPARISON_SCRIPT,
        voice_catalog_id="edge_jenny",
        speaking_rate="+8%",
        pronunciation_variant_id=PREFERRED_VARIANT_ID,
        out_dir=out,
        filename_stem="compare_jenny_plus8",
        use_ssml_controls=False,
    )
    asr = analyze_audio_against_script(
        wav_path=jenny["audio_path"],
        display_script=COMPARISON_SCRIPT,
    )

    grok = GrokTTSProvider()
    replace = brand_replace_map_for_amicor()
    # Speed ~1.08 approximates Jenny +8% when owner later approves a live sample.
    prepared_voices = []
    for v in GROK_BUILTIN_VOICES[:4]:  # eve, ara, rex, leo — character variety
        prep = grok.prepare_request(
            text=caption_text(COMPARISON_SCRIPT),
            voice_id=v["voice_id"],
            language="en",
            speed=1.08,
            replace=replace,
            with_timestamps=True,
        )
        # Dry-run synthesize path (blocked without spend auth)
        blocked = grok.synthesize(
            text=caption_text(COMPARISON_SCRIPT),
            voice_id=v["voice_id"],
            language="en",
            speed=1.08,
            replace=replace,
            with_timestamps=True,
            out_dir=out,
            filename_stem=f"compare_grok_{v['voice_id']}",
        )
        prepared_voices.append(
            {
                "voice": v,
                "prepare": prep,
                "live_result_status": blocked.get("status"),
                "spoken_preview_via_amicor_lexicon": apply_spoken(
                    COMPARISON_SCRIPT, variant_id=PREFERRED_VARIANT_ID
                ),
            }
        )

    stt_prep = GrokSTTProvider().prepare_request(
        audio_path=jenny["audio_path"],
        duration_seconds=float(jenny.get("duration_seconds") or 0),
    )
    sts = GrokRealtimeSessionFactory().status()

    report = {
        "schema": "nova_jenny_vs_grok_comparison_prepare_v1",
        "created_at": _now(),
        "identical_display_script": COMPARISON_SCRIPT,
        "jenny_sample": {
            **jenny,
            "asr_verification": {
                "transcript": (asr.get("asr") or {}).get("transcript"),
                "brand_checks": (asr.get("alignment") or {}).get("brand_checks"),
                "missing_words": (asr.get("alignment") or {}).get("missing_words"),
                "automated_acceptance": False,
                "human_listening_required": True,
            },
            "cost_usd": 0.0,
        },
        "grok_prepared_auditions": prepared_voices,
        "grok_stt_prepare_for_jenny_wav": stt_prep,
        "grok_sts_status": sts,
        "paid_grok_audio_generated": False,
        "owner_action_required": (
            "Approve Grok Voice spend separately to generate comparative audio samples. "
            "Do not replace Jenny +8% without listening approval."
        ),
        "integration": creative_studio_voice_integration_report(),
    }
    path = out / "JENNY_VS_GROK_COMPARISON.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    report["report_path"] = str(path)
    return report
