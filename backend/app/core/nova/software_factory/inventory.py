"""Read-only inventory of existing AMICOR agents, APIs, and infrastructure."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

CANONICAL_ORIGIN = "https://amicor-health-isf.onrender.com"
GROWTH_ORIGIN = "https://amicor-health-isf-py.onrender.com"

AGENT_MODULES = {
    "growth": ("app.core.nova.growth_enterprise_ops_report", "apps.nova_growth_customer_pilot"),
    "work_revenue": ("app.core.nova.work_revenue",),
    "creative_studio": ("app.core.nova.creative_studio",),
    "operations": ("app.core.nova.operations_orchestration_service", "app.core.nova.moneymaker.reporting"),
    "receptionist": (
        "app.core.nova.growth_agent",
        "app.receptionist_restore_contract",
        "app.core.nova.receptionist",
    ),
    "communications": ("app.core.nova.communications",),
    "casting": ("app.core.nova.creative_studio.casting_flags",),
}

PRODUCT_INTERFACES = (
    {
        "product_id": "growth",
        "agent_access": "owner_api",
        "base_path": "/api/nova",
        "notes": "Existing Growth commercial surfaces. Automatic outreach stays off.",
    },
    {
        "product_id": "moneymaker",
        "agent_access": "owner_api",
        "base_path": "/api/nova/moneymaker",
        "notes": "Qualification, TEST/simulated checkout, fulfillment, and refunds.",
    },
    {
        "product_id": "commercial_revenue",
        "agent_access": "owner_api",
        "base_path": "/api/nova/commercial-revenue",
        "notes": "Commercial discovery, pipeline, and revenue lanes.",
    },
    {
        "product_id": "work_revenue",
        "agent_access": "owner_api",
        "base_path": "/api/nova/work",
        "notes": "Existing Work & Revenue records and owner-recorded expenses.",
    },
    {
        "product_id": "operations",
        "agent_access": "owner_api",
        "base_path": "/api/nova/moneymaker",
        "notes": "Operations fulfillment reporting reused by MoneyMaker.",
    },
    {
        "product_id": "creative_studio",
        "agent_access": "owner_api",
        "base_path": "/api/nova/creative",
        "notes": "Creative Studio remains independently functional.",
    },
    {
        "product_id": "software_factory",
        "agent_access": "owner_api",
        "base_path": "/api/nova/software-factory",
        "notes": "Mission registry, work orders, reviews, and owner decisions.",
    },
    {
        "product_id": "voiceledger_pro",
        "agent_access": "hosted_preview",
        "base_path": "https://voiceledger-pro-staging-v15.onrender.com/",
        "notes": "Browser-local ledger. Live sales disabled. Optional NCI file ingest only.",
    },
)


def _present(names: tuple[str, ...]) -> bool:
    for name in names:
        try:
            if importlib.util.find_spec(name) is not None:
                return True
        except (ImportError, ModuleNotFoundError, ValueError):
            continue
    return False


def repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def inventory_existing_systems() -> dict[str, Any]:
    agents = [
        {
            "agent_id": agent_id,
            "present": _present(modules),
            "modules": list(modules),
        }
        for agent_id, modules in AGENT_MODULES.items()
    ]
    root = repo_root()
    return {
        "fabricated": False,
        "canonical_origin": CANONICAL_ORIGIN,
        "canonical_service": "amicor-health-isf",
        "growth_origin_preserved": GROWTH_ORIGIN,
        "growth_origin_deploy_target": False,
        "agents": agents,
        "agent_present_count": sum(1 for row in agents if row["present"]),
        "interfaces": list(PRODUCT_INTERFACES),
        "infrastructure": {
            "backend": "backend/app/main.py",
            "enterprise_dashboard": "backend/static/modules/health_isf/health-isf.js",
            "website": "website/",
            "factory_registry": str((root / "factory/missions/registry.json").relative_to(root)),
        },
        "secrets_returned": False,
        "additional_spend_cents": 0,
        "deploy_performed": False,
    }
