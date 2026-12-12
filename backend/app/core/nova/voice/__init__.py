"""Shared AMICOR Nova voice architecture (provider-independent).

Capabilities: TTS, STT, speech-to-speech, dictation, read-aloud, VAD,
push-to-talk, interruption, session recovery, multilingual where available.

Paid providers (including Grok Voice) stay gated until the owner explicitly
approves spend. The Cursor Grok Voice plugin is documentation/skills only —
API usage is billed by xAI and is never free by default.
"""

from .capabilities import VOICE_CAPABILITIES, capability_matrix
from .flags import grok_voice_live_enabled, voice_spend_authorized
from .pricing import estimate_cost_usd, pricing_report
from .registry import list_providers, resolve_tts_provider

__all__ = [
    "VOICE_CAPABILITIES",
    "capability_matrix",
    "grok_voice_live_enabled",
    "voice_spend_authorized",
    "estimate_cost_usd",
    "pricing_report",
    "list_providers",
    "resolve_tts_provider",
]
