"""Commercial coordination status for the seven AMICOR agents.

Presence is module availability. Connectivity requires a local runtime probe.
This board does not send outreach, place calls, or change frozen Communications.
"""

from __future__ import annotations

import importlib.util
from typing import Any


SEVEN_AGENTS = (
    "growth",
    "work_revenue",
    "creative_studio",
    "operations",
    "receptionist",
    "communications",
    "casting",
)


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def _growth_present() -> bool:
    return _module_present("app.core.nova.growth_enterprise_ops_report") or _module_present(
        "apps.nova_growth_customer_pilot"
    )


def _growth_runtime_connected(organization_id: str) -> bool:
    try:
        from app.core.nova.growth_enterprise_ops_report import get_ops_report

        return bool(get_ops_report(organization_id))
    except Exception:
        return False


def _operations_runtime_connected(organization_id: str) -> bool:
    try:
        from app.core.nova.moneymaker.reporting import get_ops_report

        return bool(get_ops_report(organization_id))
    except Exception:
        return False


def _probe_work_revenue() -> tuple[bool, str]:
    try:
        from app.core.nova.work_revenue.config import capability_status

        status = capability_status()
        return isinstance(status, dict) and bool(status), "work_revenue_capability_status"
    except Exception:
        return False, "work_revenue_probe_failed"


def _probe_creative_studio() -> tuple[bool, str]:
    try:
        from app.core.nova.creative_studio.walking_presenter import _WALKING_DURATION_BANDS

        ready = set(_WALKING_DURATION_BANDS) == {15, 30, 60}
        return ready, "creative_duration_bands" if ready else "creative_duration_bands_incomplete"
    except Exception:
        return False, "creative_probe_failed"


def _probe_receptionist() -> tuple[bool, str]:
    try:
        from app.core.nova.growth_agent.flags import live_flags
        from app.core.nova.growth_agent.receptionist_router import router as receptionist_router
        from app.core.nova.growth_agent.router import router as growth_router

        flags = live_flags()
        paths = {getattr(route, "path", "") for route in list(growth_router.routes) + list(receptionist_router.routes)}
        ready = (
            flags.get("REAL_VOICE") is False
            and flags.get("REAL_EMAIL_SEND") is False
            and flags.get("REAL_SMS_SEND") is False
            and "/api/nova/growth-agent/receptionist/status" in paths
            and "/api/nova/growth-agent/health" in paths
        )
        return ready, "growth_agent_routes_hard_off" if ready else "growth_agent_probe_incomplete"
    except Exception:
        return False, "receptionist_probe_failed"


def _probe_communications() -> tuple[bool, str]:
    try:
        from app.core.nova.communications.router import router

        paths = {getattr(route, "path", "") for route in router.routes}
        ready = bool(paths)
        return ready, "communications_router" if ready else "communications_router_empty"
    except Exception:
        return False, "communications_probe_failed"


def _probe_casting() -> tuple[bool, str]:
    try:
        from app.core.nova.creative_studio.casting_flags import casting_staging_reads_enabled

        enabled = casting_staging_reads_enabled()
        return True, "casting_flags_readable_off" if not enabled else "casting_flags_readable"
    except Exception:
        return False, "casting_probe_failed"


def agent_board(organization_id: str) -> dict[str, Any]:
    growth = _growth_present()
    work = _module_present("app.core.nova.work_revenue")
    creative = _module_present("app.core.nova.creative_studio")
    operations = _module_present("app.core.nova.operations_orchestration_service") or _module_present(
        "app.core.nova.moneymaker.reporting"
    )
    receptionist = _module_present("app.core.nova.growth_agent") or _module_present(
        "app.receptionist_restore_contract"
    ) or _module_present("app.core.nova.receptionist")
    communications = _module_present("app.core.nova.communications")
    casting = _module_present("app.core.nova.creative_studio.casting_flags")
    growth_connected = growth and _growth_runtime_connected(organization_id)
    operations_connected = operations and _operations_runtime_connected(organization_id)
    work_connected, work_evidence = _probe_work_revenue() if work else (False, "absent")
    creative_connected, creative_evidence = _probe_creative_studio() if creative else (False, "absent")
    receptionist_connected, receptionist_evidence = _probe_receptionist() if receptionist else (False, "absent")
    communications_connected, communications_evidence = (
        _probe_communications() if communications else (False, "absent")
    )
    casting_connected, casting_evidence = _probe_casting() if casting else (False, "absent")
    rows = [
        {
            "agent_id": "growth",
            "commercial_role": "discovery_and_customer_acquisition",
            "present": growth,
            "connected": growth_connected,
            "connection_status": "verified" if growth_connected else ("unverified" if growth else "unknown"),
            "runtime_evidence": "growth_ops_report" if growth_connected else "absent",
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "work_revenue",
            "commercial_role": "opportunity_discovery",
            "present": work,
            "connected": work_connected,
            "connection_status": "verified" if work_connected else ("unverified" if work else "unknown"),
            "runtime_evidence": work_evidence,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "creative_studio",
            "commercial_role": "creative_offer_and_fulfillment",
            "present": creative,
            "connected": creative_connected,
            "connection_status": "verified" if creative_connected else ("unverified" if creative else "unknown"),
            "runtime_evidence": creative_evidence,
            "customer_price_cents": 4900,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "operations",
            "commercial_role": "fulfillment",
            "present": operations,
            "connected": operations_connected,
            "connection_status": "verified" if operations_connected else ("unverified" if operations else "unknown"),
            "runtime_evidence": "moneymaker_ops_report" if operations_connected else "absent",
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "receptionist",
            "commercial_role": "inbound_buyer_follow_up",
            "present": receptionist,
            "connected": receptionist_connected,
            "connection_status": "verified" if receptionist_connected else ("unverified" if receptionist else "unknown"),
            "runtime_evidence": receptionist_evidence,
            "automatic_outreach_authorized": False,
            "live_telephony": False,
            "coordination": (
                "recovered_growth_agent_default_off"
                if receptionist
                else "absent_on_this_branch_owner_follow_up_task_only"
            ),
        },
        {
            "agent_id": "communications",
            "commercial_role": "owner_reviewed_messages",
            "present": communications,
            "connected": communications_connected,
            "connection_status": "verified" if communications_connected else ("unverified" if communications else "unknown"),
            "runtime_evidence": communications_evidence,
            "frozen": True,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "casting",
            "commercial_role": "casting_intake_under_creative_studio",
            "present": casting,
            "connected": casting_connected,
            "connection_status": "verified" if casting_connected else ("unverified" if casting else "unknown"),
            "runtime_evidence": casting_evidence,
            "nested_under": "creative_studio",
            "automatic_outreach_authorized": False,
        },
    ]
    return {
        "organization_id": organization_id,
        "agent_count": len(rows),
        "agents": rows,
        "present_count": sum(1 for row in rows if row["present"]),
        "connected_count": sum(1 for row in rows if row["connected"]),
        "creative_studio_coordinated": creative,
        "receptionist_coordinated": True,
        "receptionist_runtime_present": receptionist,
        "automatic_outreach_authorized": False,
        "fabricated": False,
    }
