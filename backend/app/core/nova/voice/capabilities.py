"""Provider-independent capability declarations for AMICOR voice products."""

from __future__ import annotations

from typing import Any

VOICE_CAPABILITIES: dict[str, dict[str, Any]] = {
    "tts": {
        "label": "Text to speech / read-aloud / narration",
        "required_for": ["creative_studio", "read_aloud", "commercials", "drama"],
    },
    "stt": {
        "label": "Speech to text / dictation / verification",
        "required_for": ["dictation", "narration_verification", "captions"],
    },
    "sts": {
        "label": "Speech to speech / realtime duplex",
        "required_for": ["voice_agent", "nova_assistant_voice"],
    },
    "vad": {
        "label": "Voice activity detection",
        "required_for": ["sts", "dictation_streaming"],
    },
    "push_to_talk": {
        "label": "Push-to-talk turn control",
        "required_for": ["sts", "dictation"],
    },
    "interruption": {
        "label": "Barge-in / interruption handling",
        "required_for": ["sts", "read_aloud_streaming"],
    },
    "session_recovery": {
        "label": "Resume saved realtime session / task",
        "required_for": ["sts"],
    },
    "multilingual": {
        "label": "Multilingual synthesis / recognition",
        "required_for": ["global_products"],
    },
    "word_timestamps": {
        "label": "Word-level or grapheme timing for captions / lipsync",
        "required_for": ["creative_studio", "captions", "lipsync"],
    },
    "brand_pronunciation": {
        "label": "Brand replace / pronunciation lexicon",
        "required_for": ["creative_studio"],
    },
}


def capability_matrix() -> dict[str, Any]:
    """How each registered provider maps to shared capabilities (declared, not probed)."""
    return {
        "schema": "nova_voice_capability_matrix_v1",
        "capabilities": VOICE_CAPABILITIES,
        "providers": {
            "edge_tts": {
                "tts": True,
                "stt": False,
                "sts": False,
                "vad": False,
                "push_to_talk": False,
                "interruption": False,
                "session_recovery": False,
                "multilingual": "limited_neural_locales",
                "word_timestamps": "estimated_only",
                "brand_pronunciation": "via_amicor_lexicon_pre_tts",
                "cost": "free",
                "live_default": True,
            },
            "vosk_local": {
                "tts": False,
                "stt": True,
                "sts": False,
                "vad": "implicit",
                "push_to_talk": False,
                "interruption": False,
                "session_recovery": False,
                "multilingual": "model_dependent",
                "word_timestamps": True,
                "brand_pronunciation": False,
                "cost": "free",
                "live_default": True,
            },
            "grok_voice": {
                "tts": True,
                "stt": True,
                "sts": True,
                "vad": "server_vad",
                "push_to_talk": True,
                "interruption": True,
                "session_recovery": "client_reconnect",
                "multilingual": True,
                "word_timestamps": "tts_with_timestamps_grapheme",
                "brand_pronunciation": "replace_map_and_speech_tags",
                "cost": "paid_xai_api",
                "live_default": False,
                "plugin_reference": "cursor marketplace grok-voice",
                "note": "Plugin skills are not free API access. Requires XAI_API_KEY + owner spend approval.",
            },
        },
    }
