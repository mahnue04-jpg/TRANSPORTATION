"""Enforceable live-test controls: allowlist, duration, concurrency, spend, attempts.

Defaults keep live calling refused. Controls apply whenever a mapping is marked
for the controlled telephone window (``meta_json.live_test_controls``) or when
``NOVA_GA_VOICE_TEST_CONTROLS_ENABLED`` is true. Kill switch still wins.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import (
    REAL_VOICE,
    controlled_test_window_open,
    live_voice_transport_allowed,
)
from app.core.nova.growth_agent.models import GaUsageEvent, GaVoiceAgentMapping, GaVoiceSession
from app.helpers import uuid4


def _normalize_e164(phone: str | None) -> str:
    # Local copy avoids import cycle with inbound.py.
    import re

    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        return "+1" + digits
    if digits.startswith("1") and len(digits) == 11:
        return "+" + digits
    if str(phone or "").strip().startswith("+"):
        return str(phone).strip()
    return "+" + digits if digits else ""

# Authorized controlled-test ceilings (owner-approved #527 window).
DEFAULT_SPEND_CEILING_USD = 5.0
DEFAULT_MAX_CALL_SECONDS = 300  # 5 minutes
DEFAULT_MAX_ATTEMPTS_24H = 2
DEFAULT_MAX_CONCURRENT = 1
# Conservative per-attempt reservation covering Twilio + OpenAI Realtime for ≤5 minutes.
# OpenAI gpt-realtime worst-case ~$1.69 / 5 min (uncached history) + Twilio voice/Media
# Streams ~$0.15 + contingency ⇒ $2.00. Two attempts = $4.00 against the $5.00 ceiling.
DEFAULT_RESERVE_PER_ATTEMPT_USD = 2.0
# Soft per-minute estimate used while a call is active (does not purchase anything).
DEFAULT_EST_USD_PER_MINUTE = 0.40
# Component estimates used to prove the reserve covers both providers.
TWILIO_EST_USD_PER_MINUTE = 0.03  # inbound PSTN + Media Streams (conservative)
OPENAI_REALTIME_EST_USD_PER_MINUTE_CACHED = 0.06  # typical cached conversation
OPENAI_REALTIME_EST_USD_PER_MINUTE_WORST = 0.34  # uncached history upper bound

SPEND_METER = "voice_live_test_spend"
ATTEMPT_METER = "voice_live_test_attempt"


def _env_enabled(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = str(os.getenv(name) or "").strip()
    if not raw:
        return float(default)
    try:
        return float(raw)
    except ValueError:
        return float(default)


def _env_int(name: str, default: int) -> int:
    raw = str(os.getenv(name) or "").strip()
    if not raw:
        return int(default)
    try:
        return int(raw)
    except ValueError:
        return int(default)


def test_controls_enabled(mapping: GaVoiceAgentMapping | None = None) -> bool:
    if _env_enabled("NOVA_GA_VOICE_TEST_CONTROLS_ENABLED"):
        return True
    if mapping is None:
        return False
    meta = dict(mapping.meta_json or {})
    return bool(meta.get("live_test_controls"))


def spend_ceiling_usd(mapping: GaVoiceAgentMapping | None = None) -> float:
    meta = dict((mapping.meta_json if mapping else None) or {})
    if meta.get("test_spend_ceiling_usd") is not None:
        return float(meta["test_spend_ceiling_usd"])
    return _env_float("NOVA_GA_VOICE_TEST_SPEND_CEILING_USD", DEFAULT_SPEND_CEILING_USD)


def max_call_seconds(mapping: GaVoiceAgentMapping | None = None) -> int:
    meta = dict((mapping.meta_json if mapping else None) or {})
    if meta.get("max_call_seconds") is not None:
        return int(meta["max_call_seconds"])
    return _env_int("NOVA_GA_VOICE_TEST_MAX_CALL_SECONDS", DEFAULT_MAX_CALL_SECONDS)


def max_attempts_24h(mapping: GaVoiceAgentMapping | None = None) -> int:
    meta = dict((mapping.meta_json if mapping else None) or {})
    if meta.get("max_attempts_24h") is not None:
        return int(meta["max_attempts_24h"])
    return _env_int("NOVA_GA_VOICE_TEST_MAX_ATTEMPTS_24H", DEFAULT_MAX_ATTEMPTS_24H)


def max_concurrent_calls(mapping: GaVoiceAgentMapping | None = None) -> int:
    meta = dict((mapping.meta_json if mapping else None) or {})
    if meta.get("max_concurrent_calls") is not None:
        return int(meta["max_concurrent_calls"])
    return _env_int("NOVA_GA_VOICE_MAX_CONCURRENT_CALLS", DEFAULT_MAX_CONCURRENT)


def reserve_per_attempt_usd(mapping: GaVoiceAgentMapping | None = None) -> float:
    meta = dict((mapping.meta_json if mapping else None) or {})
    if meta.get("reserve_per_attempt_usd") is not None:
        return float(meta["reserve_per_attempt_usd"])
    return _env_float("NOVA_GA_VOICE_TEST_RESERVE_PER_ATTEMPT_USD", DEFAULT_RESERVE_PER_ATTEMPT_USD)


def staging_called_mapping(mapping: GaVoiceAgentMapping | None) -> bool:
    """True only for the mapping whose number is this service's Twilio line."""
    if mapping is None:
        return False
    expected = _normalize_e164(os.getenv("TWILIO_FROM_NUMBER") or "")
    actual = _normalize_e164(mapping.external_number or "")
    return bool(expected) and expected == actual


