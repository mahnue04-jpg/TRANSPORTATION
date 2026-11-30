"""Prepared Central Intelligence coordination layer for Growth (issue #542).

Coordinates Growth Engine, Work & Revenue, and Nova Operations Agent through
shared opportunity identifiers. Live email and enterprise issue #593 stay off.
This module prepares and records coordination intents; it does not execute
autonomous fulfillment or create paid work.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.core.nova.work_revenue.providers import opportunity_fingerprint

SURFACES = ("growth_engine", "work_revenue", "operations_agent")
COORDINATION_ACTION = "central_intelligence.coordination_prepared"


def shared_opportunity_id(
    *,
    organization_id: str,
    company_name: str,
    opportunity_title: str,
    source_url: str,
) -> str:
    """Stable shared identifier used by Growth, Work & Revenue, and Operations prep."""
    return opportunity_fingerprint(
        organization_id=organization_id,
        company_name=company_name,
        opportunity_title=opportunity_title,
        source_url=source_url,
    )


def coordination_status() -> dict[str, Any]:
    """Readiness of the prepared coordination layer. No network and no spend."""
    return {
        "prepared": True,
        "issue": "542",
        "enterprise_issue_593": "deferred",
        "surfaces": list(SURFACES),
        "live_email_required": False,
        "autonomous_execution": False,
        "charge": False,
    }


def prepare_coordination(
    *,
    organization_id: str,
    prospect_id: str,
    company_name: str,
    opportunity_title: str,
    source_url: str,
    stage: str = "owner_approved_fulfillment_ready",
) -> dict[str, Any]:
    """Build a coordination package. Callers persist the audit when authorized."""
    opportunity_id = shared_opportunity_id(
        organization_id=organization_id,
        company_name=company_name,
        opportunity_title=opportunity_title,
        source_url=source_url,
    )
    correlation_id = f"ci-{uuid4().hex[:12]}"
    return {
        "status": "prepared",
        "action": COORDINATION_ACTION,
        "issue": "542",
        "organization_id": organization_id,
        "prospect_id": prospect_id,
        "opportunity_id": opportunity_id,
        "fingerprint": opportunity_id,
        "company_name": company_name,
        "opportunity_title": opportunity_title,
        "source_url": source_url,
        "stage": stage,
        "surfaces": list(SURFACES),
        "correlation_id": correlation_id,
        "autonomous_execution": False,
        "live_email": False,
        "charge": False,
        "enterprise_issue_593": "deferred",
    }
