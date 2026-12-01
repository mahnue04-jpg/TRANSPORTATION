"""Master Intelligence assistant grounded in workspace records. No paid providers."""

from __future__ import annotations

from typing import Any


def _money(value: Any) -> str:
    try:
        return f"${float(value):,.2f}"
    except Exception:
        return "unavailable"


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
    customers = snapshot.get("customers_and_opportunities") or []
    contracts = snapshot.get("contracts_and_proposals") or snapshot.get("contracts_and_deliveries") or []
    research = snapshot.get("opportunity_research_history") or {}
    auth_totals = research.get("authoritative_totals") or {}
    sources: list[str] = ["workspace_snapshot"]
    missing: list[str] = []
    recommendations: list[str] = []
    text_raw = (message or "").strip()
    welcome_tokens = {"", "hi", "hello", "hey", "welcome", "good morning", "good afternoon", "good evening"}
    if text_raw.lower() in welcome_tokens:
        return {
            "status": "answered",
            "assistant": "Nova",
            "organization_id": snapshot.get("organization_id"),
            "message": message,
            "answer": (
                "Welcome. You are signed in to the Master Workspace. "
                f"Latest research: {auth_totals.get('raw_evaluations_last_cycle') or 0} listings evaluated in the "
                f"last cycle; {auth_totals.get('unique_opportunities') or 0} unique opportunities on file; "
                f"{auth_totals.get('verified_eligible_contracts') or 0} verified eligible contracts awaiting owner review. "
                "Ask about opportunities, agents, revenue, reports, or mailbox readiness."
            ),
            "sources": ["opportunity_research_history", "executive_overview"],
            "missing_information": [],
            "recommended_actions": [
                "Review verified eligible contracts in Opportunity research history",
                "Keep live email and automatic applications disabled",
            ],
            "trust_label": "WORKSPACE_STATE",
            "paid_model": False,
            "read_only": True,
            "charge": False,
            "live_email": False,
            "is_synthetic_context": False,
            "accurate_to_snapshot": True,
            "welcome": True,
        }

    def add_missing(*labels: str) -> None:
        for label in labels:
            if label and label not in missing:
                missing.append(label)

    for item in finance.get("unavailable") or []:
        add_missing(str(item))
    if (finance.get("period_summaries") or {}).get("available") is False:
        add_missing("period revenue summaries")
    if (finance.get("estimates") or {}).get("available") is False:
        add_missing("financial estimates")
    if not lifecycle.get("available"):
        add_missing("full opportunity lifecycle history")

    agents = health.get("agents") or []
    agent_lines = []
    for agent in agents:
        name = agent.get("display_name") or agent.get("id")
        state = agent.get("state") or "unknown"
        summary = agent.get("executive_summary") or ""
        agent_lines.append(f"{name}: {state}" + (f" — {summary}" if summary else ""))

    answer: str
    if any(k in text for k in ("performance", "business", "kpi", "overview", "how are we")):
        answer = (
            f"Business overview: last cycle evaluated {overview.get('raw_evaluations_last_cycle') or auth_totals.get('raw_evaluations_last_cycle') or 0} listings; "
            f"{overview.get('unique_opportunities') or auth_totals.get('unique_opportunities') or 0} unique opportunities; "
            f"{overview.get('verified_eligible_contracts') or auth_totals.get('verified_eligible_contracts') or 0} verified eligible contracts; "
            f"{overview.get('actual_customers') or 0} actual customers. "
            f"Pending approvals: {overview.get('pending_approvals', 0)}. "
            f"Authorized revenue on record: {_money(overview.get('real_authorized_revenue_usd', 0))}. "
            f"Pending unconfirmed Work & Revenue: {_money(overview.get('pending_unconfirmed_usd') or (finance.get('pending') or {}).get('total_usd') or 0)}. "
            f"Simulation lane remains {_money(overview.get('synthetic_revenue_usd', 0))} and is not customer billing. "
            f"Emergency pause is {'active' if overview.get('emergency_paused') else 'off'}."
        )
        sources += ["executive_overview", "financial_intelligence", "opportunity_research_history"]
        if overview.get("pending_approvals"):
            recommendations.append("Review the Approval Center for decisions waiting on you")
    elif any(k in text for k in ("agent", "health", "online", "verified", "degraded", "offline", "status")):
        answer = (
            "Agent status uses verified service evidence only — idle is not treated as unhealthy. "
            + (" ".join(agent_lines) if agent_lines else "No agent evidence is available yet.")
        )
        sources += ["agent_activity.health"]
    elif any(k in text for k in ("customer", "relationship", "prospect", "opportunit", "pipeline", "qualified", "rejected")):
        filters = research.get("filters") or {}
        eligible = research.get("verified_eligible_items") or []
        names = ", ".join(
            f"{row.get('company_or_organization')} ({row.get('opportunity_title')})"
            for row in eligible[:5]
        )
        answer = (
            f"Research history: {auth_totals.get('unique_opportunities') or research.get('total_evaluated') or 0} unique opportunities "
            f"({filters.get('qualified') or 0} qualified, {filters.get('rejected') or 0} rejected, "
            f"{filters.get('pending_review') or 0} pending, {filters.get('expired') or 0} expired). "
            f"Last cycle raw evaluations: {auth_totals.get('raw_evaluations_last_cycle') or 'unavailable'}. "
            f"Verified eligible contracts within the daily cap: {auth_totals.get('verified_eligible_contracts') or 0}"
            + (f" — examples: {names}." if names else ".")
            + f" Actual customers: {auth_totals.get('actual_customers') or 0}. "
            "Qualified research candidates are for owner review and are not customers or awarded contracts."
        )
        sources += ["opportunity_research_history", "sales_pipeline", "customers_and_opportunities"]
        if eligible:
            recommendations.append("Inspect verified eligible contracts and official source links before any application")
    elif any(k in text for k in ("contract", "proposal", "handoff", "signed", "kentucky", "worcester", "editorial", "technology assessment", "execution intelligence")):
        unsigned = [c for c in contracts if not c.get("signed")]
        cex = snapshot.get("contract_execution_intelligence") or {}
        candidates = cex.get("candidates") or []
        demo_lines = []
        for row in candidates[:4]:
            demo_lines.append(
                f"{row.get('title')}: score before {row.get('capability_score_before')} → after {row.get('capability_score_after')}; "
                f"delivery readiness {row.get('delivery_readiness')}; artifacts {len(row.get('artifacts') or [])}."
            )
        answer = (
            f"There are {len(contracts)} proposal or contract records. "
            f"{len(unsigned)} are not signed contracts. "
            "Central Intelligence never auto-signs agreements. "
            + (
                "Contract Execution Intelligence demonstration packages: " + " ".join(demo_lines)
                if demo_lines
                else "Contract Execution demonstration packages are not loaded yet."
            )
            + " Live tender submission and contract acceptance remain disabled. Demonstration samples are not client projects."
        )
        sources += ["contracts_and_proposals", "contract_execution_intelligence"]
    elif any(k in text for k in ("approv", "decision", "pending")):
        pending = (snapshot.get("approval_center") or {}).get("pending") or []
        durable = (snapshot.get("approval_center") or {}).get("durable_owner_approvals") or []
        answer = (
            f"You have {len(pending)} proposal decision(s) waiting and "
            f"{len(durable)} durable executive approval record(s) on file. "
            "Sensitive actions still require your authenticated executive identity plus a durable approval."
        )
        sources += ["approval_center"]
        if pending:
            recommendations.append("Clear pending proposal decisions in Approval Center")
    elif any(k in text for k in ("revenue", "financial", "payment", "invoice", "stripe", "charge", "money")):
        real = finance.get("real") or {}
        synth = finance.get("synthetic") or {}
        pending = finance.get("pending") or {}
        answer = (
            f"Authorized actual revenue on record is {_money(real.get('authorized_total_usd', 0))}. "
            f"Pending unconfirmed Work & Revenue is {_money(pending.get('total_usd', 0))}. "
            f"The simulation lane shows {_money(synth.get('actual_charge_usd', 0))} and does not bill customers. "
            "Missing financial rollups are identified as unavailable — not presented as zero."
        )
        sources += ["financial_intelligence"]
    elif any(k in text for k in ("deliver", "deadline", "operations", "ops", "fulfill")):
        ops = (snapshot.get("operations_and_deliveries") or {}).get("summary") or {}
        answer = (
            "Operations commercial readiness is tracked separately from autonomous execution. "
            f"Assigned delivery items visible here: {ops.get('assigned_from_lifecycle', 0)}. "
            "Autonomous execution remains disabled, and production synthetic fulfillment stays off until separately authorized."
        )
        sources += ["operations_and_deliveries"]
        add_missing("delivery deadlines beyond available Operations records")
    elif any(k in text for k in ("product", "registry", "catalog")):
        answer = (
            f"The product registry lists {registry.get('count', 0)} AMICOR surfaces. "
            "Commercial, internal, preview, and future items are separated. "
            "Incomplete products are not claimed as operational."
        )
        sources += ["product_management.registry"]
    elif any(k in text for k in ("security", "pause", "emergency", "alert", "unauthorized")):
        answer = (
            f"Emergency pause is {'active' if security.get('emergency_paused') else 'off'}. "
            "Live email and real customer charges remain blocked. "
            "Cross-tenant access and unauthorized communications, payments, and contracts are denied."
        )
        sources += ["security_and_emergency"]
        if security.get("emergency_paused"):
            recommendations.append("Confirm why Growth is paused before resuming")
    elif any(k in text for k in ("mailbox", "email", "inbox", "correspondence")):
        mailbox = snapshot.get("mailbox_operations") or {}
        answer = (
            (mailbox.get("executive_summary") or "Mailbox readiness is unavailable.")
            + " External email is not sent from this workspace until the owner authorizes it."
        )
        sources += ["mailbox_operations"]
        missing += ["live mailbox traffic"] if not mailbox.get("authorized_inbox") else []
    elif any(
        k in text
        for k in (
            "marketing",
            "social",
            "metricool",
            "campaign",
            "instagram",
            "facebook",
            "tiktok",
            "linkedin",
            "pinterest",
            "youtube",
            "analytics",
            "search console",
            "google drive",
            "customer acquisition",
            "content calendar",
        )
    ):
        mkt = snapshot.get("marketing_and_customer_acquisition") or {}
        health = mkt.get("connector_health") or {}
        leads = mkt.get("qualified_leads") or {}
        answer = (
            (mkt.get("executive_summary") or "Marketing and Customer Acquisition intelligence is unavailable.")
            + f" Connectors audited: {health.get('audited_count') or 0}; "
            f"hosted-ready: {health.get('hosted_runtime_ready_count') or 0}. "
            f"Metricool integrated: {'yes' if health.get('metricool_integrated') else 'no'}. "
            f"Qualified research leads surfaced: {leads.get('qualified_lead_count') or 0}. "
            "Publishing, live email, and fabricated traffic metrics stay off. "
            f"Next scheduled marketing sync: {mkt.get('next_scheduled_operation') or 'unavailable'}."
        )
        sources += ["marketing_and_customer_acquisition"]
        for label in mkt.get("unavailable_metrics") or []:
            add_missing(str(label))
        recommendations.append("Review Marketing and Customer Acquisition for missing credentials before authorizing publish")
    elif any(k in text for k in ("growth", "tender", "discovery", "work & revenue", "work and revenue")):
        catalog = growth.get("commercial_service_catalog") or {}
        dash = ((snapshot.get("agent_activity") or {}).get("dashboards") or {}).get("by_id") or {}
        growth_detail = dash.get("growth_engine") or {}
        wr_detail = dash.get("work_revenue") or {}
        answer = (
            f"Growth status: {growth_detail.get('operational_status') or 'unavailable'} — "
            f"{growth_detail.get('current_task') or 'no current task recorded'}. "
            f"Work & Revenue status: {wr_detail.get('operational_status') or 'unavailable'} — "
            f"{wr_detail.get('current_task') or 'no current task recorded'}. "
            f"Growth is configured against {catalog.get('count', 0)} commercial service categories. "
            "Automatic applications and live outbound email stay off."
        )
        sources += ["agent_activity.dashboards", "growth_readiness"]
    elif any(k in text for k in ("report", "analytic", "week", "month", "daily")):
        completed = (reports.get("completed_work") or {}).get("count")
        failures = (reports.get("failures") or {}).get("count")
        pending_decisions = (reports.get("pending_decisions") or {}).get("count")
        auto = snapshot.get("automatic_reports") or reports.get("automatic_reports") or {}
        daily = ((auto.get("reports") or {}).get("daily") or {})
        answer = (
            f"Latest executive report time: {reports.get('generated_at_utc') or 'unavailable'}. "
            f"Completed Growth runs on record: {completed if completed is not None else 'unavailable'}. "
            f"Problems recorded: {failures if failures is not None else 'unavailable'}. "
            f"Pending decisions: {pending_decisions if pending_decisions is not None else 'unavailable'}. "
            + (f" Daily agent report: {daily.get('summary')}" if daily.get("summary") else "")
        )
        sources += ["executive_report", "automatic_reports"]
    elif any(k in text for k in ("recommend", "action", "next", "should")):
        if overview.get("pending_approvals"):
            recommendations.append("Clear pending proposal approvals")
        if security.get("emergency_paused"):
            recommendations.append("Investigate the emergency pause before resuming Growth")
        if not customers:
            recommendations.append("Expect an empty opportunity list until Growth produces qualified work")
        recommendations.append("Keep live email and Stripe live flags off until separately authorized")
        answer = "Recommended next actions: " + "; ".join(recommendations) + "."
        sources += ["executive_overview", "security_and_emergency", "approval_center"]
    elif any(k in text for k in ("master intelligence", "intelligence", "summary", "insight")):
        insights = master.get("insights") or []
        alerts = master.get("alerts") or []
        answer = (
            (master.get("executive_summary") or master.get("summary") or "No Master Intelligence summary is available.")
            + ((" Insights: " + " ".join(insights)) if insights else "")
            + ((" Alerts: " + " ".join(alerts)) if alerts else "")
        )
        sources += ["master_intelligence"]
    else:
        answer = (
            "I can explain business status, agent activity, revenue, opportunities, contracts, "
            "approvals, deliveries, products, and security using only your workspace records. "
            "Ask about a specific topic for a focused answer."
        )
        sources += ["assistant"]
        recommendations.append("Try asking about revenue, agents, opportunities, or pending approvals")

    if missing:
        answer += " Unavailable information: " + ", ".join(missing) + "."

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
        "is_synthetic_context": False,
        "accurate_to_snapshot": True,
    }
