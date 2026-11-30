"""HTTP API for Nova Growth Agent. Default-off via NOVA_GROWTH_AGENT_ENABLED."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.auth import UserContext, get_current_user_context
from app.core.nova.growth_agent.errors import GrowthAgentError
from app.core.nova.growth_agent.flags import growth_agent_enabled, live_flags, widget_public_enabled
from app.core.nova.growth_agent.demo import run_synthetic_demo
from app.core.nova.growth_agent.schemas import (
    AgentStateIn,
    OrgScoped,
    AvailabilityIn,
    BookIn,
    ConsentIn,
    LeadUpdateIn,
    CheckoutConfirmIn,
    EngineFulfillmentIn,
    EngineReplyIn,
    EngineRunIn,
    EngineSettingsIn,
    OperationsScopeIn,
    ProfileUpsertIn,
    RescheduleIn,
    RetentionIn,
    RetentionScheduleTickIn,
    WidgetChatIn,
    WidgetCreateIn,
    WorkerTickIn,
    WorkflowExecuteIn,
    WorkflowPreviewIn,
)
from app.core.nova.growth_agent.service import GrowthAgentService
from app.core.nova.growth_agent.tenant import require_growth_owner, resolve_org
from app.db.session import get_db

router = APIRouter(
    prefix="/api/nova/growth-agent",
    tags=["nova-growth-agent"],
)


def _svc(db: Session = Depends(get_db)) -> GrowthAgentService:
    return GrowthAgentService(db)


def _org(user: UserContext, organization_id: str | None) -> str:
    try:
        return resolve_org(user, organization_id)
    except GrowthAgentError as exc:
        raise HTTPException(status_code=exc.http_status, detail=exc.message) from exc


def _handle(exc: GrowthAgentError) -> None:
    raise HTTPException(status_code=exc.http_status, detail=exc.as_dict()) from exc


@router.get("/flags")
def get_flags(user: UserContext = Depends(require_growth_owner)) -> dict[str, Any]:
    return {"flags": live_flags(), "user": user.email}


@router.get("/health")
def health(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return svc.health(_org(user, organization_id))


@router.get("/plans")
def plans(user: UserContext = Depends(require_growth_owner)) -> dict[str, Any]:
    from app.core.nova.growth_agent.commercial import plan_catalog

    return plan_catalog()


@router.get("/retention")
def retention(user: UserContext = Depends(require_growth_owner)) -> dict[str, Any]:
    return GrowthAgentService.retention_policy()


@router.get("/profile")
def get_profile(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return svc.get_profile(_org(user, organization_id))


@router.post("/profile")
def upsert_profile(
    body: ProfileUpsertIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.upsert_profile(
            org,
            user.user_id,
            body.model_dump(),
            activate=body.activate,
            preview_only=body.preview_only,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/agent")
def agent_state(
    body: AgentStateIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.set_agent_state(
            org,
            paused=body.paused,
            disabled=body.disabled,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/widget/installations")
def create_widget(
    body: WidgetCreateIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.create_widget_installation(
            org,
            domain=body.domain,
            branding=body.branding,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/widget/chat")
def widget_chat(
    body: WidgetChatIn,
    request: Request,
    origin: str | None = Header(default=None, alias="Origin"),
    embed_origin: str | None = Header(default=None, alias="X-Amicor-Growth-Origin"),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    # Public embed requires both master + widget flags. Signed token alone is
    # not enough when NOVA_GROWTH_AGENT_WIDGET_ENABLED is unset.
    if not live_flags().get("GROWTH_AGENT_ENABLED") or not widget_public_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent widget disabled")
    try:
        return svc.widget_chat(
            token=body.token,
            origin=origin or embed_origin or request.headers.get("Referer"),
            message=body.message,
            conversation_id=body.conversation_id,
            visitor_name=body.visitor_name,
            visitor_email=body.visitor_email,
            consent_marketing=body.consent_marketing,
            consent_transactional=body.consent_transactional,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.get("/counts")
def workspace_counts(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Owner-only tenant-scoped summary; never invoke schema initialization or fetch PII."""
    from app.core.nova.growth_agent.models import GaAppointment, GaContact, GaConversation

    org = _org(user, organization_id)
    return {"counts": {
        "leads": db.query(GaContact).filter(GaContact.organization_id == org).count(),
        "conversations": db.query(GaConversation).filter(GaConversation.organization_id == org).count(),
        "appointments": db.query(GaAppointment).filter(GaAppointment.organization_id == org).count(),
    }}


