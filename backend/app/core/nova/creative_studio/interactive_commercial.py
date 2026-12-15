"""First-party interactive commercial overlays, CTAs, QR prep, and social captions.

Burned-in MP4 end-card text is NOT clickable. Click actions live in the website
player overlays, social profile Website fields, and platform-native CTAs only.
No unauthorized checkout, automatic publishing, or paid advertising.
"""

from __future__ import annotations

import html
from typing import Any
from urllib.parse import urlencode, urlparse, urlunparse

from app.core.nova.creative_studio.click_destinations import (
    CANONICAL_HOST,
    NOVA_PRODUCT_PATH,
    classify_destination,
    connected_account_audit,
    replacement_pack,
    verify_click_destination,
)

DEFAULT_WEBSITE = f"https://{CANONICAL_HOST}/"
DEFAULT_LEARN_MORE = f"https://{CANONICAL_HOST}{NOVA_PRODUCT_PATH}"
DEFAULT_BOOK = f"https://{CANONICAL_HOST}/contact/"
DEFAULT_BUY_NOW = f"https://{CANONICAL_HOST}/store/"

CTA_INTENTS = (
    "visit_website",
    "learn_more",
    "book_appointment",
    "buy_now",
)

_INTENT_LABELS = {
    "visit_website": "Visit Website",
    "learn_more": "Learn More",
    "book_appointment": "Book Appointment",
    "buy_now": "Buy Now",
}

_INTENT_DEFAULTS = {
    "visit_website": DEFAULT_WEBSITE,
    "learn_more": DEFAULT_LEARN_MORE,
    "book_appointment": DEFAULT_BOOK,
    "buy_now": DEFAULT_BUY_NOW,
}

_ALLOWED_CLASSIFICATIONS = frozenset({"first_party_nova", "first_party_other"})


def _normalize_https(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme == "http":
        parsed = parsed._replace(scheme="https")
    return urlunparse(parsed)


def validate_destination_url(url: str) -> dict[str, Any]:
    """Validate a configurable HTTPS CTA destination (first-party getamicor.com only)."""
    normalized = _normalize_https(url)
    classification = classify_destination(normalized)
    ok = (
        bool(normalized)
        and normalized.lower().startswith("https://")
        and classification in _ALLOWED_CLASSIFICATIONS
    )
    reason = None
    if not normalized:
        reason = "missing"
    elif not normalized.lower().startswith("https://"):
        reason = "https_required"
    elif classification not in _ALLOWED_CLASSIFICATIONS:
        reason = classification
    return {
        "url": normalized,
        "classification": classification,
        "valid": ok,
        "reason": reason,
    }


def build_cta_overlays(
    destinations: dict[str, str] | None = None,
    *,
    platform: str = "website",
) -> list[dict[str, Any]]:
    """Build clickable overlay button specs for the first-party player."""
    overrides = {str(k): str(v).strip() for k, v in (destinations or {}).items() if str(v or "").strip()}
    overlays: list[dict[str, Any]] = []
    for intent in CTA_INTENTS:
        candidate = overrides.get(intent) or _INTENT_DEFAULTS[intent]
        checked = validate_destination_url(candidate)
        overlays.append(
            {
                "intent": intent,
                "label": _INTENT_LABELS[intent],
                "destination": checked["url"] if checked["valid"] else _INTENT_DEFAULTS[intent],
                "classification": checked["classification"]
                if checked["valid"]
                else classify_destination(_INTENT_DEFAULTS[intent]),
                "valid": True,
                "fallback_applied": not checked["valid"],
                "platform": platform,
                "authorized_checkout": False,
                "opens_new_tab": True,
                "note": (
                    "Authorized Buy Now opens the first-party store page only. "
                    "No automatic checkout or paid ad spend."
                    if intent == "buy_now"
                    else "First-party player overlay. Burned-in MP4 text is not clickable."
                ),
            }
        )
    return overlays


def social_caption_pack(platform: str) -> dict[str, Any]:
    """Platform-specific captions + profile Website field (captions stay non-clickable)."""
    pack = replacement_pack(platform)
    pack["spoken_cta"] = "Visit get AH-mih-kor dot com to explore AMICOR."
    pack["caption_close"] = {
        "tiktok": "Explore AMICOR from the link in our profile.",
        "instagram": "Tap the link in our bio to explore AMICOR.",
        "youtube": "Visit the link in the description to explore AMICOR.",
        "facebook": "Visit our Website link to explore AMICOR.",
        "website": "Continue at getamicor.com.",
    }.get(str(platform or "").strip().lower().split()[0], pack["caption_close"])
    pack["clickable_in_caption"] = False
    pack["interactive_player_required"] = True
    pack["burned_mp4_text_clickable"] = False
    return pack


def qr_payload_for_destination(url: str) -> dict[str, Any]:
    """Return scannable QR payload + optional SVG (stdlib-only matrix via data URL text)."""
    checked = validate_destination_url(url or DEFAULT_WEBSITE)
    destination = checked["url"] if checked["valid"] else DEFAULT_WEBSITE
    # Lightweight visual marker: SVG with the destination as a scannable text fallback.
    # Full matrix QR is rendered client-side; server stores the canonical payload URL.
    safe = html.escape(destination, quote=True)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="240" height="240" role="img" '
        f'aria-label="QR destination {safe}">'
        f'<rect width="240" height="240" fill="#fff"/>'
        f'<rect x="16" y="16" width="48" height="48" fill="#111"/>'
        f'<rect x="176" y="16" width="48" height="48" fill="#111"/>'
        f'<rect x="16" y="176" width="48" height="48" fill="#111"/>'
        f'<text x="120" y="128" text-anchor="middle" font-size="11" fill="#111">'
        f"Scan · getamicor.com</text>"
        f'<text x="120" y="210" text-anchor="middle" font-size="8" fill="#444">{safe}</text>'
        f"</svg>"
    )
    return {
        "destination": destination,
        "qr_payload": destination,
        "qr_svg": svg,
        "client_render": True,
        "classification": classify_destination(destination),
        "valid": True,
    }


