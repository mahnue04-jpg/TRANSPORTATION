"""Growth Agent capability flags. Production defaults remain OFF.

Live send / calendar / voice / Stripe are hard-coded False. Only the surface
enable flag and demo mode may be toggled via environment for local/staging.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

_TRUE = {"1", "true", "yes", "on"}


def _env_enabled(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in _TRUE


def growth_agent_enabled() -> bool:
    """Master surface flag. When false, authenticated APIs return 404."""
    return _env_enabled("NOVA_GROWTH_AGENT_ENABLED")


def demo_mode_enabled() -> bool:
    """Owner-only synthetic demo seeding. Never uses real customer data."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_DEMO_MODE")


def widget_public_enabled() -> bool:
    """Public widget chat endpoints. Still requires signed install token."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_WIDGET_ENABLED")


def background_worker_enabled() -> bool:
    """Mock delivery worker only. Default off. Never enables live transports."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_BACKGROUND_WORKER")


def retention_delete_enabled() -> bool:
    """Explicit opt-in for destructive retention cleanup. Default off."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_RETENTION_DELETE_ENABLED")


def retention_schedule_enabled() -> bool:
    """Scheduled retention processor. Default off. Dry-run unless delete also enabled."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_RETENTION_SCHEDULE_ENABLED")


def calendar_sync_worker_enabled() -> bool:
    """Process durable calendar sync outbox with injected/mock transport. Default off."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_CALENDAR_SYNC_WORKER")


def owner_notification_worker_enabled() -> bool:
    """Process transactional owner notifications via mock provider. Default off."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_OWNER_NOTIFY_WORKER")


def voice_simulator_enabled() -> bool:
    """Labeled inbound voice simulator routes. Never proves live phone operation."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GROWTH_AGENT_VOICE_SIMULATOR")


def voice_media_streams_prepared() -> bool:
    """Allow Media Stream TwiML planning / diagnostics. Default off. Not live PSTN."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GA_VOICE_MEDIA_STREAMS_PREPARED")


def conversational_ai_provider_name() -> str:
    """Selected conversational AI adapter name. Default mock_faq (local, no HTTP)."""
    raw = str(os.getenv("NOVA_GA_CONVERSATIONAL_AI_PROVIDER") or "mock_faq").strip().lower()
    return raw or "mock_faq"


def openai_realtime_provider_selected() -> bool:
    """True when OpenAI Realtime is selected as the single voice AI provider."""
    return conversational_ai_provider_name() in {"openai_realtime", "realtime"}


def voice_test_controls_enabled() -> bool:
    """Env opt-in for enforceable live-test allowlist/spend/attempt controls."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GA_VOICE_TEST_CONTROLS_ENABLED")


def conversational_ai_http_enabled() -> bool:
    """Permit external conversational AI HTTP. Default off. Still refuse without live arm."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GA_CONVERSATIONAL_AI_HTTP_ENABLED")


def live_voice_arm_enabled() -> bool:
    """Owner staging arm for live voice transport. Default off. Insufficient alone."""
    if not growth_agent_enabled():
        return False
    return _env_enabled("NOVA_GA_LIVE_VOICE_ARM")


