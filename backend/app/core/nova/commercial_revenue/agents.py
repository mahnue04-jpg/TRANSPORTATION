"""Commercial coordination status for the seven AMICOR agents.

Reports presence on this branch. Does not restore missing agents, send
outreach, or change frozen Communications behavior.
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


def agent_board(organization_id: str) -> dict[str, Any]:
    growth = _growth_present()
    work = _module_present("app.core.nova.work_revenue")
    creative = _module_present("app.core.nova.creative_studio")
    operations = _module_present("app.core.nova.operations_orchestration_service") or _module_present(
        "app.core.nova.moneymaker.reporting"
    )
    receptionist = _module_present("app.receptionist_restore_contract") or _module_present(
        "app.core.nova.receptionist"
    )
    communications = _module_present("app.core.nova.communications")
    casting = _module_present("app.core.nova.creative_studio.casting_flags")
    rows = [
        {
            "agent_id": "growth",
            "commercial_role": "discovery_and_customer_acquisition",
            "present": growth,
            "connected": growth,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "work_revenue",
            "commercial_role": "opportunity_discovery",
            "present": work,
            "connected": work,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "creative_studio",
            "commercial_role": "creative_offer_and_fulfillment",
            "present": creative,
            "connected": creative,
            "customer_price_cents": 4900,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "operations",
            "commercial_role": "fulfillment",
            "present": operations,
            "connected": operations,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "receptionist",
            "commercial_role": "inbound_buyer_follow_up",
            "present": receptionist,
            "connected": receptionist,
            "automatic_outreach_authorized": False,
            "live_telephony": False,
            "coordination": (
                "present_on_this_branch"
                if receptionist
                else "absent_on_this_branch_owner_follow_up_task_only"
            ),
        },
        {
            "agent_id": "communications",
            "commercial_role": "owner_reviewed_messages",
            "present": communications,
            "connected": communications,
            "frozen": True,
            "automatic_outreach_authorized": False,
        },
        {
            "agent_id": "casting",
            "commercial_role": "casting_intake_under_creative_studio",
            "present": casting,
            "connected": casting,
            "nested_under": "creative_studio",
            "automatic_outreach_authorized": False,
        },
    ]
    return {
        "organization_id": organization_id,
        "agent_count": len(rows),
        "agents": rows,
        "present_count": sum(1 for row in rows if row["present"]),
        "creative_studio_coordinated": creative,
        "receptionist_coordinated": True,
        "receptionist_runtime_present": receptionist,
        "automatic_outreach_authorized": False,
        "fabricated": False,
    }
