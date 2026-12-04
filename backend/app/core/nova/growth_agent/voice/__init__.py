"""Nova Growth Agent inbound voice (Twilio).

**Provider choice — Twilio**

Health ISF already sends operational SMS through Twilio in
``app.modules.health_isf.notifications.py`` (same company stack, shared
operational patterns). Inbound voice webhooks therefore use Twilio's
``X-Twilio-Signature`` HMAC validation rather than adding a second telephony
vendor.

``REAL_VOICE`` remains hard-coded ``False`` in ``flags.py``; only the labeled
simulator exercises these code paths without proving live phone operation.

Voice helpers load on first use so the receptionist can import one module
without constructing the simulator, calendar, and realtime stack together.
"""

from __future__ import annotations

import importlib
from typing import Any

__all__ = [
    "GrowthVoiceOps",
    "SIMULATOR_AUTH",
    "compute_twilio_signature",
    "craft_signed_simulator_webhook",
    "describe_live_test_controls",
    "describe_openai_realtime_bridge",
    "describe_provider_state",
    "get_conversational_ai_provider",
    "openai_realtime_ready_for_live",
    "plan_bidirectional_audio",
    "process_inbound_event",
    "receive_inbound_webhook",
    "record_webhook_event",
    "refuse_or_describe_live_connect",
    "resolve_tenant_from_called_number",
    "run_continuous_conversation",
    "run_labeled_simulator_journey",
    "simulate_missed_call",
    "validate_twilio_signature",
]

_EXPORTS = {
    "GrowthVoiceOps": "app.core.nova.growth_agent.voice.inbound",
    "process_inbound_event": "app.core.nova.growth_agent.voice.inbound",
    "receive_inbound_webhook": "app.core.nova.growth_agent.voice.inbound",
    "record_webhook_event": "app.core.nova.growth_agent.voice.inbound",
    "resolve_tenant_from_called_number": "app.core.nova.growth_agent.voice.inbound",
    "describe_provider_state": "app.core.nova.growth_agent.voice.conversational_ai",
    "get_conversational_ai_provider": "app.core.nova.growth_agent.voice.conversational_ai",
    "describe_live_test_controls": "app.core.nova.growth_agent.voice.live_controls",
    "openai_realtime_ready_for_live": "app.core.nova.growth_agent.voice.live_controls",
    "plan_bidirectional_audio": "app.core.nova.growth_agent.voice.media_transport",
    "refuse_or_describe_live_connect": "app.core.nova.growth_agent.voice.media_transport",
    "describe_openai_realtime_bridge": "app.core.nova.growth_agent.voice.openai_realtime",
    "craft_signed_simulator_webhook": "app.core.nova.growth_agent.voice.simulator",
    "run_continuous_conversation": "app.core.nova.growth_agent.voice.simulator",
    "run_labeled_simulator_journey": "app.core.nova.growth_agent.voice.simulator",
    "simulate_missed_call": "app.core.nova.growth_agent.voice.simulator",
    "SIMULATOR_AUTH": "app.core.nova.growth_agent.voice.twilio_signature",
    "compute_twilio_signature": "app.core.nova.growth_agent.voice.twilio_signature",
    "validate_twilio_signature": "app.core.nova.growth_agent.voice.twilio_signature",
}


def __getattr__(name: str) -> Any:
    module_name = _EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))