@router.get("/leads")
def list_leads(
    organization_id: str | None = None,
    q: str | None = None,
    state: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, organization_id)
    return {"leads": svc.list_leads(org, q=q, state=state)}


@router.patch("/leads/{contact_id}")
def update_lead(
    contact_id: str,
    body: LeadUpdateIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.update_lead(
            org,
            contact_id,
            lead_state=body.lead_state,
            notes=body.notes,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/consent")
def record_consent(
    body: ConsentIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.record_consent(
            org,
            contact_id=body.contact_id,
            channel=body.channel,
            purpose=body.purpose,
            status=body.status,
            collection_source=body.collection_source,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.get("/conversations")
def list_conversations(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return {"conversations": svc.list_conversations(_org(user, organization_id))}


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    try:
        return svc.get_conversation(_org(user, organization_id), conversation_id)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/conversations/{conversation_id}/handoff")
def handoff(
    conversation_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    try:
        return svc.handoff_conversation(
            _org(user, organization_id),
            conversation_id,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/conversations/{conversation_id}/operations-scope")
def operations_scope(
    conversation_id: str,
    body: OperationsScopeIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    """Owner scope review for the supervised package. Does not create a charge."""
    try:
        return svc.request_operations_scope(
            _org(user, None),
            conversation_id,
            package=body.package,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.get("/customer/workspace")
def growth_customer_workspace(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Customer view for the signed-in organization. Payment stays unapproved."""
    from app.core.nova.growth_agent.customer_access import customer_workspace
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent is disabled")
    try:
        subscription = None
        if str(user.organization_id or "").strip() not in {"", "global"}:
            commercial = SupervisedCommercial(db)
            row = commercial.latest(user.organization_id)
            if row is not None:
                subscription = commercial.public_row(row, duplicate=False)
        return customer_workspace(user.organization_id, organization_id, subscription)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/customer/checkout")
def growth_customer_checkout(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepare the $79 supervised checkout. Does not call Stripe."""
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent is disabled")
    try:
        return SupervisedCommercial(db).prepare_checkout(
            user.organization_id,
            user.user_id,
            email=str(user.email or ""),
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/customer/checkout/confirm")
def growth_customer_confirm(
    body: CheckoutConfirmIn,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Unlock the workspace only after a verified paid test checkout."""
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent is disabled")
    try:
        return SupervisedCommercial(db).confirm_checkout(user.organization_id, body.session_id, user.user_id)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.get("/billing/live-proposal")
def growth_live_proposal(user: UserContext = Depends(require_growth_owner)) -> dict[str, Any]:
    """Reviewed live price and webhook package. Does not call Stripe."""
    del user
    from app.core.nova.growth_agent.live_release import live_stripe_proposal

    return live_stripe_proposal()


@router.post("/billing/webhook")
async def growth_billing_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Verify a Growth webhook. Operations webhook secrets are not accepted here."""
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial

    commercial = SupervisedCommercial(db)
    try:
        event = commercial.verify_webhook(await request.body(), request.headers.get("stripe-signature"))
        return commercial.apply_webhook(event)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/customer/subscription/activate")
def growth_customer_activate(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Payment is required. This route cannot unlock the workspace by itself."""
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent is disabled")
    try:
        return SupervisedCommercial(db).activate(user.organization_id, user.user_id)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/customer/subscription/cancel")
def growth_customer_cancel(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cancel the signed-in organization's supervised subscription."""
    from app.core.nova.growth_agent.supervised_billing import SupervisedCommercial

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent is disabled")
    try:
        return SupervisedCommercial(db).cancel(user.organization_id, user.user_id)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/workflows/preview")
def workflow_preview(
    body: WorkflowPreviewIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.preview_workflow(
            org,
            workflow_code=body.workflow_code,
            contact_id=body.contact_id,
            conversation_id=body.conversation_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/workflows/execute")
def workflow_execute(
    body: WorkflowExecuteIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.approve_and_execute_workflow(
            org,
            run_id=body.run_id,
            dry_run=body.dry_run,
            actor_user_id=user.user_id,
            idempotency_key=body.idempotency_key,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/workflows/recover")
def workflow_recover(
    organization_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    """Reclaim queued/retrying mock deliveries after process restart."""
    try:
        return svc.recover_pending_deliveries(
            _org(user, organization_id),
            actor_user_id=user.user_id,
            limit=limit,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/workflows/worker/tick")
def workflow_worker_tick(
    body: WorkerTickIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run one mock-worker batch for this tenant (never live delivery)."""
    from app.core.nova.growth_agent.flags import background_worker_enabled, growth_agent_enabled
    from app.core.nova.growth_agent.worker import MockDeliveryWorker
    from sqlalchemy.orm import sessionmaker

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent disabled")
    if not background_worker_enabled():
        raise HTTPException(
            status_code=404,
            detail="Mock background worker disabled (set NOVA_GROWTH_AGENT_BACKGROUND_WORKER=true)",
        )
    org = _org(user, body.organization_id)
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    worker = MockDeliveryWorker(factory, organization_id=org, worker_id=f"tick-{user.user_id[:8]}")
    result = worker.run_once(limit=body.limit)
    result["distinction"] = "mock_only"
    result["live_send"] = False
    return result


@router.get("/diagnostics")
def diagnostics(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return svc.diagnostics(_org(user, organization_id))


@router.post("/retention/preview")
def retention_preview(
    body: RetentionIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    try:
        return svc.retention_preview(_org(user, body.organization_id), batch_limit=body.batch_limit)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/retention/execute")
def retention_execute(
    body: RetentionIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    try:
        return svc.retention_execute(
            _org(user, body.organization_id),
            batch_limit=body.batch_limit,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/retention/schedule/tick")
def retention_schedule_tick(
    body: RetentionScheduleTickIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run one scheduled-retention batch for this tenant (dry-run unless delete enabled)."""
    from sqlalchemy.orm import sessionmaker

    from app.core.nova.growth_agent.flags import growth_agent_enabled, retention_schedule_enabled
    from app.core.nova.growth_agent.retention_schedule import RetentionScheduler

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent disabled")
    if not retention_schedule_enabled():
        raise HTTPException(
            status_code=404,
            detail=(
                "Retention schedule disabled "
                "(set NOVA_GROWTH_AGENT_RETENTION_SCHEDULE_ENABLED=true)"
            ),
        )
    org = _org(user, body.organization_id)
    factory = sessionmaker(bind=db.get_bind(), expire_on_commit=False)
    scheduler = RetentionScheduler(
        factory,
        organization_id=org,
        scheduler_id=f"tick-ret-{user.user_id[:8]}",
    )
    result = scheduler.run_once(
        limit=body.limit,
        window_key=body.window_key,
        ensure=body.ensure,
    )
    result["distinction"] = "scheduled_retention"
    result["owner_triggered"] = True
    return result


@router.get("/appointments")
def list_appointments(
    organization_id: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return {"appointments": svc.list_appointments(_org(user, organization_id), limit=limit)}


@router.get("/availability")
def availability(
    service_code: str = Query(...),
    day: str = Query(...),
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    try:
        return svc.list_availability(
            _org(user, organization_id),
            service_code=service_code,
            day=day,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/appointments")
def book(
    body: BookIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.book_appointment(
            org,
            contact_id=body.contact_id,
            service_code=body.service_code,
            starts_at_utc=body.starts_at_utc,
            idempotency_key=body.idempotency_key,
            conversation_id=body.conversation_id,
            actor_user_id=user.user_id,
            is_synthetic_demo=body.is_synthetic_demo,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/appointments/{appointment_id}/cancel")
def cancel_appt(
    appointment_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    try:
        return svc.cancel_appointment(
            _org(user, organization_id),
            appointment_id,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/appointments/{appointment_id}/reschedule")
def reschedule_appt(
    appointment_id: str,
    body: RescheduleIn,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    org = _org(user, body.organization_id)
    try:
        return svc.reschedule_appointment(
            org,
            appointment_id,
            starts_at_utc=body.starts_at_utc,
            idempotency_key=body.idempotency_key,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.get("/analytics")
def analytics(
    days: int = Query(default=30, ge=1, le=90),
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return svc.analytics(_org(user, organization_id), days=days)


@router.get("/audit")
def audit(
    limit: int = Query(default=100, ge=1, le=500),
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return {"events": svc.audit_history(_org(user, organization_id), limit=limit)}


@router.get("/export")
def export_org(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    return svc.export_org(_org(user, organization_id))


@router.post("/demo/synthetic")
def synthetic_demo(
    organization_id: str | None = None,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.flags import demo_mode_enabled, growth_agent_enabled

    if not growth_agent_enabled():
        raise HTTPException(status_code=404, detail="Growth Agent disabled")
    if not demo_mode_enabled():
        raise HTTPException(
            status_code=404,
            detail="Synthetic demo disabled (set NOVA_GROWTH_AGENT_DEMO_MODE=true)",
        )
    org = _org(user, organization_id)
    try:
        result = run_synthetic_demo(db, organization_id=org, owner_user_id=user.user_id)
        result["demo_mode_flag"] = True
        return result
    except GrowthAgentError as exc:
        _handle(exc)
        raise


def _engine_now(raw: str | None):
    from datetime import datetime, timezone

    if not raw:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


@router.get("/engine/settings")
def engine_settings(
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).public_settings(GrowthEngine(db).settings_for(_org(user, None)))
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.put("/engine/settings")
def save_engine_settings(
    body: EngineSettingsIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).save_settings(_org(user, None), body.model_dump(exclude_unset=True))
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/engine/pause")
def engine_pause(
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).set_pause(_org(user, None), paused=True, actor_user_id=user.user_id)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/engine/resume")
def engine_resume(
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).set_pause(_org(user, None), paused=False, actor_user_id=user.user_id)
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/engine/run")
def engine_run(
    body: EngineRunIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).run(
            _org(user, None),
            now=_engine_now(body.now),
            records=body.records,
            replies=body.replies,
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/engine/replies")
def engine_reply(
    body: EngineReplyIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).record_reply(
            _org(user, None),
            prospect_id=body.prospect_id,
            text=body.text,
            now=_engine_now(body.now),
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.get("/engine/report")
def engine_report(
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).latest_report(_org(user, None))
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.post("/engine/tick")
def engine_tick(
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).scheduled_tick(
            _org(user, None),
            now=_engine_now(None),
            actor_user_id=user.user_id,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


@router.get("/engine/mailbox")
def engine_mailbox(
    probe: bool = Query(False),
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Verify the existing AMICOR business mailbox. Never sends mail."""
    from app.core.nova.growth_agent.engine import GrowthEngine

    _ = (user, db)  # owner gate + storage session
    return GrowthEngine(db).mailbox_status(probe=probe)


@router.get("/engine/delivery-prep")
def engine_delivery_prep(
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepared reply monitoring and compliant delivery. Live send stays off."""
    from app.core.nova.growth_agent.engine import GrowthEngine

    _ = user
    return GrowthEngine(db).delivery_prep()


@router.get("/engine/coordination")
def engine_coordination(
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Prepared Central Intelligence coordination layer (issue #542). #593 deferred."""
    from app.core.nova.growth_agent.engine import GrowthEngine

    _ = (user, db)
    return GrowthEngine(db).central_intelligence_status()


@router.post("/engine/operations-fulfillment")
def engine_operations_fulfillment(
    body: EngineFulfillmentIn,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Connect owner-approved opportunities to Nova Operations Agent (prep only)."""
    from app.core.nova.growth_agent.engine import GrowthEngine

    try:
        return GrowthEngine(db).prepare_operations_fulfillment(
            _org(user, None),
            prospect_id=body.prospect_id,
            now=_engine_now(body.now),
            actor_user_id=user.user_id,
            owner_approved=body.owner_approved,
        )
    except GrowthAgentError as exc:
        _handle(exc)
        raise


# Owner-scoped website inquiries, disabled when no reviewed data adapter exists.
from app.core.nova.growth_agent.website_inquiries import router as website_inquiries_router
router.include_router(website_inquiries_router)


# Owner-only, default-OFF campaign metadata preview. Does not ingest creative
# assets or interact with the public widget, lead storage or live transports.
from pydantic import BaseModel as _CampaignBaseModel, ConfigDict as _CampaignConfigDict
from fastapi import Response as _CampaignResponse
from app.core.nova.growth_agent.campaign_preview import (
    CampaignPreviewDenied, build_campaign_preview, campaign_preview_enabled,
)


class CampaignAssetPreviewIn(_CampaignBaseModel):
    model_config = _CampaignConfigDict(extra="forbid")
    organization_id: str
    campaign_id: str
    studio_project_id: str
    asset_id: str


@router.post("/campaign-assets/preview")
def campaign_asset_preview(
    body: CampaignAssetPreviewIn,
    response: _CampaignResponse,
    user: UserContext = Depends(require_growth_owner),
    svc: GrowthAgentService = Depends(_svc),
) -> dict[str, Any]:
    """Read-only draft view; identifiers are not trusted approval evidence."""
    response.headers["Cache-Control"] = "private, no-store"
    if not campaign_preview_enabled():
        raise HTTPException(status_code=404, detail="Campaign preview disabled")
    # Resolve no global scope or support-role cross-tenant bypass.
    if (user.role != "admin" or not user.organization_id
            or body.organization_id != user.organization_id):
        raise HTTPException(status_code=403, detail="Owner tenant required")
    try:
        org = _org(user, body.organization_id)
        profile = svc.get_profile(org)
        return build_campaign_preview(
            organization_id=org,
            owner_user_id=user.user_id,
            owner_role=user.role,
            session_organization_id=user.organization_id,
            campaign_id=body.campaign_id,
            studio_project_id=body.studio_project_id,
            asset_id=body.asset_id,
            profile=profile,
        )
    except CampaignPreviewDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


# Review queue APIs are disabled independently from the campaign preview.
# Explicit schema provisioning is separate and never performed by GET/POST.
from app.core.nova.growth_agent.campaign_registry import (
    CampaignReviewRegistry, CampaignRegistryDenied, CampaignRegistryUnavailable,
)
import os as _campaign_os


def _campaign_review_enabled() -> bool:
    return (
        _campaign_os.getenv("NOVA_GA_CAMPAIGN_REVIEW_ENABLED") == "true"
        and _campaign_os.getenv("NOVA_GROWTH_CAMPAIGN_LIVE_ENABLED") != "true"
    )


def _campaign_review_owner(user: UserContext, organization_id: str) -> str:
    if not _campaign_review_enabled():
        raise HTTPException(status_code=404, detail="Campaign review queue disabled")
    if (user.role != "admin" or not user.organization_id
            or organization_id != user.organization_id):
        raise HTTPException(status_code=403, detail="Exact owner tenant required")
    return _org(user, organization_id)


class CampaignReviewRegisterIn(_CampaignBaseModel):
    model_config = _CampaignConfigDict(extra="forbid")
    organization_id: str
    campaign_id: str
    studio_project_id: str
    asset_id: str


@router.post("/campaign-assets/reviews")
def register_campaign_review(
    body: CampaignReviewRegisterIn,
    response: _CampaignResponse,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Queue an *unverified* Studio reference; no publishing, contact, or lead."""
    response.headers["Cache-Control"] = "private, no-store"
    org = _campaign_review_owner(user, body.organization_id)
    # Never allow a real/activated Growth profile into the fictional review lane.
    profile = GrowthAgentService(db).get_profile(org)
    try:
        build_campaign_preview(
            organization_id=org, owner_user_id=user.user_id,
            owner_role=user.role, session_organization_id=user.organization_id,
            campaign_id=body.campaign_id, asset_id=body.asset_id,
            studio_project_id=body.studio_project_id,
            profile=profile, enabled=True,
        )
    except CampaignPreviewDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    try:
        result, outcome = CampaignReviewRegistry(db).register(
            org=org, owner_id=user.user_id, campaign_id=body.campaign_id,
            project_id=body.studio_project_id, asset_id=body.asset_id,
        )
        return {"outcome": outcome, "review": result}
    except CampaignRegistryUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except CampaignRegistryDenied as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/campaign-assets/reviews")
def list_campaign_reviews(
    organization_id: str,
    response: _CampaignResponse,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    org = _campaign_review_owner(user, organization_id)
    try:
        return {"reviews": CampaignReviewRegistry(db).list_for_owner(
            org=org, owner_id=user.user_id,
        )}
    except CampaignRegistryUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except CampaignRegistryDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.post("/campaign-assets/reviews/{campaign_id}/withdraw")
def withdraw_campaign_review(
    campaign_id: str,
    body: OrgScoped,
    response: _CampaignResponse,
    user: UserContext = Depends(require_growth_owner),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "private, no-store"
    org = _campaign_review_owner(user, body.organization_id or "")
    try:
        result, outcome = CampaignReviewRegistry(db).withdraw(
            org=org, owner_id=user.user_id, campaign_id=campaign_id,
        )
        return {"outcome": outcome, "review": result}
    except CampaignRegistryUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except CampaignRegistryDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
