"""Twilio bidirectional audio (Media Streams) transport and connect gates."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import (
    REAL_VOICE,
    controlled_test_window_open,
    live_voice_transport_allowed,
    voice_media_streams_prepared,
    voice_simulator_enabled,
)


@dataclass(frozen=True)
class MediaStreamPlan:
    """Declarative Media Stream plan."""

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
    host = parsed.netloc
    return f"wss://{host}/api/nova/growth-agent/voice/twilio/media-stream?CallSid={call_sid}"


def plan_bidirectional_audio(
    *,
    public_base: str,
    call_sid: str,
    track: str = "both_tracks",
) -> MediaStreamPlan:
    wss = build_media_stream_wss_url(public_base=public_base, call_sid=call_sid)
    live = live_voice_transport_allowed()
    return MediaStreamPlan(
        wss_url=wss,
        track=track,
        simulated=not live,
        live_allowed=live,
    )


def build_connect_stream_twiml(
    plan: MediaStreamPlan,
    *,
    parameters: dict[str, str] | None = None,
) -> str:
    safe_url = (
        plan.wss_url.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    params_xml = ""
    for key, value in (parameters or {}).items():
        safe_key = (
            str(key)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )
        safe_val = (
            str(value)
            .replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )
        params_xml += f'<Parameter name="{safe_key}" value="{safe_val}" />'
    if params_xml:
        stream = f'<Stream url="{safe_url}" track="{plan.track}">{params_xml}</Stream>'
    else:
        stream = f'<Stream url="{safe_url}" track="{plan.track}" />'
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        "<Connect>"
        f"{stream}"
        "</Connect>"
        "</Response>"
    )


def assert_live_media_connect_allowed() -> None:
    if not voice_media_streams_prepared():
        raise GrowthAgentError(
            "VOICE_MEDIA_NOT_PREPARED",
            "Media Streams preparation gate is off "
            "(set NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED only after owner review)",
            http_status=503,
        )
    if not REAL_VOICE and not controlled_test_window_open():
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


def assert_media_stream_accept_allowed(*, simulator_mode: bool) -> None:
    """Accept WebSocket when simulator is enabled, or when live gates fully pass."""
    if simulator_mode:
        if not voice_simulator_enabled():
            raise GrowthAgentError(
                "VOICE_SIMULATOR_DISABLED",
                "Simulator Media Stream requires NOVA_GROWTH_AGENT_VOICE_SIMULATOR",
                http_status=403,
            )
        return
    assert_live_media_connect_allowed()


def refuse_or_describe_live_connect() -> dict[str, Any]:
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
            "simulator_enabled": voice_simulator_enabled(),
            "simulated": True,
        }
    return {
        "accepted": True,
        "real_voice": REAL_VOICE,
        "media_streams_prepared": voice_media_streams_prepared(),
        "live_transport_allowed": True,
        "simulated": False,
    }
