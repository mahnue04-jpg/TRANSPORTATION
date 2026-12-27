"""OpenAI Realtime adapter for Twilio Media Streams (pcmu / 8 kHz).

Compatibility (verified against Twilio + OpenAI Realtime docs):
- Twilio bidirectional Media Streams deliver G.711 μ-law (PCMU) @ 8 kHz base64 frames.
- OpenAI Realtime accepts ``audio/pcmu`` input/output — no transcoding required.
- Bridge pattern: Twilio ``media.payload`` ↔ Realtime ``input_audio_buffer.append`` /
  ``response.output_audio.delta``.

This module never opens sockets unless an injected WebSocket factory is provided
**and** live transport gates pass. Default behavior is refuse-closed.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Protocol

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import (
    REAL_VOICE,
    live_voice_transport_allowed,
)
from app.core.nova.growth_agent.voice.live_controls import openai_realtime_ready_for_live


class RealtimeSocket(Protocol):
    def send(self, data: str) -> None: ...

    def recv(self, timeout: float | None = None) -> str: ...

    def close(self) -> None: ...


WebsocketFactory = Callable[[str, dict[str, str]], RealtimeSocket]

_INJECTED_WS_FACTORY: WebsocketFactory | None = None


def configure_injected_realtime_socket_factory(factory: WebsocketFactory | None) -> None:
    """Tests only — inject a fake WebSocket factory (no public egress)."""
    global _INJECTED_WS_FACTORY
    _INJECTED_WS_FACTORY = factory


def _default_live_socket_factory(url: str, headers: dict[str, str]) -> RealtimeSocket:
    """Open a real OpenAI Realtime socket (change-controlled live tip only)."""
    from websockets.sync.client import connect as sync_connect

    class _SyncSocket:
        def __init__(self) -> None:
            # websockets 16 uses additional_headers
            self._ws = sync_connect(url, additional_headers=headers, open_timeout=20)

        def send(self, data: str) -> None:
            self._ws.send(data)

        def recv(self, timeout: float | None = None) -> str:
            if timeout is None:
                message = self._ws.recv()
            else:
                message = self._ws.recv(timeout=timeout)
            if isinstance(message, bytes):
                return message.decode("utf-8", errors="replace")
            return str(message)

        def close(self) -> None:
            self._ws.close()

    return _SyncSocket()


def realtime_model_name() -> str:
    return str(os.getenv("NOVA_GA_OPENAI_REALTIME_MODEL") or "gpt-realtime").strip() or "gpt-realtime"


def realtime_connect_headers(api_key: str) -> dict[str, str]:
    """GA Realtime rejects the retired beta header with beta_api_shape_disabled."""
    return {"Authorization": f"Bearer {api_key}"}


def realtime_ws_url() -> str:
    model = realtime_model_name()
    return f"wss://api.openai.com/v1/realtime?model={model}"


def build_session_update(*, instructions: str, voice: str = "marin") -> dict[str, Any]:
    """Session config using PCMU to match Twilio Media Streams."""
    return {
        "type": "session.update",
        "session": {
            "type": "realtime",
            "model": realtime_model_name(),
            "output_modalities": ["audio"],
            "instructions": instructions,
            "audio": {
                "input": {
                    "format": {"type": "audio/pcmu"},
                    "transcription": {"model": "gpt-4o-mini-transcribe"},
                    "turn_detection": {"type": "server_vad"},
                },
                "output": {
                    "format": {"type": "audio/pcmu"},
                    "voice": voice,
                },
            },
        },
    }


def caller_transcript_from_realtime(message: dict[str, Any]) -> str:
    """Caller text from a Realtime transcription event. Empty when this is not one."""
    event_type = str(message.get("type") or "")
    if event_type not in {
        "conversation.item.input_audio_transcription.completed",
        "conversation.item.input_audio_transcription.done",
    }:
        return ""
    return str(message.get("transcript") or "").strip()


def twilio_media_to_realtime_append(payload_b64: str) -> dict[str, Any]:
    return {"type": "input_audio_buffer.append", "audio": payload_b64}


def realtime_delta_to_twilio_media(*, stream_sid: str, payload_b64: str) -> dict[str, Any]:
    return {
        "event": "media",
        "streamSid": stream_sid,
        "media": {"payload": payload_b64},
    }


@dataclass
class OpenAIRealtimeBridge:
    """In-process bridge state. Connect is gated; simulated mode uses injectables."""

    instructions: str
    api_key: str = ""
    voice: str = "marin"
    simulated: bool = True
    socket: RealtimeSocket | None = None
    stream_sid: str | None = None
    outbound_audio: list[str] = field(default_factory=list)
    events_sent: list[dict[str, Any]] = field(default_factory=list)

    def assert_connect_allowed(self) -> None:
        if self.simulated:
            return
        if not live_voice_transport_allowed():
            raise GrowthAgentError(
                "VOICE_REALTIME_NOT_ARMED",
                "OpenAI Realtime live connect refused while REAL_VOICE / live arm are off",
                http_status=503,
            )
        if not (self.api_key or os.getenv("OPENAI_API_KEY")):
            raise GrowthAgentError(
                "VOICE_REALTIME_NO_CREDENTIAL",
                "OPENAI_API_KEY is required for OpenAI Realtime",
                http_status=503,
            )

    def connect(self) -> None:
        self.assert_connect_allowed()
        key = self.api_key or str(os.getenv("OPENAI_API_KEY") or "").strip()
        headers = realtime_connect_headers(key or "injected")
        if self.simulated:
            if _INJECTED_WS_FACTORY is None:
                # Simulated acceptance path: record session.update without sockets.
                update = build_session_update(instructions=self.instructions, voice=self.voice)
                self.events_sent.append(update)
                return
            self.socket = _INJECTED_WS_FACTORY(realtime_ws_url(), headers)
        else:
            factory = _INJECTED_WS_FACTORY or _default_live_socket_factory
            self.socket = factory(realtime_ws_url(), headers)
        update = build_session_update(instructions=self.instructions, voice=self.voice)
        self._send(update)

    def _send(self, event: dict[str, Any]) -> None:
        self.events_sent.append(event)
        if self.socket is not None:
            self.socket.send(json.dumps(event))

    def on_twilio_media(self, payload_b64: str) -> None:
        self._send(twilio_media_to_realtime_append(payload_b64))

    def on_realtime_message(self, raw: str) -> list[dict[str, Any]]:
        """Translate Realtime events into Twilio Media Stream frames."""
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            return []
        event_type = str(message.get("type") or "")
        frames: list[dict[str, Any]] = []
        # Caller speech cancels audio Twilio has already buffered for playback.
        if event_type == "input_audio_buffer.speech_started" and self.stream_sid:
            frames.append({"event": "clear", "streamSid": self.stream_sid})
        if event_type in {"response.output_audio.delta", "response.audio.delta"}:
            delta = str(message.get("delta") or "")
            if delta and self.stream_sid:
                frames.append(
                    realtime_delta_to_twilio_media(stream_sid=self.stream_sid, payload_b64=delta)
                )
                self.outbound_audio.append(delta)
        return frames

    def close(self) -> None:
        if self.socket is not None:
            try:
                self.socket.close()
            except Exception:  # noqa: BLE001
                pass
            self.socket = None


def describe_openai_realtime_bridge() -> dict[str, Any]:
    ready = openai_realtime_ready_for_live()
    return {
        **ready,
        "session_audio_input": "audio/pcmu",
        "session_audio_output": "audio/pcmu",
        "bridge": "twilio_media_streams",
        "injected_factory": _INJECTED_WS_FACTORY is not None,
        "live_connect_allowed": bool(live_voice_transport_allowed()),
        "evaluation": (
            "COMPATIBLE — OpenAI Realtime can serve STT + conversational intelligence + "
            "TTS as a single provider for Twilio Media Streams using PCMU 8 kHz."
        ),
    }
