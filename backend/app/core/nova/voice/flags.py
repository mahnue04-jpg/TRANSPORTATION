"""Live / spend gates for shared AMICOR voice providers."""

from __future__ import annotations

import os


def _truthy(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def grok_api_key_present() -> bool:
    return bool(str(os.getenv("XAI_API_KEY") or "").strip())


def grok_voice_live_enabled() -> bool:
    """Grok Voice paid APIs require key + explicit LIVE flag + owner spend auth."""
    return (
        grok_api_key_present()
        and _truthy("NOVA_GROK_VOICE_LIVE_ENABLED")
        and voice_spend_authorized()
    )


def voice_spend_authorized() -> bool:
    """Separate from Genova $0.60 sync-proof authorization."""
    return _truthy("NOVA_GROK_VOICE_SPEND_AUTHORIZED")


def stripe_live_blocked() -> bool:
    """LIVE customer payments must remain disabled unless dual gate set (elsewhere)."""
    return not (
        _truthy("NOVA_CREATIVE_STRIPE_LIVE_ENABLED")
        and str(os.getenv("NOVA_CREATIVE_STRIPE_LIVE_OWNER_CONFIRM") or "").strip()
        == "OWNER_APPROVED_LIVE_CHECKOUT"
    )


def require_mic_consent_copy() -> dict:
    return {
        "microphone_permission_required": True,
        "recording_consent_required": True,
        "customer_audio_retention": "product_policy_controlled",
        "diagnostic_logging": "development_only",
        "redact_transcripts_in_logs": True,
    }
