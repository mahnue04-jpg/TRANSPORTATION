"""Isolated Lifesaver AI Care Cloud HTTP API."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth import UserContext, get_current_user_context
from app.db.session import get_db
from app.modules.lifesaver import service
from app.modules.lifesaver.models import ensure_lifesaver_schema
from app.modules.lifesaver.schemas import (
    AccessibilityUpdate,
    AiConverse,
    AppointmentCreate,
    CircleInvite,
    CirclePermissionsUpdate,
    ConsentUpdate,
    HandoffCreate,
    JournalCreate,
    MedicationCreate,
    NotificationQueue,
    ProfileUpdate,
    ReadingCreate,
    SimulatedDeviceCreate,
    SosConfirm,
    SosStart,
    TaskCreate,
    TransportConfirm,
    TransportRequestCreate,
    TransportUpdate,
    WellnessCreate,
)
from app.modules.lifesaver.connected_health.routes import router as connected_health_router
from app.modules.lifesaver.hardware.home_hub_host import agent_router
from app.modules.lifesaver.hardware.mock_pi import router as mock_pi_router
from app.modules.lifesaver.hardware.routes import router as hardware_router
from app.responses import normalize_success

router = APIRouter(prefix="/api/lifesaver", tags=["lifesaver"])
router.include_router(hardware_router)
router.include_router(mock_pi_router)
router.include_router(agent_router())
router.include_router(connected_health_router)


def _db(db: Session = Depends(get_db)) -> Session:
    ensure_lifesaver_schema()
    return db


@router.get("/health")
def lifesaver_health():
    """Public product identity. No user data."""
    return normalize_success(data=service.product_meta())


@router.get("/me")
def get_me(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.bootstrap(db, ctx))


@router.patch("/me")
def patch_me(
    payload: ProfileUpdate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.update_profile(db, ctx, payload))


@router.get("/today")
def get_today(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.today_view(db, ctx, member_profile_id))


@router.get("/consents")
def get_consents(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_consents(db, ctx))


@router.post("/consents")
def post_consent(
    payload: ConsentUpdate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.set_consent(db, ctx, payload.consent_type, payload.granted))


@router.put("/accessibility")
def put_accessibility(
    payload: AccessibilityUpdate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.update_accessibility(db, ctx, payload))


@router.get("/medications")
def get_medications(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_medications(db, ctx, member_profile_id))


@router.post("/medications")
def post_medication(
    payload: MedicationCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_medication(db, ctx, payload))


@router.delete("/medications/{medication_id}")
def delete_medication(
    medication_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.deactivate_medication(db, ctx, medication_id))


@router.get("/reminders")
def get_reminders(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_reminders(db, ctx, member_profile_id))


@router.post("/reminders/{reminder_id}/acknowledge")
def post_acknowledge_reminder(
    reminder_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.acknowledge_reminder(db, ctx, reminder_id))


@router.get("/appointments")
def get_appointments(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_appointments(db, ctx, member_profile_id))


@router.post("/appointments")
def post_appointment(
    payload: AppointmentCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_appointment(db, ctx, payload))


@router.get("/wellness")
def get_wellness(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_wellness(db, ctx, member_profile_id))


@router.post("/wellness")
def post_wellness(
    payload: WellnessCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_wellness(db, ctx, payload))


@router.get("/journal")
def get_journal(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_journal(db, ctx, member_profile_id))


@router.post("/journal")
def post_journal(
    payload: JournalCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_journal(db, ctx, payload))


@router.get("/readings")
def get_readings(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_readings(db, ctx, member_profile_id))


@router.post("/readings")
def post_reading(
    payload: ReadingCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_reading(db, ctx, payload))


@router.get("/transport")
def get_transport(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.get_transport(db, ctx, member_profile_id))


@router.post("/transport")
def post_transport(
    payload: TransportUpdate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.set_transport(db, ctx, payload))


@router.get("/sos")
def get_sos(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_sos(db, ctx))


@router.post("/sos/start")
def post_sos_start(
    payload: SosStart,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.start_sos(db, ctx, payload))


@router.post("/sos/{sos_id}/confirm")
def post_sos_confirm(
    sos_id: str,
    payload: SosConfirm,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.confirm_sos(db, ctx, sos_id, payload))


@router.post("/sos/{sos_id}/acknowledge")
def post_sos_acknowledge(
    sos_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.acknowledge_sos(db, ctx, sos_id))


@router.get("/circle")
def get_circle(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_circle(db, ctx))


@router.get("/circle/caring-for")
def get_caring_for(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_caring_for(db, ctx))


@router.post("/circle/invite")
def post_circle_invite(
    payload: CircleInvite,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.invite_caregiver(db, ctx, payload))


@router.patch("/circle/{link_id}/permissions")
def patch_circle_permissions(
    link_id: str,
    payload: CirclePermissionsUpdate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.update_circle_permissions(db, ctx, link_id, payload.permissions))


@router.post("/circle/{link_id}/revoke")
def post_circle_revoke(
    link_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.revoke_circle(db, ctx, link_id))


@router.get("/alerts")
def get_alerts(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_alerts(db, ctx))


@router.post("/alerts/{alert_id}/acknowledge")
def post_alert_acknowledge(
    alert_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.acknowledge_alert(db, ctx, alert_id))


@router.get("/tasks")
def get_tasks(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_tasks(db, ctx, member_profile_id))


@router.post("/tasks")
def post_task(
    payload: TaskCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_task(db, ctx, payload))


@router.post("/tasks/{task_id}/complete")
def post_task_complete(
    task_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.complete_task(db, ctx, task_id))


@router.get("/handoffs")
def get_handoffs(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_handoffs(db, ctx))


@router.post("/handoffs")
def post_handoff(
    payload: HandoffCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_handoff(db, ctx, payload))


@router.post("/handoffs/{handoff_id}/accept")
def post_handoff_accept(
    handoff_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.resolve_handoff(db, ctx, handoff_id, True))


@router.post("/handoffs/{handoff_id}/decline")
def post_handoff_decline(
    handoff_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.resolve_handoff(db, ctx, handoff_id, False))


@router.get("/coordination")
def get_coordination(
    member_profile_id: str | None = Query(default=None),
    filter: str = Query(default="all"),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.coordination_view(db, ctx, member_profile_id, filter))


@router.post("/ai/converse")
def post_ai_converse(
    payload: AiConverse,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.converse(db, ctx, payload))


@router.post("/ai/orchestrate")
def post_ai_orchestrate(
    payload: AiConverse,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.orchestrate(db, ctx, payload))


@router.get("/transport/requests")
def get_transport_requests(
    member_profile_id: str | None = Query(default=None),
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_transport_requests(db, ctx, member_profile_id))


@router.post("/transport/requests")
def post_transport_request(
    payload: TransportRequestCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_transport_request(db, ctx, payload))


@router.post("/transport/requests/{request_id}/confirm")
def post_transport_confirm(
    request_id: str,
    payload: TransportConfirm,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.confirm_transport_request(db, ctx, request_id, payload))


@router.post("/transport/requests/{request_id}/handoff-simulated")
def post_transport_handoff(
    request_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.simulated_transport_handoff(db, ctx, request_id))


@router.post("/transport/requests/{request_id}/cancel")
def post_transport_cancel(
    request_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.cancel_transport_request(db, ctx, request_id))


@router.get("/notifications")
def get_notifications(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_notifications(db, ctx))


@router.post("/notifications")
def post_notification(
    payload: NotificationQueue,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.queue_notification(db, ctx, payload))


@router.post("/notifications/{notice_id}/simulate-deliver")
def post_notification_deliver(
    notice_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.simulate_notification(db, ctx, notice_id, succeed=True))


@router.post("/notifications/{notice_id}/simulate-fail")
def post_notification_fail(
    notice_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.simulate_notification(db, ctx, notice_id, succeed=False))


@router.post("/notifications/{notice_id}/suppress")
def post_notification_suppress(
    notice_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.suppress_notification(db, ctx, notice_id))


@router.post("/notifications/{notice_id}/retry")
def post_notification_retry(
    notice_id: str,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.retry_notification(db, ctx, notice_id))


@router.post("/readings/simulated-device")
def post_simulated_device(
    payload: SimulatedDeviceCreate,
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.create_simulated_device_reading(db, ctx, payload))


@router.get("/audit")
def get_audit(
    ctx: UserContext = Depends(get_current_user_context),
    db: Session = Depends(_db),
):
    return normalize_success(data=service.list_audit(db, ctx))


@router.get("/v3/preview")
def get_v3_preview(
    ctx: UserContext = Depends(get_current_user_context),
):
    """Authenticated fictional demonstration only; never reads patient records."""
    from app.modules.lifesaver.unified_preview import fictional_preview
    from fastapi import HTTPException
    import os
    if os.environ.get("AMICOR_HEALTH_V3_REVIEW_ENABLED") != "1":
        raise HTTPException(status_code=404, detail="Review preview disabled")
    return normalize_success(data=fictional_preview())


@router.get("/v3/business-preview")
def get_v3_business_preview(ctx: UserContext = Depends(get_current_user_context)):
    import os
    from fastapi import HTTPException
    from app.modules.lifesaver.business_onboarding import fictional_business_preview
    if os.environ.get("AMICOR_HEALTH_V3_REVIEW_ENABLED") != "1":
        raise HTTPException(status_code=404, detail="Review preview disabled")
    return normalize_success(data=fictional_business_preview())

from .business_review_routes import router as business_review_router
router.include_router(business_review_router)


@router.get("/v3/enterprise-demo-report")
def get_v3_enterprise_demo_report():
    """Public synthetic-only bridge. No patient, business, account or database data."""
    import os
    from fastapi import HTTPException
    from .staging import environment_name, lifesaver_staging_isolated, validate_isolated_runtime
    from .enterprise_reporting import fictional_enterprise_report
    if (os.getenv("AMICOR_HEALTH_V3_REVIEW_ENABLED") != "1"
            or environment_name() != "lifesaver_staging"
            or not lifesaver_staging_isolated()
            or validate_isolated_runtime()):
        raise HTTPException(404, "Staging demonstration unavailable")
    return {"contract_version": 1, "product_version": "3.0", "report": fictional_enterprise_report()}


@router.get("/v3/owner-demo", response_class=__import__("fastapi.responses", fromlist=["HTMLResponse"]).HTMLResponse)
def get_v3_owner_demo():
    """Read-only synthetic demonstration, not an authenticated account or clinical portal."""
    from fastapi.responses import HTMLResponse
    get_v3_enterprise_demo_report()  # enforce staging-only gates and validate synthetic contract
    from .unified_preview import fictional_preview
    from .business_onboarding import fictional_business_preview
    from html import escape
    preview = fictional_preview()
    business = fictional_business_preview()
    cards = [
        ("AI Receptionist", "Fictional appointment availability and booking requests.", "booking"),
        ("Laboratory coordination", "Synthetic order, specimen and result matching.", "laboratory"),
        ("Clinician review", "Simulated acknowledgment, review and follow-up.", "review"),
        ("Telehealth", "Fictional consultation and follow-up.", "consultation"),
        ("Home recovery", "Synthetic recovery tasks and care coordination.", "recovery"),
    ]
    rendered = "".join(f"<article><h2>{escape(title)}</h2><p>{escape(description)}</p><small>Simulation only • {'workflow prepared' if key in preview else 'unavailable'}</small></article>" for title,description,key in cards)
    stages = " → ".join(escape(str(stage)) for stage in business["stages"])
    return HTMLResponse(
        '<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>AMICOR Health V3.0 | Owner demonstration</title>'
        '<style>body{margin:0;background:#f4f7fb;color:#102c46;font:16px system-ui,sans-serif}main{max-width:1020px;margin:auto;padding:32px 20px}header{background:#102c46;color:white;border-radius:18px;padding:26px}h1{font-size:clamp(1.8rem,4vw,3rem);margin:.4rem 0}h2{font-size:1.15rem;margin:.2rem 0}p{line-height:1.55}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px;margin:18px 0}article,section{background:white;border:1px solid #dbe5ef;border-radius:14px;padding:18px}small{color:#456477}.stop{color:#ffd8d8;font-weight:700}a{color:#075e87;font-weight:600}header a{color:white}footer{padding:14px 0}</style></head>'
        '<body><main><header><strong>AMICOR HEALTH • V3.0</strong><h1>Unified healthcare demonstration</h1><p>Fictional, read-only staging walkthrough. No clinical service, patient data, live booking, payments or device connections.</p><p class="stop">RELEASE STOP ACTIVE</p></header>'
        '<div class="grid">' + rendered + '</div>'
        '<section><h2>Business onboarding and proposal</h2><p>' + stages + '</p><p>Illustrative proposed pilot: $299. Not approved; payment, activation and outreach disabled.</p></section>'
        '<section><h2>Enterprise Dashboard</h2><p>Read-only demonstration aggregate: zero configured clinics, zero subscriptions and $0 actual revenue. No external clinic reports.</p><p><a href="https://nova-central-intelligence-staging.onrender.com/">Open Enterprise staging</a> · <a href="/api/lifesaver/v3/enterprise-demo-report">View synthetic report</a></p></section>'
        '<footer>Staging only. Clinical safety, partner integration and production release are not established.</footer></main></body></html>',
        headers={"Cache-Control":"no-store"})
