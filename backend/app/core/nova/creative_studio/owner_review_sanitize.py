"""Strip provider metadata and internal fields from owner-downloadable review files.

Downloadable gallery/evidence JSON must never expose credentials, provider CDN URLs,
queue task tokens, absolute machine paths, or internal engineering ledgers.
"""

from __future__ import annotations

import copy
import re
from typing import Any

_SENSITIVE_KEY_FRAGMENTS = (
    "task_id",
    "request_id",
    "status_url",
    "response_url",
    "provider_source_url",
    "cdn",
    "fal_key",
    "api_key",
    "authorization",
    "bearer",
    "secret",
    "token",
    "password",
    "credential",
    "queue.fal",
    "xai_api",
    "stripe",
    "webhook",
)

_SENSITIVE_VALUE_RE = re.compile(
    r"(?i)("
    r"fal-kling[^\s\"']{0,400}"
    r"|https?://[^\s\"']*fal\.(run|ai)[^\s\"']*"
    r"|data:(?:image|audio|video)/[^\s\"']{20,}"
    r"|sk_(?:live|test)_[A-Za-z0-9]+"
    r"|Bearer\s+[A-Za-z0-9._\-]+"
    r")"
)

_INTERNAL_TOP_KEYS = {
    "pre_submit_pricing",
    "spend_ledger",
    "genova_still",
    "provider_request_submitted",
}


def _key_sensitive(key: str) -> bool:
    low = key.lower()
    return any(frag in low for frag in _SENSITIVE_KEY_FRAGMENTS)


def _scrub_string(value: str) -> str:
    if _SENSITIVE_VALUE_RE.search(value):
        return "[redacted]"
    # Absolute agent/workspace paths are internal
    if value.startswith("/agent/") or value.startswith("/home/") or value.startswith("/tmp/"):
        # Keep only a short basename hint for media the owner already has in the gallery
        name = value.rsplit("/", 1)[-1]
        if name and "." in name:
            return f"media/{name}"
        return "[path-redacted]"
    return value


def sanitize_value(value: Any) -> Any:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if _key_sensitive(str(k)):
                out[str(k)] = "[redacted]"
                continue
            out[str(k)] = sanitize_value(v)
        return out
    if isinstance(value, list):
        return [sanitize_value(v) for v in value]
    if isinstance(value, str):
        return _scrub_string(value)
    return value


def owner_safe_sync_summary(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """Minimal owner-facing sync-proof summary — no provider internals."""
    raw = raw or {}
    test_a = raw.get("test_a") or {}
    inspection = test_a.get("human_inspection") or {}
    return {
        "schema": "nova_owner_review_sync_summary_v1",
        "live_customer_payments": False,
        "full_commercial_blocked": True,
        "approved_voice": {
            "voice": "en-US-JennyNeural",
            "speaking_rate": "+8%",
            "pronunciation": "am_ih_core",
        },
        "test_a": {
            "status": test_a.get("status") or "GENERATED",
            "estimated_usd": test_a.get("estimated_usd") or "0.0140",
            "verdict": inspection.get("verdict") or "FAIL",
            "finding": inspection.get("finding")
            or "Static mouth shapes on full-body open-smile still lipsync.",
            "proceed_to_test_b": False,
        },
        "test_b": {"status": "NOT_STARTED", "reason": "Blocked after Test A FAIL"},
        "actual_spend_usd": raw.get("actual_spend_usd") or "0.0140",
        "note": "Provider task tokens, CDN URLs, and machine paths intentionally omitted.",
    }


def owner_safe_option_c_summary(raw: dict[str, Any] | None = None) -> dict[str, Any]:
    raw = raw or {}
    narr = raw.get("narration") or {}
    avatar = raw.get("avatar") or {}
    inspection = raw.get("inspection") or {}
    acceptance = raw.get("owner_acceptance") or {}
    asr = inspection.get("asr") or {}
    return {
        "schema": "nova_owner_review_option_c_summary_v1",
        "live_customer_payments": False,
        "full_commercial_blocked": True,
        "option": "C_kling_avatar_v2",
        "reconfirmed_5s_list_price_usd": raw.get("reconfirmed_5s_estimate_usd") or "0.2810",
        "avatar_unit_price_usd": raw.get("avatar_unit_price_usd") or "0.0562",
        "actual_spend_usd_estimate": raw.get("actual_spend_usd_estimate") or raw.get("actual_spend_usd"),
        "voice": narr.get("voice") or "Jenny Neural +8%",
        "display_script": narr.get("display_script")
        or "Meet AMICOR Nova. Visit getamicor.com today.",
        "audio_duration_seconds": narr.get("duration_seconds"),
        "video_duration_seconds": avatar.get("video_duration_seconds"),
        "provider_returned_video": bool(acceptance.get("provider_returned_video")),
        "automated_pass": False,
        "verdict": acceptance.get("verdict") or "PENDING_OWNER_REVIEW",
        "asr_brand_checks": asr.get("brand_checks"),
        "asr_transcript_summary": asr.get("transcript"),
        "human_notes": (inspection.get("human_audiovisual") or {}).get("summary")
        or inspection.get("human_summary"),
        "blockers": inspection.get("blockers") or [],
        "note": "No provider task tokens, CDN URLs, or absolute paths included.",
    }


def sanitize_owner_download(payload: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy and scrub a report before writing it into the public gallery."""
    cleaned = sanitize_value(copy.deepcopy(payload))
    if isinstance(cleaned, dict):
        for key in list(cleaned.keys()):
            if key in _INTERNAL_TOP_KEYS:
                cleaned.pop(key, None)
    return cleaned
