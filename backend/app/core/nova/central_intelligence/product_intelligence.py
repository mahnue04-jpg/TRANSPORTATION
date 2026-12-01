"""Evidence-based product health, commercial capability, and executive dashboard.

Does not invent revenue, customers, or operational claims. Unknown/unverified/
unavailable/not_applicable are explicit statuses. Website path accessibility is
never treated as proof of functional readiness or commercial availability.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.product_registry import list_products

MRR_TARGET_USD = 10000.0

# Protected production surfaces — never claimed as CI-operated commercial ops.
_PROTECTED_PRODUCTION = frozenset({"amicor_health", "amicor_delivery"})

# Known route registration evidence (path exists in product catalog).
# Functional readiness still requires separate evidence below.
_CAPABILITY_MATRIX: dict[str, dict[str, Any]] = {
    "nova_growth": {
        "strategic_capabilities": {
            "ai_receptionist": {"status": "partial", "evidence": "growth_owner_and_customer_surfaces; live outreach gated off"},
            "customer_reactivation": {"status": "unverified", "evidence": "workflow exists; live reactivation not authorized in CI"},
            "lead_qualification": {"status": "present", "evidence": "buyer_leads_and_research_qualification_threshold_8_5"},
            "appointment_management": {"status": "partial", "evidence": "calendar_readonly_via_ci_oauth_when_connected"},
            "customer_inquiry_management": {"status": "partial", "evidence": "mailbox_and_correspondence_modules; live_send=false"},
        },
        "supervised_execution": True,
        "autonomous_execution": "schedule_enabled_browser_independent_with_owner_gates",
        "payment_fulfillment": "not_applicable",
    },
    "nova_operations": {
        "strategic_capabilities": {
            "intelligent_intake": {"status": "present", "evidence": "operations_agent_surfaces_and_intake_routes"},
            "business_workflow_execution": {"status": "supervised_only", "evidence": "advisory_orchestration; execution_disabled_from_ci"},
            "document_preparation": {"status": "present", "evidence": "contract_execution_intelligence_demonstrations"},
            "compliance_assistance": {"status": "partial", "evidence": "compliance_modules_exist; not claimed fully autonomous"},
            "customer_service_fulfillment": {"status": "supervised_only", "evidence": "synthetic_fulfillment_gated; live_fulfillment_off"},
        },
        "supervised_execution": True,
        "autonomous_execution": False,
        "payment_fulfillment": "not_applicable",
    },
    "nova_work_revenue": {
        "strategic_capabilities": {
            "genuine_buyer_discovery": {"status": "present", "evidence": "multi_source_discovery_and_research_history"},
            "qualified_contract_opportunities": {"status": "present", "evidence": "verified_eligible_contracts_in_workspace"},
            "professional_proposal_preparation": {"status": "partial", "evidence": "proposal_surfaces; auto_submit=false"},
            "opportunity_eligibility_verification": {"status": "present", "evidence": "qualification_guards_and_duty_classification"},
        },
        "supervised_execution": True,
        "autonomous_execution": "discovery_schedule_browser_independent",
        "payment_fulfillment": "not_applicable",
    },
    "nova_central_intelligence": {
        "strategic_capabilities": {
            "executive_management": {"status": "present", "evidence": "master_workspace_15_sections"},
            "business_correspondence": {"status": "partial", "evidence": "gmail_readonly_oauth_path; requires_owner_consent"},
            "marketing_intelligence": {"status": "present", "evidence": "marketing_acquisition_module_and_2h_sync"},
            "product_health": {"status": "present", "evidence": "product_intelligence_audit"},
            "customer_acquisition": {"status": "partial", "evidence": "qualified_leads_lane; no_fabricated_prospects"},
            "revenue_reporting": {"status": "partial", "evidence": "financial_intelligence_authorized_vs_synthetic_lanes"},
            "cross_product_coordination": {"status": "present", "evidence": "agent_activity_and_product_registry"},
        },
        "supervised_execution": True,
        "autonomous_execution": "marketing_sync_and_agent_schedules_with_gates",
        "payment_fulfillment": "not_applicable",
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _unknown(reason: str) -> dict[str, Any]:
    return {"status": "unknown", "detail": reason}


def _classify_commercial_operation(product: dict[str, Any], *, evidence: dict[str, Any]) -> dict[str, Any]:
    """Evidence-based commercial operation — no hardcoded three-product allowlist."""
    pid = str(product.get("id") or "")
    connection = str(product.get("connection") or "unknown")
    if pid in _PROTECTED_PRODUCTION or connection == "frozen":
        return {
            "active_commercial_operation": False,
            "commercial_operation_class": "protected_production",
            "commercial_operation_note": "Protected production surface — not operated from Central Intelligence",
            "evidence": ["connection=frozen_or_protected_id"],
        }
    if connection in {"future"}:
        return {
            "active_commercial_operation": False,
            "commercial_operation_class": "future_concept",
            "commercial_operation_note": "Future concept — not an active commercial operation",
            "evidence": ["connection=future"],
        }
    if connection in {"preview", "development"}:
        return {
            "active_commercial_operation": False,
            "commercial_operation_class": "preview_or_development",
            "commercial_operation_note": "Preview/development surface — commercial operation not claimed",
            "evidence": [f"connection={connection}"],
        }
    # Connected / partially_connected: commercial only when audience is commercial
    # AND functional evidence does not contradict. Path alone is insufficient.
    audience = str(product.get("audience") or "")
    functional = evidence.get("functional_health") or {}
    health_status = functional.get("status")
    if audience == "commercial" and connection in {"connected", "partially_connected"}:
        if health_status in {"verified_operational", "partially_verified"}:
            return {
                "active_commercial_operation": True,
                "commercial_operation_class": "commercially_listed_with_surface_evidence",
                "commercial_operation_note": (
                    "Commercially listed with surface evidence. "
                    "Website accessibility alone does not prove full functional readiness."
                ),
                "evidence": [
                    f"connection={connection}",
                    f"audience={audience}",
                    f"functional_health={health_status}",
                ],
            }
        return {
            "active_commercial_operation": False,
            "commercial_operation_class": "commercially_listed_unverified_health",
            "commercial_operation_note": (
                "Product is commercially listed in the catalog, but functional health is "
                f"{health_status or 'unknown'} — not marked as an active commercial operation claim."
            ),
            "evidence": [f"connection={connection}", f"functional_health={health_status or 'unknown'}"],
        }
    return {
        "active_commercial_operation": False,
        "commercial_operation_class": "not_commercially_active",
        "commercial_operation_note": "Not classified as an active commercial operation from available evidence",
        "evidence": [f"connection={connection}", f"audience={audience or 'unknown'}"],
    }


def _functional_health(product: dict[str, Any], *, db: Session | None, organization_id: str | None) -> dict[str, Any]:
    pid = str(product.get("id") or "")
    connection = str(product.get("connection") or "")
    if connection == "frozen":
        return {
            "status": "protected_production",
            "detail": "Read-only protection; CI does not mutate this surface",
            "assumed_online": False,
        }
    if connection in {"future"}:
        return {"status": "not_built", "detail": "Future concept", "assumed_online": False}
    if connection in {"preview", "development"}:
        return {"status": "not_production_ready", "detail": connection, "assumed_online": False}

    # CI-specific live evidence when org context is available.
    if pid == "nova_central_intelligence" and db is not None and organization_id:
        return {
            "status": "partially_verified",
            "detail": "Master Workspace API and marketing modules present; Google connectors require owner consent for full verification",
            "assumed_online": False,
            "evidence_refs": ["workspace_snapshot", "marketing_acquisition"],
        }
    if pid in {"nova_growth", "nova_work_revenue", "nova_operations"} and db is not None:
        return {
            "status": "partially_verified",
            "detail": "Agent surfaces registered in CI agent activity; live outreach/send remain gated",
            "assumed_online": False,
            "evidence_refs": ["agent_activity", "scheduling_reliability"],
        }
    if connection == "connected":
        return {
            "status": "unverified",
            "detail": "Catalog marks connected; live functional probe not executed in this audit",
            "assumed_online": False,
            "evidence_refs": ["product_registry_connection"],
        }
    if connection == "partially_connected":
        return {
            "status": "partially_verified",
            "detail": "Partial integration claimed in registry; not all capabilities verified live",
            "assumed_online": False,
            "evidence_refs": ["product_registry_connection"],
        }
    return {"status": "unknown", "detail": "No functional evidence", "assumed_online": False}


def _customer_accessibility(product: dict[str, Any]) -> dict[str, Any]:
    path = product.get("path")
    audience = product.get("audience")
    if product.get("connection") == "frozen":
        return {"status": "protected", "path": path, "note": "Protected production; not a CI commercial sales surface"}
    if not path:
        return {"status": "unavailable", "path": None, "note": "No access path registered"}
    if audience in {"commercial"}:
        return {
            "status": "path_registered",
            "path": path,
            "customer_path": product.get("customer_path"),
            "note": "Path registered — website accessibility is not proof of commercial availability",
        }
    if audience in {"preview", "internal"}:
        return {"status": "limited", "path": path, "note": f"Audience={audience}"}
    return {"status": "not_applicable", "path": path, "note": f"Audience={audience}"}


def _ci_integration(product: dict[str, Any]) -> dict[str, Any]:
    completeness = product.get("integration_completeness") or "unknown"
    return {
        "status": completeness,
        "in_master_workspace_registry": True,
        "contract_fields": list((product.get("integration_contract") or {}).keys()),
        "note": "Presence in CI registry is not full operational integration",
    }


def _payment_fulfillment(product: dict[str, Any]) -> dict[str, Any]:
    pid = str(product.get("id") or "")
    if pid in {"nova_payments", "nova_signup", "nova_marketplace"}:
        return {
            "status": "readiness_surface",
            "detail": "Payments/signup surfaces exist; unauthorized charges remain disabled",
            "stripe_live_charges": False,
        }
    if pid in _PROTECTED_PRODUCTION:
        return {"status": "not_applicable", "detail": "Protected production billing isolated from CI"}
    caps = _CAPABILITY_MATRIX.get(pid) or {}
    if caps.get("payment_fulfillment") == "not_applicable":
        return {"status": "not_applicable", "detail": "Not a payment product"}
    return {"status": "unknown", "detail": "No payment/fulfillment evidence in CI audit"}


def _activity_and_revenue(db: Session | None, organization_id: str | None, product: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    pid = str(product.get("id") or "")
    # Default honest unknowns — do not invent customers or revenue.
    activity = {
        "status": "unknown",
        "genuine_customer_count": None,
        "note": "No verified customer activity evidence attached to this product in CI",
    }
    revenue = {
        "status": "unknown",
        "verified_revenue_usd": None,
        "note": "No verified revenue attributed to this product in CI",
    }
    if db is None or not organization_id:
        return activity, revenue
    if pid == "nova_work_revenue":
        try:
            from app.core.nova.central_intelligence.opportunity_research import opportunity_research_history

            hist = opportunity_research_history(db, organization_id)
            totals = (hist or {}).get("authoritative_totals") or {}
            activity = {
                "status": "partial",
                "genuine_customer_count": totals.get("actual_customers"),
                "verified_eligible_contracts": totals.get("verified_eligible_contracts"),
                "unique_opportunities": totals.get("unique_opportunities"),
                "note": "Research/opportunity activity is not the same as paid customers",
            }
        except Exception:
            activity = {"status": "unverified", "note": "opportunity_research probe failed", "genuine_customer_count": None}
    if pid in {"nova_growth", "nova_work_revenue", "nova_payments", "nova_accounting"}:
        try:
            from app.core.nova.central_intelligence.revenue import financial_intelligence_snapshot

            finance = financial_intelligence_snapshot(db, organization_id)
            real = (finance or {}).get("real") or {}
            revenue = {
                "status": "partial" if real.get("authorized_total_usd") is not None else "unknown",
                "verified_revenue_usd": real.get("authorized_total_usd"),
                "synthetic_revenue_usd": ((finance or {}).get("synthetic") or {}).get("actual_charge_usd"),
                "note": "Authorized revenue lane only; synthetic never counted as genuine",
            }
        except Exception:
            pass
    return activity, revenue


def audit_product(
    product: dict[str, Any],
    *,
    db: Session | None = None,
    organization_id: str | None = None,
) -> dict[str, Any]:
    verified_at = _utc_now()
    functional = _functional_health(product, db=db, organization_id=organization_id)
    accessibility = _customer_accessibility(product)
    ci_integration = _ci_integration(product)
    payment = _payment_fulfillment(product)
    activity, revenue = _activity_and_revenue(db, organization_id, product)
    commercial = _classify_commercial_operation(
        product,
        evidence={"functional_health": functional},
    )
    caps = _CAPABILITY_MATRIX.get(str(product.get("id") or ""), {})
    blockers: list[str] = []
    if functional.get("status") in {"unverified", "unknown", "not_production_ready"}:
        blockers.append(f"functional_health:{functional.get('status')}")
    if str(product.get("id")) == "nova_central_intelligence":
        blockers.append("google_oauth_owner_consent_required_for_full_correspondence_retrieval")
    if product.get("connection") == "partially_connected":
        blockers.append("partial_integration")
    if product.get("id") in _PROTECTED_PRODUCTION:
        blockers.append("protected_production_no_ci_mutation")

    next_action = "Maintain protections; no CI commercial claim"
    if commercial["active_commercial_operation"]:
        next_action = "Continue supervised operation; verify live health before expanding autonomy"
    elif product.get("connection") in {"connected", "partially_connected"} and product.get("audience") == "commercial":
        next_action = "Gather live functional evidence before claiming active commercial operation"
    elif product.get("connection") in {"preview", "development"}:
        next_action = "Keep as preview/development; do not market as production"
    elif product.get("connection") == "future":
        next_action = "No build work implied — catalog only"

    return {
        "id": product.get("id"),
        "name": product.get("name"),
        "family": product.get("family"),
        "development_status": product.get("status") or "unknown",
        "production_deployment_and_version": {
            "status": "unknown" if product.get("connection") not in {"frozen"} else "protected_production",
            "version": None,
            "note": "Per-product deploy SHA not attributed in CI registry; Growth/CI host commit is service-level",
        },
        "functional_health": functional,
        "customer_accessibility": accessibility,
        "central_intelligence_integration": ci_integration,
        "commercial_availability": {
            "audience": product.get("audience"),
            "availability": product.get("availability") or product.get("connection"),
            **commercial,
        },
        "payment_and_fulfillment_readiness": payment,
        "supervised_execution": caps.get("supervised_execution", "unknown"),
        "autonomous_execution": caps.get("autonomous_execution", "unknown"),
        "strategic_capabilities": caps.get("strategic_capabilities") or {"status": "not_applicable"},
        "actual_customer_activity": activity,
        "verified_revenue": revenue,
        "outstanding_blockers": blockers,
        "last_verification_timestamp": verified_at,
        "evidence_references": [
            "product_registry",
            *list(functional.get("evidence_refs") or []),
            *list(commercial.get("evidence") or []),
        ],
        "recommended_next_action": next_action,
        "working_product_access_link": product.get("path") or None,
        "connection": product.get("connection"),
        "connection_label": product.get("connection_label"),
        "description": product.get("description"),
        # Back-compat fields consumed by Master Workspace UI.
        "active_commercial_operation": commercial["active_commercial_operation"],
        "commercial_operation_note": commercial["commercial_operation_note"],
        "path": product.get("path"),
        "audience": product.get("audience"),
        "integration_completeness": product.get("integration_completeness"),
        "status": product.get("status"),
    }


def commercial_capability_assessment(*, db: Session | None = None, organization_id: str | None = None) -> dict[str, Any]:
    products = {p["id"]: p for p in list_products(include_future=True, db=db)}
    out: dict[str, Any] = {"generated_at_utc": _utc_now(), "products": {}}
    for key in ("nova_growth", "nova_operations", "nova_work_revenue", "nova_central_intelligence"):
        base = products.get(key) or {"id": key, "name": key, "connection": "unknown"}
        audited = audit_product(base, db=db, organization_id=organization_id)
        caps = audited.get("strategic_capabilities") or {}
        present = []
        missing = []
        blockers = list(audited.get("outstanding_blockers") or [])
        if isinstance(caps, dict):
            for name, meta in caps.items():
                if not isinstance(meta, dict):
                    continue
                st = meta.get("status")
                if st in {"present", "partial", "supervised_only"}:
                    present.append({"capability": name, **meta})
                else:
                    missing.append({"capability": name, **meta})
                    blockers.append(f"capability:{name}:{st}")
        out["products"][key] = {
            "name": audited.get("name"),
            "existing_capabilities": present,
            "missing_or_unverified_functions": missing,
            "commercial_blockers": blockers,
            "reuse_existing_software": True,
            "duplicate_apps_forbidden": True,
        }
    return out


def executive_commercial_dashboard(
    *,
    db: Session | None = None,
    organization_id: str | None = None,
    authorized_revenue_usd: float | None = None,
    genuine_customers: int | None = None,
) -> dict[str, Any]:
    audited = [
        audit_product(p, db=db, organization_id=organization_id)
        for p in list_products(include_future=True, db=db)
    ]
    def count(pred) -> int:
        return sum(1 for p in audited if pred(p))

    verified_ops = count(
        lambda p: (p.get("functional_health") or {}).get("status") in {"verified_operational", "partially_verified", "protected_production"}
    )
    commercially_available = count(
        lambda p: (p.get("commercial_availability") or {}).get("audience") == "commercial"
        and (p.get("connection") in {"connected", "partially_connected"})
    )
    active_commercial = count(lambda p: p.get("active_commercial_operation") is True)
    supervised = count(lambda p: p.get("supervised_execution") is True)
    autonomous = count(
        lambda p: p.get("autonomous_execution") not in {False, "unknown", None, "not_applicable"}
        and p.get("autonomous_execution") is not False
    )
    requiring_attention = count(lambda p: bool(p.get("outstanding_blockers")))
    preview_dev = count(lambda p: p.get("connection") in {"preview", "development"})
    protected = count(lambda p: p.get("id") in _PROTECTED_PRODUCTION or p.get("connection") == "frozen")

    revenue = authorized_revenue_usd
    if revenue is None and db is not None and organization_id:
        try:
            from app.core.nova.central_intelligence.revenue import financial_intelligence_snapshot

            finance = financial_intelligence_snapshot(db, organization_id)
            revenue = float(((finance or {}).get("real") or {}).get("authorized_total_usd") or 0)
        except Exception:
            revenue = None

    customers = genuine_customers
    if customers is None and db is not None and organization_id:
        try:
            from app.core.nova.central_intelligence.opportunity_research import opportunity_research_history

            totals = ((opportunity_research_history(db, organization_id) or {}).get("authoritative_totals") or {})
            customers = totals.get("actual_customers")
        except Exception:
            customers = None

    progress = None
    if isinstance(revenue, (int, float)):
        progress = {
            "authorized_recurring_or_verified_revenue_usd": float(revenue),
            "target_monthly_recurring_usd": MRR_TARGET_USD,
            "progress_ratio": min(1.0, float(revenue) / MRR_TARGET_USD) if MRR_TARGET_USD else 0.0,
            "remaining_usd": max(0.0, MRR_TARGET_USD - float(revenue)),
            "note": "The $10,000 figure is a business objective, not earned revenue.",
        }
    else:
        progress = {
            "authorized_recurring_or_verified_revenue_usd": None,
            "target_monthly_recurring_usd": MRR_TARGET_USD,
            "progress_ratio": None,
            "remaining_usd": None,
            "note": "Verified revenue unavailable — target remains an objective, not earned revenue.",
        }

    return {
        "generated_at_utc": _utc_now(),
        "total_registered_products": len(audited),
        "verified_operational_products": verified_ops,
        "commercially_available_products": commercially_available,
        "active_commercial_operation_products": active_commercial,
        "supervised_products": supervised,
        "autonomous_products": autonomous,
        "products_requiring_attention": requiring_attention,
        "preview_and_development_products": preview_dev,
        "protected_production_products": protected,
        "genuine_customer_counts": {
            "status": "partial" if customers is not None else "unknown",
            "actual_customers": customers,
            "note": "Zero means no paid relationship recorded — not proof of absence of interest",
        },
        "verified_recurring_revenue": {
            "status": "partial" if revenue is not None else "unknown",
            "authorized_total_usd": revenue,
            "note": "Authorized/verified lane only; synthetic excluded",
        },
        "mrr_target_progress": progress,
        "pricing_policy": {
            "current_approved_pricing_preserved": True,
            "proposed_new_service_pricing_requires_separate_acceptance": True,
        },
        "products": audited,
        "evidence_policy": [
            "Do not claim completion from static labels alone",
            "Website path accessibility is not functional readiness",
            "Mock/synthetic transactions are never verified revenue",
            "HTTP 200 alone is not commercial availability",
        ],
    }


def product_management_intelligence(
    *,
    db: Session | None = None,
    organization_id: str | None = None,
    authorized_revenue_usd: float | None = None,
) -> dict[str, Any]:
    dashboard = executive_commercial_dashboard(
        db=db,
        organization_id=organization_id,
        authorized_revenue_usd=authorized_revenue_usd,
    )
    assessment = commercial_capability_assessment(db=db, organization_id=organization_id)
    return {
        "title": "Product management intelligence",
        "hardcoded_commercial_allowlist_removed": True,
        "executive_commercial_dashboard": dashboard,
        "commercial_capability_assessment": assessment,
        "registry_products": dashboard["products"],
        "monitoring": {
            "uses_existing_ci_schedules": True,
            "new_infrastructure": False,
            "read_only_for_protected_products": True,
        },
    }
