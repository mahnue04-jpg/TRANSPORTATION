"""AMICOR product registry with integration contract and durable future registration.

Static catalog covers existing and planned surfaces. Future products persist through
GaAuditEvent storage (no production migration applied). Each product stays independently usable.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

PRODUCT_REGISTRATION_ACTION = "central_intelligence.product_registered"
PLATFORM_ORG = "amicor-platform-registry"

INTEGRATION_CONTRACT_FIELDS = (
    "identity",
    "permissions",
    "health",
    "activity",
    "revenue",
    "approvals",
    "events",
    "capabilities",
)

# connection: connected | partially_connected | preview | development | future | frozen
# audience: commercial | internal | preview | future | frozen
_PRODUCTS: list[dict[str, Any]] = [
    {"id": "nova_central_intelligence", "name": "Nova Central Intelligence", "family": "nova", "audience": "commercial", "path": "/nova/central-intelligence", "connection": "partially_connected", "status": "prepared", "description": "Executive Master Workspace coordinating Growth, Work & Revenue, and Operations."},
    {"id": "nova_operations", "name": "Nova Operations Agent", "family": "nova", "audience": "commercial", "path": "/nova/anonymous-operations", "connection": "connected", "status": "live_capable", "description": "Operations orchestration for assigned work and delivery follow-through.", "note": "Advisory orchestration; execution supervised"},
    {"id": "nova_growth", "name": "Nova Growth Agent", "family": "nova", "audience": "commercial", "path": "/nova/growth/owner", "customer_path": "/nova/growth", "connection": "connected", "status": "live_capable", "description": "Business development, qualification, and owner-supervised growth workflow."},
    {"id": "nova_work_revenue", "name": "Nova Work & Revenue", "family": "nova", "audience": "commercial", "path": "/nova/work", "connection": "connected", "status": "live_capable", "description": "Opportunity tracking and revenue workflow with duplicate prevention."},
    {"id": "nova_creative", "name": "Nova Creative Studio", "family": "nova", "audience": "commercial", "path": "/nova/creative", "connection": "connected", "status": "live_capable", "description": "Creative production workspace for AMICOR content and casting surfaces."},
    {"id": "nova_casting", "name": "Nova Casting & Auditions", "family": "nova", "audience": "preview", "path": "/nova/creative", "connection": "preview", "status": "preview", "description": "Casting and audition workflows hosted inside Creative Studio.", "note": "Not claimed fully operational as a standalone product"},
    {"id": "ask_nova", "name": "Ask Nova", "family": "nova", "audience": "commercial", "path": "/nova/today#ask-nova", "connection": "connected", "status": "live_capable", "description": "Conversational assistant entry inside Nova Today."},
    {"id": "nova_today", "name": "Nova Today", "family": "nova", "audience": "commercial", "path": "/nova/today", "connection": "connected", "status": "live_capable", "description": "Daily operating view for AMICOR Nova priorities."},
    {"id": "nova_snap", "name": "Nova Snap", "family": "nova", "audience": "internal", "path": "/nova/workspace", "connection": "development", "status": "development", "description": "Internal workspace-adjacent capture surface under development.", "note": "Not claimed operational as a standalone product"},
    {"id": "voiceledger_pro", "name": "VoiceLedger Pro", "family": "nova", "audience": "commercial", "path": "/nova/voice", "connection": "partially_connected", "status": "live_capable", "description": "Voice and ledger workflows for AMICOR Nova."},
    {"id": "cfss_budget_copilot", "name": "CFSS Budget Co-Pilot", "family": "health", "audience": "preview", "path": "/health-isf", "connection": "preview", "status": "preview", "description": "Health-adjacent budget assistance capability.", "note": "Not claimed as an independent operational product"},
    {"id": "lifesaver_ai_care_cloud", "name": "Lifesaver AI Care Cloud", "family": "health", "audience": "future", "path": "/health-isf", "connection": "future", "status": "future", "description": "Future care-cloud concept linked to AMICOR Health."},
    {"id": "amicor_health", "name": "AMICOR Health", "family": "health", "audience": "frozen", "path": "/health-isf", "connection": "frozen", "status": "production_frozen_surface", "description": "Production Health ISF service. Hostname and records are preserved.", "note": "Hostname amicor-health-isf preserved"},
    {"id": "amicor_delivery", "name": "AMICOR Delivery", "family": "delivery", "audience": "frozen", "path": "/ops-shell", "connection": "frozen", "status": "production_freeze", "description": "Production Delivery operations surface under freeze controls.", "note": "Delivery freeze; Driver 001 protected"},
    {"id": "amicor_farm", "name": "AMICOR Farm", "family": "amicor", "audience": "future", "path": "/nova", "connection": "future", "status": "future", "description": "Future AMICOR Farm product concept."},
    {"id": "nova_home_hub", "name": "Nova Home", "family": "nova", "audience": "commercial", "path": "/nova", "connection": "connected", "status": "live_capable", "description": "Primary Nova home hub for product navigation."},
    {"id": "amicor_nova_smart_glasses", "name": "AMICOR Nova Smart Glasses", "family": "hardware", "audience": "future", "path": "/nova", "connection": "future", "status": "future", "description": "Future hardware concept. Not an operational software product."},
    {"id": "nova_workspace", "name": "Nova Workspace", "family": "nova", "audience": "commercial", "path": "/nova/workspace", "connection": "connected", "status": "live_capable", "description": "Shared Nova workspace surface for day-to-day coordination."},
    {"id": "nova_synapse", "name": "Nova Synapse", "family": "nova", "audience": "commercial", "path": "/nova/synapse", "connection": "connected", "status": "live_capable", "description": "Meeting and realtime collaboration surface."},
    {"id": "nova_communications", "name": "Nova Communications", "family": "nova", "audience": "commercial", "path": "/nova/communications", "connection": "connected", "status": "live_capable", "description": "Communications center for Nova messaging workflows."},
    {"id": "nova_government", "name": "Nova Government", "family": "nova", "audience": "commercial", "path": "/nova/government", "connection": "connected", "status": "live_capable", "description": "Government opportunity and compliance-oriented Nova surface."},
    {"id": "nova_business", "name": "Nova Business", "family": "nova", "audience": "commercial", "path": "/nova/business", "connection": "connected", "status": "live_capable", "description": "Business operations surface inside Nova."},
    {"id": "nova_marketplace", "name": "Nova Marketplace", "family": "nova", "audience": "commercial", "path": "/nova/marketplace", "connection": "connected", "status": "live_capable", "description": "Marketplace listings and related commercial workflows."},
    {"id": "nova_accounting", "name": "Nova Accounting", "family": "nova", "audience": "commercial", "path": "/nova/accounting", "connection": "connected", "status": "live_capable", "description": "Accounting readiness and financial operations surface."},
    {"id": "nova_payments", "name": "Nova Payments Readiness", "family": "nova", "audience": "commercial", "path": "/nova/payments/readiness", "connection": "connected", "status": "live_capable", "description": "Payments readiness checks without initiating unauthorized charges."},
    {"id": "nova_freight", "name": "Nova Freight", "family": "nova", "audience": "commercial", "path": "/nova/freight", "connection": "connected", "status": "live_capable", "description": "Freight operations surface linked to AMICOR logistics work."},
    {"id": "nova_signup", "name": "Nova Signup / Early Access", "family": "nova", "audience": "commercial", "path": "/nova/signup", "connection": "connected", "status": "live_capable", "description": "Customer signup and early-access onboarding."},
    {"id": "nova_master_demo", "name": "Nova Master Demo", "family": "nova", "audience": "preview", "path": "/nova/master-demo", "connection": "preview", "status": "preview", "description": "Demonstration application for presentations. Not a production customer product."},
    {"id": "nova_v3_lab", "name": "Nova V3 Lab", "family": "nova", "audience": "internal", "path": "/nova/v3-lab", "connection": "development", "status": "development", "description": "Internal development laboratory for Nova V3 experiments. Not a commercial product."},
]

_RUNTIME_FUTURE: list[dict[str, Any]] = []


def product_integration_contract(product: dict[str, Any]) -> dict[str, Any]:
    connection = product.get("connection") or product.get("status") or "future"
    operational = connection in {"connected", "partially_connected", "frozen"}
    return {
        "identity": {"id": product.get("id"), "name": product.get("name"), "family": product.get("family"), "path": product.get("path")},
        "permissions": {"owner_required_for_ci": True, "independent_usable": True},
        "health": {"reported": operational, "assumed_online": False},
        "activity": {"supported": operational},
        "revenue": {"supported": product.get("id") in {"nova_growth", "nova_work_revenue", "nova_operations", "nova_payments", "nova_accounting"}},
        "approvals": {"supported": product.get("id") in {"nova_central_intelligence", "nova_growth", "nova_operations"}},
        "events": {"audit_via": "nova_ga_audit_events"},
        "capabilities": {
            "connection": connection,
            "status": product.get("status"),
            "operational_claim": operational and connection != "frozen",
            "frozen": connection == "frozen",
            "note": product.get("note"),
        },
    }


def _enrich(product: dict[str, Any]) -> dict[str, Any]:
    row = deepcopy(product)
    row.setdefault("connection", row.get("status") or "future")
    connection = str(row.get("connection") or "future")
    if "audience" not in row:
        if connection == "frozen":
            row["audience"] = "frozen"
        elif connection in {"future"}:
            row["audience"] = "future"
        elif connection in {"preview", "development"}:
            row["audience"] = "preview" if connection == "preview" else "internal"
        else:
            row["audience"] = "commercial"
    row.setdefault(
        "description",
        row.get("note") or f"{row.get('name')} — AMICOR product surface.",
    )
    row["integration_contract"] = product_integration_contract(row)
    row["independent_usable"] = True
    row["connection_label"] = {
        "connected": "Available surface",
        "partially_connected": "Partially integrated",
        "preview": "Preview only",
        "development": "Internal development",
        "future": "Future concept",
        "frozen": "Production freeze",
    }.get(connection, connection.replace("_", " ").title())
    # Distinguish catalog availability from proven commercial operation in CI.
    row["availability"] = connection
    row["integration_completeness"] = {
        "connected": "integrated",
        "partially_connected": "partial",
        "preview": "preview",
        "development": "development",
        "future": "not_built",
        "frozen": "frozen_production",
    }.get(connection, "unknown")
    # Evidence-based commercial classification — no hardcoded three-product allowlist.
    from app.core.nova.central_intelligence.product_intelligence import (
        _classify_commercial_operation,
        _functional_health,
    )

    functional = _functional_health(row, db=None, organization_id=None)
    commercial = _classify_commercial_operation(row, evidence={"functional_health": functional})
    row["active_commercial_operation"] = commercial["active_commercial_operation"]
    row["commercial_operation_note"] = commercial["commercial_operation_note"]
    row["commercial_operation_class"] = commercial.get("commercial_operation_class")
    row["commercial_operation_evidence"] = commercial.get("evidence")
    return row


def _load_persisted_future(db: Session | None) -> list[dict[str, Any]]:
    if db is None:
        return []
    try:
        if not inspect(db.get_bind()).has_table("nova_ga_audit_events"):
            return []
        from app.core.nova.growth_agent.models import GaAuditEvent

        rows = (
            db.query(GaAuditEvent)
            .filter(GaAuditEvent.action == PRODUCT_REGISTRATION_ACTION)
            .order_by(GaAuditEvent.created_at.desc())
            .limit(100)
            .all()
        )
        seen: set[str] = set()
        out: list[dict[str, Any]] = []
        for row in rows:
            payload = row.payload_redacted_json if isinstance(row.payload_redacted_json, dict) else {}
            pid = str(payload.get("id") or row.entity_id or "")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            out.append(
                {
                    "id": pid,
                    "name": payload.get("name") or pid,
                    "family": payload.get("family") or "future",
                    "path": payload.get("path") or "/nova",
                    "connection": "future",
                    "status": "future",
                    "persisted": True,
                    "registered_at": row.created_at.isoformat() if row.created_at else None,
                }
            )
        return out
    except Exception:
        return []


def register_future_product(
    product: dict[str, Any],
    *,
    db: Session | None = None,
    actor_user_id: str | None = None,
    organization_id: str = PLATFORM_ORG,
) -> dict[str, Any]:
    required = {"id", "name", "family", "path"}
    missing = required - set(product)
    if missing:
        raise ValueError(f"future product missing fields: {sorted(missing)}")
    entry = {
        "status": "future",
        "connection": "future",
        "registered_at": datetime.now(timezone.utc).isoformat(),
        **{k: product[k] for k in product},
    }
    existing_ids = {item["id"] for item in _PRODUCTS} | {item["id"] for item in _RUNTIME_FUTURE}
    if db is not None:
        existing_ids |= {item["id"] for item in _load_persisted_future(db)}
    if entry["id"] in existing_ids:
        raise ValueError(f"product already registered: {entry['id']}")

    if db is not None and inspect(db.get_bind()).has_table("nova_ga_audit_events"):
        from app.core.nova.growth_agent.service import GrowthAgentService

        GrowthAgentService(db).audit(
            organization_id,
            action=PRODUCT_REGISTRATION_ACTION,
            entity_type="ci_product",
            entity_id=entry["id"],
            actor_user_id=actor_user_id,
            summary=f"Registered future product {entry['id']}",
            payload=entry,
        )
        db.commit()
        entry["persisted"] = True
    else:
        _RUNTIME_FUTURE.append(entry)
        entry["persisted"] = False
    return _enrich(entry)


def list_products(*, include_future: bool = True, db: Session | None = None) -> list[dict[str, Any]]:
    rows = [_enrich(item) for item in _PRODUCTS]
    if include_future:
        rows.extend(_enrich(item) for item in _RUNTIME_FUTURE)
        rows.extend(_enrich(item) for item in _load_persisted_future(db))
    # de-dupe by id preserving first
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for row in rows:
        if row["id"] in seen:
            continue
        seen.add(row["id"])
        unique.append(row)
    return unique


def product_registry_snapshot(
    *,
    db: Session | None = None,
    organization_id: str | None = None,
) -> dict[str, Any]:
    from app.core.nova.central_intelligence.product_intelligence import (
        product_management_intelligence,
    )

    products = list_products(include_future=True, db=db)
    # Prefer evidence-enriched audits when org context is available.
    intelligence = product_management_intelligence(db=db, organization_id=organization_id)
    audited = list((intelligence.get("executive_commercial_dashboard") or {}).get("products") or [])
    if audited and len(audited) >= len(products):
        # Preserve registry order using audited rows keyed by id.
        by_id = {str(p.get("id")): p for p in audited}
        products = [by_id.get(str(p.get("id")), p) for p in products]
    by_family: dict[str, int] = {}
    by_connection: dict[str, int] = {}
    for item in products:
        family = str(item.get("family") or "other")
        connection = str(item.get("connection") or "unknown")
        by_family[family] = by_family.get(family, 0) + 1
        by_connection[connection] = by_connection.get(connection, 0) + 1
    return {
        "count": len(products),
        "by_family": by_family,
        "by_connection": by_connection,
        "products": products,
        "future_supported": True,
        "future_persistence": "nova_ga_audit_events",
        "independent_usable": True,
        "integration_contract_fields": list(INTEGRATION_CONTRACT_FIELDS),
        "register_api": "register_future_product",
        "operational_claim_policy": "Do not claim unfinished products as operational",
        "hardcoded_commercial_allowlist_removed": True,
        "intelligence": {
            "executive_commercial_dashboard": {
                k: v
                for k, v in (intelligence.get("executive_commercial_dashboard") or {}).items()
                if k != "products"
            },
            "commercial_capability_assessment": intelligence.get("commercial_capability_assessment"),
            "monitoring": intelligence.get("monitoring"),
        },
    }


def product_connection_matrix(db: Session | None = None) -> list[dict[str, Any]]:
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "connection": item.get("connection"),
            "status": item.get("status"),
            "path": item.get("path"),
            "operational_claim": item["integration_contract"]["capabilities"]["operational_claim"],
        }
        for item in list_products(include_future=True, db=db)
    ]
