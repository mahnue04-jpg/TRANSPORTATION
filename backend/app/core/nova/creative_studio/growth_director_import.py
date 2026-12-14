"""Validate and map Growth→Creative prepare-only bridge packages.

Accepts the advertised director import package shape without invoking paid
providers, Stripe LIVE, outreach, or automatic generation jobs.
"""
from __future__ import annotations

import json
from typing import Any


PACKAGE_TYPE = "growth_to_creative_commercial_brief_request"
COMPATIBLE_WITH = "nova_ai_creative_director"
READY_STATUS = "READY_FOR_CREATIVE_OWNER_REVIEW"
PREPARE_MODE = "PREPARE_ONLY"

_AUTHORIZED_FALSE_KEYS = (
    "paid_generation_authorized",
    "provider_submission_authorized",
    "publication_authorized",
    "billing_authorized",
    "customer_outreach_authorized",
    "stripe_live_authorized",
    "automatic_outreach_authorized",
)


class GrowthDirectorImportError(ValueError):
    """Invalid or unsafe Growth bridge package."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def validate_growth_bridge_package(bridge_package: Any) -> dict[str, Any]:
    if not isinstance(bridge_package, dict):
        raise GrowthDirectorImportError("INVALID_PACKAGE", "bridge_package must be an object")

    package_type = bridge_package.get("package_type")
    if package_type not in {None, PACKAGE_TYPE}:
        raise GrowthDirectorImportError("INVALID_PACKAGE_TYPE", "Unsupported Growth bridge package_type")

    status = bridge_package.get("status")
    if status != READY_STATUS:
        raise GrowthDirectorImportError(
            "NOT_READY",
            f"Package status must be {READY_STATUS}",
        )

    mode = str(bridge_package.get("mode") or PREPARE_MODE).strip().upper()
    if mode != PREPARE_MODE:
        raise GrowthDirectorImportError("NOT_PREPARE_ONLY", "Only PREPARE_ONLY Growth packages may be imported")

    if bridge_package.get("owner_approved") is not True:
        raise GrowthDirectorImportError("OWNER_APPROVAL_REQUIRED", "Growth package requires owner_approved=true")

    stripe_mode = str(bridge_package.get("stripe_mode") or "TEST").strip().upper()
    if stripe_mode == "LIVE":
        raise GrowthDirectorImportError("LIVE_STRIPE_BLOCKED", "LIVE Stripe packages cannot be imported")

    for key in _AUTHORIZED_FALSE_KEYS:
        if bridge_package.get(key) is True:
            raise GrowthDirectorImportError(
                "AUTHORIZATION_BLOCKED",
                f"{key} must remain false for prepare-only import",
            )

    director = bridge_package.get("director_import") if isinstance(bridge_package.get("director_import"), dict) else {}
    # Nested director_import gates must also stay prepare-only when present.
    for key in _AUTHORIZED_FALSE_KEYS:
        if director.get(key) is True:
            raise GrowthDirectorImportError(
                "AUTHORIZATION_BLOCKED",
                f"director_import.{key} must remain false for prepare-only import",
            )
    compatible = director.get("compatible_with")
    if compatible is None:
        compatible = COMPATIBLE_WITH
    elif compatible != COMPATIBLE_WITH:
        raise GrowthDirectorImportError("INCOMPATIBLE_DIRECTOR", "Package is not compatible with Nova AI Creative Director")

    handoff = bridge_package.get("handoff") if isinstance(bridge_package.get("handoff"), dict) else {}
    if handoff.get("create_brief_authorized") is True and bridge_package.get("requires_creative_owner_acceptance") is not True:
        raise GrowthDirectorImportError(
            "AUTO_CREATE_BLOCKED",
            "Auto brief creation requires creative owner acceptance",
        )

    serialized = json.dumps(bridge_package, sort_keys=True, allow_nan=False, default=str)
    if "<html" in serialized.casefold() or "<body" in serialized.casefold():
        raise GrowthDirectorImportError("HTML_FORBIDDEN", "Bridge package must not include raw HTML")
    if len(serialized.encode("utf-8")) > 1_000_000:
        raise GrowthDirectorImportError("PACKAGE_TOO_LARGE", "Bridge package exceeds size bound")

    brief = bridge_package.get("creative_brief_request")
    if not isinstance(brief, dict) or not str(brief.get("topic") or "").strip():
        raise GrowthDirectorImportError("BRIEF_REQUIRED", "creative_brief_request.topic is required")

    return bridge_package


def map_brief_payload(bridge_package: dict[str, Any]) -> dict[str, Any]:
    brief = dict(bridge_package.get("creative_brief_request") or {})
    brief.pop("brand_name", None)
    return {
        "topic": str(brief.get("topic") or "").strip(),
        "audience": str(brief.get("audience") or "").strip(),
        "objective": str(brief.get("objective") or "").strip(),
        "tone": str(brief.get("tone") or "").strip(),
        "cta": str(brief.get("cta") or "").strip(),
        "style": str(brief.get("style") or "").strip(),
        "key_points": list(brief.get("key_points") or []),
        "duration_target": brief.get("duration_target"),
        "platform": str(brief.get("platform") or "generic").strip() or "generic",
    }


def map_project_payload(bridge_package: dict[str, Any], brief: dict[str, Any]) -> dict[str, Any]:
    source = bridge_package.get("source") if isinstance(bridge_package.get("source"), dict) else {}
    brand_name = str(
        (bridge_package.get("creative_brief_request") or {}).get("brand_name")
        or source.get("brand_name")
        or "AMICOR Growth"
    ).strip()
    duration = brief.get("duration_target")
    try:
        duration_i = int(duration) if duration is not None else 30
    except (TypeError, ValueError):
        duration_i = 30
    title = f"{brand_name}: {brief['topic']}".strip()[:200]
    return {
        "title": title or brief["topic"],
        "project_type": "promo_video",
        "platform": brief.get("platform") or "generic",
        "objective": brief.get("objective") or "",
        "audience": brief.get("audience") or "",
        "tone": brief.get("tone") or "",
        "duration_target": duration_i,
        "metadata_growth_bridge": {
            "source": {
                "offer_id": source.get("offer_id"),
                "site_url": source.get("site_url"),
            },
            "director_import": bridge_package.get("director_import") or {},
            "status": bridge_package.get("status"),
            "mode": bridge_package.get("mode"),
            "stripe_mode": bridge_package.get("stripe_mode") or "TEST",
            "paid_generation_authorized": False,
            "provider_submission_authorized": False,
            "publication_authorized": False,
        },
    }


def map_storyboard_hints(bridge_package: dict[str, Any]) -> list[dict[str, Any]]:
    hints = bridge_package.get("storyboard_hints")
    if not isinstance(hints, list):
        return []
    scenes: list[dict[str, Any]] = []
    for idx, raw in enumerate(hints, start=1):
        if not isinstance(raw, dict):
            continue
        try:
            index = int(raw.get("index") if raw.get("index") is not None else idx)
        except (TypeError, ValueError) as exc:
            raise GrowthDirectorImportError(
                "INVALID_SCENE_INDEX",
                f"storyboard_hints[{idx}].index must be an integer",
            ) from exc
        try:
            duration_seconds = float(raw.get("duration_seconds") if raw.get("duration_seconds") is not None else 5)
        except (TypeError, ValueError) as exc:
            raise GrowthDirectorImportError(
                "INVALID_SCENE_DURATION",
                f"storyboard_hints[{idx}].duration_seconds must be a number",
            ) from exc
        scenes.append(
            {
                "index": index,
                "heading": str(raw.get("heading") or f"Scene {idx}").strip()[:200],
                "description": str(raw.get("description") or "").strip()[:2000],
                "visual_prompt": str(raw.get("visual_prompt") or "").strip()[:2000],
                "voiceover_text": str(raw.get("voiceover_text") or "").strip()[:4000],
                "subtitle_text": str(raw.get("subtitle_text") or "").strip()[:4000],
                "duration_seconds": duration_seconds,
                "transition_note": str(raw.get("transition_note") or "").strip()[:500],
                "music_mood_note": str(raw.get("music_mood_note") or "").strip()[:500],
            }
        )
    return scenes
