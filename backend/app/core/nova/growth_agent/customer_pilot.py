"""Supervised customer pilot runtime for Growth Agent (#622).

Executes consent-gated intake, CRM lead discovery/dedup/opt-out, two-hour
prospecting/reply windows, appointments, feedback, and retention follow-ups
with tenant isolation. Live outreach and Stripe LIVE remain hard-off.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.models import (
    GaAppointment,
    GaContact,
    GaContactIdentity,
    GaCustomerFeedback,
    GaLeadEvent,
    GaPilotRunLog,
    GaRetentionFollowUp,
)
from app.core.nova.growth_agent.service import GrowthAgentService, _hash_identity


TWO_HOUR_SECONDS = 2 * 60 * 60
PILOT_WINDOW = "two_hour"


def _utcnow() -> datetime:
    return datetime.utcnow()


def _id() -> str:
    return uuid4().hex


def _require_tz(now: datetime) -> datetime:
    if now.tzinfo is None:
        raise GrowthAgentError("TIMEZONE_REQUIRED", "Timezone-aware clock required", http_status=400)
    return now.astimezone(timezone.utc)


class CustomerPilotService:
    """Tenant-scoped customer pilot operations layered on GrowthAgentService."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.growth = GrowthAgentService(db)

    def _assert_active(self, org_id: str) -> None:
        profile = self.growth._require_profile(org_id)
        if profile.agent_disabled or profile.agent_paused:
            raise GrowthAgentError(
                "AGENT_PAUSED",
                "Growth Agent is paused or disabled (kill switch)",
                http_status=409,
            )

    def discover_leads(
        self,
        org_id: str,
        *,
        actor_id: str,
        prospects: list[dict[str, Any]],
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Consent-gated qualified lead discovery with dedup + opt-out respect."""
        self._assert_active(org_id)
        clock = _require_tz(now or datetime.now(timezone.utc))
        created: list[dict[str, Any]] = []
        duplicates = 0
        opted_out = 0
        rejected = 0
        for raw in prospects:
            if not isinstance(raw, dict):
                rejected += 1
                continue
            email = str(raw.get("email") or "").strip().lower()
            name = str(raw.get("name") or "").strip()
            consent = raw.get("consent") is True
            if not email or not name or not consent:
                rejected += 1
                continue
            email_hash = _hash_identity("email", email)
            existing_ident = (
                self.db.query(GaContactIdentity)
                .filter_by(organization_id=org_id, channel="email", external_id=email_hash)
                .one_or_none()
            )
            if existing_ident is not None:
                existing = (
                    self.db.query(GaContact)
                    .filter_by(organization_id=org_id, id=existing_ident.contact_id)
                    .one_or_none()
                )
                if existing is not None and existing.do_not_contact:
                    opted_out += 1
                else:
                    duplicates += 1
                continue

            contact = self.growth._upsert_contact(
                org_id,
                name=name,
                email=email,
                channel="web",
                source="pilot_discovery",
                consent_marketing=True,
                consent_transactional=True,
                is_synthetic_demo=bool(raw.get("is_synthetic_demo", True)),
            )
            contact.lead_state = "qualified"
            company = str(raw.get("company") or "").strip()
            if company:
                note = f"company={company[:160]}"
                contact.notes = ((contact.notes + "\n") if contact.notes else "") + note
            self.db.add(
                GaLeadEvent(
                    id=_id(),
                    organization_id=org_id,
                    contact_id=contact.id,
                    event_type="discovered_qualified",
                    payload_json={"source": "pilot_discovery", "actor_id": actor_id},
                )
            )
            created.append(
                {
                    "contact_id": contact.id,
                    "email": email,
                    "name": name,
                    "lead_state": "qualified",
                }
            )
        self.growth.audit(
            org_id,
            action="pilot.lead_discovery",
            entity_type="lead_batch",
            entity_id=None,
            actor_user_id=actor_id,
            summary=f"discovered={len(created)} duplicates={duplicates} opted_out={opted_out}",
            payload={"discovered": len(created), "duplicates": duplicates, "opted_out": opted_out},
        )
        self.db.commit()
        return {
            "organization_id": org_id,
            "discovered_count": len(created),
            "duplicate_count": duplicates,
            "opted_out_count": opted_out,
            "rejected_count": rejected,
            "leads": created,
            "live_outreach_authorized": False,
            "generated_at": clock.isoformat().replace("+00:00", "Z"),
        }

    def opt_out_lead(self, org_id: str, contact_id: str, *, actor_id: str) -> dict[str, Any]:
        contact = self.db.query(GaContact).filter_by(organization_id=org_id, id=contact_id).one_or_none()
        if contact is None:
            raise GrowthAgentError("NOT_FOUND", "Lead not found", http_status=404)
        self.growth.record_consent(
            org_id,
            contact_id=contact_id,
            channel="email",
            purpose="marketing",
            status="opted_out",
            collection_source="owner_global_stop",
            actor_user_id=actor_id,
        )
        contact = self.db.query(GaContact).filter_by(organization_id=org_id, id=contact_id).one()
        return {
            "contact_id": contact_id,
            "do_not_contact": bool(contact.do_not_contact),
            "opted_out": True,
        }

    def run_two_hour_window(
        self,
        org_id: str,
        *,
        actor_id: str,
        window_kind: str = "prospecting",
        now: datetime | None = None,
        kill_switch: bool = False,
    ) -> dict[str, Any]:
        """Independent two-hour prospecting/reply execution with durable run log."""
        clock = _require_tz(now or datetime.now(timezone.utc))
        if window_kind not in {"prospecting", "reply"}:
            raise GrowthAgentError("VALIDATION", "window_kind must be prospecting or reply")

        if kill_switch:
            self.growth.set_agent_state(
                org_id, paused=True, disabled=True, actor_user_id=actor_id
            )
            log = GaPilotRunLog(
                id=_id(),
                organization_id=org_id,
                window_kind=window_kind,
                window_key=PILOT_WINDOW,
                status="KILLED",
                started_at_utc=clock.replace(tzinfo=None),
                ended_at_utc=clock.replace(tzinfo=None),
                summary_json={"reason": "kill_switch", "actor_id": actor_id},
            )
            self.db.add(log)
            self.db.commit()
            return {
                "status": "KILLED",
                "window_kind": window_kind,
                "run_id": log.id,
                "live_send_authorized": False,
            }

        self._assert_active(org_id)
        window_end = clock + timedelta(seconds=TWO_HOUR_SECONDS)
        leads = (
            self.db.query(GaContact)
            .filter(
                GaContact.organization_id == org_id,
                GaContact.do_not_contact.is_(False),
                GaContact.lead_state.in_(("new", "qualified", "contacted")),
            )
            .order_by(GaContact.created_at.asc())
            .limit(25)
            .all()
        )
        followups_queued = 0
        for lead in leads:
            due = (clock + timedelta(hours=24)).replace(tzinfo=None)
            self.db.add(
                GaRetentionFollowUp(
                    id=_id(),
                    organization_id=org_id,
                    contact_id=lead.id,
                    due_at_utc=due,
                    status="scheduled",
                    reason=f"{window_kind}_follow_up",
                    channel="owner_review",
                    meta_json={"window": PILOT_WINDOW, "live_send": False},
                )
            )
            if lead.lead_state == "qualified":
                lead.lead_state = "contacted"
            followups_queued += 1

        log = GaPilotRunLog(
            id=_id(),
            organization_id=org_id,
            window_kind=window_kind,
            window_key=PILOT_WINDOW,
            status="SUCCEEDED",
            started_at_utc=clock.replace(tzinfo=None),
            ended_at_utc=window_end.replace(tzinfo=None),
            summary_json={
                "leads_considered": len(leads),
                "followups_queued": followups_queued,
                "live_send_authorized": False,
                "actor_id": actor_id,
            },
        )
        self.db.add(log)
        self.growth.audit(
            org_id,
            action="pilot.two_hour_run",
            entity_type="pilot_run",
            entity_id=log.id,
            actor_user_id=actor_id,
            summary=f"window={window_kind} followups={followups_queued}",
            payload={"run_id": log.id, "followups_queued": followups_queued},
        )
        self.db.commit()
        return {
            "status": "SUCCEEDED",
            "run_id": log.id,
            "window_kind": window_kind,
            "window_seconds": TWO_HOUR_SECONDS,
            "started_at": clock.isoformat().replace("+00:00", "Z"),
            "planned_end_at": window_end.isoformat().replace("+00:00", "Z"),
            "leads_considered": len(leads),
            "followups_queued": followups_queued,
            "live_send_authorized": False,
            "automatic_publishing": False,
        }

    def list_run_logs(self, org_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self.db.query(GaPilotRunLog)
            .filter_by(organization_id=org_id)
            .order_by(GaPilotRunLog.created_at.desc())
            .limit(max(1, min(int(limit), 200)))
            .all()
        )
        return [
            {
                "run_id": row.id,
                "window_kind": row.window_kind,
                "window_key": row.window_key,
                "status": row.status,
                "started_at_utc": row.started_at_utc.isoformat() + "Z" if row.started_at_utc else None,
                "ended_at_utc": row.ended_at_utc.isoformat() + "Z" if row.ended_at_utc else None,
                "summary": row.summary_json or {},
            }
            for row in rows
        ]

    def record_feedback(
        self,
        org_id: str,
        *,
        contact_id: str,
        actor_id: str,
        satisfaction_score: int,
        comment: str = "",
        repeat_service_intent: bool = False,
        appointment_id: str | None = None,
    ) -> dict[str, Any]:
        contact = self.db.query(GaContact).filter_by(organization_id=org_id, id=contact_id).one_or_none()
        if contact is None:
            raise GrowthAgentError("NOT_FOUND", "Lead not found", http_status=404)
        score = int(satisfaction_score)
        if score < 1 or score > 5:
            raise GrowthAgentError("INVALID_SCORE", "satisfaction_score must be 1-5", http_status=400)
        if appointment_id:
            appt = (
                self.db.query(GaAppointment)
                .filter_by(organization_id=org_id, id=appointment_id)
                .one_or_none()
            )
            if appt is None:
                raise GrowthAgentError("NOT_FOUND", "Appointment not found", http_status=404)
        row = GaCustomerFeedback(
            id=_id(),
            organization_id=org_id,
            contact_id=contact_id,
            appointment_id=appointment_id,
            satisfaction_score=score,
            comment=(comment or "")[:2000],
            repeat_service_intent=bool(repeat_service_intent),
        )
        self.db.add(row)
        due_days = 7 if repeat_service_intent and score >= 4 else 14
        follow = GaRetentionFollowUp(
            id=_id(),
            organization_id=org_id,
            contact_id=contact_id,
            due_at_utc=_utcnow() + timedelta(days=due_days),
            status="scheduled",
            reason="post_feedback_retention",
            channel="owner_review",
            meta_json={
                "feedback_id": row.id,
                "satisfaction_score": score,
                "repeat_service_intent": bool(repeat_service_intent),
                "live_send": False,
            },
        )
        self.db.add(follow)
        self.growth.audit(
            org_id,
            action="pilot.feedback",
            entity_type="customer_feedback",
            entity_id=row.id,
            actor_user_id=actor_id,
            summary=f"score={score} repeat={bool(repeat_service_intent)}",
            payload={"feedback_id": row.id, "score": score, "follow_up_id": follow.id},
        )
        self.db.commit()
        return {
            "feedback_id": row.id,
            "contact_id": contact_id,
            "satisfaction_score": score,
            "repeat_service_intent": bool(repeat_service_intent),
            "retention_follow_up_id": follow.id,
            "retention_due_at_utc": follow.due_at_utc.isoformat() + "Z",
        }

    def list_feedback(self, org_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self.db.query(GaCustomerFeedback)
            .filter_by(organization_id=org_id)
            .order_by(GaCustomerFeedback.created_at.desc())
            .limit(max(1, min(int(limit), 200)))
            .all()
        )
        return [
            {
                "feedback_id": row.id,
                "contact_id": row.contact_id,
                "appointment_id": row.appointment_id,
                "satisfaction_score": row.satisfaction_score,
                "comment": row.comment,
                "repeat_service_intent": row.repeat_service_intent,
                "created_at": row.created_at.isoformat() + "Z" if row.created_at else None,
            }
            for row in rows
        ]

    def list_retention_followups(
        self, org_id: str, *, status: str | None = None, limit: int = 50
    ) -> list[dict[str, Any]]:
        q = self.db.query(GaRetentionFollowUp).filter_by(organization_id=org_id)
        if status:
            q = q.filter_by(status=status)
        rows = (
            q.order_by(GaRetentionFollowUp.due_at_utc.asc())
            .limit(max(1, min(int(limit), 200)))
            .all()
        )
        return [
            {
                "follow_up_id": row.id,
                "contact_id": row.contact_id,
                "due_at_utc": row.due_at_utc.isoformat() + "Z" if row.due_at_utc else None,
                "status": row.status,
                "reason": row.reason,
                "channel": row.channel,
                "meta": row.meta_json or {},
            }
            for row in rows
        ]

    def dashboard(self, org_id: str) -> dict[str, Any]:
        leads = self.db.query(GaContact).filter_by(organization_id=org_id).count()
        booked = (
            self.db.query(GaAppointment)
            .filter_by(organization_id=org_id)
            .filter(GaAppointment.status != "cancelled")
            .count()
        )
        feedback = self.db.query(GaCustomerFeedback).filter_by(organization_id=org_id).count()
        followups = (
            self.db.query(GaRetentionFollowUp)
            .filter_by(organization_id=org_id, status="scheduled")
            .count()
        )
        runs = self.db.query(GaPilotRunLog).filter_by(organization_id=org_id).count()
        profile = self.growth.get_profile(org_id)
        return {
            "organization_id": org_id,
            "pilot": "supervised_customer_pilot",
            "leads": leads,
            "active_appointments": booked,
            "feedback_count": feedback,
            "open_retention_followups": followups,
            "two_hour_runs": runs,
            "agent_paused": bool(profile.get("agent_paused")),
            "agent_disabled": bool(profile.get("agent_disabled")),
            "live_outreach_authorized": False,
            "stripe_live_authorized": False,
            "billing_authorized": False,
            "enterprise_readback": {
                "nci_lane": "growth.customer_pilot",
                "commercial_products_path": "/api/nova/commercial-products",
                "workspace_growth_panel": "/nova/workspace#growth-readonly-panel",
            },
        }
