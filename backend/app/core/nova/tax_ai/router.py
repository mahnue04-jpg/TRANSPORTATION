"""Owner-gated Tax AI foundation API. No return transmission."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context
from app.core.nova.router import require_nova_access
from app.core.nova.tax_ai.calculator import minnesota_architecture
from app.core.nova.tax_ai.foundation import calculate_synthetic, foundation_report

router = APIRouter(
    prefix="/api/nova/tax-ai",
    tags=["nova-tax-ai"],
    dependencies=[Depends(require_nova_access)],
)


def _owner_emails() -> set[str]:
    owners = {
        str(grant.get("email") or "").strip().lower()
        for grant in OPERATOR_ACCOUNT_GRANTS
        if str(grant.get("email") or "").strip()
    }
    configured = str(os.getenv("NOVA_V3_OWNER_EMAILS") or "").strip()
    if configured:
        owners.update(item.strip().lower() for item in configured.split(",") if item.strip())
    return owners


def _require_owner(user: UserContext) -> None:
    email = str(getattr(user, "email", "") or "").strip().lower()
    if email and email in _owner_emails():
        return
    raise HTTPException(status_code=403, detail="AMICOR Tax AI owner access required")


@router.get("/foundation")
def tax_ai_foundation(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return foundation_report()


@router.get("/synthetic/{fixture_id}")
def tax_ai_synthetic(fixture_id: str, user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    try:
        return calculate_synthetic(fixture_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Unknown synthetic fixture") from exc


@router.get("/minnesota-architecture")
def tax_ai_minnesota(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    payload = minnesota_architecture()
    payload["transmission_enabled"] = False
    return payload


@router.post("/transmit")
def tax_ai_refuse_transmission(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    raise HTTPException(
        status_code=403,
        detail={"transmission_enabled": False, "returns_transmitted": False, "reason": "foundation_blocks_transmission"},
    )