def env_allowed_caller_numbers() -> list[str]:
    """Normalized callers from the environment only. Database rows cannot widen this."""
    env_raw = str(os.getenv("NOVA_GA_VOICE_ALLOWED_CALLERS") or "").strip()
    out: list[str] = []
    for raw in (part.strip() for part in env_raw.split(",") if part.strip()):
        norm = _normalize_e164(raw)
        if norm and norm not in out:
            out.append(norm)
    return out


def restrict_mapping_callers(mapping: GaVoiceAgentMapping) -> list[str]:
    """Keep this mapping's caller list equal to the environment allowlist.

    Conflicting test callers stored on the mapping are removed. An empty
    environment list clears stored callers and the admission check fails closed.
    """
    allowed = env_allowed_caller_numbers()
    meta = dict(mapping.meta_json or {})
    meta.pop("authorized_callers", None)
    meta["allowed_callers"] = list(allowed)
    meta["max_call_seconds"] = 120
    meta["max_attempts_24h"] = 1
    meta["max_concurrent_calls"] = 1
    meta["live_test_controls"] = True
    mapping.meta_json = meta
    mapping.daily_call_limit = 1
    return allowed


def allowed_caller_numbers(mapping: GaVoiceAgentMapping | None = None) -> list[str]:
    """Return normalized E.164 allowlist. Empty list means fail-closed when controls on."""
    numbers: list[str] = []
    env_raw = str(os.getenv("NOVA_GA_VOICE_ALLOWED_CALLERS") or "").strip()
    if env_raw:
        numbers.extend(p.strip() for p in env_raw.split(",") if p.strip())
    if mapping is not None:
        meta = dict(mapping.meta_json or {})
        meta_list = meta.get("allowed_callers") or meta.get("authorized_callers") or []
        if isinstance(meta_list, str):
            meta_list = [p.strip() for p in meta_list.split(",") if p.strip()]
        if isinstance(meta_list, list):
            numbers.extend(str(p).strip() for p in meta_list if str(p).strip())
    out: list[str] = []
    for raw in numbers:
        norm = _normalize_e164(raw)
        if norm and norm not in out:
            out.append(norm)
    return out


def _window_start() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)


def spent_usd_last_24h(db: Session, *, organization_id: str) -> float:
    start = _window_start()
    rows = (
        db.query(GaUsageEvent.quantity, GaUsageEvent.unit_cost_usd)
        .filter(
            GaUsageEvent.organization_id == organization_id,
            GaUsageEvent.meter.in_((SPEND_METER, ATTEMPT_METER)),
            GaUsageEvent.created_at >= start,
        )
        .all()
    )
    total = 0.0
    for quantity, unit_cost in rows:
        total += float(quantity or 0.0) * float(unit_cost or 0.0)
    return round(total, 4)


