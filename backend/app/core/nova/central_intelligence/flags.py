"""Central Intelligence surface flags. Independent of Delivery and live email."""

from __future__ import annotations

import os

_TRUE = {"1", "true", "yes", "on"}


def _env(name: str) -> bool:
    return str(os.getenv(name) or "").strip().lower() in _TRUE


def central_intelligence_enabled() -> bool:
    """Master Workspace API/UI. Default off until explicitly enabled."""
    return _env("NOVA_CENTRAL_INTELLIGENCE_ENABLED")


def synthetic_fulfillment_enabled() -> bool:
    """Allow synthetic Ops task acceptance rehearsals. Never charges customers."""
    if not central_intelligence_enabled():
        return False
    return _env("NOVA_CI_SYNTHETIC_FULFILLMENT_ENABLED") or _env("NOVA_GROWTH_AGENT_DEMO_MODE")


def owner_authorization_header_required() -> bool:
    """Mutating CI endpoints require explicit AMICOR owner authorization header."""
    if not central_intelligence_enabled():
        return True
    # Default on. Set NOVA_CI_OWNER_HEADER_REQUIRED=false only for tightly scoped local demos.
    raw = str(os.getenv("NOVA_CI_OWNER_HEADER_REQUIRED") or "true").strip().lower()
    return raw not in {"0", "false", "no", "off"}


OWNER_AUTHORIZATION_HEADER = "X-Amicor-Ci-Owner-Authorization"
OWNER_AUTHORIZATION_VALUE = "owner-approved"
