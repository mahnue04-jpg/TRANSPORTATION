"""Supervised business-development cycle.

Discovery, qualification, drafts, replies, scheduling, proposals, and the
Operations handoff all run inside the existing Growth tenant. Live email, SMS,
calendar invites, and charges stay off. Work & Revenue is checked so the same
buyer is not contacted twice.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.nova.growth_agent.engine_schedule import run_due
from app.core.nova.growth_agent.authorized_mail import (
    AuthorizedAmicorMailer,
    AuthorizedInbox,
    authorized_email_configured,
    authorized_inbox_configured,
    compliant_delivery_prep,
    mailbox_readiness,
    reply_monitoring_status,
)
from app.core.nova.growth_agent.engine_central_intelligence import (
    coordination_status,
    prepare_coordination,
    shared_opportunity_id,
)
from app.core.nova.growth_agent.engine_sources import (
    AMICOR_SERVICE_CATALOG,
    PermittedResearch,
    ReplyMailbox,
    assess_opportunity,
)
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import REAL_CALENDAR_WRITE, REAL_EMAIL_SEND, REAL_SMS_SEND
from app.core.nova.growth_agent.providers.mock_email import MockEmailAdapter
from app.core.nova.growth_agent.models import (
    GaContact,
    GaConversation,
    GaEngineOutreach,
    GaEngineProposal,
    GaEngineProspect,
    GaEngineRun,
    GaEngineSettings,
)
from app.core.nova.growth_agent.quiet_hours import in_quiet_hours, next_send_after_quiet_hours
from app.core.nova.growth_agent.service import GrowthAgentService, _id, _now
from app.core.nova.growth_agent.website_inquiries import inquiry_kind
from app.core.nova.work_revenue.providers import opportunity_fingerprint

ENGINE_TABLES = (
    "nova_ga_engine_settings",
    "nova_ga_engine_prospects",
    "nova_ga_engine_outreach",
    "nova_ga_engine_proposals",
    "nova_ga_engine_runs",
)
CONTROLS = (
    "research",
    "qualification",
    "outreach",
    "monitoring",
    "scheduling",
    "proposals",
    "operations_handoff",
    "daily_report",
)
DAILY_CAP_MAX = 20
MAX_ATTEMPTS = 3
LEASE = timedelta(minutes=15)
SENSITIVE = re.compile(
    r"\b\d{3}-\d{2}-\d{4}\b|\bssn\b|passport|date of birth|medical record",
    re.IGNORECASE,
)
CHANNELS = {"email", "sms"}
AMICOR_PILOT = {
    "pilot": "amicor",
    "services": [item["category"] for item in AMICOR_SERVICE_CATALOG],
    "ideal_customers": ["organizations seeking contractors for software, research, data, and customer operations"],
    "geography": {"scope": "worldwide"},
    "daily_cap": DAILY_CAP_MAX,
    "approved_channels": [],
    "quiet_hours": {"enabled": True, "start": "21:00", "end": "08:00"},
    "spending_limit_usd": 0,
    "external_actions_enabled": False,
    "controls": {name: True for name in CONTROLS},
}


def engine_tables_ready(db: Session) -> bool:
    present = set(inspect(db.get_bind()).get_table_names())
    return set(ENGINE_TABLES).issubset(present)


class WorkRevenueDirectory:
    """Read-only duplicate check against Nova Work & Revenue on this database.

    Shared opportunity identifiers use the Work & Revenue fingerprint so Growth
    and Work & Revenue never contact the same buyer twice.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def shared_id(
        self,
        *,
        organization_id: str,
        company: str,
        title: str,
        source_url: str,
    ) -> str:
        return shared_opportunity_id(
            organization_id=organization_id,
            company_name=company,
            opportunity_title=title,
            source_url=source_url,
        )

    def lookup_detail(
        self,
        *,
        organization_id: str,
        company: str,
        title: str,
        source_url: str,
    ) -> dict[str, Any]:
        fingerprint = self.shared_id(
            organization_id=organization_id,
            company=company,
            title=title,
            source_url=source_url,
        )
        detail: dict[str, Any] = {
            "result": "unavailable",
            "fingerprint": fingerprint,
            "opportunity_id": None,
            "shared_opportunity_id": fingerprint,
        }
        if not inspect(self.db.get_bind()).has_table("nova_work_opportunities"):
            return detail
        from app.core.nova.work_revenue.models import NovaWorkOpportunity

        row = (
            self.db.query(NovaWorkOpportunity.opportunity_id, NovaWorkOpportunity.fingerprint)
            .filter(
                NovaWorkOpportunity.organization_id == organization_id,
                NovaWorkOpportunity.fingerprint == fingerprint,
            )
            .first()
        )
        if row is not None:
            detail["result"] = "duplicate"
            detail["opportunity_id"] = row.opportunity_id
            detail["shared_opportunity_id"] = row.fingerprint or fingerprint
        else:
            detail["result"] = "clear"
        return detail

    def lookup(self, *, organization_id: str, company: str, title: str, source_url: str) -> str:
        return str(
            self.lookup_detail(
                organization_id=organization_id,
                company=company,
                title=title,
                source_url=source_url,
            )["result"]
        )

    def known_fingerprints(self, organization_id: str) -> set[str]:
        """Fingerprints already present in Work & Revenue for discovery skip."""
        if not inspect(self.db.get_bind()).has_table("nova_work_opportunities"):
            return set()
        from app.core.nova.work_revenue.models import NovaWorkOpportunity

        rows = (
            self.db.query(NovaWorkOpportunity.fingerprint)
            .filter(NovaWorkOpportunity.organization_id == organization_id)
            .all()
        )
        return {str(row[0]) for row in rows if row and row[0]}


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _priority(score: int) -> str:
    if score >= 80:
        return "high"
    if score >= 50:
        return "medium"
    return "none"