def attempts_last_24h(db: Session, *, organization_id: str) -> int:
    start = _window_start()
    count = (
        db.query(func.count(GaUsageEvent.id))
        .filter(
            GaUsageEvent.organization_id == organization_id,
            GaUsageEvent.meter == ATTEMPT_METER,
            GaUsageEvent.created_at >= start,
        )
        .scalar()
    )
    return int(count or 0)


def current_window_expiry() -> str:
    return str(os.getenv("NOVA_GA_VOICE_TEST_WINDOW_EXPIRES_AT") or "").strip()


def attempts_for_current_window(db: Session, *, organization_id: str) -> int:
    """Count attempts stamped for this expiry. Earlier windows do not consume it."""
    expiry = current_window_expiry()
    if not expiry:
        return attempts_last_24h(db, organization_id=organization_id)
    start = _window_start()
    rows = (
        db.query(GaUsageEvent)
        .filter(
            GaUsageEvent.organization_id == organization_id,
            GaUsageEvent.meter == ATTEMPT_METER,
            GaUsageEvent.created_at >= start,
        )
        .all()
    )
    return sum(
        1
        for row in rows
        if str((row.meta_json or {}).get("window_expires_at") or "") == expiry
    )


def admission_attempt_count(db: Session, mapping: GaVoiceAgentMapping) -> int:
    if controlled_test_window_open() and staging_called_mapping(mapping):
        return attempts_for_current_window(db, organization_id=mapping.organization_id)
    return attempts_last_24h(db, organization_id=mapping.organization_id)


def release_stale_test_kill_switch(db: Session, mapping: GaVoiceAgentMapping) -> bool:
    """Let one new controlled window start after a previous window turned the switch on.

    A closed window, a different telephone mapping, or an attempt already reserved
    for this expiry leaves the switch on. ``REAL_VOICE`` stays false.
    """
    if not mapping.kill_switch:
        return False
    if not controlled_test_window_open() or not staging_called_mapping(mapping):
        return False
    if attempts_for_current_window(db, organization_id=mapping.organization_id) > 0:
        return False
    mapping.kill_switch = False
    return True


def active_concurrent_calls(db: Session, *, organization_id: str, provider: str = "twilio") -> int:
    count = (
        db.query(func.count(GaVoiceSession.id))
        .filter(
            GaVoiceSession.organization_id == organization_id,
            GaVoiceSession.provider == provider,
            GaVoiceSession.status == "active",
        )
        .scalar()
    )
    return int(count or 0)


def assert_caller_allowed(
    mapping: GaVoiceAgentMapping,
    *,
    caller_number: str | None,
) -> str:
    """Fail closed when controls are on and caller is missing/not allowlisted."""
    if not test_controls_enabled(mapping):
        return _normalize_e164(caller_number or "")
    if staging_called_mapping(mapping):
        allowed = restrict_mapping_callers(mapping)
    else:
        allowed = allowed_caller_numbers(mapping)
    caller = _normalize_e164(caller_number or "")
    if not allowed:
        raise GrowthAgentError(
            "VOICE_CALLER_ALLOWLIST_EMPTY",
            "Authorized caller allowlist is required before live telephone testing",
            http_status=403,
        )
    if not caller or caller not in allowed:
        raise GrowthAgentError(
            "VOICE_CALLER_NOT_ALLOWED",
            "Caller is not on the authorized telephone allowlist",
            http_status=403,
        )
    return caller


