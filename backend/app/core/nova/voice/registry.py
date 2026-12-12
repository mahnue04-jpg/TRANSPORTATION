"""Resolve shared voice providers for AMICOR products."""

from __future__ import annotations

from typing import Any

from app.core.nova.voice.grok.realtime import GrokRealtimeSessionFactory
from app.core.nova.voice.grok.stt import GrokSTTProvider
from app.core.nova.voice.grok.tts import GROK_BUILTIN_VOICES, GrokTTSProvider


def list_providers() -> dict[str, Any]:
    tts = GrokTTSProvider().status()
    stt = GrokSTTProvider().status()
    sts = GrokRealtimeSessionFactory().status()
    return {
        "schema": "nova_voice_provider_registry_v1",
        "tts": [
            {
                "id": "edge_tts",
                "live_default": True,
                "cost": "free",
                "role": "owner_approved_creative_studio_default",
            },
            {
                "id": "grok_tts",
                "live_default": False,
                "cost": "paid",
                "status": tts,
                "voices": GROK_BUILTIN_VOICES,
            },
            {"id": "vosk_local_stt_companion", "note": "Local STT for narration verification"},
        ],
        "stt": [
            {"id": "vosk_local", "live_default": True, "cost": "free"},
            {"id": "grok_stt", "live_default": False, "status": stt},
        ],
        "sts": [{"id": "grok_sts", "live_default": False, "status": sts}],
        "approved_default_profile": {
            "voice_catalog_id": "edge_jenny",
            "speaking_rate": "+8%",
            "pronunciation_variant_id": "am_ih_core",
            "do_not_replace_without_comparative_approval": True,
        },
    }


def resolve_tts_provider(provider_id: str = "edge_tts"):
    if provider_id in {"grok", "grok_tts", "xai_tts"}:
        return GrokTTSProvider()
    raise KeyError(
        f"TTS provider '{provider_id}' is not the free default. "
        "Use Creative Studio voice_engine for edge-tts, or grok_tts when gated."
    )
