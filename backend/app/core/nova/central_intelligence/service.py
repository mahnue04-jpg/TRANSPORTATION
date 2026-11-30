"""Nova Central Intelligence — Master Workspace data plane (issue #542)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.central_intelligence.flags import (
    central_intelligence_enabled,
    synthetic_fulfillment_enabled,
)
from app.core.nova.central_intelligence.fulfillment import (
    connect_owner_approved_fulfillment,
    ops_tables_ready,
    rehearsal_synthetic_record,
    revenue_reconciliation,
)
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_central_intelligence import (
    SURFACES,
    coordination_status,
)
from app.core.nova.growth_agent.flags import live_flags as growth_live_flags
from app.core.nova.growth_agent.models import (
    GaAuditEvent,
    GaEngineProposal,
    GaEngineProspect,
)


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

        wr_count = 0
        if inspect(self.db.get_bind()).has_table("nova_work_opportunities"):
            from app.core.nova.work_revenue.models import NovaWorkOpportunity

            wr_count = (
                self.db.query(NovaWorkOpportunity)
                .filter(NovaWorkOpportunity.organization_id == organization_id)
                .count()
            )

        ops_ready = ops_tables_ready(self.db)
        foundation = coordination_status()
        rehearsal = rehearsal_synthetic_record(organization_id=organization_id)

        return {
            "title": "Nova Central Intelligence — Master Workspace",
            "issue": "542",
            "enterprise_issue_593": "deferred",
            "organization_id": organization_id,
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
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
            },
            "executive_overview": {
                "agents_online": list(SURFACES),
                "emergency_paused": emergency_paused,
                "growth_prospects": len(prospects),
                "synthetic_prospects": len(synthetic),
                "actual_prospects": len(production_like),
                "work_revenue_opportunities": wr_count,
                "pending_approvals": len(pending_approvals),
                "ops_tables_ready": ops_ready,
                "live_email": False,
                "charge": False,
                "spending_limit_usd": float(getattr(settings, "spending_limit_usd", 0) or 0) if settings else 0,
            },
            "agent_activity": {
                "growth": {
                    "controls": dict(settings.controls_json or {}) if settings else {},
                    "schedule_enabled": growth_live_flags().get("ENGINE_SCHEDULE_ENABLED"),
                    "outreach_live": False,
                },
                "work_revenue": {
                    "opportunities": wr_count,
                    "duplicate_prevention": "fingerprint_shared_opportunity_id",
                },
                "operations": {
                    "tables_ready": ops_ready,
                    "synthetic_fulfillment_enabled": synthetic_fulfillment_enabled(),
                    "advisory_only": True,
                    "execution_disabled": True,
                },
            },
            "customers_and_opportunities": [
                {
                    "id": p.id,
                    "company_name": p.company_name,
                    "title": p.title,
                    "status": p.status,
                    "score": p.score,
                    "record_kind": "simulated" if p.is_synthetic else "actual",
                    "is_synthetic": p.is_synthetic,
                    "opportunity_id": p.fingerprint,
                    "work_result": p.work_result,
                    "source_url": p.source_url,
                }
                for p in prospects
            ],
            "contracts_and_deliveries": [
                {
                    "proposal_id": row.id,
                    "prospect_id": row.prospect_id,
                    "status": row.status,
                    "handoff_status": row.handoff_status,
                    "price_approved": row.price_approved,
                    "charge": row.charge,
                    "created_at": _iso(row.created_at),
                }
                for row in proposals
            ],
            "financial_intelligence": {
                **revenue_reconciliation(is_synthetic=True),
                "open_proposals": len(proposals),
                "price_approved_count": sum(1 for row in proposals if row.price_approved),
                "stripe_live_enabled": False,
            },
            "product_management": {
                "surfaces": list(SURFACES),
                "foundation": foundation,
                "independent_entry_points": {
                    "growth": "/nova/growth/owner",
                    "work_revenue": "/nova/work",
                    "operations": "/nova/operations",
                    "central_intelligence": "/nova/central-intelligence",
                },
            },
            "approval_center": {
                "pending": pending_approvals,
                "requires_owner": True,
                "synthetic_fulfillment_gate": synthetic_fulfillment_enabled(),
            },
            "security_and_emergency": {
                "emergency_paused": emergency_paused,
                "live_email": False,
                "real_email_send": False,
                "real_stripe_charges": False,
                "tenant_isolation": True,
                "actor_user_id_present": bool(actor_user_id),
            },
            "assistant": {
                "name": "Nova",
                "mode": "conversational_workspace_guide",
                "paid_model": False,
                "hint": "Ask about approvals, pause state, shared opportunity IDs, or synthetic fulfillment.",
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
                or row.action.startswith("engine.")
            ][:12],
            "charge": False,
            "live_email": False,
        }

    def connect_fulfillment(
        self,
        organization_id: str,
        *,
        prospect_id: str,
        actor_user_id: str,
        owner_approved: bool,
    ) -> dict[str, Any]:
        return connect_owner_approved_fulfillment(
            self.db,
            organization_id=organization_id,
            prospect_id=prospect_id,
            actor_user_id=actor_user_id,
            owner_approved=owner_approved,
        )

    def assistant_reply(
        self,
        organization_id: str,
        *,
        message: str,
        actor_user_id: str | None,
    ) -> dict[str, Any]:
        snapshot = self.workspace_snapshot(organization_id, actor_user_id=actor_user_id)
        text = (message or "").strip().lower()
        overview = snapshot["executive_overview"]
        if "pause" in text or "emergency" in text:
            answer = (
                f"Emergency pause is {'ON' if overview['emergency_paused'] else 'OFF'} "
                f"for this tenant. Security controls keep live email and Stripe charges off."
            )
        elif "approv" in text:
            answer = (
                f"Approval center has {overview['pending_approvals']} pending item(s). "
                "Owner approval is required before Operations fulfillment."
            )
        elif "opportunit" in text or "shared" in text or "fingerprint" in text:
            answer = (
                "Shared opportunity identifiers use the Work & Revenue fingerprint. "
                "Growth and Operations reuse that ID for duplicate prevention."
            )
        elif "revenue" in text or "charge" in text or "stripe" in text:
            fin = snapshot["financial_intelligence"]
            answer = (
                f"Revenue reconciliation for synthetic work is "
                f"${fin['actual_charge_usd']} charged (expected ${fin['expected_charge_usd']}). "
                "Customers are not billed from Central Intelligence."
            )
        elif "synthetic" in text or "simulat" in text:
            answer = (
                f"There are {overview['synthetic_prospects']} simulated and "
                f"{overview['actual_prospects']} actual opportunity rows visible. "
                "Labels keep production activity distinct from rehearsals."
            )
        else:
            answer = (
                "Nova Central Intelligence coordinates Growth, Work & Revenue, and Operations. "
                f"Agents online: {', '.join(overview['agents_online'])}. "
                "Ask about pause, approvals, shared IDs, revenue, or synthetic records."
            )
        return {
            "status": "answered",
            "assistant": "Nova",
            "organization_id": organization_id,
            "message": message,
            "answer": answer,
            "trust_label": "WORKSPACE_STATE",
            "paid_model": False,
            "charge": False,
            "live_email": False,
            "is_synthetic_context": True,
        }