def _classify_reply(text: str) -> str:
    lowered = (text or "").lower()
    if any(word in lowered for word in ("stop", "unsubscribe", "opt out", "opt-out", "do not contact")):
        return "opt_out"
    if any(word in lowered for word in ("interested", "schedule", "consultation")):
        return "interested"
    return "follow_up"


class GrowthEngine:
    def __init__(
        self,
        db: Session,
        directory: WorkRevenueDirectory | None = None,
        source: PermittedResearch | None = None,
        mailbox: ReplyMailbox | None = None,
        mailer: MockEmailAdapter | None = None,
    ) -> None:
        self.db = db
        self.svc = GrowthAgentService(db)
        self.directory = directory or WorkRevenueDirectory(db)
        self.source = source or PermittedResearch()
        if mailbox is not None:
            self.mailbox = mailbox
        elif authorized_inbox_configured():
            self.mailbox = AuthorizedInbox(db)
        else:
            self.mailbox = ReplyMailbox()
        if mailer is not None:
            self.mailer = mailer
        elif authorized_email_configured():
            self.mailer = AuthorizedAmicorMailer()
        else:
            self.mailer = MockEmailAdapter()
        self._research_meta: dict[str, Any] = {}

    def require_storage(self) -> None:
        if not engine_tables_ready(self.db):
            raise GrowthAgentError(
                "ENGINE_STORAGE_UNAVAILABLE",
                "Growth engine storage is not provisioned",
                http_status=503,
            )

    def settings_for(self, org_id: str) -> GaEngineSettings:
        self.require_storage()
        row = self.db.query(GaEngineSettings).filter_by(organization_id=org_id).one_or_none()
        if row is None:
            row = GaEngineSettings(
                id=_id(),
                organization_id=org_id,
                geography_json={"scope": "worldwide"},
                daily_cap=DAILY_CAP_MAX,
                quiet_hours_json={"enabled": True, "start": "21:00", "end": "08:00"},
                controls_json={name: False for name in CONTROLS},
                suppression_json=[],
                services_json=[],
                ideal_customers_json=[],
                approved_channels_json=[],
            )
            self.db.add(row)
            self.db.commit()
        return row

    def public_settings(self, row: GaEngineSettings) -> dict[str, Any]:
        return {
            "organization_id": row.organization_id,
            "pilot": row.pilot or None,
            "services": list(row.services_json or []),
            "ideal_customers": list(row.ideal_customers_json or []),
            "geography": dict(row.geography_json or {}),
            "daily_cap": int(row.daily_cap),
            "approved_channels": list(row.approved_channels_json or []),
            "quiet_hours": dict(row.quiet_hours_json or {}),
            "spending_limit_usd": float(row.spending_limit_usd or 0),
            "external_actions_enabled": bool(row.external_actions_enabled),
            "emergency_paused": bool(row.emergency_paused),
            "controls": {name: bool((row.controls_json or {}).get(name)) for name in CONTROLS},
            "suppression": list(row.suppression_json or []),
            "live_send": False,
            "charge": False,
        }

    def save_settings(self, org_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        row = self.settings_for(org_id)
        if payload.get("preset") == "amicor":
            merged = dict(AMICOR_PILOT)
            for key, value in payload.items():
                if key == "preset":
                    continue
                if value in ([], {}, "", None) and key in merged:
                    continue
                merged[key] = value
            payload = merged
        services = [str(item).strip() for item in payload.get("services", row.services_json or []) if str(item).strip()]
        customers = [
            str(item).strip()
            for item in payload.get("ideal_customers", row.ideal_customers_json or [])
            if str(item).strip()
        ]
        cap = int(payload.get("daily_cap", row.daily_cap))
        if cap < 1 or cap > DAILY_CAP_MAX:
            raise GrowthAgentError("VALIDATION", "daily_cap must be from 1 to 20", http_status=422)
        channels = [str(item).strip().lower() for item in payload.get("approved_channels", row.approved_channels_json or [])]
        if any(channel not in CHANNELS for channel in channels):
            raise GrowthAgentError("VALIDATION", "approved channels are email or sms", http_status=422)
        spend = float(payload.get("spending_limit_usd", row.spending_limit_usd or 0))
        if spend < 0:
            raise GrowthAgentError("VALIDATION", "spending_limit_usd cannot be negative", http_status=422)
        controls = dict(row.controls_json or {name: False for name in CONTROLS})
        incoming = payload.get("controls") or {}
        for name in CONTROLS:
            if name in incoming:
                controls[name] = bool(incoming[name])
        row.pilot = str(payload.get("pilot", row.pilot or ""))[:40]
        row.services_json = services[:20]
        row.ideal_customers_json = customers[:20]
        row.geography_json = dict(payload.get("geography", row.geography_json or {"scope": "worldwide"}))
        row.daily_cap = cap
        row.approved_channels_json = channels
        row.quiet_hours_json = dict(payload.get("quiet_hours", row.quiet_hours_json or {}))
        row.spending_limit_usd = spend
        row.external_actions_enabled = bool(payload.get("external_actions_enabled", row.external_actions_enabled))
        row.controls_json = controls
        if "suppression" in payload:
            row.suppression_json = [str(item).strip() for item in payload.get("suppression") or [] if str(item).strip()][:50]
        row.updated_at = _now()
        self.db.commit()
        return self.public_settings(row)

    def set_pause(self, org_id: str, *, paused: bool, actor_user_id: str | None) -> dict[str, Any]:
        row = self.settings_for(org_id)
        row.emergency_paused = paused
        row.updated_at = _now()
        self.svc.audit(
            org_id,
            action="engine.pause" if paused else "engine.resume",
            entity_type="engine_settings",
            entity_id=row.id,
            actor_user_id=actor_user_id,
            summary="Emergency pause" if paused else "Emergency pause cleared",
            payload={"paused": paused, "messages_sent": False},
        )
        self.db.commit()
        return self.public_settings(row)

    def scheduled_tick(self, org_id: str, *, now: datetime, actor_user_id: str | None) -> dict[str, Any]:
        return run_due(self, org_id, now=now, actor_user_id=actor_user_id)

    def durable(self, org_id: str, window: str, moment: datetime, worker) -> dict[str, Any]:
        self.require_storage()
        moment = _aware(moment)
        settings = self.settings_for(org_id)
        if settings.emergency_paused:
            # Skip claim so a paused org does not burn the durable window.
            return {
                "status": "paused",
                "paused": True,
                "window": window,
                "messages_sent": 0,
                "cost_usd": 0,
                "live_send": False,
                "charge": False,
                "claimed": False,
                "duplicate": False,
            }
        run, action = self._claim(org_id, window, moment)
        if action == "replay":
            stored = dict(run.result_json or {})
            stored["duplicate"] = True
            return stored
        if action == "busy":
            return {
                "status": "in_progress",
                "duplicate": True,
                "messages_sent": 0,
                "cost_usd": 0,
                "live_send": False,
                "charge": False,
            }
        if action == "exhausted":
            return {**dict(run.result_json or {}), "status": "exhausted", "duplicate": True}
        try:
            # Reload pause after claim in case the owner paused mid-queue.
            settings = self.settings_for(org_id)
            if settings.emergency_paused:
                report = {
                    "status": "paused",
                    "paused": True,
                    "window": window,
                    "attempt": run.attempt_number,
                    "messages_sent": 0,
                    "live_send": False,
                    "cost_usd": 0,
                    "charge": False,
                }
                # Mark failed (not completed) so resume can reclaim this window.
                run.status = "failed"
                run.result_json = report
                run.error_code = "emergency_paused"
                run.updated_at = _now()
                self.db.commit()
                return report
            report = worker()
            if not isinstance(report, dict):
                report = {"status": "completed"}
            report["window"] = window
            report["attempt"] = run.attempt_number
            report.setdefault("messages_sent", 0)
            report.setdefault("live_send", False)
            report.setdefault("cost_usd", 0)
            report.setdefault("charge", False)
            run.status = "paused" if report.get("paused") else "completed"
            run.result_json = report
            run.error_code = ""
            run.updated_at = _now()
            self.db.commit()
            return report
        except Exception as exc:
            self.db.rollback()
            failed = self.db.query(GaEngineRun).filter_by(organization_id=org_id, window_key=window).one()
            failed.status = "failed" if failed.attempt_number < failed.max_attempts else "exhausted"
            failed.error_code = type(exc).__name__[:80]
            failed.updated_at = _now()
            self.db.commit()
            if isinstance(exc, GrowthAgentError):
                raise
            raise GrowthAgentError("ENGINE_RUN_FAILED", "Business development run failed", http_status=500) from exc

    def run(
        self,
        org_id: str,
        *,
        now: datetime,
        records: list[dict[str, Any]] | None,
        replies: list[dict[str, Any]] | None,
        actor_user_id: str | None,
        window_key: str | None = None,
    ) -> dict[str, Any]:
        settings = self.settings_for(org_id)
        moment = _aware(now)
        window = window_key or self._window_key(org_id, moment)
        if settings.emergency_paused:
            return {
                "status": "paused",
                "paused": True,
                "organization_id": org_id,
                "discoveries": 0,
                "qualified": 0,
                "messages_sent": 0,
                "cost_usd": 0,
                "live_send": False,
                "charge": False,
                "claimed": False,
                "next_actions": ["Emergency pause is on. Clear it before the next cycle."],
            }
        supplied = records

        def worker() -> dict[str, Any]:
            current = self.settings_for(org_id)
            if current.emergency_paused:
                return {
                    "status": "paused",
                    "paused": True,
                    "organization_id": org_id,
                    "discoveries": 0,
                    "qualified": 0,
                    "messages_sent": 0,
                    "cost_usd": 0,
                    "live_send": False,
                    "charge": False,
                    "research": {"provider": "skipped", "status": "paused", "fetched": 0, "matched": 0},
                }
            if not supplied:
                # Seed discovery skip list from Work & Revenue fingerprints.
                known = getattr(self.directory, "known_fingerprints", None)
                if callable(known):
                    setattr(current, "_work_revenue_fingerprints", known(org_id))
                incoming, meta = self.source.discover(current)
            else:
                incoming = list(supplied)
                meta = {
                    "provider": "owner_supplied",
                    "status": "manual",
                    "fetched": len(incoming),
                    "matched": len(incoming),
                }
            self._research_meta = meta
            report = self._execute(org_id, current, moment, incoming, list(replies or []), actor_user_id)
            report["research"] = meta
            return report

        return self.durable(org_id, window, moment, worker)

    def record_reply(
        self,
        org_id: str,
        *,
        prospect_id: str,
        text: str,
        now: datetime,
        actor_user_id: str | None,
    ) -> dict[str, Any]:
        settings = self.settings_for(org_id)
        prospect = (
            self.db.query(GaEngineProspect)
            .filter_by(organization_id=org_id, id=prospect_id)
            .one_or_none()
        )
        if prospect is None:
            raise GrowthAgentError("NOT_FOUND", "Prospect not found", http_status=404)
        prospect.reply_text = (text or "").strip()[:500]
        prospect.reply_class = _classify_reply(prospect.reply_text)
        prospect.updated_at = _now()
        if settings.emergency_paused or not (settings.controls_json or {}).get("monitoring"):
            prospect.actions_applied = False
            self.db.commit()
            return {
                "prospect_id": prospect.id,
                "reply_class": prospect.reply_class,
                "paused_or_monitoring_off": True,
                "actions_applied": False,
                "messages_sent": 0,
                "charge": False,
            }
        result = self._apply_reply(org_id, settings, prospect, _aware(now), actor_user_id)
        self.db.commit()
        return result

    def latest_report(self, org_id: str) -> dict[str, Any]:
        self.require_storage()
        run = (
            self.db.query(GaEngineRun)
            .filter_by(organization_id=org_id)
            .order_by(GaEngineRun.created_at.desc())
            .first()
        )
        if run is None or not run.result_json:
            return {
                "status": "no_report",
                "messages_sent": 0,
                "cost_usd": 0,
                "live_send": False,
                "charge": False,
            }
        return dict(run.result_json)

    def _claim(self, org_id: str, window: str, moment: datetime) -> tuple[GaEngineRun, str]:
        run = self.db.query(GaEngineRun).filter_by(organization_id=org_id, window_key=window).one_or_none()
        if run is None:
            run = GaEngineRun(
                id=_id(),
                organization_id=org_id,
                window_key=window,
                status="running",
                attempt_number=1,
                max_attempts=MAX_ATTEMPTS,
                result_json={},
            )
            self.db.add(run)
            self.db.commit()
            return run, "execute"
        if run.status == "completed" and run.result_json:
            return run, "replay"
        if run.status == "running":
            updated = run.updated_at or run.created_at
            stale = updated is None or _aware(updated) <= moment - LEASE
            if not stale:
                return run, "busy"
        if run.attempt_number >= run.max_attempts and run.status in {"failed", "exhausted", "running"}:
            run.status = "exhausted"
            self.db.commit()
            return run, "exhausted"
        run.status = "running"
        run.attempt_number = int(run.attempt_number or 0) + 1
        run.updated_at = _now()
        self.db.commit()
        return run, "execute"

    def _execute(
        self,
        org_id: str,
        settings: GaEngineSettings,
        moment: datetime,
        records: list[dict[str, Any]],
        replies: list[dict[str, Any]],
        actor_user_id: str | None,
    ) -> dict[str, Any]:
        controls = {name: bool((settings.controls_json or {}).get(name)) for name in CONTROLS}
        report: dict[str, Any] = {
            "organization_id": org_id,
            "pilot": settings.pilot or None,
            "paused": bool(settings.emergency_paused),
            "discoveries": 0,
            "qualified": 0,
            "duplicates": 0,
            "disqualified": 0,
            "capped": 0,
            "suppressed": 0,
            "employment_excluded": 0,
            "replies": 0,
            "appointments": 0,
            "proposals": 0,
            "handoffs": 0,
            "failures": 0,
            "outreach_drafts": 0,
            "messages_sent": 0,
            "cost_usd": 0,
            "live_send": False,
            "external_calendar": False,
            "charge": False,
            "cap": int(settings.daily_cap),
            "skipped_controls": [name for name, enabled in controls.items() if not enabled],
            "work_revenue": {"checked": 0, "duplicates": 0, "unavailable": 0},
            "next_actions": [],
            "duplicate": False,
            "research": dict(self._research_meta),
        }
        if settings.emergency_paused:
            report["status"] = "paused"
            report["next_actions"] = ["Emergency pause is on. Clear it before the next cycle."]
            return report
        candidates = list(records)
        if controls["research"]:
            candidates.extend(self._inbound_records(org_id))
        scored: list[tuple[int, str, dict[str, Any]]] = []
        seen: set[str] = set()
        if controls["research"] or controls["qualification"]:
            for record in candidates:
                try:
                    prepared = self._prepare_record(org_id, settings, record, seen, report)
                except GrowthAgentError:
                    report["failures"] += 1
                    continue
                if prepared is None:
                    continue
                score, reason, clean = prepared
                scored.append((score, reason, clean))
            scored.sort(
                key=lambda item: (
                    {"contract": 0, "unspecified": 1, "employment": 2}.get(
                        str(item[2].get("buyer_kind") or "unspecified"),
                        1,
                    ),
                    -item[0],
                )
            )
            qualified_budget = int(settings.daily_cap)
            for score, reason, clean in scored:
                qualified = self._store_prospect(
                    org_id,
                    settings,
                    clean,
                    score,
                    reason,
                    qualified_budget,
                    moment,
                    report,
                    controls,
                )
                if qualified:
                    qualified_budget -= 1
        if controls["monitoring"]:
            for reply in replies:
                prospect = self._prospect_for_reply(org_id, reply)
                if prospect is None:
                    report["failures"] += 1
                    continue
                prospect.reply_text = str(reply.get("text") or "").strip()[:500]
                prospect.reply_class = _classify_reply(prospect.reply_text)
                applied = self._apply_reply(org_id, settings, prospect, moment, actor_user_id)
                report["replies"] += 1
                report["appointments"] += int(applied.get("appointment_created") is True)
                report["proposals"] += int(applied.get("proposal_created") is True)
                report["handoffs"] += int(
                    applied.get("handoff_status")
                    in {"scope_requested", "operations_fulfillment_prepared"}
                )
        qualified = report["qualified"]
        report["conversion"] = round(report["appointments"] / qualified, 4) if qualified else 0
        if controls["daily_report"]:
            report["status"] = "reported"
        else:
            report["status"] = "completed_without_report_publish"
        if report["messages_sent"] == 0:
            report["next_actions"].append("No message was sent. Live outreach remains off.")
        if report["proposals"]:
            report["next_actions"].append("Proposal drafts require owner approval before a price or commitment.")
        self.svc.audit(
            org_id,
            action="engine.run",
            entity_type="engine_run",
            actor_user_id=actor_user_id,
            summary="Business development cycle finished",
            payload={
                "qualified": report["qualified"],
                "messages_sent": 0,
                "cost_usd": 0,
                "charge": False,
            },
        )
        return report

    def _prepare_record(
        self,
        org_id: str,
        settings: GaEngineSettings,
        record: dict[str, Any],
        seen: set[str],
        report: dict[str, Any],
    ) -> tuple[int, str, dict[str, Any]] | None:
        company = str(record.get("company_name") or "").strip()
        title = str(record.get("title") or "").strip()
        source_url = str(record.get("source_url") or "").strip()
        if not company or not title:
            raise GrowthAgentError("VALIDATION", "company and title are required")
        if str(record.get("buyer_kind") or "") == "employment":
            report["employment_excluded"] += 1
            report["discoveries"] += 1
            return None
        blob = " ".join(
            str(record.get(key) or "")
            for key in ("company_name", "title", "summary", "email", "location")
        )
        if SENSITIVE.search(blob):
            report["disqualified"] += 1
            report["discoveries"] += 1
            return None
        if not source_url.startswith("https://"):
            report["disqualified"] += 1
            report["discoveries"] += 1
            return None
        fingerprint = opportunity_fingerprint(
            organization_id=org_id,
            company_name=company,
            opportunity_title=title,
            source_url=source_url,
        )
        if fingerprint in seen:
            report["duplicates"] += 1
            return None
        seen.add(fingerprint)
        existing = (
            self.db.query(GaEngineProspect)
            .filter_by(organization_id=org_id, fingerprint=fingerprint)
            .one_or_none()
        )
        if existing is not None:
            report["duplicates"] += 1
            return None
        suppressed = {str(item).casefold() for item in (settings.suppression_json or [])}
        if company.casefold() in suppressed:
            report["suppressed"] += 1
            report["discoveries"] += 1
            return None
        report["work_revenue"]["checked"] += 1
        detail_fn = getattr(self.directory, "lookup_detail", None)
        if callable(detail_fn):
            work_detail = detail_fn(
                organization_id=org_id,
                company=company,
                title=title,
                source_url=source_url,
            )
        else:
            work = self.directory.lookup(
                organization_id=org_id,
                company=company,
                title=title,
                source_url=source_url,
            )
            work_detail = {
                "result": work,
                "fingerprint": fingerprint,
                "opportunity_id": None,
                "shared_opportunity_id": fingerprint,
            }
        work = str(work_detail.get("result") or "unavailable")
        if work == "duplicate":
            report["work_revenue"]["duplicates"] += 1
            report["duplicates"] += 1
            report.setdefault("work_revenue_ids", []).append(
                {
                    "fingerprint": work_detail.get("fingerprint") or fingerprint,
                    "opportunity_id": work_detail.get("opportunity_id"),
                    "shared_opportunity_id": work_detail.get("shared_opportunity_id") or fingerprint,
                }
            )
            return None
        if work == "unavailable":
            report["work_revenue"]["unavailable"] += 1
        score, reason = self._score(settings, record)
        report["discoveries"] += 1
        clean = {
            "fingerprint": fingerprint,
            "shared_opportunity_id": work_detail.get("shared_opportunity_id") or fingerprint,
            "work_opportunity_id": work_detail.get("opportunity_id"),
            "company_name": company[:200],
            "title": title[:200],
            "source_url": source_url[:500],
            "source_name": str(record.get("source_name") or "permitted public source")[:120],
            "location": str(record.get("location") or "")[:120],
            "country": str(record.get("country") or "")[:8],
            "summary": str(record.get("summary") or "")[:500],
            "email": str(record.get("email") or "").strip().lower()[:254],
            "inbound": bool(record.get("inbound")),
            "buyer_kind": str(record.get("buyer_kind") or "unspecified")[:20],
            "marketing_consent": record.get("marketing_consent") is True,
            "work_result": work,
        }
        return score, reason, clean

    def _score(self, settings: GaEngineSettings, record: dict[str, Any]) -> tuple[int, str]:
        services = [str(item).strip() for item in (settings.services_json or []) if str(item).strip()]
        decision = assess_opportunity(record, services)
        if not decision["qualified"]:
            return 0, str(decision["reason"])
        geography = settings.geography_json or {}
        if geography.get("scope") != "worldwide":
            country = str(record.get("country") or "")
            allowed = {str(item) for item in geography.get("countries") or []}
            if country not in allowed:
                return 0, "outside_geography"
        rank = float(decision.get("rank_score") or 0)
        if rank > 0:
            score = min(100, max(50, int(round(rank))))
        else:
            score = 60 + min(len(decision["categories"]), 3) * 10
            if decision["buyer_kind"] == "contract":
                score += 15
            if record.get("inbound"):
                score += 10
        if decision.get("verification") == "potential":
            return min(score, 49), "potential_match"
        return min(score, 100), "service_fit"

    def _store_prospect(
        self,
        org_id: str,
        settings: GaEngineSettings,
        clean: dict[str, Any],
        score: int,
        reason: str,
        budget: int,
        moment: datetime,
        report: dict[str, Any],
        controls: dict[str, bool],
    ) -> bool:
        status = "disqualified"
        if reason == "service_fit" and score >= 50:
            if budget > 0 and controls["qualification"]:
                status = "qualified"
                report["qualified"] += 1
            elif not controls["qualification"]:
                status = "discovered"
            else:
                status = "capped"
                report["capped"] += 1
        else:
            report["disqualified"] += 1
        # Default remains synthetic for Growth engine discovery cycles.
        # Genuine buyer leads are persisted via marketing buyer_leads bridge
        # (is_synthetic=False) or when a record is explicitly marked.
        force_synthetic = clean.get("force_synthetic") is True
        marked_synthetic = clean.get("is_synthetic")
        if force_synthetic:
            is_synthetic = True
        elif marked_synthetic is False:
            is_synthetic = False
        elif clean.get("work_result") in {"research_bridge", "imported"}:
            is_synthetic = False
        else:
            is_synthetic = True
        prospect = GaEngineProspect(
            id=_id(),
            organization_id=org_id,
            fingerprint=clean["fingerprint"],
            company_name=clean["company_name"],
            title=clean["title"],
            source_url=clean["source_url"],
            source_name=clean["source_name"],
            location=clean["location"],
            country=clean["country"],
            summary=clean["summary"],
            email=clean["email"],
            score=score,
            fit_reason=reason,
            priority=_priority(score) if status == "qualified" else "none",
            status=status,
            inbound=clean["inbound"],
            work_result=clean["work_result"],
            is_synthetic=is_synthetic,
        )
        if status == "qualified":
            contact = self.svc._upsert_contact(
                org_id,
                name=clean["company_name"],
                email=clean["email"] or None,
                source="growth_engine",
                is_synthetic_demo=is_synthetic,
            )
            prospect.contact_id = contact.id
            contact.lead_state = "qualified"
            contact.notes = f"Source: {clean['source_url']}"[:2000]
            if clean.get("marketing_consent"):
                self.svc.record_consent(
                    org_id,
                    contact_id=contact.id,
                    channel="email",
                    purpose="marketing",
                    status="opted_in",
                    collection_source="owner_recorded_test_consent",
                    actor_user_id=None,
                )
        self.db.add(prospect)
        self.db.flush()
        if status == "qualified" and controls["outreach"]:
            self._draft_outreach(org_id, settings, prospect, "initial", moment, report)
        return status == "qualified"

    def _draft_outreach(
        self,
        org_id: str,
        settings: GaEngineSettings,
        prospect: GaEngineProspect,
        kind: str,
        moment: datetime,
        report: dict[str, Any] | None,
    ) -> GaEngineOutreach | None:
        existing = (
            self.db.query(GaEngineOutreach)
            .filter_by(organization_id=org_id, prospect_id=prospect.id, kind=kind)
            .one_or_none()
        )
        if existing is not None:
            return existing
        profile = self.svc._profile(org_id)
        timezone_name = profile.timezone if profile is not None else "America/Chicago"
        channel = str((settings.approved_channels_json or ["email"])[0] if settings.approved_channels_json else "email")
        body = (
            f"{prospect.company_name}: AMICOR can discuss {prospect.title}. "
            f"This note cites {prospect.source_url}. Reply STOP to opt out. "
            "No payment is requested in this draft."
        )
        status, scheduled = self._outreach_status(org_id, settings, prospect, channel, moment, timezone_name)
        row = GaEngineOutreach(
            id=_id(),
            organization_id=org_id,
            prospect_id=prospect.id,
            kind=kind,
            channel=channel,
            body=body,
            status=status,
            scheduled_for=scheduled.replace(tzinfo=None) if scheduled is not None else None,
            messages_sent=False,
            attempt_number=1,
            max_attempts=MAX_ATTEMPTS,
        )
        self.db.add(row)
        if report is not None:
            report["outreach_drafts"] += 1
        return row

    def _outreach_status(
        self,
        org_id: str,
        settings: GaEngineSettings,
        prospect: GaEngineProspect,
        channel: str,
        moment: datetime,
        timezone_name: str,
    ) -> tuple[str, datetime | None]:
        if channel not in set(settings.approved_channels_json or []):
            return "blocked_unauthorized", None
        contact_blocked = False
        marketing = None
        if prospect.contact_id:
            contact = self.svc._org_query(GaContact, org_id).filter_by(id=prospect.contact_id).one_or_none()
            contact_blocked = bool(contact and contact.do_not_contact)
            marketing = self.svc._latest_consent_status(org_id, prospect.contact_id, "marketing")
        if contact_blocked or marketing == "opted_out":
            return "suppressed", None
        if marketing != "opted_in":
            return "held_consent", None
        if in_quiet_hours(moment, settings.quiet_hours_json, tz_name=timezone_name):
            return "draft_quiet_hours", next_send_after_quiet_hours(
                moment, settings.quiet_hours_json, tz_name=timezone_name
            )
        if REAL_EMAIL_SEND or REAL_SMS_SEND:
            return "ready_unsent", moment
        return "ready_unsent", moment

    def _apply_reply(
        self,
        org_id: str,
        settings: GaEngineSettings,
        prospect: GaEngineProspect,
        moment: datetime,
        actor_user_id: str | None,
    ) -> dict[str, Any]:
        controls = settings.controls_json or {}
        result: dict[str, Any] = {
            "prospect_id": prospect.id,
            "reply_class": prospect.reply_class,
            "appointment_created": False,
            "proposal_created": False,
            "handoff_status": "not_requested",
            "messages_sent": 0,
            "charge": False,
            "actions_applied": False,
        }
        if prospect.reply_class == "opt_out":
            self._suppress(org_id, settings, prospect, actor_user_id)
            prospect.actions_applied = True
            result["actions_applied"] = True
            result["handoff_status"] = "suppressed"
            return result
        if prospect.reply_class == "follow_up" and controls.get("outreach"):
            self._draft_outreach(org_id, settings, prospect, "follow_up", moment + timedelta(days=2), None)
            prospect.actions_applied = True
            result["actions_applied"] = True
            return result
        if prospect.reply_class != "interested":
            return result
        if prospect.contact_id is None:
            contact = self.svc._upsert_contact(
                org_id,
                name=prospect.company_name,
                email=prospect.email or None,
                source="growth_engine_reply",
                is_synthetic_demo=True,
            )
            prospect.contact_id = contact.id
        if controls.get("scheduling") and not prospect.appointment_id:
            booked = self._book(org_id, prospect, moment, actor_user_id)
            if booked:
                prospect.appointment_id = booked["id"]
                result["appointment_created"] = True
        if controls.get("proposals"):
            proposal = self._proposal(org_id, prospect)
            result["proposal_created"] = proposal is not None
        if controls.get("operations_handoff"):
            result["handoff_status"] = self._handoff(org_id, prospect, actor_user_id)
        prospect.actions_applied = True
        result["actions_applied"] = True
        return result

    def _suppress(
        self,
        org_id: str,
        settings: GaEngineSettings,
        prospect: GaEngineProspect,
        actor_user_id: str | None,
    ) -> None:
        prospect.status = "suppressed"
        names = list(settings.suppression_json or [])
        if prospect.company_name not in names:
            names.append(prospect.company_name)
            settings.suppression_json = names
        if prospect.contact_id:
            contact = self.svc._org_query(GaContact, org_id).filter_by(id=prospect.contact_id).one_or_none()
            if contact is not None:
                contact.do_not_contact = True
            self.svc.record_consent(
                org_id,
                contact_id=prospect.contact_id,
                channel="email",
                purpose="marketing",
                status="opted_out",
                collection_source="growth_engine_reply",
                actor_user_id=actor_user_id,
            )

    def _book(
        self,
        org_id: str,
        prospect: GaEngineProspect,
        moment: datetime,
        actor_user_id: str | None,
    ) -> dict[str, Any] | None:
        if REAL_CALENDAR_WRITE:
            return None
        start = (moment + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
        try:
            return self.svc.book_appointment(
                org_id,
                contact_id=prospect.contact_id or "",
                service_code="consult",
                starts_at_utc=start.isoformat().replace("+00:00", "Z"),
                idempotency_key=f"engine-{prospect.id}",
                actor_user_id=actor_user_id,
                is_synthetic_demo=True,
            )
        except GrowthAgentError:
            return None

    def _proposal(self, org_id: str, prospect: GaEngineProspect) -> GaEngineProposal | None:
        existing = (
            self.db.query(GaEngineProposal)
            .filter_by(organization_id=org_id, prospect_id=prospect.id)
            .one_or_none()
        )
        if existing is not None:
            return None
        row = GaEngineProposal(
            id=_id(),
            organization_id=org_id,
            prospect_id=prospect.id,
            summary=(
                f"Draft consultation proposal for {prospect.company_name}. "
                "Price, commitment, and contract require owner approval."
            ),
            status="owner_approval_required",
            price_approved=False,
            charge=False,
        )
        self.db.add(row)
        self.db.flush()
        return row

    def _handoff(self, org_id: str, prospect: GaEngineProspect, actor_user_id: str | None) -> str:
        if not prospect.contact_id:
            return "consent_required"
        self.svc.record_consent(
            org_id,
            contact_id=prospect.contact_id,
            channel="email",
            purpose="transactional",
            status="opted_in",
            collection_source="growth_engine_consultation",
            actor_user_id=actor_user_id,
        )
        conversation = GaConversation(
            id=_id(),
            organization_id=org_id,
            contact_id=prospect.contact_id,
            status="open",
            handler="human",
            subject=f"Consultation {prospect.company_name}"[:300],
            is_synthetic_demo=True,
        )
        self.db.add(conversation)
        self.db.flush()
        try:
            scope = self.svc.request_operations_scope(
                org_id,
                conversation.id,
                package="supervised_intake",
                actor_user_id=actor_user_id,
            )
        except GrowthAgentError:
            return "consent_required"
        from app.core.nova.growth_agent.engine_operations import prepare_fulfillment

        fulfillment = prepare_fulfillment(
            self,
            org_id,
            prospect_id=prospect.id,
            now=_now(),
            actor_user_id=actor_user_id,
            owner_approved=True,
        )
        coordination = prepare_coordination(
            organization_id=org_id,
            prospect_id=prospect.id,
            company_name=prospect.company_name,
            opportunity_title=prospect.title,
            source_url=prospect.source_url or "",
            stage="owner_approved_fulfillment_ready",
        )
        self.svc.audit(
            org_id,
            action="engine.central_intelligence.prepared",
            entity_type="engine_prospect",
            entity_id=prospect.id,
            actor_user_id=actor_user_id,
            summary="Central Intelligence coordination prepared for Operations",
            payload={
                "opportunity_id": coordination["opportunity_id"],
                "fingerprint": coordination["fingerprint"],
                "correlation_id": coordination["correlation_id"],
                "handoff_ref": fulfillment.get("handoff_ref"),
                "operations_connected": fulfillment.get("operations_connected"),
                "live_email": False,
                "charge": False,
                "enterprise_issue_593": "deferred",
            },
        )
        proposal = (
            self.db.query(GaEngineProposal)
            .filter_by(organization_id=org_id, prospect_id=prospect.id)
            .one_or_none()
        )
        if proposal is not None:
            if fulfillment.get("status") == "prepared" and scope.get("charge") is False:
                proposal.handoff_status = "operations_fulfillment_prepared"
            else:
                proposal.handoff_status = "scope_requested" if scope.get("charge") is False else "blocked"
        if fulfillment.get("status") == "prepared" and scope.get("charge") is False:
            return "operations_fulfillment_prepared"
        return "scope_requested" if scope.get("charge") is False else "blocked"

    def mailbox_status(self, *, probe: bool = False) -> dict[str, Any]:
        return mailbox_readiness(probe=probe)

    def delivery_prep(self) -> dict[str, Any]:
        prep = compliant_delivery_prep()
        prep["reply_monitoring"] = reply_monitoring_status()
        prep["coordination"] = coordination_status()
        return prep

    def prepare_operations_fulfillment(
        self,
        org_id: str,
        *,
        prospect_id: str,
        now: datetime,
        actor_user_id: str | None,
        owner_approved: bool = True,
    ) -> dict[str, Any]:
        from app.core.nova.growth_agent.engine_operations import prepare_fulfillment

        return prepare_fulfillment(
            self,
            org_id,
            prospect_id=prospect_id,
            now=now,
            actor_user_id=actor_user_id,
            owner_approved=owner_approved,
        )

    def central_intelligence_status(self) -> dict[str, Any]:
        return coordination_status()

    def _inbound_records(self, org_id: str) -> list[dict[str, Any]]:
        from app.core.nova.growth_agent.models import GaWebsiteInquiry

        rows = (
            self.db.query(GaWebsiteInquiry)
            .filter_by(organization_id=org_id, status="needs_review")
            .all()
        )
        found = []
        for row in rows:
            kind = inquiry_kind(email=row.email or "", is_synthetic=row.is_synthetic is True)
            if kind != "customer":
                continue
            if not row.company:
                continue
            product = " ".join(str(row.product or "crm support").split()) or "crm support"
            found.append({
                "company_name": row.company,
                "title": product[:200],
                "source_url": "https://getamicor.com/growth-agent/",
                "source_name": "customer inquiry",
                "summary": f"Customer inquiry requested {product}"[:500],
                "email": row.email or "",
                "country": "US",
                "inbound": True,
            })
        return found

    def _prospect_for_reply(self, org_id: str, reply: dict[str, Any]) -> GaEngineProspect | None:
        prospect_id = str(reply.get("prospect_id") or "")
        if prospect_id:
            return (
                self.db.query(GaEngineProspect)
                .filter_by(organization_id=org_id, id=prospect_id)
                .one_or_none()
            )
        email = str(reply.get("email") or "").strip().lower()
        if email:
            by_email = (
                self.db.query(GaEngineProspect)
                .filter_by(organization_id=org_id, email=email)
                .one_or_none()
            )
            if by_email is not None:
                return by_email
        company = str(reply.get("company_name") or "").strip()
        if not company:
            return None
        return (
            self.db.query(GaEngineProspect)
            .filter_by(organization_id=org_id, company_name=company)
            .one_or_none()
        )

    def collect_replies(self, org_id: str, *, now: datetime, actor_user_id: str | None) -> dict[str, Any]:
        from app.core.nova.growth_agent.engine_mail import collect_replies

        return collect_replies(self, org_id, now=now, actor_user_id=actor_user_id)

    def dispatch_ready(self, org_id: str, *, now: datetime, actor_user_id: str | None) -> dict[str, Any]:
        from app.core.nova.growth_agent.engine_mail import dispatch_ready

        return dispatch_ready(self, org_id, now=now, actor_user_id=actor_user_id)

    def daily_report(self, org_id: str, discovery: dict[str, Any]) -> dict[str, Any]:
        from app.core.nova.growth_agent.engine_mail import daily_report

        return daily_report(org_id, discovery)

    def _window_key(self, org_id: str, moment: datetime) -> str:
        profile = self.svc._profile(org_id)
        name = profile.timezone if profile is not None else "America/Chicago"
        try:
            zone = ZoneInfo(name)
        except Exception:
            zone = ZoneInfo("America/Chicago")
        return moment.astimezone(zone).date().isoformat()
