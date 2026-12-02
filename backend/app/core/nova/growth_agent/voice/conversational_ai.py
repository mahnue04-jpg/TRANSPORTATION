"""Conversational AI provider for receptionist voice turns (injectable HTTP).

Default provider is the local FAQ/intent engine (no external HTTP). The
OpenAI-compatible adapter performs real request shaping through an injected
``HttpClient`` so offline acceptance can exercise the transport without paid
calls. Without an injected client, HTTP mode refuses closed (no public egress).
"""

from __future__ import annotations

import json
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
    """Deterministic grounded replies — default offline path."""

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
    """OpenAI-compatible chat completions via injected HTTP client only."""

    provider_id = "openai_compatible"

    def __init__(
        self,
        http_client: Any | None = None,
        *,
        url: str = "https://api.openai.com/v1/chat/completions",
        api_key: str = "",
        model: str = "gpt-4o-mini",
        require_live_arm: bool = True,
    ) -> None:
        self.http_client = http_client
        self.url = url
        self.api_key = api_key
        self.model = model
        self.require_live_arm = require_live_arm

    def complete_turn(
        self,
        *,
        utterance: str,
        faqs: list[dict[str, Any]] | None,
        business_name: str,
        transcript_tail: list[dict[str, Any]] | None = None,
    ) -> ConversationalTurn:
        if self.http_client is None:
            if not conversational_ai_http_enabled():
                raise GrowthAgentError(
                    "VOICE_AI_HTTP_DISABLED",
                    "Conversational AI HTTP provider is default-off and no client was injected",
                    http_status=503,
                )
            raise GrowthAgentError(
                "VOICE_AI_HTTP_NO_CLIENT",
                "HTTP conversational AI requires an injected client (no implicit egress)",
                http_status=503,
            )
        if self.require_live_arm and (
            not conversational_ai_http_enabled()
            or not live_voice_transport_allowed()
            or not REAL_VOICE
        ):
            # Injected offline tests set require_live_arm=False.
            raise GrowthAgentError(
                "VOICE_AI_LIVE_NOT_ARMED",
                "External conversational AI refuses until live voice is fully armed",
                http_status=503,
            )

        intent_hint = intent_to_event_type(None, utterance)
        system = (
            f"You are an AI receptionist for {business_name}. "
            "Answer only from the approved FAQ JSON. "
            "If unknown, say you do not know and offer a human handoff. "
            "Respond as compact JSON with keys intent, answer, escalate."
        )
        faq_blob = json.dumps(faqs or [])[:4000]
        messages = [
            {"role": "system", "content": system},
            {"role": "system", "content": f"FAQ:{faq_blob}"},
        ]
        for turn in (transcript_tail or [])[-4:]:
            if turn.get("role_caller"):
                messages.append({"role": "user", "content": str(turn.get("role_caller"))})
            if turn.get("role_agent"):
                messages.append({"role": "assistant", "content": str(turn.get("role_agent"))})
        messages.append({"role": "user", "content": utterance})
        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "temperature": 0,
                "response_format": {"type": "json_object"},
            }
        )
        resp = self.http_client.request(
            "POST",
            self.url,
            headers={
                "Authorization": f"Bearer {self.api_key or 'injected'}",
                "Content-Type": "application/json",
            },
            data=body,
            timeout=30.0,
        )
        status = int(getattr(resp, "status_code", 0) or 0)
        if status >= 400:
            raise GrowthAgentError(
                "VOICE_AI_HTTP_ERROR",
                f"Conversational AI HTTP {status}",
                http_status=502,
            )
        payload = resp.json() if hasattr(resp, "json") else {}
        content = ""
        try:
            content = str(payload["choices"][0]["message"]["content"])
        except Exception:  # noqa: BLE001
            content = str((payload or {}).get("content") or "")
        parsed: dict[str, Any]
        try:
            parsed = json.loads(content) if content else {}
        except json.JSONDecodeError:
            parsed = {"intent": intent_hint, "answer": content, "escalate": False}
        intent = str(parsed.get("intent") or intent_hint or "faq_answer")
        answer = str(parsed.get("answer") or "")
        escalate = bool(parsed.get("escalate"))
        return ConversationalTurn(
            intent=intent,
            reply_text=answer,
            grounded=bool(answer),
            escalate=escalate,
            provider=self.provider_id,
            meta={"injected_http": True, "model": self.model, "live_voice": REAL_VOICE},
        )


_INJECTED_HTTP_CLIENT: Any | None = None
_INJECTED_HTTP_URL: str | None = None
_INJECTED_HTTP_KEY: str = ""


def configure_injected_http_client(
    client: Any | None,
    *,
    url: str | None = None,
    api_key: str = "",
) -> None:
    """Test/staging hook — never opens sockets by itself."""
    global _INJECTED_HTTP_CLIENT, _INJECTED_HTTP_URL, _INJECTED_HTTP_KEY
    _INJECTED_HTTP_CLIENT = client
    _INJECTED_HTTP_URL = url
    _INJECTED_HTTP_KEY = api_key


def get_conversational_ai_provider(
    *,
    require_live_arm: bool | None = None,
) -> ConversationalAIProvider:
    name = conversational_ai_provider_name()
    if name in {"openai", "openai_compatible", "http"}:
        arm = True if require_live_arm is None else require_live_arm
        if _INJECTED_HTTP_CLIENT is not None:
            # Injected client implies offline/test transport; do not require live arm.
            arm = False if require_live_arm is None else require_live_arm
        return HttpConversationalAI(
            _INJECTED_HTTP_CLIENT,
            url=_INJECTED_HTTP_URL or "https://api.openai.com/v1/chat/completions",
            api_key=_INJECTED_HTTP_KEY,
            require_live_arm=arm,
        )
    return MockFaqConversationalAI()


def describe_provider_state() -> dict[str, Any]:
    return {
        "provider": conversational_ai_provider_name(),
        "http_enabled": conversational_ai_http_enabled(),
        "live_voice": REAL_VOICE,
        "live_transport_allowed": live_voice_transport_allowed(),
        "injected_client": _INJECTED_HTTP_CLIENT is not None,
        "default": "mock_faq",
        "external_http_calls_possible": bool(
            conversational_ai_http_enabled() and live_voice_transport_allowed() and REAL_VOICE
        ),
        "note": redact_text(
            "HTTP conversational AI uses an injected client only; live egress stays gated."
        ),
    }