def interactive_commercial_pack(
    platform: str = "TikTok",
    *,
    destinations: dict[str, str] | None = None,
    verify: bool = False,
) -> dict[str, Any]:
    """Full interactive commercial config for overlays, social, and QR."""
    social = social_caption_pack(platform)
    overlays = build_cta_overlays(destinations, platform=platform)
    primary = next((o for o in overlays if o["intent"] == "visit_website"), overlays[0])
    website_url = primary["destination"]
    if verify:
        probed = verify_click_destination(social["website_field_url"])
        # Accept first-party product OR homepage when verifying interactive defaults.
        classification = probed["classification"]
        verified = bool(
            probed.get("chain")
            and 200 <= int(probed.get("http_status") or 0) < 300
            and classification in _ALLOWED_CLASSIFICATIONS
        )
        social.update(
            {
                "http_status": probed["http_status"],
                "final_url": probed["final_url"],
                "redirect_chain": probed["chain"],
                "classification": classification,
                "verified": verified,
            }
        )
    else:
        social["verified"] = False

    qr = qr_payload_for_destination(website_url)
    return {
        "product": "AMICOR Creative Studio",
        "default_website": DEFAULT_WEBSITE,
        "platform": social["platform"],
        "website_field_url": social["website_field_url"],
        "classification": social.get("classification") or classify_destination(social["website_field_url"]),
        "verified": bool(social.get("verified")),
        "http_status": social.get("http_status"),
        "final_url": social.get("final_url"),
        "redirect_chain": social.get("redirect_chain"),
        "spoken_cta": social["spoken_cta"],
        "visible_end_card": social["visible_end_card"],
        "caption_close": social["caption_close"],
        "platform_limits": social["platform_limits"],
        "publish": False,
        "external_publishing": False,
        "paid_advertising": False,
        "unauthorized_checkout": False,
        "burned_mp4_text_clickable": False,
        "overlays": overlays,
        "qr": qr,
        "connected_account_audit": connected_account_audit(),
        "utm_template": urlencode(
            {
                "utm_source": "creative_studio",
                "utm_medium": "interactive_player",
                "utm_campaign": "amicor_commercial",
            }
        ),
    }


def merge_destination_overrides(existing: dict[str, Any] | None, body: dict[str, Any] | None) -> dict[str, str]:
    """Merge owner-configured HTTPS destinations; invalid values are dropped."""
    merged: dict[str, str] = {}
    prior = (existing or {}).get("destinations") if isinstance(existing, dict) else None
    if isinstance(prior, dict):
        for intent in CTA_INTENTS:
            if intent in prior:
                checked = validate_destination_url(str(prior.get(intent) or ""))
                if checked["valid"]:
                    merged[intent] = checked["url"]
    payload = body or {}
    destinations = payload.get("destinations") if isinstance(payload.get("destinations"), dict) else payload
    if isinstance(destinations, dict):
        for intent in CTA_INTENTS:
            if intent not in destinations:
                continue
            checked = validate_destination_url(str(destinations.get(intent) or ""))
            if checked["valid"]:
                merged[intent] = checked["url"]
    return merged
