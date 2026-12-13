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
    GaPilotAcceptanceEvidence,
    GaPilotCheckoutSession,
    GaPilotRunLog,
    GaPilotScheduleState,
    GaRetentionFollowUp,
)
from app.core.nova.growth_agent.pilot_stripe import (
    OFFER_PRICES,
    build_checkout_payload,
    get_growth_pilot_stripe_client,
    stripe_webhook_secret,
    verify_test_webhook_signature,
)
from app.core.nova.growth_agent.service import GrowthAgentService, _hash_identity


TWO_HOUR_SECONDS = 2 * 60 * 60
PILOT_WINDOW = "two_hour"
SCHEDULE_KINDS = ("prospecting", "reply")
OFFER_IDS = tuple(OFFER_PRICES.keys())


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

            source = str(raw.get("source") or "pilot_discovery").strip()[:80] or "pilot_discovery"
            # Align with Next.js pilot: only explicit demo/synthetic sources default fictional.
            # Jordan Demo placeholders are always synthetic even if the demo flag is omitted.
            name_l = name.lower()
            email_l = email.lower()
            company_l = str(raw.get("company") or "").strip().lower()
            jordan_demo = (
                name_l in {"jordan lee", "jordan demo", "jordan studio"}
                or email_l in {
                    "jordan@business.example",
                    "jordan@example.com",
                    "jordan@example.invalid",
                    "jordan.lee@example.com",
                }
                or company_l in {"jordan studio", "jordan demo", "jordan llc demo"}
            )
            default_synthetic = source in {"demo", "synthetic", "pilot_demo"} or jordan_demo
            if jordan_demo and source in {"pilot_discovery", "cloudflare_amicor_leads"}:
                source = "pilot_demo"
            if "is_synthetic_demo" in raw:
                is_synthetic = bool(raw.get("is_synthetic_demo")) or jordan_demo
            else:
                is_synthetic = default_synthetic
            contact = self.growth._upsert_contact(
                org_id,
                name=name,
                email=email,
                channel="web",
                source=source,
                consent_marketing=True,
                consent_transactional=True,
                is_synthetic_demo=is_synthetic,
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
                    payload_json={
                        "source": source,
                        "actor_id": actor_id,
                        "is_synthetic_demo": is_synthetic,
                        "qualification": "consent_gated_v1",
                    },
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

    def ensure_schedules(self, org_id: str, *, now: datetime | None = None) -> list[dict[str, Any]]:
        """Ensure independent prospecting + reply schedule rows exist."""
        clock = _require_tz(now or datetime.now(timezone.utc)).replace(tzinfo=None)
        rows: list[dict[str, Any]] = []
        for kind in SCHEDULE_KINDS:
            row = (
                self.db.query(GaPilotScheduleState)
                .filter_by(organization_id=org_id, window_kind=kind)
                .one_or_none()
            )
            if row is None:
                row = GaPilotScheduleState(
                    id=_id(),
                    organization_id=org_id,
                    window_kind=kind,
                    enabled=True,
                    next_due_at_utc=clock,
                    meta_json={"interval_seconds": TWO_HOUR_SECONDS, "live_send": False},
                )
                self.db.add(row)
            rows.append(self._schedule_dict(row))
        self.db.commit()
        return rows

    def _schedule_dict(self, row: GaPilotScheduleState) -> dict[str, Any]:
        return {
            "window_kind": row.window_kind,
            "enabled": bool(row.enabled),
            "last_started_at_utc": (
                row.last_started_at_utc.isoformat() + "Z" if row.last_started_at_utc else None
            ),
            "next_due_at_utc": (
                row.next_due_at_utc.isoformat() + "Z" if row.next_due_at_utc else None
            ),
            "last_run_id": row.last_run_id,
            "interval_seconds": TWO_HOUR_SECONDS,
            "live_send_authorized": False,
        }

    def list_schedules(self, org_id: str) -> list[dict[str, Any]]:
        self.ensure_schedules(org_id)
        rows = (
            self.db.query(GaPilotScheduleState)
            .filter_by(organization_id=org_id)
            .order_by(GaPilotScheduleState.window_kind.asc())
            .all()
        )
        return [self._schedule_dict(row) for row in rows]

    def tick_schedules(
        self,
        org_id: str,
        *,
        actor_id: str,
        now: datetime | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Run due independent two-hour prospecting/reply windows (no live send)."""
        clock = _require_tz(now or datetime.now(timezone.utc))
        naive = clock.replace(tzinfo=None)
        self.ensure_schedules(org_id, now=clock)
        executed: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for kind in SCHEDULE_KINDS:
            row = (
                self.db.query(GaPilotScheduleState)
                .filter_by(organization_id=org_id, window_kind=kind)
                .one()
            )
            due = row.next_due_at_utc
            if not row.enabled:
                skipped.append({"window_kind": kind, "reason": "disabled"})
                continue
            if not force and due is not None and due > naive:
                skipped.append(
                    {
                        "window_kind": kind,
                        "reason": "not_due",
                        "next_due_at_utc": due.isoformat() + "Z",
                    }
                )
                continue
            result = self.run_two_hour_window(
                org_id, actor_id=actor_id, window_kind=kind, now=clock
            )
            row = (
                self.db.query(GaPilotScheduleState)
                .filter_by(organization_id=org_id, window_kind=kind)
                .one()
            )
            row.last_started_at_utc = naive
            row.next_due_at_utc = naive + timedelta(seconds=TWO_HOUR_SECONDS)
            row.last_run_id = result.get("run_id")
            row.updated_at = naive
            executed.append({"window_kind": kind, "run": result})
        self.db.commit()
        return {
            "organization_id": org_id,
            "executed": executed,
            "skipped": skipped,
            "schedules": self.list_schedules(org_id),
            "live_send_authorized": False,
            "automatic_outreach_authorized": False,
        }

    def discover_from_inquiries(
        self,
        org_id: str,
        *,
        actor_id: str,
        inquiries: list[dict[str, Any]],
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Qualify consented website/CRM inquiries into durable pilot leads."""
        prospects: list[dict[str, Any]] = []
        for row in inquiries:
            if not isinstance(row, dict):
                continue
            if row.get("consent") is not True:
                continue
            email = str(row.get("email") or "").strip().lower()
            name = str(row.get("name") or "").strip()
            if not email or not name:
                continue
            prospects.append(
                {
                    "name": name,
                    "email": email,
                    "company": str(row.get("company") or "").strip(),
                    "consent": True,
                    "source": str(row.get("source_system") or "website_inquiry")[:80],
                    "is_synthetic_demo": bool(row.get("is_synthetic")),
                }
            )
        result = self.discover_leads(org_id, actor_id=actor_id, prospects=prospects, now=now)
        result["source"] = "website_inquiry_qualification"
        result["inquiries_considered"] = len(inquiries)
        return result

    def create_test_checkout(
        self,
        org_id: str,
        *,
        actor_id: str,
        offer_id: str,
        success_url: str,
        cancel_url: str,
    ) -> dict[str, Any]:
        """Create a TEST-only checkout session (FakeStripe or sk_test_ env)."""
        self._assert_active(org_id)
        if offer_id not in OFFER_PRICES:
            raise GrowthAgentError("INVALID_OFFER", "Unknown Growth TEST offer", http_status=400)
        request_id = _id()
        payload = build_checkout_payload(
            offer_id=offer_id,
            organization_id=org_id,
            request_id=request_id,
            success_url=success_url,
            cancel_url=cancel_url,
        )
        client = get_growth_pilot_stripe_client()
        session = client.create_checkout_session(payload=payload)
        if session.get("livemode") is True:
            raise GrowthAgentError("LIVE_STRIPE_BLOCKED", "Live Stripe is hard-disabled", http_status=403)
        row = GaPilotCheckoutSession(
            id=_id(),
            organization_id=org_id,
            offer_id=offer_id,
            session_id=str(session["id"]),
            status=str(session.get("status") or "open"),
            payment_status=str(session.get("payment_status") or "unpaid"),
            amount_total=int(session.get("amount_total") or OFFER_PRICES[offer_id]),
            currency=str(session.get("currency") or "usd"),
            livemode=False,
            simulation_only=bool(session.get("simulation_only", True)),
            metadata_json=dict(session.get("metadata") or payload["metadata"]),
        )
        self.db.add(row)
        self.growth.audit(
            org_id,
            action="pilot.test_checkout_created",
            entity_type="checkout_session",
            entity_id=row.id,
            actor_user_id=actor_id,
            summary=f"offer={offer_id} session={row.session_id}",
            payload={"offer_id": offer_id, "session_id": row.session_id, "stripe_mode": "TEST"},
        )
        self.db.commit()
        return {
            "organization_id": org_id,
            "offer_id": offer_id,
            "session_id": row.session_id,
            "checkout_url": session.get("url"),
            "amount_total": row.amount_total,
            "currency": row.currency,
            "stripe_mode": "TEST",
            "livemode": False,
            "simulation_only": row.simulation_only,
            "billing_authorized": False,
            "stripe_live_authorized": False,
            "customer_charged": False,
        }

    def apply_test_webhook(
        self,
        *,
        payload: bytes,
        sig_header: str,
        organization_id: str | None = None,
    ) -> dict[str, Any]:
        """Verify TEST webhook signature and mark checkout complete (no live charges)."""
        from app.core.nova.growth_agent.pilot_stripe import get_growth_pilot_stripe_override

        override = get_growth_pilot_stripe_override()
        secret = stripe_webhook_secret()
        if not secret and override is not None:
            secret = str(getattr(override, "webhook_secret", "") or "")
        if not secret:
            raise GrowthAgentError(
                "WEBHOOK_NOT_CONFIGURED",
                "NOVA_GROWTH_STRIPE_WEBHOOK_SECRET (or STRIPE_WEBHOOK_SECRET) required",
                http_status=503,
            )
        if not verify_test_webhook_signature(payload=payload, sig_header=sig_header, secret=secret):
            raise GrowthAgentError("WEBHOOK_SIGNATURE", "Invalid TEST webhook signature", http_status=400)
        import json

        try:
            event = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise GrowthAgentError("WEBHOOK_BODY", "Invalid webhook JSON", http_status=400) from exc
        if not isinstance(event, dict):
            raise GrowthAgentError("WEBHOOK_BODY", "Invalid webhook JSON", http_status=400)
        if event.get("livemode") is True:
            raise GrowthAgentError("LIVE_STRIPE_BLOCKED", "Live Stripe webhooks rejected", http_status=403)
        data_object = ((event.get("data") or {}) if isinstance(event.get("data"), dict) else {}).get(
            "object"
        ) or {}
        if not isinstance(data_object, dict):
            raise GrowthAgentError("WEBHOOK_BODY", "Missing checkout session object", http_status=400)
        session_id = str(data_object.get("id") or "").strip()
        if not session_id:
            raise GrowthAgentError("WEBHOOK_BODY", "Missing session id", http_status=400)
        q = self.db.query(GaPilotCheckoutSession).filter_by(session_id=session_id)
        if organization_id:
            q = q.filter_by(organization_id=organization_id)
        row = q.one_or_none()
        if row is None:
            raise GrowthAgentError("NOT_FOUND", "Checkout session not found", http_status=404)
        if row.livemode:
            raise GrowthAgentError("LIVE_STRIPE_BLOCKED", "Live Stripe session blocked", http_status=403)
        event_id = str(event.get("id") or _id())
        if row.webhook_event_id == event_id:
            return {
                "status": "duplicate",
                "session_id": session_id,
                "offer_id": row.offer_id,
                "payment_status": row.payment_status,
            }
        row.status = str(data_object.get("status") or "complete")
        row.payment_status = str(data_object.get("payment_status") or "paid")
        row.webhook_event_id = event_id
        row.updated_at = _utcnow()
        self.db.commit()
        return {
            "status": "processed",
            "session_id": session_id,
            "offer_id": row.offer_id,
            "organization_id": row.organization_id,
            "payment_status": row.payment_status,
            "stripe_mode": "TEST",
            "livemode": False,
            "billing_authorized": False,
            "stripe_live_authorized": False,
            "customer_charged": False,
        }

    def store_acceptance_evidence(
        self,
        org_id: str,
        *,
        offer_id: str,
        scorecard: dict[str, Any],
        evidence_key: str | None = None,
    ) -> dict[str, Any]:
        """Persist separate $49 / $99 acceptance evidence rows tied to TEST checkout."""
        if offer_id not in OFFER_IDS:
            raise GrowthAgentError("INVALID_OFFER", "Unknown Growth TEST offer", http_status=400)
        session_id = str(scorecard.get("session_id") or "").strip()
        if not session_id:
            raise GrowthAgentError(
                "CHECKOUT_REQUIRED",
                "Acceptance requires a TEST checkout session_id",
                http_status=400,
            )
        checkout = (
            self.db.query(GaPilotCheckoutSession)
            .filter_by(organization_id=org_id, session_id=session_id, offer_id=offer_id)
            .one_or_none()
        )
        if checkout is None:
            raise GrowthAgentError(
                "NOT_FOUND",
                "Checkout session not found for this offer",
                http_status=404,
            )
        verified = checkout.status in ("complete", "paid") or checkout.payment_status in (
            "paid",
            "no_payment_required",
        )
        status = (
            "EXECUTED_TEST_CHECKOUT_VERIFIED"
            if verified
            else "EXECUTED_TEST_CHECKOUT_RECORDED"
        )
        sealed = {
            **dict(scorecard),
            "offer_id": offer_id,
            "session_id": session_id,
            "stripe_mode": "TEST",
            "simulation_only": bool(checkout.simulation_only),
            "checkout_status": checkout.status,
            "payment_status": checkout.payment_status,
            "acceptance_status": status,
            "customer_charged": False,
            "billing_authorized": False,
            "stripe_live_authorized": False,
        }
        key = (evidence_key or str(scorecard.get("executed_at") or _id()))[:120]
        existing = (
            self.db.query(GaPilotAcceptanceEvidence)
            .filter_by(organization_id=org_id, offer_id=offer_id, evidence_key=key)
            .one_or_none()
        )
        if existing is not None:
            return {
                "id": existing.id,
                "offer_id": offer_id,
                "evidence_key": key,
                "status": existing.status,
                "duplicate": True,
            }
        row = GaPilotAcceptanceEvidence(
            id=_id(),
            organization_id=org_id,
            offer_id=offer_id,
            evidence_key=key,
            status=status,
            scorecard_json=sealed,
            stripe_mode="TEST",
            stripe_live_authorized=False,
        )
        self.db.add(row)
        self.db.commit()
        return {
            "id": row.id,
            "offer_id": offer_id,
            "evidence_key": key,
            "status": row.status,
            "duplicate": False,
            "stripe_mode": "TEST",
            "stripe_live_authorized": False,
            "verified_checkout": verified,
        }

    def list_acceptance_evidence(self, org_id: str) -> dict[str, Any]:
        rows = (
            self.db.query(GaPilotAcceptanceEvidence)
            .filter_by(organization_id=org_id)
            .order_by(GaPilotAcceptanceEvidence.created_at.desc())
            .all()
        )
        by_offer: dict[str, list[dict[str, Any]]] = {oid: [] for oid in OFFER_IDS}
        for row in rows:
            by_offer.setdefault(row.offer_id, []).append(
                {
                    "id": row.id,
                    "offer_id": row.offer_id,
                    "evidence_key": row.evidence_key,
                    "status": row.status,
                    "stripe_mode": row.stripe_mode,
                    "stripe_live_authorized": row.stripe_live_authorized,
                    "created_at": row.created_at.isoformat() + "Z" if row.created_at else None,
                    "scorecard": row.scorecard_json or {},
                }
            )
        return {
            "organization_id": org_id,
            "offers": by_offer,
            "audit_49_count": len(by_offer.get("growth_website_audit_49") or []),
            "monthly_99_count": len(by_offer.get("growth_monthly_marketing_99") or []),
        }

    def activity_history(self, org_id: str, *, limit: int = 40) -> list[dict[str, Any]]:
        """Customer-facing activity feed (no raw dumps)."""
        items: list[dict[str, Any]] = []
        for run in self.list_run_logs(org_id, limit=limit):
            items.append(
                {
                    "kind": "two_hour_run",
                    "title": f"{run['window_kind'].title()} window {run['status']}",
                    "at": run.get("started_at_utc"),
                    "detail": run.get("summary") or {},
                }
            )
        for fb in self.list_feedback(org_id, limit=limit):
            items.append(
                {
                    "kind": "feedback",
                    "title": f"Satisfaction {fb['satisfaction_score']}/5",
                    "at": fb.get("created_at"),
                    "detail": {"contact_id": fb["contact_id"], "comment": fb.get("comment")},
                }
            )
        for appt in (
            self.db.query(GaAppointment)
            .filter_by(organization_id=org_id)
            .order_by(GaAppointment.created_at.desc())
            .limit(max(1, min(int(limit), 100)))
            .all()
        ):
            items.append(
                {
                    "kind": "appointment",
                    "title": f"Appointment {appt.status}",
                    "at": appt.starts_at_utc.isoformat() + "Z" if appt.starts_at_utc else None,
                    "detail": {
                        "appointment_id": appt.id,
                        "contact_id": appt.contact_id,
                        "status": appt.status,
                    },
                }
            )
        items.sort(key=lambda row: row.get("at") or "", reverse=True)
        return items[: max(1, min(int(limit), 100))]

    def dashboard(self, org_id: str) -> dict[str, Any]:
        leads = self.db.query(GaContact).filter_by(organization_id=org_id).count()
        opted_out = (
            self.db.query(GaContact)
            .filter_by(organization_id=org_id, do_not_contact=True)
            .count()
        )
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
        acceptance = self.list_acceptance_evidence(org_id)
        schedules = self.list_schedules(org_id)
        avg_score = None
        scores = [row["satisfaction_score"] for row in self.list_feedback(org_id, limit=200)]
        if scores:
            avg_score = round(sum(scores) / len(scores), 2)
        return {
            "organization_id": org_id,
            "pilot": "supervised_customer_pilot",
            "metrics": {
                "leads": leads,
                "opted_out_leads": opted_out,
                "active_appointments": booked,
                "feedback_count": feedback,
                "avg_satisfaction": avg_score,
                "open_retention_followups": followups,
                "two_hour_runs": runs,
                "acceptance_audit_49": acceptance["audit_49_count"],
                "acceptance_monthly_99": acceptance["monthly_99_count"],
            },
            "leads": leads,
            "active_appointments": booked,
            "feedback_count": feedback,
            "open_retention_followups": followups,
            "two_hour_runs": runs,
            "schedules": schedules,
            "activity": self.activity_history(org_id, limit=25),
            "acceptance_evidence": acceptance,
            "agent_paused": bool(profile.get("agent_paused")),
            "agent_disabled": bool(profile.get("agent_disabled")),
            "live_outreach_authorized": False,
            "stripe_live_authorized": False,
            "billing_authorized": False,
            "enterprise_readback": {
                "nci_lane": "growth.customer_pilot",
                "commercial_products_path": "/api/nova/commercial-products",
                "workspace_growth_panel": "/nova/workspace#growth-readonly-panel",
                "connected": False,
                "paths_configured": True,
            },
        }
