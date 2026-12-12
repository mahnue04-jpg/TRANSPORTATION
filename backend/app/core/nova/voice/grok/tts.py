"""Grok Text-to-Speech adapter (batch POST /v1/tts).

Docs: https://docs.x.ai/developers/model-capabilities/audio/text-to-speech
Pricing: $15 / 1M characters — paid; gated until owner approval.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from app.core.nova.voice.flags import grok_voice_live_enabled
from app.core.nova.voice.pricing import estimate_cost_usd
from app.core.nova.voice.provider_base import TTSProvider

TTS_URL = "https://api.x.ai/v1/tts"
VOICES_URL = "https://api.x.ai/v1/tts/voices"

# Built-ins from plugin docs (GET /v1/tts/voices is authoritative when LIVE).
GROK_BUILTIN_VOICES: list[dict[str, Any]] = [
    {"id": "grok_eve", "voice_id": "eve", "label": "Grok Eve (default)", "gender": "female"},
    {"id": "grok_ara", "voice_id": "ara", "label": "Grok Ara", "gender": "female"},
    {"id": "grok_rex", "voice_id": "rex", "label": "Grok Rex", "gender": "male"},
    {"id": "grok_leo", "voice_id": "leo", "label": "Grok Leo", "gender": "male"},
    {"id": "grok_luna", "voice_id": "luna", "label": "Grok Luna", "gender": "female"},
    {"id": "grok_atlas", "voice_id": "atlas", "label": "Grok Atlas", "gender": "male"},
    {"id": "grok_aurora", "voice_id": "aurora", "label": "Grok Aurora", "gender": "female"},
    {"id": "grok_orion", "voice_id": "orion", "label": "Grok Orion", "gender": "male"},
]


class GrokTTSProvider(TTSProvider):
    provider_id = "grok_tts"

    def status(self) -> dict[str, Any]:
        key = bool(str(os.getenv("XAI_API_KEY") or "").strip())
        live = grok_voice_live_enabled()
        return {
            "provider": self.provider_id,
            "configured": key,
            "live_enabled": live,
            "can_synthesize": live,
            "message": (
                "Grok TTS ready (owner spend authorized)."
                if live
                else "Grok TTS catalogued only — set XAI_API_KEY, NOVA_GROK_VOICE_LIVE_ENABLED, "
                "and NOVA_GROK_VOICE_SPEND_AUTHORIZED after owner approval. No request sent."
            ),
        }

    def prepare_request(
        self,
        *,
        text: str,
        voice_id: str = "eve",
        language: str = "en",
        speed: float = 1.0,
        replace: dict[str, str] | None = None,
        with_timestamps: bool = False,
        output_format: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build the JSON body and cost estimate without submitting."""
        clean = (text or "").strip()
        if not clean or len(clean) > 15_000:
            raise ValueError("TTS text must be 1–15,000 characters")
        if not re.fullmatch(r"[a-z0-9-]{1,64}", voice_id, flags=re.I):
            raise ValueError("Invalid voice_id")
        speed = max(0.7, min(1.5, float(speed)))
        body: dict[str, Any] = {
            "text": clean,
            "voice_id": voice_id,
            "language": language or "en",
            "speed": speed,
            "text_normalization": True,
        }
        if replace:
            # ≤200 entries; keys ≤100 chars
            body["replace"] = {str(k)[:100]: str(v)[:128] for k, v in list(replace.items())[:200]}
        if with_timestamps:
            body["with_timestamps"] = True
        if output_format:
            body["output_format"] = output_format
        estimate = estimate_cost_usd(mode="tts", characters=len(clean))
        return {
            "schema": "nova_grok_tts_prepare_v1",
            "endpoint": TTS_URL,
            "body": body,
            "cost_estimate": estimate,
            "submitted": False,
            "requires_owner_approval": True,
        }

    def synthesize(
        self,
        *,
        text: str,
        voice_id: str = "eve",
        language: str = "en",
        speed: float = 1.0,
        replace: dict[str, str] | None = None,
        with_timestamps: bool = False,
        out_dir: str | Path | None = None,
        filename_stem: str = "grok_tts",
        **kwargs: Any,
    ) -> dict[str, Any]:
        prepared = self.prepare_request(
            text=text,
            voice_id=voice_id,
            language=language,
            speed=speed,
            replace=replace,
            with_timestamps=with_timestamps,
            output_format=kwargs.get("output_format"),
        )
        st = self.status()
        if not st["can_synthesize"]:
            return {
                **prepared,
                "status": "BLOCKED",
                "asset_generated": False,
                "message": st["message"],
            }

        key = str(os.getenv("XAI_API_KEY") or "").strip()
        req = urllib.request.Request(
            TTS_URL,
            method="POST",
            data=json.dumps(prepared["body"]).encode(),
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
                "Accept": "application/json, audio/mpeg, audio/*",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                ctype = str(resp.headers.get("Content-Type") or "")
                data = resp.read()
        except urllib.error.HTTPError as exc:
            body = exc.read()[:400].decode("utf-8", "ignore")
            return {
                **prepared,
                "status": "ERROR",
                "asset_generated": False,
                "http_status": exc.code,
                "message": f"Grok TTS HTTP {exc.code}",
                "error_body_redacted": body[:200],
            }

        out = Path(out_dir or ".")
        out.mkdir(parents=True, exist_ok=True)
        if "application/json" in ctype:
            payload = json.loads(data.decode())
            # with_timestamps envelope
            import base64

            audio_b64 = payload.get("audio")
            if not audio_b64:
                return {**prepared, "status": "ERROR", "asset_generated": False, "message": "No audio in JSON"}
            raw = base64.b64decode(audio_b64)
            audio_path = out / f"{filename_stem}.mp3"
            audio_path.write_bytes(raw)
            return {
                **prepared,
                "status": "GENERATED",
                "asset_generated": True,
                "submitted": True,
                "audio_path": str(audio_path),
                "duration": payload.get("duration"),
                "audio_timestamps": payload.get("audio_timestamps"),
                "content_type": payload.get("content_type") or "audio/mpeg",
                "message": "Grok TTS generated with timestamps.",
            }

        audio_path = out / f"{filename_stem}.mp3"
        audio_path.write_bytes(data)
        return {
            **prepared,
            "status": "GENERATED",
            "asset_generated": True,
            "submitted": True,
            "audio_path": str(audio_path),
            "content_type": ctype or "audio/mpeg",
            "bytes": len(data),
            "message": "Grok TTS audio saved.",
        }


def brand_replace_map_for_amicor() -> dict[str, str]:
    """Grok TTS replace lexicon — captions stay AMICOR; spoken uses preferred pronunciation."""
    return {
        "AMICOR": "Ammicor",
        "AMICOR Nova": "Ammicor Nova",
        "getamicor.com": "get Ammicor dot com",
        "AH-mih-kor": "Ammicor",  # reject AH rendering if it appears in text
    }