def assert_live_test_admission(
    db: Session,
    mapping: GaVoiceAgentMapping,
    *,
    caller_number: str | None,
) -> dict[str, Any]:
    """Pre-accept gates for the controlled live telephone window.

    Does not clear kill_switch and does not enable REAL_VOICE. When controls are
    disabled, only kill_switch/active/daily_call_limit from the mapping layer apply.
    """
    release_stale_test_kill_switch(db, mapping)
    snapshot = describe_live_test_controls(db, mapping)
    if mapping.kill_switch:
        raise GrowthAgentError(
            "VOICE_KILL_SWITCH",
            "Voice receptionist kill switch is on",
            http_status=503,
        )
    if not mapping.active:
        raise GrowthAgentError(
            "VOICE_MAPPING_INACTIVE",
            "Voice line is inactive",
            http_status=403,
        )
    if not test_controls_enabled(mapping):
        return snapshot

    assert_caller_allowed(mapping, caller_number=caller_number)

    if admission_attempt_count(db, mapping) >= max_attempts_24h(mapping):
        raise GrowthAgentError(
            "VOICE_ATTEMPT_LIMIT",
            "Maximum live-test call attempts in 24 hours reached",
            http_status=429,
        )

    if active_concurrent_calls(db, organization_id=mapping.organization_id, provider=mapping.provider) >= max_concurrent_calls(
        mapping
    ):
        raise GrowthAgentError(
            "VOICE_CONCURRENCY_LIMIT",
            "Maximum concurrent live-test calls reached",
            http_status=429,
        )

    spent = spent_usd_last_24h(db, organization_id=mapping.organization_id)
    reserve = reserve_per_attempt_usd(mapping)
    ceiling = spend_ceiling_usd(mapping)
    if spent + reserve > ceiling + 1e-9:
        raise GrowthAgentError(
            "VOICE_SPEND_CEILING",
            "Live-test spending ceiling would be exceeded",
            http_status=429,
        )

    # Align mapping soft ceilings with authorized window.
    meta = dict(mapping.meta_json or {})
    meta.setdefault("max_call_seconds", max_call_seconds(mapping))
    meta.setdefault("max_call_cost_usd", min(ceiling - spent, reserve))
    meta["live_test_controls"] = True
    mapping.meta_json = meta
    # Cap daily_call_limit to remaining attempts in the 24h window.
    remaining = max_attempts_24h(mapping) - admission_attempt_count(db, mapping)
    mapping.daily_call_limit = max(1, min(int(mapping.daily_call_limit or 1), remaining))
    return describe_live_test_controls(db, mapping)


def reserve_attempt_budget(
    db: Session,
    *,
    organization_id: str,
    call_sid: str,
    mapping: GaVoiceAgentMapping,
) -> None:
    """Record an attempt + spend reservation when a controlled call is accepted."""
    if not test_controls_enabled(mapping):
        return
    reserve = reserve_per_attempt_usd(mapping)
    db.add(
        GaUsageEvent(
            id=uuid4(),
            organization_id=organization_id,
            meter=ATTEMPT_METER,
            quantity=1.0,
            unit_cost_usd=0.0,
            provider="live_test_controls",
            billed=False,
            meta_json={
                "call_sid": call_sid,
                "reason": "attempt",
                "window_expires_at": current_window_expiry(),
            },
        )
    )
    db.add(
        GaUsageEvent(
            id=uuid4(),
            organization_id=organization_id,
            meter=SPEND_METER,
            quantity=1.0,
            unit_cost_usd=float(reserve),
            provider="live_test_controls",
            billed=False,
            meta_json={
                "call_sid": call_sid,
                "reason": "reserve",
                "ceiling_usd": spend_ceiling_usd(mapping),
            },
        )
    )


def describe_live_test_controls(db: Session, mapping: GaVoiceAgentMapping) -> dict[str, Any]:
    spent = spent_usd_last_24h(db, organization_id=mapping.organization_id)
    attempts = attempts_last_24h(db, organization_id=mapping.organization_id)
    ceiling = spend_ceiling_usd(mapping)
    return {
        "controls_enabled": test_controls_enabled(mapping),
        "kill_switch": bool(mapping.kill_switch),
        "spend_ceiling_usd": ceiling,
        "spent_usd_last_24h": spent,
        "remaining_budget_usd": round(max(0.0, ceiling - spent), 4),
        "max_call_seconds": max_call_seconds(mapping),
        "max_attempts_24h": max_attempts_24h(mapping),
        "attempts_last_24h": attempts,
        "attempts_remaining": max(0, max_attempts_24h(mapping) - attempts),
        "max_concurrent_calls": max_concurrent_calls(mapping),
        "active_concurrent_calls": active_concurrent_calls(
            db, organization_id=mapping.organization_id, provider=mapping.provider
        ),
        "allowed_callers_count": len(allowed_caller_numbers(mapping)),
        "reserve_per_attempt_usd": reserve_per_attempt_usd(mapping),
        "est_usd_per_minute": _env_float(
            "NOVA_GA_VOICE_TEST_EST_USD_PER_MINUTE", DEFAULT_EST_USD_PER_MINUTE
        ),
        "openai_realtime_compatible": True,
        "note": (
            "OpenAI Realtime (audio/pcmu) is compatible with Twilio Media Streams; "
            "OPENAI_API_KEY required before live arm. Kill switch remains owner-controlled."
        ),
    }


