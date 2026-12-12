"""Grok Speech-to-Text adapter (batch POST /v1/stt).

Docs: https://docs.x.ai/developers/model-capabilities/audio/speech-to-text
Pricing: $0.10/hr REST, $0.20/hr streaming — paid; gated.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from app.core.nova.voice.flags import grok_voice_live_enabled
from app.core.nova.voice.pricing import estimate_cost_usd
from app.core.nova.voice.provider_base import STTProvider

STT_URL = "https://api.x.ai/v1/stt"
# Snapshot from plugin docs — re-read model-selection before LIVE calls.
DEFAULT_STT_MODEL = "grok-voice-transcribe-2.0"


class GrokSTTProvider(STTProvider):
    provider_id = "grok_stt"

    def status(self) -> dict[str, Any]:
        key = bool(str(os.getenv("XAI_API_KEY") or "").strip())
        live = grok_voice_live_enabled()
        return {
            "provider": self.provider_id,
            "configured": key,
            "live_enabled": live,
            "can_transcribe": live,
            "default_model": DEFAULT_STT_MODEL,
            "message": (
                "Grok STT ready."
                if live
                else "Grok STT catalogued only — no paid transcription without owner approval."
            ),
        }

    def prepare_request(
        self,
        *,
        audio_path: str,
        language: str = "en",
        model: str = DEFAULT_STT_MODEL,
        duration_seconds: float = 0.0,
    ) -> dict[str, Any]:
        path = Path(audio_path)
        if not path.is_file():
            raise FileNotFoundError(audio_path)
        if duration_seconds <= 0:
            # rough from size if unknown
            duration_seconds = max(1.0, path.stat().st_size / 32000.0)
        return {
            "schema": "nova_grok_stt_prepare_v1",
            "endpoint": STT_URL,
            "model": model,
            "language": language,
            "audio_path": str(path),
            "cost_estimate": estimate_cost_usd(mode="stt", duration_seconds=duration_seconds),
            "submitted": False,
            "requires_owner_approval": True,
        }

    def transcribe(self, *, audio_path: str, **kwargs: Any) -> dict[str, Any]:
        prepared = self.prepare_request(
            audio_path=audio_path,
            language=str(kwargs.get("language") or "en"),
            model=str(kwargs.get("model") or DEFAULT_STT_MODEL),
            duration_seconds=float(kwargs.get("duration_seconds") or 0.0),
        )
        st = self.status()
        if not st["can_transcribe"]:
            return {
                **prepared,
                "status": "BLOCKED",
                "text": None,
                "message": st["message"],
                "fallback_hint": "Use local Vosk STT for zero-cost verification until Grok STT is approved.",
            }

        # Multipart construction without third-party deps
        path = Path(audio_path)
        boundary = "----NovaGrokSTTBoundary"
        fields = [
            ("model", prepared["model"]),
            ("language", prepared["language"]),
            ("format", "true"),
        ]
        body = bytearray()
        for name, value in fields:
            body.extend(f"--{boundary}\r\n".encode())
            body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
            body.extend(f"{value}\r\n".encode())
        filename = path.name
        mime = "audio/wav" if path.suffix.lower() == ".wav" else "application/octet-stream"
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'.encode()
        )
        body.extend(f"Content-Type: {mime}\r\n\r\n".encode())
        body.extend(path.read_bytes())
        body.extend(f"\r\n--{boundary}--\r\n".encode())

        key = str(os.getenv("XAI_API_KEY") or "").strip()
        req = urllib.request.Request(
            STT_URL,
            method="POST",
            data=bytes(body),
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": f"multipart/form-data; boundary={boundary}",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                payload = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            err = exc.read()[:300].decode("utf-8", "ignore")
            return {
                **prepared,
                "status": "ERROR",
                "http_status": exc.code,
                "message": f"Grok STT HTTP {exc.code}",
                "error_body_redacted": err[:150],
            }
        return {
            **prepared,
            "status": "OK",
            "submitted": True,
            "text": payload.get("text"),
            "language": payload.get("language"),
            "duration": payload.get("duration"),
            "words": payload.get("words"),
            "message": "Grok STT transcript ready.",
        }
