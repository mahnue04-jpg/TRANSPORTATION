"""Nova Central Intelligence — Master Workspace data plane (issue #542)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.auth import UserContext
from app.core.nova.central_intelligence.agent_ops import agent_activity_dashboards
from app.core.nova.central_intelligence.assistant import assistant_answer
from app.core.nova.central_intelligence.auto_reports import build_automatic_reports
from app.core.nova.central_intelligence.flags import (
    central_intelligence_enabled,
    synthetic_fulfillment_enabled,
)
from app.core.nova.central_intelligence.fulfillment import (
    connect_owner_approved_fulfillment,
    ops_tables_ready,
    persistent_opportunity_state,
    rehearsal_synthetic_record,
)
from app.core.nova.central_intelligence.growth_readiness import growth_business_development_readiness
from app.core.nova.central_intelligence.health import verify_agent_health
from app.core.nova.central_intelligence.lifecycle import build_lifecycle, sales_pipeline
from app.core.nova.central_intelligence.mailbox_ops import business_mailbox_status
from app.core.nova.central_intelligence.opportunity_research import opportunity_research_history
from app.core.nova.central_intelligence.product_registry import (
    product_connection_matrix,
    product_registry_snapshot,
)
from app.core.nova.central_intelligence.reports import executive_report
from app.core.nova.central_intelligence.revenue import financial_intelligence
from app.core.nova.central_intelligence.security import (
    authorize_mutation,
    grant_owner_approval,
    list_owner_approvals,
    security_snapshot,
)
from app.core.nova.central_intelligence.wr_discovery_cycle import run_work_revenue_discovery_cycle
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_central_intelligence import coordination_status
from app.core.nova.growth_agent.flags import live_flags as growth_live_flags
from app.core.nova.growth_agent.models import GaAuditEvent, GaEngineProposal, GaEngineProspect


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat()
    return value.astimezone(timezone.utc).isoformat()


class CentralIntelligenceService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.engine = GrowthEngine(db)

    def workspace_snapshot(self, organization_id: str, *, actor_user_id: str | None) -> dict[str, Any]:
        settings = None
        emergency_paused = False
        try:
            settings = self.engine.settings_for(organization_id)
            emergency_paused = bool(settings.emergency_paused)
        except Exception:
            settings = None

        prospects = (
            self.db.query(GaEngineProspect)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineProspect.created_at.desc())
            .limit(40)
            .all()
        ) if inspect(self.db.get_bind()).has_table("nova_ga_engine_prospects") else []

        proposals = (
            self.db.query(GaEngineProposal)
            .filter_by(organization_id=organization_id)
            .order_by(GaEngineProposal.created_at.desc())
            .limit(40)
            .all()
        ) if inspect(self.db.get_bind()).has_table("nova_ga_engine_proposals") else []

        audits = (
            self.db.query(GaAuditEvent)
            .filter_by(organization_id=organization_id)
            .order_by(GaAuditEvent.created_at.desc())
            .limit(30)
            .all()
        ) if inspect(self.db.get_bind()).has_table("nova_ga_audit_events") else []

        synthetic = [p for p in prospects if p.is_synthetic]
        production_like = [p for p in prospects if not p.is_synthetic]
        pending_approvals = [
            {
                "kind": "proposal",
                "id": row.id,
                "prospect_id": row.prospect_id,
                "status": row.status,
                "handoff_status": row.handoff_status,
                "price_approved": row.price_approved,
                "charge": row.charge,
            }
            for row in proposals
            if row.status == "owner_approval_required" or row.handoff_status in {
                "not_requested",
                "operations_fulfillment_prepared",
            }
        ]

        health = verify_agent_health(self.db, organization_id)
        finance = financial_intelligence(self.db, organization_id, proposals=proposals)
        registry = product_registry_snapshot(db=self.db, organization_id=organization_id)
        foundation = coordination_status()
        rehearsal = rehearsal_synthetic_record(organization_id=organization_id)
        lifecycle = build_lifecycle(self.db, organization_id)
        pipeline = sales_pipeline(lifecycle)
        report = executive_report(self.db, organization_id)
        growth = growth_business_development_readiness(self.db, organization_id)
        security = security_snapshot(self.db, organization_id, actor_user_id=actor_user_id)
        durable_approvals = list_owner_approvals(self.db, organization_id, limit=30)
        agent_dashboards = agent_activity_dashboards(self.db, organization_id)
        opportunity_research = opportunity_research_history(self.db, organization_id)
        mailbox = business_mailbox_status(probe=False)
        automatic_reports = build_automatic_reports(self.db, organization_id, persist=True)
        # Evaluate discovery against fixtures/candidates without live fetch or auto-submit.
        wr_discovery = run_work_revenue_discovery_cycle(
            self.db,
            organization_id,
            candidates=None,
            actor_user_id=actor_user_id,
            persist_audit=False,
        )

        persistence = []
        for prospect in prospects[:8]:
            persistence.append(
                persistent_opportunity_state(
                    self.db,
                    organization_id=organization_id,
                    company_name=prospect.company_name,
                    opportunity_title=prospect.title,
                    source_url=prospect.source_url or "",
                )
            )

        prospect_by_id = {p.id: p for p in prospects}
        customers = [
            {
                "id": p.id,
                "company_name": p.company_name,
                "title": p.title,
                "service_requirement": p.title,
                "status": p.status,
                "qualification_status": p.status,
                "score": p.score,
                "fit_reason": p.fit_reason,
                "location": p.location,
                "deadline": None,
                "deadline_available": False,
                "compensation": None,
                "compensation_available": False,
                "next_step": (
                    "Owner approval required before proposal pricing"
                    if p.status in {"qualified", "owner_approval_required"}
                    else (
                        "Continue qualification review"
                        if p.status in {"discovered", "researching"}
                        else "Monitor progress"
                    )
                ),
                "record_kind": "simulated" if p.is_synthetic else "actual",
                "is_synthetic": p.is_synthetic,
                "opportunity_id": p.fingerprint,
                "work_result": p.work_result,
                "source_url": p.source_url,
                "source_name": p.source_name,
            }
            for p in prospects
        ]
        contracts = [
            {
                "proposal_id": row.id,
                "prospect_id": row.prospect_id,
                "company_name": (
                    prospect_by_id[row.prospect_id].company_name
                    if row.prospect_id in prospect_by_id
                    else None
                ),
                "summary": row.summary,
                "status": row.status,
                "handoff_status": row.handoff_status,
                "price_approved": row.price_approved,
                "amount_usd": None,
                "amount_available": False,
                "deadline": None,
                "deadline_available": False,
                "signed": False,
                "owner_decision_required": row.status == "owner_approval_required" or not row.price_approved,
                "charge": row.charge,
                "record_kind": (
                    "simulated"
                    if row.prospect_id in prospect_by_id and prospect_by_id[row.prospect_id].is_synthetic
                    else "actual"
                ),
                "created_at": _iso(row.created_at),
            }
            for row in proposals
        ]
        ops_deliveries = {
            "summary": {
                "tables_ready": ops_tables_ready(self.db),
                "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
                "advisory_only": True,
                "execution_disabled": True,
                "assigned_from_lifecycle": sum(
                    1 for row in (lifecycle.get("opportunities") or [])
                    if row.get("ops_task_id")
                ),
            },
            "items": [
                {
                    "opportunity_id": row.get("opportunity_id"),
                    "ops_task_id": row.get("ops_task_id"),
                    "stage": row.get("stage"),
                    "is_synthetic": row.get("is_synthetic"),
                }
                for row in (lifecycle.get("opportunities") or [])
                if row.get("ops_task_id")
            ],
        }

        insights: list[str] = []
        alerts: list[str] = []
        next_actions: list[str] = []
        if emergency_paused:
            alerts.append("Emergency pause is active for Growth on this account.")
            next_actions.append("Review Security & Emergency before resuming Growth activity.")
        if pending_approvals:
            insights.append(f"{len(pending_approvals)} proposal decision(s) need owner attention.")
            next_actions.append("Open Approval Center and clear pending decisions.")
        if not customers:
            insights.append("No customer opportunities are recorded for this account yet.")
        else:
            insights.append(
                f"{len(customers)} opportunity record(s) are visible "
                f"({len(synthetic)} simulated / {len(production_like)} actual)."
            )
        insights.append(
            f"{health.get('verified_online_count', 0)} agent service(s) currently online; "
            "idle services are not treated as degraded."
        )
        if (finance.get("period_summaries") or {}).get("available") is False:
            insights.append("Period revenue rollups are unavailable and are not shown as zero.")
        next_actions.append("Keep live email and customer charges disabled until separately authorized.")
        master_intelligence = {
            "summary": (
                f"{health.get('verified_online_count', 0)} agents online; "
                f"{len(customers)} opportunities; "
                f"{len(pending_approvals)} proposal approvals pending; "
                f"authorized revenue ${finance['real']['authorized_total_usd']} "
                f"(simulation lane ${finance['synthetic']['actual_charge_usd']})"
            ),
            "executive_summary": (
                "Central Intelligence is coordinating Growth, Work & Revenue, and Operations "
                "in private read-only mode. Live customer messaging and charges remain off."
            ),
            "insights": insights,
            "alerts": alerts,
            "recommended_next_actions": next_actions,
            "signals": {
                "emergency_paused": emergency_paused,
                "pipeline_available": lifecycle.get("available"),
                "finance_lanes_separated": finance.get("lanes_separated"),
                "growth_catalog_count": (growth.get("commercial_service_catalog") or {}).get("count"),
            },
            "fabricated": False,
        }

        system_settings = {
            "central_intelligence_enabled": central_intelligence_enabled(),
            "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
            "dashboard_mode": "read_only",
            "identity_proof": "server_side_jwt_owner_role_and_organization",
            "client_approval_flag_trusted": False,
            "fixed_authorization_header_trusted": False,
            "live_email": False,
            "charge": False,
            "enterprise_issue_593": "deferred",
            "growth_controls": dict(settings.controls_json or {}) if settings else {},
            "daily_cap": getattr(settings, "daily_cap", None) if settings else None,
            "spending_limit_usd": float(getattr(settings, "spending_limit_usd", 0) or 0) if settings else 0,
            "mailbox": {
                "configured": mailbox.get("configured"),
                "authorized_send": mailbox.get("authorized_send"),
                "authorized_inbox": mailbox.get("authorized_inbox"),
                "healthcare_gmail_overlap_risk": mailbox.get("healthcare_gmail_overlap_risk"),
            },
            "schedules": {
                "growth_schedule_enabled": growth_live_flags().get("ENGINE_SCHEDULE_ENABLED"),
                "two_hour_monitor_and_follow_up": True,
                "browser_independent": True,
            },
        }

        return {
            "title": "Nova Central Intelligence — Master Workspace",
            "issue": "542",
            "related_issue": "592",
            "enterprise_issue_593": "deferred",
            "organization_id": organization_id,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "dashboard_mode": "read_only",
            "privacy": {
                "customer_pii_redacted": True,
                "record_labels": ["actual", "simulated"],
                "note": "Simulated rows are labeled. Production customer records stay tenant-scoped.",
            },
            "products_independent": {
                "growth_engine": True,
                "work_revenue": True,
                "operations_agent": True,
                "central_intelligence": central_intelligence_enabled(),
                "registry_count": registry["count"],
            },
            "executive_overview": {
                "agents_verified_online": health["verified_online"],
                "agents_verified_online_count": health["verified_online_count"],
                "agents_not_verified": health["not_verified"],
                "agent_state_counts": health.get("state_counts"),
                "assumed_online": False,
                "emergency_paused": emergency_paused,
                "growth_prospects": len(prospects),
                "synthetic_prospects": len(synthetic),
                "actual_prospects": len(production_like),
                "work_revenue_opportunities": next(
                    (
                        item.get("opportunity_count")
                        for item in health["agents"]
                        if item["id"] == "work_revenue"
                    ),
                    "unavailable",
                ),
                "pending_approvals": len(pending_approvals),
                "ops_tables_ready": ops_tables_ready(self.db),
                "live_email": False,
                "charge": False,
                "spending_limit_usd": float(getattr(settings, "spending_limit_usd", 0) or 0) if settings else 0,
                "real_authorized_revenue_usd": finance["real"]["authorized_total_usd"],
                "synthetic_revenue_usd": finance["synthetic"]["actual_charge_usd"],
            },
            "master_intelligence": master_intelligence,
            "agent_activity": {
                "health": health,
                "dashboards": agent_dashboards,
                "growth": {
                    "controls": dict(settings.controls_json or {}) if settings else {},
                    "schedule_enabled": growth_live_flags().get("ENGINE_SCHEDULE_ENABLED"),
                    "outreach_live": False,
                    "detail": (agent_dashboards.get("by_id") or {}).get("growth_engine"),
                },
                "work_revenue": {
                    "duplicate_prevention": "fingerprint_shared_opportunity_id",
                    "discovery_cycle": wr_discovery,
                    "detail": (agent_dashboards.get("by_id") or {}).get("work_revenue"),
                },
                "operations": {
                    "tables_ready": ops_tables_ready(self.db),
                    "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
                    "advisory_only": True,
                    "execution_disabled": True,
                    "detail": (agent_dashboards.get("by_id") or {}).get("operations_agent"),
                },
                "scheduling_reliability": agent_dashboards.get("scheduling_reliability"),
            },
            "opportunity_research_history": opportunity_research,
            "mailbox_operations": mailbox,
            "customers_and_opportunities": customers,
            "sales_pipeline": pipeline,
            "opportunity_lifecycle": lifecycle,
            "shared_opportunity_persistence": persistence,
            "contracts_and_proposals": contracts,
            "contracts_and_deliveries": contracts,
            "operations_and_deliveries": ops_deliveries,
            "financial_intelligence": finance,
            "product_management": {
                "foundation": foundation,
                "registry": registry,
                "connection_matrix": product_connection_matrix(self.db),
                "independent_entry_points": {
                    item["id"]: item.get("path")
                    for item in registry["products"]
                    if item.get("path")
                },
            },
            "approval_center": {
                "pending": pending_approvals,
                "durable_owner_approvals": durable_approvals,
                "requires_owner": True,
                "requires_durable_server_side_approval": True,
                "client_flag_trusted": False,
                "fixed_header_trusted": False,
                "synthetic_fulfillment_gate": synthetic_fulfillment_enabled(),
                "dashboard_mutations": False,
            },
            "security_and_emergency": security,
            "reports_and_analytics": {
                **report,
                "automatic_reports": automatic_reports,
                "business_language": True,
            },
            "executive_report": report,
            "automatic_reports": automatic_reports,
            "growth_readiness": growth,
            "system_settings": system_settings,
            "assistant": {
                "name": "Nova",
                "mode": "master_intelligence",
                "paid_model": False,
                "read_only": True,
                "hint": "Ask about performance, health, customers, contracts, approvals, finance, products, security, or recommended actions.",
            },
            "rehearsal_template": rehearsal,
            "recent_audits": [
                {
                    "action": row.action,
                    "entity_type": row.entity_type,
                    "entity_id": row.entity_id,
                    "summary": row.summary,
                    "created_at": _iso(row.created_at),
                }
                for row in audits
                if "central_intelligence" in (row.action or "")
                or "operations_fulfillment" in (row.action or "")
                or (row.action or "").startswith("engine.")
            ][:12],
            "charge": False,
            "live_email": False,
        }

    def grant_approval(
        self,
        organization_id: str,
        *,
        actor: UserContext,
        prospect_id: str,
        purpose: str = "synthetic_fulfillment",
    ) -> dict[str, Any]:
        return grant_owner_approval(
            self.db,
            organization_id=organization_id,
            actor=actor,
            prospect_id=prospect_id,
            purpose=purpose,
        )

    def connect_fulfillment(
        self,
        organization_id: str,
        *,
        prospect_id: str,
        actor: UserContext,
        client_owner_approved: bool | None = None,
    ) -> dict[str, Any]:
        approval = authorize_mutation(
            self.db,
            user=actor,
            organization_id=organization_id,
            prospect_id=prospect_id,
            purpose="synthetic_fulfillment",
            client_owner_approved=client_owner_approved,
        )
        result = connect_owner_approved_fulfillment(
            self.db,
            organization_id=organization_id,
            prospect_id=prospect_id,
            actor_user_id=actor.user_id,
            owner_approved=True,
        )
        result["authorization"] = {
            "approval_id": approval.get("approval_id"),
            "purpose": approval.get("purpose") or "synthetic_fulfillment",
            "identity": "persistent_executive_owner_email_plus_jwt",
            "client_flag_trusted": False,
            "approval_consumed_atomically": True,
        }
        return result

    def assistant_reply(
        self,
        organization_id: str,
        *,
        message: str,
        actor_user_id: str | None,
    ) -> dict[str, Any]:
        snapshot = self.workspace_snapshot(organization_id, actor_user_id=actor_user_id)
        return assistant_answer(snapshot, message)