def _env_int(name: str, default: int) -> int | None:
    raw = str(os.getenv(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return None


def controlled_test_window_open() -> bool:
    """Fail closed unless a timezone-aware expiry is still in the future.

    A missing, naive, malformed, or past timestamp refuses live audio. The
    Rose Garden window also refuses unless the call ceilings are exactly one
    attempt, one concurrent session, and 120 seconds. ``REAL_VOICE`` stays false.
    """
    try:
        if not growth_agent_enabled() or not voice_test_controls_enabled():
            return False
        raw = str(os.getenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT") or "").strip()
        if not raw:
            return False
        expires = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if expires.tzinfo is None or expires <= datetime.now(timezone.utc):
            return False
        if _env_int("NOVA_GA_VOICE_TEST_MAX_CALL_SECONDS", 0) != 120:
            return False
        if _env_int("NOVA_GA_VOICE_TEST_MAX_ATTEMPTS_24H", 0) != 1:
            return False
        if _env_int("NOVA_GA_VOICE_MAX_CONCURRENT_CALLS", 0) != 1:
            return False
        return True
    except Exception:
        return False


def live_voice_transport_allowed() -> bool:
    """Open transport only for an unexpired controlled test window.

    Prepared media, the live arm, and test controls are all required. A code
    constant cannot open the line by itself, and a missing window fails closed.
    """
    if not growth_agent_enabled():
        return False
    if not controlled_test_window_open():
        return False
    if not voice_media_streams_prepared():
        return False
    if not live_voice_arm_enabled():
        return False
    return True


def google_oauth_configured() -> bool:
    """True only when OAuth client id/secret/redirect and encryption key are present."""
    required = (
        "NOVA_GA_GOOGLE_OAUTH_CLIENT_ID",
        "NOVA_GA_GOOGLE_OAUTH_CLIENT_SECRET",
        "NOVA_GA_GOOGLE_OAUTH_REDIRECT_URI",
        "NOVA_GA_CREDENTIAL_ENCRYPTION_KEY",
    )
    return all(str(os.getenv(name) or "").strip() for name in required)


def google_oauth_http_enabled() -> bool:
    """Allow live Google token exchange/refresh without enabling calendar writes.

    Staging opt-in only. Default off. Independent of REAL_CALENDAR_WRITE (always False).
    """
    if not growth_agent_enabled():
        return False
    if not google_oauth_configured():
        return False
    return _env_enabled("NOVA_GA_GOOGLE_OAUTH_HTTP_ENABLED")


# Hard-off live capabilities — cannot be enabled via headers or UI alone.
REAL_EMAIL_SEND = False
REAL_SMS_SEND = False
REAL_CALENDAR_WRITE = False
# Restored hard-off after owner-approved #527 controlled live window.
REAL_VOICE = False
REAL_STRIPE_CHARGES = False
BULK_COLD_OUTREACH = False
HEADER_CAN_ENABLE_LIVE = False
# Backward-compatible alias: always False for live; use background_worker_enabled() for mock worker.
BACKGROUND_WORKER_ENABLED = False


def live_flags() -> dict[str, bool]:
    return {
        "GROWTH_AGENT_ENABLED": growth_agent_enabled(),
        "DEMO_MODE": demo_mode_enabled(),
        "WIDGET_PUBLIC_ENABLED": widget_public_enabled(),
        "BACKGROUND_WORKER_MOCK": background_worker_enabled(),
        "RETENTION_SCHEDULE_ENABLED": retention_schedule_enabled(),
        "RETENTION_DELETE_ENABLED": retention_delete_enabled(),
        "CALENDAR_SYNC_WORKER_MOCK": calendar_sync_worker_enabled(),
        "OWNER_NOTIFY_WORKER_MOCK": owner_notification_worker_enabled(),
        "VOICE_SIMULATOR": voice_simulator_enabled(),
        "VOICE_MEDIA_STREAMS_PREPARED": voice_media_streams_prepared(),
        "CONVERSATIONAL_AI_PROVIDER": conversational_ai_provider_name(),
        "CONVERSATIONAL_AI_HTTP_ENABLED": conversational_ai_http_enabled(),
        "OPENAI_REALTIME_SELECTED": openai_realtime_provider_selected(),
        "OPENAI_API_KEY_PRESENT": bool(str(os.getenv("OPENAI_API_KEY") or "").strip()),
        "VOICE_TEST_CONTROLS_ENABLED": voice_test_controls_enabled(),
        "LIVE_VOICE_ARM": live_voice_arm_enabled(),
        "CONTROLLED_TEST_WINDOW_OPEN": controlled_test_window_open(),
        "LIVE_VOICE_TRANSPORT_ALLOWED": live_voice_transport_allowed(),
        "GOOGLE_OAUTH_CONFIGURED": google_oauth_configured(),
        "GOOGLE_OAUTH_HTTP_ENABLED": google_oauth_http_enabled(),
        "REAL_EMAIL_SEND": REAL_EMAIL_SEND,
        "REAL_SMS_SEND": REAL_SMS_SEND,
        "REAL_CALENDAR_WRITE": REAL_CALENDAR_WRITE,
        "REAL_VOICE": REAL_VOICE,
        "REAL_STRIPE_CHARGES": REAL_STRIPE_CHARGES,
        "BACKGROUND_WORKER_ENABLED": False,  # live worker hard-off; mock uses BACKGROUND_WORKER_MOCK
        "BULK_COLD_OUTREACH": BULK_COLD_OUTREACH,
        "HEADER_CAN_ENABLE_LIVE": HEADER_CAN_ENABLE_LIVE,
        "MOCK_TRANSPORT_ONLY": True,
        "CONSENT_REQUIRED_FOR_MARKETING": True,
        "TRANSACTIONAL_SEPARATE_FROM_MARKETING": True,
        "CHANGE_CONTROL_LIVE_VOICE_TIP": False,
    }