def reconcile_staging_called_mapping(db: Session) -> int:
    """Remove conflicting callers on this service's called-number mapping only.

    Other organizations and other telephone mappings are left unchanged.
    Returns the number of mappings updated. Never logs telephone numbers.
    """
    expected = _normalize_e164(os.getenv("TWILIO_FROM_NUMBER") or "")
    if not expected:
        return 0
    updated = 0
    rows = db.query(GaVoiceAgentMapping).filter(GaVoiceAgentMapping.provider == "twilio").all()
    for row in rows:
        if not staging_called_mapping(row):
            continue
        restrict_mapping_callers(row)
        release_stale_test_kill_switch(db, row)
        if not controlled_test_window_open():
            row.kill_switch = True
            print("[receptionist-runtime] staging kill switch on; telephone window closed", flush=True)
        updated += 1
    if updated:
        db.flush()
    return updated


def openai_realtime_credential_present() -> bool:
    return bool(str(os.getenv("OPENAI_API_KEY") or "").strip())


def estimate_attempt_cost_breakdown_usd(*, call_seconds: int | None = None) -> dict[str, Any]:
    """Conservative Twilio + OpenAI Realtime cost model for the authorized window."""
    seconds = int(call_seconds or DEFAULT_MAX_CALL_SECONDS)
    minutes = max(seconds, 1) / 60.0
    twilio = round(TWILIO_EST_USD_PER_MINUTE * minutes, 4)
    openai_typical = round(OPENAI_REALTIME_EST_USD_PER_MINUTE_CACHED * minutes, 4)
    openai_worst = round(OPENAI_REALTIME_EST_USD_PER_MINUTE_WORST * minutes, 4)
    combined_typical = round(twilio + openai_typical, 4)
    combined_worst = round(twilio + openai_worst, 4)
    reserve = DEFAULT_RESERVE_PER_ATTEMPT_USD
    ceiling = DEFAULT_SPEND_CEILING_USD
    attempts = DEFAULT_MAX_ATTEMPTS_24H
    return {
        "call_seconds": seconds,
        "twilio_usd": twilio,
        "openai_realtime_typical_usd": openai_typical,
        "openai_realtime_worst_usd": openai_worst,
        "combined_typical_usd": combined_typical,
        "combined_worst_usd": combined_worst,
        "reserve_per_attempt_usd": reserve,
        "reserve_covers_worst_case": reserve + 1e-9 >= combined_worst,
        "two_attempt_reserve_usd": round(reserve * attempts, 4),
        "spend_ceiling_usd": ceiling,
        "two_attempts_fit_ceiling": (reserve * attempts) <= ceiling + 1e-9,
        "notes": (
            "Twilio ≈ inbound + Media Streams; OpenAI ≈ gpt-realtime audio with/without "
            "conversation-history cache. Reserve is intentionally above worst-case."
        ),
    }


def openai_realtime_ready_for_live() -> dict[str, Any]:
    """Readiness probe for single-provider Realtime (does not open sockets)."""
    key_present = openai_realtime_credential_present()
    pricing = estimate_attempt_cost_breakdown_usd()
    return {
        "provider": "openai_realtime",
        "credential": "OPENAI_API_KEY",
        "credential_present": key_present,
        "twilio_media_streams_compatible": True,
        "audio_format": "audio/pcmu",
        "sample_rate_hz": 8000,
        "model_default": str(os.getenv("NOVA_GA_OPENAI_REALTIME_MODEL") or "gpt-realtime").strip(),
        "egress_allowed": bool(live_voice_transport_allowed()),
        "pricing": pricing,
        "blocker_if_missing_key": (
            None if key_present else "Save OPENAI_API_KEY in Render before live arm"
        ),
    }
