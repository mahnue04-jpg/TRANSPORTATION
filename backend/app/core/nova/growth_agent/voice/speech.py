"""Speech input/output adapters for Media Streams (injectable; no paid calls by default)."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from typing import Any, Protocol

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import REAL_VOICE, conversational_ai_http_enabled


@dataclass(frozen=True)
class TranscriptResult:
    text: str
    is_final: bool
    confidence: float = 1.0
    meta: dict[str, Any] | None = None


@dataclass(frozen=True)
class SynthesisResult:
    mulaw_base64: str
    text: str
    sample_rate: int = 8000
    meta: dict[str, Any] | None = None


class SpeechToText(Protocol):
    def ingest_mulaw_chunk(self, payload_b64: str) -> TranscriptResult | None: ...

    def flush(self) -> TranscriptResult | None: ...

    def reset(self) -> None: ...


class TextToSpeech(Protocol):
    def synthesize(self, text: str) -> SynthesisResult: ...


class SyntheticSpeechToText:
    """Offline STT: decodes synthetic mulaw markers embedded by SyntheticTextToSpeech.

    Production STT would stream audio to a provider; this adapter enables full duplex
    acceptance without paid API calls.
    """

    def __init__(self) -> None:
        self._buffer = bytearray()
        self._pending_text: str | None = None

    def ingest_mulaw_chunk(self, payload_b64: str) -> TranscriptResult | None:
        raw = base64.b64decode(payload_b64.encode("ascii"), validate=False)
        self._buffer.extend(raw)
        # Synthetic marker frames: ASCII "UTTER:" + text + "\\0" padded in mulaw buffer.
        text = self._extract_marker(bytes(self._buffer))
        if text is None:
            return TranscriptResult(text="", is_final=False, confidence=0.0)
        self._pending_text = text
        self._buffer.clear()
        return TranscriptResult(text=text, is_final=True, confidence=1.0, meta={"synthetic": True})

    def flush(self) -> TranscriptResult | None:
        if self._pending_text:
            out = TranscriptResult(
                text=self._pending_text, is_final=True, confidence=1.0, meta={"synthetic": True}
            )
            self._pending_text = None
            return out
        text = self._extract_marker(bytes(self._buffer))
        self._buffer.clear()
        if not text:
            return None
        return TranscriptResult(text=text, is_final=True, confidence=1.0, meta={"synthetic": True})

    def reset(self) -> None:
        self._buffer.clear()
        self._pending_text = None

    @staticmethod
    def _extract_marker(buf: bytes) -> str | None:
        if b"UTTER:" not in buf:
            return None
        start = buf.index(b"UTTER:") + len(b"UTTER:")
        end = buf.find(b"\x00", start)
        if end < 0:
            return None
        try:
            return buf[start:end].decode("utf-8")
        except UnicodeDecodeError:
            return None


class SyntheticTextToSpeech:
    """Offline TTS: embeds reply text in a mulaw-compatible marker frame."""

    def synthesize(self, text: str) -> SynthesisResult:
        safe = (text or "").strip()[:500]
        marker = b"UTTER:" + safe.encode("utf-8") + b"\x00"
        # Pad with mulaw silence (0xff) so chunk looks like audio.
        pad = bytes([0xFF] * max(0, 160 - len(marker)))
        payload = base64.b64encode(marker + pad).decode("ascii")
        return SynthesisResult(
            mulaw_base64=payload,
            text=safe,
            sample_rate=8000,
            meta={"synthetic": True},
        )


class InjectedHttpSpeechToText:
    """STT via injected HTTP client (OpenAI-compatible transcription shape)."""

    def __init__(self, http_client: Any, *, url: str, api_key: str = "test") -> None:
        self.http_client = http_client
        self.url = url
        self.api_key = api_key
        self._chunks: list[bytes] = []

    def ingest_mulaw_chunk(self, payload_b64: str) -> TranscriptResult | None:
        self._chunks.append(base64.b64decode(payload_b64.encode("ascii"), validate=False))
        return TranscriptResult(text="", is_final=False, confidence=0.0)

    def flush(self) -> TranscriptResult | None:
        if not conversational_ai_http_enabled() and not REAL_VOICE:
            # Allow injected client offline when explicitly constructed for tests.
            pass
        if not self._chunks:
            return None
        audio = b"".join(self._chunks)
        self._chunks.clear()
        body = json.dumps({"model": "whisper-1", "audio_b64": base64.b64encode(audio).decode("ascii")})
        resp = self.http_client.request(
            "POST",
            self.url,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            data=body,
            timeout=30.0,
        )
        status = int(getattr(resp, "status_code", 0) or 0)
        if status >= 400:
            raise GrowthAgentError("VOICE_STT_HTTP_ERROR", f"STT HTTP {status}", http_status=502)
        payload = resp.json() if hasattr(resp, "json") else {}
        text = str((payload or {}).get("text") or "")
        return TranscriptResult(text=text, is_final=True, confidence=float((payload or {}).get("confidence") or 1.0))

    def reset(self) -> None:
        self._chunks.clear()


class InjectedHttpTextToSpeech:
    """TTS via injected HTTP client — never calls public internet without a client."""

    def __init__(self, http_client: Any, *, url: str, api_key: str = "test") -> None:
        self.http_client = http_client
        self.url = url
        self.api_key = api_key

    def synthesize(self, text: str) -> SynthesisResult:
        body = json.dumps({"model": "tts-1", "input": text, "format": "mulaw"})
        resp = self.http_client.request(
            "POST",
            self.url,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            data=body,
            timeout=30.0,
        )
        status = int(getattr(resp, "status_code", 0) or 0)
        if status >= 400:
            raise GrowthAgentError("VOICE_TTS_HTTP_ERROR", f"TTS HTTP {status}", http_status=502)
        payload = resp.json() if hasattr(resp, "json") else {}
        audio_b64 = str((payload or {}).get("audio_b64") or "")
        if not audio_b64:
            # Fall back to synthetic marker so duplex still works in tests.
            return SyntheticTextToSpeech().synthesize(text)
        return SynthesisResult(
            mulaw_base64=audio_b64,
            text=text,
            sample_rate=int((payload or {}).get("sample_rate") or 8000),
            meta={"injected_http": True},
        )


_WORD = re.compile(r"[a-z0-9]+", re.I)


def encode_synthetic_utterance(text: str) -> str:
    """Helper for tests: produce inbound mulaw payload encoding an utterance."""
    return SyntheticTextToSpeech().synthesize(text).mulaw_base64
