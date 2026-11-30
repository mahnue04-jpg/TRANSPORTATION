"""Master Intelligence assistant grounded in workspace records. No paid providers."""

from __future__ import annotations

from typing import Any


def _missing(label: str, value: Any) -> str | None:
    if value is None or value == "unavailable" or value is False:
        return label
    if isinstance(value, dict) and value.get("available") is False:
        return label
    return None


def assistant_answer(snapshot: dict[str, Any], message: str) -> dict[str, Any]:
    text = (message or "").strip().lower()
    overview = snapshot.get("executive_overview") or {}
    health = (snapshot.get("agent_activity") or {}).get("health") or {}
    finance = snapshot.get("financial_intelligence") or {}
    registry = (snapshot.get("product_management") or {}).get("registry") or {}
    lifecycle = snapshot.get("opportunity_lifecycle") or {}
    reports = snapshot.get("executive_report") or {}
    growth = snapshot.get("growth_readiness") or {}
    security = snapshot.get("security_and_emergency") or {}
    master = snapshot.get("master_intelligence") or {}
    sources: list[str] = ["workspace_snapshot"]
    missing: list[str] = []
    recommendations: list[str] = []

    def add_missing(*labels: str) -> None:
        for label in labels:
            if label and label not in missing:
                missing.append(label)

    # Collect known gaps
    for item in finance.get("unavailable") or []:
        add_missing(f"finance:{item}")
    if (finance.get("period_summaries") or {}).get("available") is False:
        add_missing("period_revenue_rollups")
    if (finance.get("estimates") or {}).get("available") is False:
        add_missing("financial_estimates")
    if not lifecycle.get("available"):
        add_missing("opportunity_lifecycle_storage")

    answer: str
    if any(k in text for k in ("performance", "business", "kpi", "overview")):
        answer = (
            f"Business snapshot for tenant {snapshot.get('organization_id')}: "
            f"{overview.get('growth_prospects', 0)} prospects "
            f"({overview.get('synthetic_prospects', 0)} simulated / {overview.get('actual_prospects', 0)} actual), "
            f"{overview.get('pending_approvals', 0)} pending approvals, "
            f"real authorized revenue ${overview.get('real_authorized_revenue_usd', 0)}, "
            f"synthetic ${overview.get('synthetic_revenue_usd', 0)}. "
            f"Emergency pause is {'ON' if overview.get('emergency_paused') else 'OFF'}."
        )
        sources += ["executive_overview", "financial_intelligence"]
        if overview.get("pending_approvals"):
            recommendations.append("Review Approval center for owner decisions")
    elif any(k in text for k in ("agent", "health", "online", "verified", "degraded", "offline")):
        states = health.get("state_counts") or {}
        answer = (
            f"Agent health states: {states}. "
            f"Online: {', '.join(health.get('verified_online') or []) or 'none'}. "
            f"Not online: {', '.join(health.get('not_verified') or []) or 'none'}. "
            "Status is evidence-based; nothing is assumed online."
        )
        sources += ["agent_activity.health"]
    elif any(k in text for k in ("customer", "relationship", "prospect", "opportunit", "pipeline", "shared", "fingerprint")):
        counts = lifecycle.get("pipeline_counts") or {}
        answer = (
            f"Opportunity lifecycle available={lifecycle.get('available')}. "
            f"Pipeline counts: {counts}. "
            f"Shared opportunity IDs are Work & Revenue fingerprints reused across Growth and Operations."
        )
        sources += ["opportunity_lifecycle", "customers_and_opportunities"]
    elif any(k in text for k in ("contract", "proposal", "handoff")):
        contracts = snapshot.get("contracts_and_proposals") or snapshot.get("contracts_and_deliveries") or []
        answer = (
            f"There are {len(contracts)} proposal/contract rows in the tenant snapshot. "
            "Contracts are never auto-approved by Central Intelligence."
        )
        sources += ["contracts_and_proposals"]
    elif any(k in text for k in ("approv", "decision", "pending")):
        pending = (snapshot.get("approval_center") or {}).get("pending") or []
        durable = (snapshot.get("approval_center") or {}).get("durable_owner_approvals") or []
        answer = (
            f"Pending proposal approvals: {len(pending)}. "
            f"Durable executive owner approvals on file: {len(durable)}. "
            "Mutations require JWT owner identity plus a durable approval record — not a client flag."
        )
        sources += ["approval_center"]
        if pending or durable:
            recommendations.append("Process pending approvals before fulfillment connect")
    elif any(k in text for k in ("revenue", "financial", "payment", "invoice", "stripe", "charge")):
        real = finance.get("real") or {}
        synth = finance.get("synthetic") or {}
        pending = finance.get("pending") or {}
        answer = (
            f"Real authorized revenue: ${real.get('authorized_total_usd', 0)}. "
            f"Pending (unconfirmed WR): ${pending.get('total_usd', 0)}. "
            f"Synthetic lane: ${synth.get('actual_charge_usd', 0)} "
            f"(customer_charged={synth.get('customer_charged')}). "
            "Lanes stay separated; Stripe is not modified by CI."
        )
        sources += ["financial_intelligence"]
    elif any(k in text for k in ("deliver", "deadline", "operations", "ops")):
        ops = ((snapshot.get("operations_and_deliveries") or {}).get("summary")
               or (snapshot.get("agent_activity") or {}).get("operations") or {})
        answer = (
            f"Operations delivery view: {ops}. "
            "Synthetic fulfillment is advisory with execution disabled. "
            "Delivery deadlines beyond available Ops task metadata are marked unavailable."
        )
        sources += ["operations_and_deliveries"]
        add_missing("delivery_deadlines")
    elif any(k in text for k in ("product", "registry", "readiness")):
        answer = (
            f"Product registry lists {registry.get('count')} products. "
            f"Connection matrix: {registry.get('by_connection')}. "
            "Unfinished products are not claimed operational."
        )
        sources += ["product_management.registry"]
    elif any(k in text for k in ("security", "pause", "emergency", "alert", "unauthorized")):
        answer = (
            f"Emergency pause={'ON' if security.get('emergency_paused') else 'OFF'}. "
            f"Identity proof={security.get('identity_proof')}. "
            f"Live email={security.get('live_email')}, Stripe charges={security.get('real_stripe_charges')}. "
            "Cross-tenant access and unauthorized communications/payments/contracts are blocked."
        )
        sources += ["security_and_emergency"]
        if security.get("emergency_paused"):
            recommendations.append("Resume Growth engine only after owner verification")
    elif any(k in text for k in ("growth", "mailbox", "catalog", "tender", "discovery")):
        catalog = (growth.get("commercial_service_catalog") or {})
        answer = (
            f"Growth catalog services: {catalog.get('count')}. "
            f"Daily cap configured={((growth.get('schedules') or {}).get('daily_cap_configured'))} "
            f"(max {((growth.get('schedules') or {}).get('daily_cap_max'))}). "
            f"Live email disabled. Mailbox readiness available={((growth.get('mailbox') or {}).get('available'))}."
        )
        sources += ["growth_readiness"]
    elif any(k in text for k in ("report", "analytic", "fail", "completed")):
        answer = (
            f"Executive report generated_at={reports.get('generated_at_utc')}. "
            f"Completed runs={(reports.get('completed_work') or {}).get('count')}, "
            f"failures={(reports.get('failures') or {}).get('count')}, "
            f"pending decisions={(reports.get('pending_decisions') or {}).get('count')}."
        )
        sources += ["executive_report"]
    elif any(k in text for k in ("recommend", "action", "next", "should")):
        if overview.get("pending_approvals"):
            recommendations.append("Clear pending proposal approvals")
        if security.get("emergency_paused"):
            recommendations.append("Investigate emergency pause before resuming agents")
        if not (health.get("verified_online") or []):
            recommendations.append("Verify agent storage/flags — no agents currently online")
        recommendations.append("Keep live email and Stripe live flags off until separately authorized")
        answer = "Recommended executive actions: " + "; ".join(recommendations)
        sources += ["executive_overview", "security_and_emergency", "approval_center"]
    elif any(k in text for k in ("master intelligence", "intelligence", "summary")):
        answer = (
            f"Master Intelligence summary: {master.get('summary') or 'unavailable'}. "
            f"Signals={master.get('signals')}."
        )
        sources += ["master_intelligence"]
    else:
        answer = (
            "Nova Master Intelligence can answer business performance, agent health, customers, "
            "contracts, opportunities, approvals, finance, deliveries, products, security, growth readiness, "
            "and recommended actions — grounded only in workspace records. "
            f"Verified online agents: {', '.join(overview.get('agents_verified_online') or []) or 'none'}."
        )
        sources += ["executive_overview", "assistant"]
        recommendations.append("Ask a specific topic such as approvals, revenue, or agent health")

    if missing:
        answer += " Missing/unavailable: " + ", ".join(missing) + "."

    return {
        "status": "answered",
        "assistant": "Nova",
        "organization_id": snapshot.get("organization_id"),
        "message": message,
        "answer": answer,
        "sources": sources,
        "missing_information": missing,
        "recommended_actions": recommendations,
        "trust_label": "WORKSPACE_STATE",
        "paid_model": False,
        "read_only": True,
        "charge": False,
        "live_email": False,
        "is_synthetic_context": True,
        "accurate_to_snapshot": True,
    }
