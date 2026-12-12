"""Official xAI Voice API pricing (documented) and local cost estimates.

Source: https://docs.x.ai/developers/pricing (Voice API section).
The Cursor Grok Voice plugin does not make API usage free.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any


# Documented rates (USD) — do not invent. Update when docs change.
GROK_STS_USD_PER_MIN = Decimal("0.08")
GROK_STS_TEXT_INPUT_USD = Decimal("0.004")  # per text input item
GROK_STT_REST_USD_PER_HOUR = Decimal("0.10")
GROK_STT_STREAM_USD_PER_HOUR = Decimal("0.20")
GROK_TTS_USD_PER_1M_CHARS = Decimal("15.00")


def estimate_cost_usd(
    *,
    mode: str,
    characters: int = 0,
    duration_seconds: float = 0.0,
    text_input_items: int = 0,
    streaming_stt: bool = False,
) -> dict[str, Any]:
    mode_l = str(mode or "").strip().lower()
    if mode_l in {"tts", "read_aloud", "narration"}:
        chars = max(0, int(characters))
        cost = (Decimal(chars) / Decimal(1_000_000) * GROK_TTS_USD_PER_1M_CHARS).quantize(Decimal("0.000001"))
        return {
            "mode": "tts",
            "characters": chars,
            "estimated_usd": str(cost),
            "rate": f"${GROK_TTS_USD_PER_1M_CHARS}/1M chars",
            "provider_billing_guaranteed": False,
        }
    if mode_l in {"stt", "dictation"}:
        hours = Decimal(str(max(0.0, float(duration_seconds)))) / Decimal("3600")
        rate = GROK_STT_STREAM_USD_PER_HOUR if streaming_stt else GROK_STT_REST_USD_PER_HOUR
        cost = (hours * rate).quantize(Decimal("0.000001"))
        return {
            "mode": "stt_stream" if streaming_stt else "stt_rest",
            "duration_seconds": duration_seconds,
            "estimated_usd": str(cost),
            "rate": f"${rate}/hr",
            "provider_billing_guaranteed": False,
        }
    if mode_l in {"sts", "realtime", "speech_to_speech"}:
        minutes = Decimal(str(max(0.0, float(duration_seconds)))) / Decimal("60")
        cost = (minutes * GROK_STS_USD_PER_MIN + Decimal(text_input_items) * GROK_STS_TEXT_INPUT_USD).quantize(
            Decimal("0.000001")
        )
        return {
            "mode": "sts",
            "duration_seconds": duration_seconds,
            "text_input_items": text_input_items,
            "estimated_usd": str(cost),
            "rate": f"${GROK_STS_USD_PER_MIN}/min + ${GROK_STS_TEXT_INPUT_USD}/text item",
            "provider_billing_guaranteed": False,
        }
    raise ValueError(f"Unknown voice pricing mode: {mode}")


def pricing_report() -> dict[str, Any]:
    return {
        "schema": "nova_grok_voice_pricing_v1",
        "source": "https://docs.x.ai/developers/pricing",
        "plugin_is_not_free_api_access": True,
        "rates_usd": {
            "speech_to_speech_per_min": str(GROK_STS_USD_PER_MIN),
            "speech_to_speech_text_input": str(GROK_STS_TEXT_INPUT_USD),
            "stt_rest_per_hour": str(GROK_STT_REST_USD_PER_HOUR),
            "stt_streaming_per_hour": str(GROK_STT_STREAM_USD_PER_HOUR),
            "tts_per_1m_chars": str(GROK_TTS_USD_PER_1M_CHARS),
        },
        "models": {
            "sts": ["grok-voice-latest", "grok-voice-3.0"],
            "stt": ["grok-voice-transcribe-2.0", "grok-voice-transcribe-1.0"],
            "tts": "POST https://api.x.ai/v1/tts (built-in voices via GET /v1/tts/voices)",
        },
        "commercial_usage": "Subject to xAI API terms; verify rights for commercial narration before production use.",
        "amicor_policy": {
            "no_paid_requests_without_owner_approval": True,
            "genova_sync_budget_usd": "0.60_restricted_to_kling_sync_proofs_only",
            "live_customer_payments": "disabled",
        },
    }
