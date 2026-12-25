"""Enterprise strip for Software Factory management."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.software_factory.engine import factory_status
from app.core.nova.software_factory.inventory import inventory_existing_systems


def build_enterprise_strip(db: Session, organization_id: str) -> dict[str, Any]:
    status = factory_status(db, organization_id)
    inventory = inventory_existing_systems()
    return {
        **status,
        "product_id": "amicor_software_factory",
        "agent_present_count": inventory["agent_present_count"],
        "canonical_origin": inventory["canonical_origin"],
        "growth_origin_deploy_target": False,
        "secrets_returned": False,
    }
