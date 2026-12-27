"""Twilio Media Streams duplex session — speech in/out, barge-in, recovery, CRM turns."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.models import GaUsageEvent, GaVoiceAgentMapping, GaVoiceSession
from app.core.nova.growth_agent.redact import redact_text
from app.core.nova.growth_agent.voice.conversation import (
    COST_PER_BARGE_IN_USD,
    assert_conversation_allowed,
    emergency_shutdown_session,
    handle_conversation_turn,
)
from app.core.nova.growth_agent.voice.inbound import GrowthVoiceOps, get_or_create_session
from app.core.nova.growth_agent.voice.speech import (
    SpeechToText,
    SynthesisResult,
    TextToSpeech,
    TranscriptResult,
)
from app.helpers import now, uuid4

RECONNECT_GRACE_SECONDS = 30
ROSE_GARDEN_GREETING = (
    "Thank you for calling Rose Garden. I'm Nova, your virtual receptionist. "
    "How may I assist you today?"
)
SIMULATED_GREETING = (
    "I am an AI receptionist. This call is simulated unless live voice is armed. How can I help?"
)
ROSE_GARDEN_INSTRUCTIONS = (
    "You are Nova, the virtual receptionist for Rose Garden. "
    f"Begin with exactly this greeting: {ROSE_GARDEN_GREETING} "
    "Speak naturally, listen, and let the caller finish before you answer. "
    "Capture the caller's name, callback number, and inquiry. "
    "If verified business hours are unavailable, offer a callback and do not invent hours, prices, or policies. "
    "Keep the call under two minutes. If the caller asks to stop, say goodbye."
)


def opening_greeting(*, business_name: str = "") -> str:
    """Rose Garden greeting during the controlled window; simulator text otherwise."""
    from app.core.nova.growth_agent.flags import controlled_test_window_open

    if controlled_test_window_open() or "rose garden" in (business_name or "").lower():
        return ROSE_GARDEN_GREETING
    return SIMULATED_GREETING


# Controlled live-test defaults (owner #527): 5 minutes / soft per-call reserve.
DEFAULT_MAX_CALL_SECONDS = 300
DEFAULT_MAX_COST_USD = 2.0  # aligned with live-test per-attempt reserve


@dataclass
class OutboundFrame:
    event: str
    payload: dict[str, Any]


@dataclass
class MediaStreamSession:
    """In-memory duplex call state bound to a DB ``GaVoiceSession``."""

    db: Session
    mapping: GaVoiceAgentMapping
    voice_session: GaVoiceSession
    growth_ops: GrowthVoiceOps
    stt: SpeechToText
    tts: TextToSpeech
    stream_sid: str | None = None
    call_sid: str = ""
    simulated: bool = True
    agent_speaking: bool = False
    closed: bool = False
    started_monotonic: float = field(default_factory=time.monotonic)
    last_seen_monotonic: float = field(default_factory=time.monotonic)
    estimated_cost_usd: float = 0.0
    outbound_queue: list[OutboundFrame] = field(default_factory=list)
    marks_pending: set[str] = field(default_factory=set)
    reconnect_count: int = 0
    turn_count: int = 0

    def touch(self) -> None:
        self.last_seen_monotonic = time.monotonic()

    def max_call_seconds(self) -> int:
        meta = dict(self.mapping.meta_json or {})
        seconds = int(meta.get("max_call_seconds") or DEFAULT_MAX_CALL_SECONDS)
        from app.core.nova.growth_agent.flags import controlled_test_window_open

        if controlled_test_window_open():
            return min(seconds, 120)
        return seconds

    def max_cost_usd(self) -> float:
        meta = dict(self.mapping.meta_json or {})
        return float(meta.get("max_call_cost_usd") or DEFAULT_MAX_COST_USD)

    def assert_within_ceilings(self) -> None:
        assert_conversation_allowed(self.mapping, self.voice_session)
        elapsed = time.monotonic() - self.started_monotonic
        if elapsed > self.max_call_seconds():
            raise GrowthAgentError(
                "VOICE_DURATION_LIMIT",
                "Call duration ceiling reached",
                http_status=429,
            )
        if self.estimated_cost_usd >= self.max_cost_usd():
            raise GrowthAgentError(
                "VOICE_COST_LIMIT",
                "Estimated call cost ceiling reached",
                http_status=429,
            )

    def _record_usage(self, *, quantity: float, unit_cost: float, reason: str) -> None:
        self.db.add(
            GaUsageEvent(
                id=uuid4(),
                organization_id=self.mapping.organization_id,
                meter="voice_turns",
                quantity=float(quantity),
                unit_cost_usd=float(unit_cost),
                provider="media_stream_simulator" if self.simulated else "media_stream",
                billed=False,
                meta_json={
                    "simulated": self.simulated,
                    "call_sid": self.call_sid,
                    "stream_sid": self.stream_sid,
                    "reason": reason,
                },
            )
        )
        self.estimated_cost_usd += float(unit_cost) * float(quantity)

    def enqueue_media(self, synthesis: SynthesisResult) -> None:
        if not self.stream_sid:
            return
        self.agent_speaking = True
        self.outbound_queue.append(
            OutboundFrame(
                event="media",
                payload={
                    "event": "media",
                    "streamSid": self.stream_sid,
                    "media": {"payload": synthesis.mulaw_base64},
                },
            )
        )
        mark_name = f"agent-done-{uuid4()[:8]}"
        self.marks_pending.add(mark_name)
        self.outbound_queue.append(
            OutboundFrame(
                event="mark",
                payload={
                    "event": "mark",
                    "streamSid": self.stream_sid,
                    "mark": {"name": mark_name},
                },
            )
        )

    def barge_in(self) -> list[OutboundFrame]:
        """Clear in-flight agent audio and mark barge-in cost."""
        cleared: list[OutboundFrame] = []
        if self.stream_sid and self.agent_speaking:
            cleared.append(
                OutboundFrame(
                    event="clear",
                    payload={"event": "clear", "streamSid": self.stream_sid},
                )
            )
            self._record_usage(quantity=1.0, unit_cost=COST_PER_BARGE_IN_USD, reason="barge_in")
        self.agent_speaking = False
        self.marks_pending.clear()
        self.outbound_queue.clear()
        self.stt.reset()
        return cleared

    def handle_final_transcript(self, transcript: TranscriptResult) -> list[OutboundFrame]:
        text = (transcript.text or "").strip()
        if not text:
            return []
        self.assert_within_ceilings()
        frames: list[OutboundFrame] = []
        if self.agent_speaking:
            frames.extend(self.barge_in())
        outcome = handle_conversation_turn(
            self.db,
            mapping=self.mapping,
            session=self.voice_session,
            utterance=text,
            growth_ops=self.growth_ops,
            interrupted=bool(frames),
        )
        self.turn_count += 1
        # Cost already metered inside handle_conversation_turn; mirror for duration ceilings.
        conv = dict((self.voice_session.meta_json or {}).get("conversation") or {})
        self.estimated_cost_usd = max(
            self.estimated_cost_usd, float(conv.get("estimated_cost_usd") or 0.0)
        )
        reply = str(outcome.get("reply") or "How else can I help?")
        synthesis = self.tts.synthesize(reply)
        self.enqueue_media(synthesis)
        frames.extend(list(self.outbound_queue))
        self.outbound_queue.clear()
        if self.voice_session.status in {"handed_off", "killed", "completed"}:
            self.closed = True
        self.db.flush()
        return frames

    def drain_outbound(self) -> list[OutboundFrame]:
        frames = list(self.outbound_queue)
        self.outbound_queue.clear()
        return frames

    def on_mark(self, name: str) -> None:
        self.marks_pending.discard(name)
        if not self.marks_pending:
            self.agent_speaking = False

    def emergency_shutdown(self, reason: str = "emergency_shutdown") -> list[OutboundFrame]:
        emergency_shutdown_session(
            self.db,
            mapping=self.mapping,
            session=self.voice_session,
            reason=reason,
        )
        self.closed = True
        self.agent_speaking = False
        frames = self.barge_in()
        if self.stream_sid:
            frames.append(
                OutboundFrame(
                    event="media",
                    payload={
                        "event": "media",
                        "streamSid": self.stream_sid,
                        "media": {
                            "payload": self.tts.synthesize(
                                "This line is paused by the business owner. Goodbye."
                            ).mulaw_base64
                        },
                    },
                )
            )
        return frames


# Process-local registry for reconnect recovery (single-worker staging).
_ACTIVE: dict[str, MediaStreamSession] = {}
_BY_CALL: dict[str, str] = {}


def register_session(session: MediaStreamSession) -> None:
    if session.stream_sid:
        _ACTIVE[session.stream_sid] = session
    if session.call_sid:
        _BY_CALL[session.call_sid] = session.stream_sid or ""


def unregister_session(session: MediaStreamSession) -> None:
    if session.stream_sid and _ACTIVE.get(session.stream_sid) is session:
        _ACTIVE.pop(session.stream_sid, None)
    if session.call_sid and _BY_CALL.get(session.call_sid) == (session.stream_sid or ""):
        _BY_CALL.pop(session.call_sid, None)


def recover_session(call_sid: str, new_stream_sid: str) -> MediaStreamSession | None:
    old_sid = _BY_CALL.get(call_sid)
    if not old_sid:
        return None
    existing = _ACTIVE.get(old_sid)
    if existing is None:
        return None
    if time.monotonic() - existing.last_seen_monotonic > RECONNECT_GRACE_SECONDS:
        unregister_session(existing)
        return None
    unregister_session(existing)
    existing.stream_sid = new_stream_sid
    existing.reconnect_count += 1
    existing.touch()
    register_session(existing)
    return existing


def clear_session_registry() -> None:
    _ACTIVE.clear()
    _BY_CALL.clear()


def create_media_stream_session(
    db: Session,
    *,
    mapping: GaVoiceAgentMapping,
    growth_ops: GrowthVoiceOps,
    stt: SpeechToText,
    tts: TextToSpeech,
    call_sid: str,
    stream_sid: str,
    simulated: bool = True,
) -> MediaStreamSession:
    voice_session = get_or_create_session(
        db,
        organization_id=mapping.organization_id,
        provider="twilio",
        call_sid=call_sid,
        caller_phone=None,
    )
    recovered = recover_session(call_sid, stream_sid)
    if recovered is not None:
        recovered.stt = stt
        recovered.tts = tts
        recovered.growth_ops = growth_ops
        recovered.db = db
        recovered.mapping = mapping
        recovered.voice_session = voice_session
        return recovered
    session = MediaStreamSession(
        db=db,
        mapping=mapping,
        voice_session=voice_session,
        growth_ops=growth_ops,
        stt=stt,
        tts=tts,
        stream_sid=stream_sid,
        call_sid=call_sid,
        simulated=simulated,
    )
    register_session(session)
    return session


def handle_twilio_stream_event(
    session: MediaStreamSession,
    message: dict[str, Any],
) -> list[OutboundFrame]:
    """Process one Twilio Media Stream JSON message; return outbound frames."""
    session.touch()
    event = str(message.get("event") or "")
    if event == "connected":
        return []
    if event == "start":
        start = message.get("start") or {}
        session.stream_sid = str(start.get("streamSid") or session.stream_sid or "")
        session.call_sid = str(start.get("callSid") or session.call_sid or "")
        register_session(session)
        # Greeting
        business_name = str((session.mapping.meta_json or {}).get("business_name") or "")
        greeting = session.tts.synthesize(opening_greeting(business_name=business_name))
        session.enqueue_media(greeting)
        return session.drain_outbound()
    if event == "media":
        session.assert_within_ceilings()
        media = message.get("media") or {}
        track = str(media.get("track") or "inbound")
        if track not in {"inbound", "inbound_track", ""}:
            return []
        payload = str(media.get("payload") or "")
        if not payload:
            return []
        partial = session.stt.ingest_mulaw_chunk(payload)
        if partial and partial.is_final and partial.text.strip():
            return session.handle_final_transcript(partial)
        return []
    if event == "mark":
        mark = message.get("mark") or {}
        session.on_mark(str(mark.get("name") or ""))
        return []
    if event == "stop":
        final = session.stt.flush()
        frames: list[OutboundFrame] = []
        if final and final.text.strip():
            frames.extend(session.handle_final_transcript(final))
        session.closed = True
        session.voice_session.status = (
            session.voice_session.status
            if session.voice_session.status in {"handed_off", "killed"}
            else "completed"
        )
        session.voice_session.updated_at = now()
        session.db.flush()
        unregister_session(session)
        return frames
    return []


def run_synthetic_duplex_call(
    db: Session,
    *,
    mapping: GaVoiceAgentMapping,
    growth_ops: GrowthVoiceOps,
    stt: SpeechToText,
    tts: TextToSpeech,
    utterances: list[str],
    call_sid: str | None = None,
    interrupt_on: set[int] | None = None,
) -> dict[str, Any]:
    """Offline acceptance driver: synthetic telephone audio through the real session engine."""
    from app.core.nova.growth_agent.voice.speech import encode_synthetic_utterance

    sid = call_sid or f"SIMSTREAM-{uuid4()[:12]}"
    stream_sid = f"MZ{uuid4()[:16]}"
    session = create_media_stream_session(
        db,
        mapping=mapping,
        growth_ops=growth_ops,
        stt=stt,
        tts=tts,
        call_sid=sid,
        stream_sid=stream_sid,
        simulated=True,
    )
    transcript: list[dict[str, Any]] = []
    frames_out: list[dict[str, Any]] = []

    for frame in handle_twilio_stream_event(
        session,
        {"event": "start", "start": {"streamSid": stream_sid, "callSid": sid}},
    ):
        frames_out.append(frame.payload)

    for index, utterance in enumerate(utterances):
        if interrupt_on and index in interrupt_on and session.agent_speaking:
            for frame in session.barge_in():
                frames_out.append(frame.payload)
        payload = encode_synthetic_utterance(utterance)
        for frame in handle_twilio_stream_event(
            session,
            {
                "event": "media",
                "media": {"track": "inbound", "payload": payload},
            },
        ):
            frames_out.append(frame.payload)
        transcript.append({"utterance": redact_text(utterance), "turn": index + 1})

    for frame in handle_twilio_stream_event(session, {"event": "stop"}):
        frames_out.append(frame.payload)

    return {
        "simulated": True,
        "live_phone": False,
        "call_sid": sid,
        "stream_sid": stream_sid,
        "session_id": session.voice_session.id,
        "session_status": session.voice_session.status,
        "turn_count": session.turn_count,
        "reconnect_count": session.reconnect_count,
        "estimated_cost_usd": round(session.estimated_cost_usd, 4),
        "transcript": transcript,
        "outbound_events": [f.get("event") for f in frames_out],
        "contact_id": session.voice_session.contact_id,
    }
