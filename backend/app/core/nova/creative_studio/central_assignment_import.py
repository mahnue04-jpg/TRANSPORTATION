"""Validate Central→Creative prepare-only assignment packages (Creative side).

No paid providers, Stripe LIVE, outreach, or automatic generation jobs.
"""
from __future__ import annotations

import json
from typing import Any

READY_STATUSES = frozenset({"READY_FOR_CREATIVE_OWNER_REVIEW", "ASSIGNED_PREPARE_ONLY"})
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


class CentralAssignmentImportError(ValueError):
    """Invalid or unsafe Central assignment package."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def validate_central_assignment_package(package: Any) -> dict[str, Any]:
    if not isinstance(package, dict):
        raise CentralAssignmentImportError("INVALID_PACKAGE", "package must be an object")

    assignment_id = str(package.get("assignment_id") or "").strip()
    if not assignment_id:
        raise CentralAssignmentImportError("ASSIGNMENT_ID_REQUIRED", "assignment_id is required")

    status = str(package.get("status") or "").strip()
    if status not in READY_STATUSES:
        raise CentralAssignmentImportError(
            "NOT_READY",
            "status must be READY_FOR_CREATIVE_OWNER_REVIEW or ASSIGNED_PREPARE_ONLY",
        )

    mode = str(package.get("mode") or "").strip().upper()
    if mode != PREPARE_MODE:
        raise CentralAssignmentImportError("NOT_PREPARE_ONLY", "Only PREPARE_ONLY assignments may be imported")

    if package.get("owner_approved") is not True:
        raise CentralAssignmentImportError("OWNER_APPROVAL_REQUIRED", "Assignment requires owner_approved=true")

    stripe_mode = str(package.get("stripe_mode") or "TEST").strip().upper()
    if stripe_mode == "LIVE":
        raise CentralAssignmentImportError("LIVE_STRIPE_BLOCKED", "LIVE Stripe packages cannot be imported")

    for key in _AUTHORIZED_FALSE_KEYS:
        if package.get(key) is True:
            raise CentralAssignmentImportError(
                "AUTHORIZATION_BLOCKED",
                f"{key} must remain false for prepare-only import",
            )

    # Nested authorization bags (handoff / director_import) must also stay false.
    for nest_key in ("handoff", "director_import", "authorization"):
        nested = package.get(nest_key)
        if not isinstance(nested, dict):
            continue
        for key in _AUTHORIZED_FALSE_KEYS:
            if nested.get(key) is True:
                raise CentralAssignmentImportError(
                    "AUTHORIZATION_BLOCKED",
                    f"{nest_key}.{key} must remain false for prepare-only import",
                )

    serialized = json.dumps(package, sort_keys=True, allow_nan=False, default=str)
    if "<html" in serialized.casefold() or "<body" in serialized.casefold():
        raise CentralAssignmentImportError("HTML_FORBIDDEN", "Assignment package must not include raw HTML")
    if len(serialized.encode("utf-8")) > 1_000_000:
        raise CentralAssignmentImportError("PACKAGE_TOO_LARGE", "Assignment package exceeds size bound")

    brief = package.get("creative_brief_request")
    if not isinstance(brief, dict) or not str(brief.get("topic") or "").strip():
        raise CentralAssignmentImportError("BRIEF_REQUIRED", "creative_brief_request.topic is required")

    return package


def to_growth_bridge_package(package: dict[str, Any]) -> dict[str, Any]:
    """Shape a validated Central assignment as a Growth prepare-only bridge package."""
    brief = dict(package.get("creative_brief_request") or {})
    source = package.get("source") if isinstance(package.get("source"), dict) else {}
    director = package.get("director_import") if isinstance(package.get("director_import"), dict) else {}
    captions = package.get("captions") if isinstance(package.get("captions"), dict) else {}
    storyboard = package.get("storyboard_hints") if isinstance(package.get("storyboard_hints"), list) else []

    growth = {
        "schema_version": package.get("schema_version") or 1,
        "package_type": "growth_to_creative_commercial_brief_request",
        "mode": PREPARE_MODE,
        "status": "READY_FOR_CREATIVE_OWNER_REVIEW",
        "destination": "creative_studio",
        "owner_approved": True,
        "stripe_mode": str(package.get("stripe_mode") or "TEST").strip().upper() or "TEST",
        "paid_generation_authorized": False,
        "provider_submission_authorized": False,
        "publication_authorized": False,
        "billing_authorized": False,
        "customer_outreach_authorized": False,
        "stripe_live_authorized": False,
        "automatic_outreach_authorized": False,
        "requires_creative_owner_acceptance": True,
        "creative_brief_request": brief,
        "storyboard_hints": storyboard,
        "captions": captions,
        "source": {
            **source,
            "assignment_id": str(package.get("assignment_id") or "").strip(),
            "central_assignment": True,
        },
        "director_import": {
            **{
                k: v
                for k, v in director.items()
                if k not in _AUTHORIZED_FALSE_KEYS
                and k
                not in {
                    "compatible_with",
                    "import_endpoint",
                }
            },
            "compatible_with": "nova_ai_creative_director",
            "import_endpoint": "/api/nova/creative/director/central-assignment",
            "recommended_mode": str(director.get("recommended_mode") or "guided_studio"),
            "paid_generation_authorized": False,
            "publication_authorized": False,
        },
        "assignment_id": str(package.get("assignment_id") or "").strip(),
        "generated_at": package.get("generated_at"),
    }
    return growth
