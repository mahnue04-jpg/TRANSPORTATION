"""Twilio bidirectional audio (Media Streams) transport — prepared, default-off.

This module defines the Connect/Stream TwiML shape and a fail-closed live
activation gate. It never opens a public Media Stream WebSocket while
``REAL_VOICE`` is hard-off or any staging arm/env gate is unset.

Live telephone testing still requires a separate owner authorization after
software readiness; this file only prepares the integration boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import (
    REAL_VOICE,
    live_voice_transport_allowed,
    voice_media_streams_prepared,
)


@dataclass(frozen=True)
class MediaStreamPlan:
    """Declarative Media Stream plan — never proof of an open PSTN session."""

    wss_url: str
    track: str = "inbound_track"
    status_callback_path: str = "/api/nova/growth-agent/voice/twilio/stream-status"
    simulated: bool = True
    live_allowed: bool = False


def build_media_stream_wss_url(*, public_base: str, call_sid: str) -> str:
    base = (public_base or "").strip().rstrip("/")
    if not base:
        raise GrowthAgentError(
            "VOICE_PUBLIC_URL_REQUIRED",
            "AMICOR_PUBLIC_URL is required for Media Stream planning",
            http_status=400,
        )
    parsed = urlparse(base)
    if parsed.scheme not in {"https", "http"}:
        raise GrowthAgentError(
            "VOICE_PUBLIC_URL_INVALID",
            "Public base URL must be http(s)",
            http_status=400,
        )
    # Twilio Media Streams require wss against the public host.
    host = parsed.netloc
    return f"wss://{host}/api/nova/growth-agent/voice/twilio/media-stream?CallSid={call_sid}"


def plan_bidirectional_audio(
    *,
    public_base: str,
    call_sid: str,
    track: str = "both_tracks",
) -> MediaStreamPlan:
    """Build a Media Stream plan. Live connect remains refused until all gates pass."""
    wss = build_media_stream_wss_url(public_base=public_base, call_sid=call_sid)
    live = live_voice_transport_allowed()
    return MediaStreamPlan(
        wss_url=wss,
        track=track,
        simulated=not live,
        live_allowed=live,
    )


def build_connect_stream_twiml(plan: MediaStreamPlan) -> str:
    """Twilio Connect/Stream TwiML for offline inspection or future gated live use."""
    safe_url = (
        plan.wss_url.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        "<Connect>"
        f'<Stream url="{safe_url}" track="{plan.track}" />'
        "</Connect>"
        "</Response>"
    )


def assert_live_media_connect_allowed() -> None:
    """Fail closed before any live Media Stream accept/upgrade."""
    if not voice_media_streams_prepared():
        raise GrowthAgentError(
            "VOICE_MEDIA_NOT_PREPARED",
            "Media Streams preparation gate is off "
            "(set NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED only after owner review)",
            http_status=503,
        )
    if not REAL_VOICE:
        raise GrowthAgentError(
            "VOICE_LIVE_HARD_OFF",
            "REAL_VOICE is hard-off; refusing live Media Stream connect",
            http_status=503,
        )
    if not live_voice_transport_allowed():
        raise GrowthAgentError(
            "VOICE_LIVE_NOT_ARMED",
            "Live voice transport is not fully armed "
            "(requires REAL_VOICE + prepared + NOVA_GA_LIVE_VOICE_ARM)",
            http_status=503,
        )


def refuse_or_describe_live_connect() -> dict[str, Any]:
    """Owner/diagnostics helper — never upgrades a WebSocket here."""
    try:
        assert_live_media_connect_allowed()
    except GrowthAgentError as exc:
        return {
            "accepted": False,
            "code": exc.code,
            "message": exc.message,
            "real_voice": REAL_VOICE,
            "media_streams_prepared": voice_media_streams_prepared(),
            "live_transport_allowed": live_voice_transport_allowed(),
            "simulated": True,
        }
    # Unreachable while REAL_VOICE remains hard-coded False.
    return {
        "accepted": True,
        "real_voice": REAL_VOICE,
        "media_streams_prepared": voice_media_streams_prepared(),
        "live_transport_allowed": True,
        "simulated": False,
    }
