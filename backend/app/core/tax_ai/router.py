"""Owner-gated Tax AI read API. Filing endpoints refuse transmission."""

from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context, require_any_role
from app.auth import (
    ROLE_ADMIN,
    ROLE_ANALYTICS_READONLY,
    ROLE_DISPATCHER,
    ROLE_DRIVER,
    ROLE_PROVIDER,
    ROLE_STAFF,
    ROLE_SUPER_ADMIN_SUPPORT,
)
from app.core.tax_ai.calculator import calculate_synthetic_return
from app.core.tax_ai.errors import IdentifierRejected, TaxCalculationError
from app.core.tax_ai.filing_paths import compare_filing_paths
from app.core.tax_ai.fixtures_loader import load_synthetic_taxpayers
from app.core.tax_ai.identifiers import require_synthetic_identifier, validate_synthetic_taxpayer
from app.core.tax_ai.inventory import build_voiceledger_inventory
from app.core.tax_ai.privacy import PRIVACY_POLICY
from app.core.tax_ai.research import load_research_findings
from app.core.tax_ai.status import foundation_status
from app.core.tax_ai.transmission import refuse_transmission, transmit_return

require_tax_ai_access = require_any_role(
    ROLE_ADMIN,
    ROLE_SUPER_ADMIN_SUPPORT,
    ROLE_DISPATCHER,
    ROLE_DRIVER,
    ROLE_PROVIDER,
    ROLE_STAFF,
    ROLE_ANALYTICS_READONLY,
)

router = APIRouter(
    prefix="/api/nova/tax-ai",
    tags=["tax-ai-foundation"],
    dependencies=[Depends(require_tax_ai_access)],
)


def _owner_emails() -> set[str]:
    owners = {
        str(grant.get("email") or "").strip().lower()
        for grant in OPERATOR_ACCOUNT_GRANTS
        if str(grant.get("email") or "").strip()
    }
    for env_name in ("TAX_AI_OWNER_EMAILS", "NOVA_V3_OWNER_EMAILS"):
        configured = str(os.getenv(env_name) or "").strip()
        if configured:
            owners.update(item.strip().lower() for item in configured.split(",") if item.strip())
    return owners


def _require_owner(user: UserContext) -> None:
    email = str(getattr(user, "email", "") or "").strip().lower()
    if email and email in _owner_emails():
        return
    raise HTTPException(status_code=403, detail="AMICOR Tax AI owner access required")


class SyntheticCalculateIn(BaseModel):
    taxpayer_id: str = Field(min_length=1, max_length=40)


class IdentifierCheckIn(BaseModel):
    kind: str = Field(min_length=2, max_length=20)
    value: str = Field(min_length=1, max_length=80)


class TaxpayerIntakeIn(BaseModel):
    taxpayer_id: str = ""
    ssn: str = ""
    display_name: str = ""
    address: str = ""
    real_person: bool = False


@router.get("/status")
def tax_ai_status(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return foundation_status()


@router.get("/inventory")
def tax_ai_inventory(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return build_voiceledger_inventory()


@router.get("/research")
def tax_ai_research(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return load_research_findings()


@router.get("/filing-paths")
def tax_ai_filing_paths(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return compare_filing_paths()


@router.get("/privacy")
def tax_ai_privacy(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return PRIVACY_POLICY


@router.get("/fixtures")
def tax_ai_fixtures(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    taxpayers = load_synthetic_taxpayers()
    return {
        "synthetic_only": True,
        "count": len(taxpayers),
        "taxpayer_ids": [item["taxpayer_id"] for item in taxpayers],
        "ssn_values": [item["ssn"] for item in taxpayers],
    }


@router.post("/calculate")
def tax_ai_calculate(
    body: SyntheticCalculateIn,
    user: UserContext = Depends(get_current_user_context),
):
    _require_owner(user)
    try:
        require_synthetic_identifier("taxpayer_id", body.taxpayer_id)
        return calculate_synthetic_return(body.taxpayer_id)
    except IdentifierRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except TaxCalculationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/identifiers/validate")
def tax_ai_validate_identifier(
    body: IdentifierCheckIn,
    user: UserContext = Depends(get_current_user_context),
):
    _require_owner(user)
    try:
        accepted = require_synthetic_identifier(body.kind, body.value)
    except IdentifierRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"accepted": True, "synthetic": True, "kind": body.kind, "value": accepted}


@router.post("/taxpayers/intake")
def tax_ai_taxpayer_intake(
    body: TaxpayerIntakeIn,
    user: UserContext = Depends(get_current_user_context),
):
    _require_owner(user)
    try:
        checked = validate_synthetic_taxpayer(body.model_dump())
    except IdentifierRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "stored": False,
        "accepted_for_synthetic_fixture_use_only": True,
        "taxpayer": checked,
        "server_side_taxpayer_store": False,
    }


@router.post("/file")
def tax_ai_file(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return refuse_transmission({"action": "file"})


@router.post("/transmit")
def tax_ai_transmit(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    try:
        transmit_return()
    except Exception:
        refused = refuse_transmission({"action": "transmit"})
        refused["http_refused"] = True
        return refused
    return refuse_transmission({"action": "transmit"})


@router.post("/efile")
def tax_ai_efile(user: UserContext = Depends(get_current_user_context)):
    _require_owner(user)
    return refuse_transmission({"action": "efile"})
