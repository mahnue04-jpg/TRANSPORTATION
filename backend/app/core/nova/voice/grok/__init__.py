"""Grok Voice (xAI) adapters — gated paid APIs.

Implements the marketplace plugin contracts (TTS / STT / realtime STS) behind
AMICOR spend gates. No requests are sent unless NOVA_GROK_VOICE_LIVE_ENABLED
and NOVA_GROK_VOICE_SPEND_AUTHORIZED are set with XAI_API_KEY present.
"""

from .tts import GrokTTSProvider, GROK_BUILTIN_VOICES
from .stt import GrokSTTProvider
from .realtime import GrokRealtimeSessionFactory

__all__ = [
    "GrokTTSProvider",
    "GrokSTTProvider",
    "GrokRealtimeSessionFactory",
    "GROK_BUILTIN_VOICES",
]
