"""Conversational AI provider boundary for receptionist voice turns.

Default provider is the local FAQ/intent engine (no external HTTP). An
OpenAI-compatible HTTP adapter exists behind ``NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED``
and still refuses to run when that gate is off or when live voice is not armed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.faq_engine import answer_from_faqs
from app.core.nova.growth_agent.flags import (
    REAL_VOICE,
    conversational_ai_http_enabled,
    conversational_ai_provider_name,
    live_voice_transport_allowed,
)
from app.core.nova.growth_agent.redact import redact_text
from app.core.nova.growth_agent.voice.ops import intent_to_event_type


@dataclass(frozen=True)
class ConversationalTurn:
    intent: str
    reply_text: str
    grounded: bool
    escalate: bool
    provider: str
    meta: dict[str, Any]


class ConversationalAIProvider(Protocol):
    def complete_turn(
        self,
        *,
        utterance: str,
        faqs: list[dict[str, Any]] | None,
        business_name: str,
        transcript_tail: list[dict[str, Any]] | None = None,
    ) -> ConversationalTurn: ...


class MockFaqConversationalAI:
    """Deterministic grounded replies — used for all offline acceptance."""

    provider_id = "mock_faq"

    def complete_turn(
        self,
        *,
        utterance: str,
        faqs: list[dict[str, Any]] | None,
        business_name: str,
        transcript_tail: list[dict[str, Any]] | None = None,
    ) -> ConversationalTurn:
        intent = intent_to_event_type(None, utterance)
        if intent != "faq_answer":
            return ConversationalTurn(
                intent=intent,
                reply_text="",
                grounded=True,
                escalate=False,
                provider=self.provider_id,
                meta={"simulated": True, "transcript_turns": len(transcript_tail or [])},
            )
        reply = answer_from_faqs(utterance, faqs, business_name=business_name)
        return ConversationalTurn(
            intent="faq_answer",
            reply_text=str(reply.get("answer") or ""),
            grounded=bool(reply.get("grounded")),
            escalate=bool(reply.get("escalate") or reply.get("blocked_prompt_injection")),
            provider=self.provider_id,
            meta={
                "simulated": True,
                "faq_id": reply.get("faq_id"),
                "disclosure": reply.get("disclosure"),
                "blocked_prompt_injection": bool(reply.get("blocked_prompt_injection")),
            },
        )


class HttpConversationalAI:
    """OpenAI-compatible stub — refuses unless HTTP gate + live arm are on."""

    provider_id = "openai_compatible"

    def complete_turn(
        self,
        *,
        utterance: str,
        faqs: list[dict[str, Any]] | None,
        business_name: str,
        transcript_tail: list[dict[str, Any]] | None = None,
    ) -> ConversationalTurn:
        if not conversational_ai_http_enabled():
            raise GrowthAgentError(
                "VOICE_AI_HTTP_DISABLED",
                "Conversational AI HTTP provider is default-off",
                http_status=503,
            )
        if not live_voice_transport_allowed() or not REAL_VOICE:
            raise GrowthAgentError(
                "VOICE_AI_LIVE_NOT_ARMED",
                "External conversational AI refuses until live voice is fully armed",
                http_status=503,
            )
        # Live HTTP path is intentionally unimplemented in this release candidate.
        # Keeping the raise prevents accidental paid provider calls.
        raise GrowthAgentError(
            "VOICE_AI_HTTP_NOT_IMPLEMENTED_LIVE",
            "Live conversational AI HTTP calls are not authorized in this revision",
            http_status=503,
        )


def get_conversational_ai_provider() -> ConversationalAIProvider:
    name = conversational_ai_provider_name()
    if name in {"openai", "openai_compatible", "http"}:
        # Still returns the HTTP stub which fail-closes unless fully armed.
        return HttpConversationalAI()
    return MockFaqConversationalAI()


def describe_provider_state() -> dict[str, Any]:
    return {
        "provider": conversational_ai_provider_name(),
        "http_enabled": conversational_ai_http_enabled(),
        "live_voice": REAL_VOICE,
        "live_transport_allowed": live_voice_transport_allowed(),
        "default": "mock_faq",
        "external_http_calls_possible": False,
        "note": redact_text(
            "External AI HTTP remains refuse-closed until owner arms live voice "
            "and enables NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED in a separate release."
        ),
    }
