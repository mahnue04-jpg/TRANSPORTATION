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


# Twilio error 31941: <Connect><Stream> accepts only inbound_track.
# Nova still speaks by sending media frames back on the same WebSocket.
CONNECT_STREAM_TRACK = "inbound_track"
_FORBIDDEN_CONNECT_TRACKS = frozenset({"both_tracks", "outbound_track"})


@dataclass(frozen=True)
class MediaStreamPlan:
    """Declarative Media Stream plan."""

    wss_url: str
    call_sid: str
    track: str = CONNECT_STREAM_TRACK
    status_callback_path: str = "/api/nova/growth-agent/voice/twilio/stream-status"
    simulated: bool = True
    live_allowed: bool = False


def assert_connect_stream_track(track: str) -> str:
    """Reject tracks Twilio will not accept on a bidirectional Connect stream."""
    chosen = str(track or "").strip()
    if chosen in _FORBIDDEN_CONNECT_TRACKS or chosen != CONNECT_STREAM_TRACK:
        raise GrowthAgentError(
            "VOICE_STREAM_TRACK_INVALID",
            "Bidirectional Connect streams accept only inbound_track",
            http_status=400,
        )
    return CONNECT_STREAM_TRACK


def build_media_stream_wss_url(*, public_base: str, call_sid: str) -> str:
    """WebSocket URL with no query string.

    Twilio's Stream url attribute does not accept query parameters. CallSid,
    From, and To travel as <Parameter> nouns and arrive on the start event.
    """
    if not str(call_sid or "").strip():
        raise GrowthAgentError(
            "VOICE_CALL_SID_REQUIRED",
            "CallSid is required before a Media Stream URL is issued",
            http_status=400,
        )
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
    if not host or "?" in host or "/" in host:
        raise GrowthAgentError(
            "VOICE_PUBLIC_URL_INVALID",
            "Public base URL host is not usable for a Media Stream",
            http_status=400,
        )
    return f"wss://{host}/api/nova/growth-agent/voice/twilio/media-stream"


def plan_bidirectional_audio(
    *,
    public_base: str,
    call_sid: str,
    track: str = CONNECT_STREAM_TRACK,
) -> MediaStreamPlan:
    chosen = assert_connect_stream_track(track)
    wss = build_media_stream_wss_url(public_base=public_base, call_sid=call_sid)
    live = live_voice_transport_allowed()
    return MediaStreamPlan(
        wss_url=wss,
        call_sid=str(call_sid).strip(),
        track=chosen,
        simulated=not live,
        live_allowed=live,
    )


def parse_twilio_stream_start(message: dict[str, Any]) -> dict[str, Any]:
    """Identity and media format from Twilio's Media Stream start event."""
    start = message.get("start") if isinstance(message.get("start"), dict) else {}
    custom = start.get("customParameters") if isinstance(start.get("customParameters"), dict) else {}
    media = start.get("mediaFormat") if isinstance(start.get("mediaFormat"), dict) else {}
    encoding = str(media.get("encoding") or "")
    try:
        sample_rate = int(media.get("sampleRate") or 0)
    except (TypeError, ValueError):
        sample_rate = 0
    try:
        channels = int(media.get("channels") or 0)
    except (TypeError, ValueError):
        channels = 0
    return {
        "call_sid": str(start.get("callSid") or custom.get("CallSid") or "").strip(),
        "stream_sid": str(start.get("streamSid") or message.get("streamSid") or "").strip(),
        "to_number": str(custom.get("To") or "").strip(),
        "from_number": str(custom.get("From") or "").strip(),
        "encoding": encoding,
        "sample_rate": sample_rate,
        "channels": channels,
        "format_ok": encoding == "audio/x-mulaw" and sample_rate == 8000 and channels == 1,
    }


def build_connect_stream_twiml(
    plan: MediaStreamPlan,
    *,
    parameters: dict[str, str] | None = None,
) -> str:
    assert_connect_stream_track(plan.track)
    if "?" in plan.wss_url or not plan.wss_url.startswith("wss://"):
        raise GrowthAgentError(
            "VOICE_STREAM_URL_INVALID",
            "Connect Stream URL must be wss and must not include a query string",
            http_status=400,
        )
    safe_url = (
        plan.wss_url.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )
    merged = {str(key): str(value) for key, value in (parameters or {}).items()}
    if plan.call_sid and "CallSid" not in merged:
        merged["CallSid"] = plan.call_sid
    params_xml = ""
    for key, value in merged.items():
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
