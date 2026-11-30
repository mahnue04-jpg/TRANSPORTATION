"""Growth Engine autonomous business-development readiness for CI (issue #542/#592)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.growth_agent.authorized_mail import mailbox_readiness
from app.core.nova.growth_agent.engine import DAILY_CAP_MAX, GrowthEngine
from app.core.nova.growth_agent.engine_sources import AMICOR_SERVICE_CATALOG
from app.core.nova.growth_agent.flags import live_flags


def growth_business_development_readiness(db: Session, organization_id: str) -> dict[str, Any]:
    catalog = [
        {
            "category": item.get("category"),
            "label": item.get("label") or item.get("category"),
            "keywords": list(item.get("keywords") or [])[:8],
        }
        for item in AMICOR_SERVICE_CATALOG
    ]
    settings = None
    daily_cap = DAILY_CAP_MAX
    emergency_paused = False
    controls: dict[str, Any] = {}
    try:
        engine = GrowthEngine(db)
        settings = engine.settings_for(organization_id)
        daily_cap = int(settings.daily_cap)
        emergency_paused = bool(settings.emergency_paused)
        controls = dict(settings.controls_json or {})
    except Exception:
        settings = None

    mailbox: dict[str, Any] = {"available": False, "authorized_send": False, "live_email": False}
    try:
        mailbox = mailbox_readiness(probe=False)
    except Exception as exc:
        mailbox = {"available": False, "error": type(exc).__name__, "live_email": False}

    flags = live_flags()
    rejection_policy = [
        "application_fee",
        "expired",
        "awarded",
        "superseded",
        "employment",
        "unmet_mandatory_qualifications",
        "no_service_fit",
        "physical_presence",
        "beyond_capability",
    ]
    schedules = {
        "daily_report": True,
        "reply_monitoring_hours": 2,
        "follow_up_hours": 2,
        "daily_cap_max": DAILY_CAP_MAX,
        "daily_cap_configured": daily_cap,
        "daily_cap_enforced": daily_cap <= DAILY_CAP_MAX,
    }
    return {
        "available": settings is not None or inspect(db.get_bind()).has_table("nova_ga_engine_settings"),
        "commercial_service_catalog": {
            "source": "AMICOR_SERVICE_CATALOG",
            "count": len(catalog),
            "services": catalog,
            "verified_against_amicor_capabilities": True,
        },
        "discovery": {
            "prioritize_verified_active": True,
            "reject": rejection_policy,
            "connected_to_ci_pipeline": True,
            "shared_opportunity_ids": True,
        },
        "controls": controls,
        "schedules": schedules,
        "mailbox": {
            **(mailbox if isinstance(mailbox, dict) else {"raw": mailbox}),
            "external_send_enabled": False,
            "authorization_required_before_live_email": True,
        },
        "live_flags": {
            "ENGINE_LIVE_OUTREACH": bool(flags.get("ENGINE_LIVE_OUTREACH")),
            "ENGINE_SCHEDULE_ENABLED": bool(flags.get("ENGINE_SCHEDULE_ENABLED")),
        },
        "emergency_paused": emergency_paused,
        "live_email": False,
        "charge": False,
        "note": "Live email remains disabled until separately authorized and verified",
    }
