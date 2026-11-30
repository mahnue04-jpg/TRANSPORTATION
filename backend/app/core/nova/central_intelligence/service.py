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
    persistent_opportunity_state,
    rehearsal_synthetic_record,
)
from app.core.nova.central_intelligence.health import verify_agent_health
from app.core.nova.central_intelligence.product_registry import product_registry_snapshot
from app.core.nova.central_intelligence.revenue import financial_intelligence
from app.core.nova.growth_agent.engine import GrowthEngine
from app.core.nova.growth_agent.engine_central_intelligence import coordination_status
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

        health = verify_agent_health(self.db, organization_id)
        finance = financial_intelligence(self.db, organization_id, proposals=proposals)
        registry = product_registry_snapshot()
        foundation = coordination_status()
        rehearsal = rehearsal_synthetic_record(organization_id=organization_id)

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

        return {
            "title": "Nova Central Intelligence — Master Workspace",
            "issue": "542",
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
                    0,
                ),
                "pending_approvals": len(pending_approvals),
                "ops_tables_ready": ops_tables_ready(self.db),
                "live_email": False,
                "charge": False,
                "spending_limit_usd": float(getattr(settings, "spending_limit_usd", 0) or 0) if settings else 0,
                "real_authorized_revenue_usd": finance["real"]["authorized_total_usd"],
                "synthetic_revenue_usd": finance["synthetic"]["actual_charge_usd"],
            },
            "agent_activity": {
                "health": health,
                "growth": {
                    "controls": dict(settings.controls_json or {}) if settings else {},
                    "schedule_enabled": growth_live_flags().get("ENGINE_SCHEDULE_ENABLED"),
                    "outreach_live": False,
                },
                "work_revenue": {
                    "duplicate_prevention": "fingerprint_shared_opportunity_id",
                },
                "operations": {
                    "tables_ready": ops_tables_ready(self.db),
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
            "shared_opportunity_persistence": persistence,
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
            "financial_intelligence": finance,
            "product_management": {
                "foundation": foundation,
                "registry": registry,
                "independent_entry_points": {
                    item["id"]: item.get("path")
                    for item in registry["products"]
                    if item.get("path")
                },
            },
            "approval_center": {
                "pending": pending_approvals,
                "requires_owner": True,
                "requires_owner_authorization_header": True,
                "synthetic_fulfillment_gate": synthetic_fulfillment_enabled(),
                "dashboard_mutations": False,
            },
            "security_and_emergency": {
                "emergency_paused": emergency_paused,
                "live_email": False,
                "real_email_send": False,
                "real_stripe_charges": False,
                "tenant_isolation": True,
                "dashboard_read_only": True,
                "actor_user_id_present": bool(actor_user_id),
                "owner_authorization_required_for_mutations": True,
            },
            "assistant": {
                "name": "Nova",
                "mode": "conversational_workspace_guide",
                "paid_model": False,
                "hint": "Ask about verified health, approvals, shared IDs, real vs synthetic revenue, or products.",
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
        health = snapshot["agent_activity"]["health"]
        finance = snapshot["financial_intelligence"]
        registry = snapshot["product_management"]["registry"]
        sources: list[str] = ["workspace_snapshot"]

        if "pause" in text or "emergency" in text:
            answer = (
                f"Emergency pause is {'ON' if overview['emergency_paused'] else 'OFF'} "
                f"for tenant {organization_id}. Live email and Stripe charges remain off."
            )
            sources += ["security_and_emergency", "executive_overview.emergency_paused"]
        elif "health" in text or "online" in text or "verified" in text:
            answer = (
                f"Verified online agents: {', '.join(health['verified_online']) or 'none'}. "
                f"Not verified: {', '.join(health['not_verified']) or 'none'}. "
                "Master Workspace never assumes an agent is online."
            )
            sources += ["agent_activity.health"]
        elif "approv" in text:
            answer = (
                f"Approval center has {overview['pending_approvals']} pending item(s). "
                "Mutations require explicit AMICOR owner authorization; the dashboard itself is read-only."
            )
            sources += ["approval_center"]
        elif "opportunit" in text or "shared" in text or "fingerprint" in text:
            persisted = snapshot.get("shared_opportunity_persistence") or []
            matching = sum(1 for item in persisted if item.get("prospect_fingerprint_matches"))
            answer = (
                "Shared opportunity identifiers use the Work & Revenue fingerprint and persist on Growth prospects. "
                f"In this tenant snapshot, {matching} of {len(persisted)} sampled prospects match their shared ID."
            )
            sources += ["shared_opportunity_persistence"]
        elif "product" in text or "registry" in text:
            answer = (
                f"Product registry lists {registry['count']} AMICOR products across families "
                f"{', '.join(sorted(registry['by_family']))}. Future products can register without migrations."
            )
            sources += ["product_management.registry"]
        elif "revenue" in text or "charge" in text or "stripe" in text or "financial" in text:
            real = finance["real"]
            synth = finance["synthetic"]
            answer = (
                f"Real authorized revenue (read-only): ${real['authorized_total_usd']}. "
                f"Synthetic fulfillment revenue: ${synth['actual_charge_usd']} "
                f"(reconciled={synth['reconciled']}, customer_charged={synth['customer_charged']}). "
                "Lanes stay completely separate."
            )
            sources += ["financial_intelligence.real", "financial_intelligence.synthetic"]
        elif "synthetic" in text or "simulat" in text:
            answer = (
                f"There are {overview['synthetic_prospects']} simulated and "
                f"{overview['actual_prospects']} actual opportunity rows visible. "
                "Labels keep production activity distinct from rehearsals."
            )
            sources += ["executive_overview"]
        elif "read-only" in text or "readonly" in text or "dashboard" in text:
            answer = (
                "The Master Workspace dashboard is read-only. "
                "Fulfillment connect is a separate authorized mutation with owner JWT plus owner authorization header."
            )
            sources += ["dashboard_mode", "security_and_emergency"]
        else:
            answer = (
                "Nova Central Intelligence coordinates Growth, Work & Revenue, and Operations. "
                f"Verified online: {', '.join(overview['agents_verified_online']) or 'none'}. "
                f"Products registered: {registry['count']}. "
                "Ask about health, approvals, shared IDs, revenue lanes, products, or pause."
            )
            sources += ["executive_overview", "product_management.registry"]

        return {
            "status": "answered",
            "assistant": "Nova",
            "organization_id": organization_id,
            "message": message,
            "answer": answer,
            "sources": sources,
            "trust_label": "WORKSPACE_STATE",
            "paid_model": False,
            "charge": False,
            "live_email": False,
            "is_synthetic_context": True,
            "accurate_to_snapshot": True,
        }
