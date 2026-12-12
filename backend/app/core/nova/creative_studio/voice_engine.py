"""Professional voice generation and audition system.

Default free path: edge-tts. Paid providers (OpenAI, ElevenLabs, Azure) are
catalogued and gated — never purchased or submitted without owner approval.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import wave
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .brand_pronunciation import apply_spoken, caption_text


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


VOICE_CATALOG: list[dict[str, Any]] = [
    {
        "id": "edge_jenny",
        "provider": "edge-tts",
        "voice_id": "en-US-JennyNeural",
        "label": "Jenny (professional female)",
        "gender": "female",
        "character": False,
        "cost_class": "free",
        "live_gated": False,
        "supports": ["rate", "pitch", "emotion_style_limited"],
        "recovered_from": "C_amicor_full30_render.json",
        "authorized_default": True,
    },
    {
        "id": "edge_aria",
        "provider": "edge-tts",
        "voice_id": "en-US-AriaNeural",
        "label": "Aria (professional female)",
        "gender": "female",
        "character": False,
        "cost_class": "free",
        "live_gated": False,
        "supports": ["rate", "pitch"],
    },
    {
        "id": "edge_guy",
        "provider": "edge-tts",
        "voice_id": "en-US-GuyNeural",
        "label": "Guy (professional male)",
        "gender": "male",
        "character": False,
        "cost_class": "free",
        "live_gated": False,
        "supports": ["rate", "pitch"],
    },
    {
        "id": "edge_davis",
        "provider": "edge-tts",
        "voice_id": "en-US-DavisNeural",
        "label": "Davis (professional male)",
        "gender": "male",
        "character": False,
        "cost_class": "free",
        "live_gated": False,
        "supports": ["rate", "pitch"],
    },
    {
        "id": "edge_tony",
        "provider": "edge-tts",
        "voice_id": "en-US-TonyNeural",
        "label": "Tony (character / warm male)",
        "gender": "male",
        "character": True,
        "cost_class": "free",
        "live_gated": False,
        "supports": ["rate", "pitch"],
    },
    {
        "id": "edge_nancy",
        "provider": "edge-tts",
        "voice_id": "en-US-NancyNeural",
        "label": "Nancy (character / warm female)",
        "gender": "female",
        "character": True,
        "cost_class": "free",
        "live_gated": False,
        "supports": ["rate", "pitch"],
    },
    {
        "id": "openai_alloy",
        "provider": "openai",
        "voice_id": "alloy",
        "label": "OpenAI Alloy (gated)",
        "gender": "neutral",
        "character": False,
        "cost_class": "paid",
        "live_gated": True,
        "supports": ["speed"],
        "requires_env": ["OPENAI_API_KEY", "VOICE_PROVIDER_LIVE_ENABLED"],
        "status": "catalog_only_until_owner_approval",
    },
    {
        "id": "openai_nova",
        "provider": "openai",
        "voice_id": "nova",
        "label": "OpenAI Nova (gated)",
        "gender": "female",
        "character": False,
        "cost_class": "paid",
        "live_gated": True,
        "supports": ["speed"],
        "requires_env": ["OPENAI_API_KEY", "VOICE_PROVIDER_LIVE_ENABLED"],
        "status": "catalog_only_until_owner_approval",
    },
    {
        "id": "elevenlabs_rachel",
        "provider": "elevenlabs",
        "voice_id": "21m00Tcm4TlvDq8ikWAM",
        "label": "ElevenLabs Rachel (gated — not purchased)",
        "gender": "female",
        "character": False,
        "cost_class": "paid_subscription",
        "live_gated": True,
        "supports": ["stability", "similarity", "style"],
        "requires_env": ["ELEVENLABS_API_KEY"],
        "status": "disabled_no_subscription_without_approval",
    },
    {
        "id": "azure_jenny",
        "provider": "azure_speech",
        "voice_id": "en-US-JennyNeural",
        "label": "Azure Speech Jenny (gated)",
        "gender": "female",
        "character": False,
        "cost_class": "paid",
        "live_gated": True,
        "supports": ["rate", "pitch", "ssml_emphasis", "viseme"],
        "requires_env": ["AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION"],
        "status": "disabled_no_paid_request_without_approval",
    },
    # Grok Voice (xAI) — marketplace plugin capabilities; API is paid and gated.
    {
        "id": "grok_eve",
        "provider": "grok_voice",
        "voice_id": "eve",
        "label": "Grok Eve (gated TTS)",
        "gender": "female",
        "character": False,
        "cost_class": "paid",
        "live_gated": True,
        "supports": ["speed", "replace_lexicon", "speech_tags", "timestamps", "multilingual"],
        "requires_env": ["XAI_API_KEY", "NOVA_GROK_VOICE_LIVE_ENABLED", "NOVA_GROK_VOICE_SPEND_AUTHORIZED"],
        "status": "catalog_only_until_owner_approval",
        "does_not_replace_jenny_default": True,
    },
    {
        "id": "grok_ara",
        "provider": "grok_voice",
        "voice_id": "ara",
        "label": "Grok Ara (gated TTS)",
        "gender": "female",
        "character": True,
        "cost_class": "paid",
        "live_gated": True,
        "supports": ["speed", "replace_lexicon", "speech_tags", "timestamps", "multilingual"],
        "requires_env": ["XAI_API_KEY", "NOVA_GROK_VOICE_LIVE_ENABLED", "NOVA_GROK_VOICE_SPEND_AUTHORIZED"],
        "status": "catalog_only_until_owner_approval",
    },
    {
        "id": "grok_rex",
        "provider": "grok_voice",
        "voice_id": "rex",
        "label": "Grok Rex (gated TTS)",
        "gender": "male",
        "character": True,
        "cost_class": "paid",
        "live_gated": True,
        "supports": ["speed", "replace_lexicon", "speech_tags", "timestamps", "multilingual"],
        "requires_env": ["XAI_API_KEY", "NOVA_GROK_VOICE_LIVE_ENABLED", "NOVA_GROK_VOICE_SPEND_AUTHORIZED"],
        "status": "catalog_only_until_owner_approval",
    },
    {
        "id": "grok_leo",
        "provider": "grok_voice",
        "voice_id": "leo",
        "label": "Grok Leo (gated TTS)",
        "gender": "male",
        "character": False,
        "cost_class": "paid",
        "live_gated": True,
        "supports": ["speed", "replace_lexicon", "speech_tags", "timestamps", "multilingual"],
        "requires_env": ["XAI_API_KEY", "NOVA_GROK_VOICE_LIVE_ENABLED", "NOVA_GROK_VOICE_SPEND_AUTHORIZED"],
        "status": "catalog_only_until_owner_approval",
    },
]


PROVIDER_EVALUATION = {
    "edge-tts": {
        "authorized_now": True,
        "cost": 0.0,
        "quality": "good_neural_free",
        "pros": ["Already integrated", "Multiple voices", "Rate/pitch", "Zero cost"],
        "cons": ["Less natural than top paid voices", "Limited emotion control"],
        "recommendation": "Use for auditions and recovered commercial path until owner approves paid voice.",
    },
    "openai": {
        "authorized_now": False,
        "cost": "usage-based TTS when LIVE + key present",
        "quality": "high",
        "pros": ["Natural delivery", "Existing gated wiring in Creative Studio"],
        "cons": ["Paid", "Requires VOICE_PROVIDER_LIVE_ENABLED"],
        "recommendation": "Offer only after owner approves spend; do not auto-enable.",
    },
    "elevenlabs": {
        "authorized_now": False,
        "cost": "subscription / character billing",
        "quality": "very_high",
        "pros": ["Highly natural", "Strong character voices"],
        "cons": ["Requires purchase/subscription — blocked without approval"],
        "recommendation": "Catalog only. Do not purchase.",
    },
    "azure_speech": {
        "authorized_now": False,
        "cost": "Azure Speech billing",
        "quality": "high",
        "pros": ["SSML emphasis", "Viseme / phoneme timing"],
        "cons": ["Paid", "Not currently wired"],
        "recommendation": "Catalog only until owner approves Azure spend.",
    },
    "grok_voice": {
        "authorized_now": False,
        "cost": "$15/1M chars TTS; $0.10–0.20/hr STT; $0.08/min STS (docs.x.ai pricing)",
        "quality": "high_candidate",
        "pros": [
            "Natural multilingual TTS",
            "Brand replace lexicon",
            "Grapheme timestamps for captions/lipsync",
            "Realtime STS with server VAD / PTT / barge-in",
            "Ephemeral client secrets for browsers",
        ],
        "cons": [
            "Paid xAI API — Cursor plugin is not free usage",
            "Requires XAI_API_KEY + explicit owner spend approval",
            "Must not replace approved Jenny +8% without comparative listening",
        ],
        "recommendation": (
            "Wire as alternate Creative Studio narration provider. "
            "Prepare auditions and cost estimates; submit only after separate owner approval."
        ),
        "plugin_reference": "cursor marketplace grok-voice",
    },
}


@dataclass
class VoiceProfile:
    profile_id: str
    voice_catalog_id: str
    label: str
    speaking_rate: str = "+8%"
    pitch: str = "+0Hz"
    emotion: str = "professional"
    pronunciation_variant_id: str | None = None
    pause_ms_between_sentences: int = 280
    emphasis_terms: list[str] = field(default_factory=list)
    reusable_for: list[str] = field(
        default_factory=lambda: ["commercials", "movies", "cartoons", "drama", "social", "presentations"]
    )
    approved: bool = False
    approved_at: str | None = None
    notes: str = ""
    created_at: str = field(default_factory=_now)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


_PROFILES: dict[str, VoiceProfile] = {}


def list_voices(*, include_gated: bool = True) -> list[dict[str, Any]]:
    rows = []
    for v in VOICE_CATALOG:
        if not include_gated and v.get("live_gated"):
            continue
        row = dict(v)
        row["available_now"] = (not v.get("live_gated")) or _provider_live_ok(v["provider"])
        rows.append(row)
    return rows


def _provider_live_ok(provider: str) -> bool:
    if provider == "edge-tts":
        return True
    if provider == "openai":
        return bool(str(os.getenv("OPENAI_API_KEY") or "").strip()) and str(
            os.getenv("VOICE_PROVIDER_LIVE_ENABLED") or ""
        ).strip().lower() in {"1", "true", "yes", "on"}
    if provider == "elevenlabs":
        return False  # blocked until owner purchase approval
    if provider == "azure_speech":
        return False
    if provider == "grok_voice":
        from app.core.nova.voice.flags import grok_voice_live_enabled

        return grok_voice_live_enabled()
    return False


def provider_evaluation() -> dict[str, Any]:
    return {
        "schema": "nova_voice_provider_evaluation_v1",
        "providers": PROVIDER_EVALUATION,
        "active_default": "edge-tts",
        "do_not_continue_solely_because_integrated": True,
        "decision": (
            "Edge TTS remains the only authorized zero-cost provider for auditions and "
            "master narration proofs. OpenAI/ElevenLabs/Azure stay catalogued and disabled "
            "until the owner explicitly approves paid use."
        ),
    }


def save_voice_profile(profile: VoiceProfile) -> dict[str, Any]:
    _PROFILES[profile.profile_id] = profile
    return profile.as_dict()


def get_voice_profile(profile_id: str) -> dict[str, Any] | None:
    p = _PROFILES.get(profile_id)
    return p.as_dict() if p else None


def list_voice_profiles() -> list[dict[str, Any]]:
    return [p.as_dict() for p in _PROFILES.values()]


def approve_voice_profile(profile_id: str, *, notes: str = "") -> dict[str, Any]:
    p = _PROFILES.get(profile_id)
    if not p:
        raise KeyError(f"Unknown voice profile: {profile_id}")
    p.approved = True
    p.approved_at = _now()
    p.notes = notes
    return p.as_dict()


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return float(wf.getnframes()) / float(wf.getframerate() or 1)


def _ffmpeg_bin() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def _to_wav16(src: Path, dst: Path) -> None:
    """edge-tts writes MPEG/ADTS even when the suffix is .wav — normalize to PCM WAV."""
    import subprocess

    subprocess.run(
        [
            _ffmpeg_bin(),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-ac",
            "1",
            "-ar",
            "24000",
            "-sample_fmt",
            "s16",
            str(dst),
        ],
        check=True,
        capture_output=True,
    )


def build_ssml(
    spoken: str,
    *,
    voice_id: str,
    rate: str,
    pitch: str,
    pause_ms_between_sentences: int = 280,
    emphasis_terms: list[str] | None = None,
) -> str:
    """Build Edge-compatible SSML with rate/pitch, sentence pauses, and emphasis."""
    import html
    import re

    emphasis_terms = list(emphasis_terms or [])
    # Split into sentences while keeping punctuation
    parts = re.split(r"(?<=[.!?])\s+", spoken.strip())
    body: list[str] = []
    for i, part in enumerate(parts):
        chunk = html.escape(part)
        for term in sorted(emphasis_terms, key=len, reverse=True):
            if not term.strip():
                continue
            esc = re.escape(html.escape(term))
            chunk = re.sub(
                rf"\b{esc}\b",
                f'<emphasis level="moderate">{html.escape(term)}</emphasis>',
                chunk,
                flags=re.IGNORECASE,
            )
        body.append(chunk)
        if i < len(parts) - 1 and pause_ms_between_sentences > 0:
            body.append(f'<break time="{int(pause_ms_between_sentences)}ms"/>')
    inner = " ".join(body)
    # Edge neural voices accept prosody rate/pitch as percentages / Hz strings
    return (
        f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='en-US'>"
        f"<voice name='{html.escape(voice_id)}'>"
        f"<prosody rate='{html.escape(rate)}' pitch='{html.escape(pitch)}'>{inner}</prosody>"
        f"</voice></speak>"
    )


async def _edge_tts_save(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_path: Path,
    *,
    use_ssml: bool = False,
) -> None:
    import edge_tts

    communicate = edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)
    await communicate.save(str(out_path))


async def _edge_tts_save_ssml(ssml: str, voice: str, out_path: Path) -> None:
    import edge_tts

    # When SSML is provided, rate/pitch are embedded; still pass voice for API compatibility.
    communicate = edge_tts.Communicate(ssml, voice=voice)
    await communicate.save(str(out_path))


def synthesize_preview(
    *,
    text: str,
    voice_catalog_id: str = "edge_jenny",
    speaking_rate: str = "+8%",
    pitch: str = "+0Hz",
    pronunciation_variant_id: str | None = None,
    out_dir: str | Path,
    filename_stem: str | None = None,
    apply_brand_pronunciation: bool = True,
    pause_ms_between_sentences: int = 280,
    emphasis_terms: list[str] | None = None,
    use_ssml_controls: bool = True,
) -> dict[str, Any]:
    """Generate a voice-only preview. Paid providers refuse without LIVE approval."""
    voice = next((v for v in VOICE_CATALOG if v["id"] == voice_catalog_id), None)
    if not voice:
        raise ValueError(f"Unknown voice: {voice_catalog_id}")
    if voice.get("live_gated") and not _provider_live_ok(voice["provider"]):
        raise PermissionError(
            f"Voice {voice_catalog_id} is gated/paid and not authorized. "
            "Use a free edge-tts voice or request owner approval."
        )
    if voice["provider"] == "grok_voice":
        from app.core.nova.voice.grok.tts import GrokTTSProvider, brand_replace_map_for_amicor

        display = caption_text(text)
        # Captions keep AMICOR; Grok replace map handles spoken brand forms.
        result = GrokTTSProvider().synthesize(
            text=display,
            voice_id=voice["voice_id"],
            language="en",
            speed=_edge_rate_to_grok_speed(speaking_rate),
            replace=brand_replace_map_for_amicor(),
            with_timestamps=True,
            out_dir=out_dir,
            filename_stem=filename_stem or f"voice_preview_{voice_catalog_id}",
        )
        if not result.get("asset_generated"):
            raise PermissionError(result.get("message") or "Grok TTS blocked")
        meta = {
            "schema": "nova_voice_preview_v1",
            "created_at": _now(),
            "voice_catalog_id": voice_catalog_id,
            "provider": "grok_voice",
            "voice_id": voice["voice_id"],
            "speaking_rate": speaking_rate,
            "pitch": pitch,
            "display_text": display,
            "spoken_text": display,
            "audio_path": result.get("audio_path"),
            "duration_seconds": result.get("duration"),
            "cost_usd": result.get("cost_estimate", {}).get("estimated_usd"),
            "grok_timestamps": result.get("audio_timestamps"),
            "customer_facing_phonetics": False,
            "continuous_single_file": True,
            "does_not_replace_jenny_default": True,
        }
        return meta
    if voice["provider"] != "edge-tts":
        raise PermissionError(
            f"Provider {voice['provider']} synthesis is disabled until owner approval."
        )

    display = caption_text(text)
    spoken = apply_spoken(text, variant_id=pronunciation_variant_id) if apply_brand_pronunciation else text
    emphasis_terms = list(emphasis_terms or ["AMICOR Nova", "getamicor.com", "AM ih core"])
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(
        f"{voice['voice_id']}|{speaking_rate}|{pitch}|{pause_ms_between_sentences}|{spoken}".encode()
    ).hexdigest()[:10]
    stem = filename_stem or f"voice_preview_{voice_catalog_id}_{digest}"
    raw_path = out / f"{stem}.mp3"
    wav_path = out / f"{stem}.wav"
    meta_path = out / f"{stem}.json"

    if use_ssml_controls:
        ssml = build_ssml(
            spoken,
            voice_id=voice["voice_id"],
            rate=speaking_rate,
            pitch=pitch,
            pause_ms_between_sentences=pause_ms_between_sentences,
            emphasis_terms=emphasis_terms,
        )
        try:
            asyncio.run(_edge_tts_save_ssml(ssml, voice["voice_id"], raw_path))
        except Exception:
            # Fallback to plain text if SSML rejected by service
            asyncio.run(_edge_tts_save(spoken, voice["voice_id"], speaking_rate, pitch, raw_path))
            ssml = None
    else:
        ssml = None
        asyncio.run(_edge_tts_save(spoken, voice["voice_id"], speaking_rate, pitch, raw_path))

    _to_wav16(raw_path, wav_path)
    try:
        raw_path.unlink(missing_ok=True)
    except Exception:
        pass
    duration = _wav_duration(wav_path)
    meta = {
        "schema": "nova_voice_preview_v1",
        "created_at": _now(),
        "voice_catalog_id": voice_catalog_id,
        "provider": voice["provider"],
        "voice_id": voice["voice_id"],
        "speaking_rate": speaking_rate,
        "pitch": pitch,
        "pause_ms_between_sentences": pause_ms_between_sentences,
        "emphasis_terms": emphasis_terms,
        "ssml_used": bool(ssml),
        "pronunciation_variant_id": pronunciation_variant_id,
        "display_text": display,
        "spoken_text": spoken,
        "audio_path": str(wav_path),
        "duration_seconds": round(duration, 3),
        "cost_usd": 0.0,
        "customer_facing_phonetics": False,
        "continuous_single_file": True,
        "no_five_second_cuts": True,
    }
    meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def _edge_rate_to_grok_speed(rate: str) -> float:
    """Map edge-tts '+8%' style rates to Grok TTS speed (0.7–1.5)."""
    raw = str(rate or "+0%").strip()
    try:
        if raw.endswith("%"):
            pct = float(raw[:-1].replace("+", "") or "0")
            return max(0.7, min(1.5, 1.0 + pct / 100.0))
        return max(0.7, min(1.5, float(raw)))
    except ValueError:
        return 1.0


def recovered_default_profile() -> VoiceProfile:
    return VoiceProfile(
        profile_id="recovered_jenny_plus8",
        voice_catalog_id="edge_jenny",
        label="Recovered Jenny +8% (prior C commercial)",
        speaking_rate="+8%",
        pitch="+0Hz",
        emotion="professional",
        pronunciation_variant_id="am_ih_core",  # preferred starting point — not owner-approved yet
        pause_ms_between_sentences=280,
        emphasis_terms=["AMICOR Nova", "getamicor.com", "AM ih core"],
        approved=False,
        notes=(
            "Recovered from C_amicor_full30_render.json. AH-mih-kor rejected by owner. "
            "AM ih core is the preferred starting point pending listening approval."
        ),
    )
