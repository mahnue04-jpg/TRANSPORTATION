"""Nova Work & Revenue Engine APIs. External actions stay approval-gated and channel-specific."""
from __future__ import annotations

import os
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth import OPERATOR_ACCOUNT_GRANTS, UserContext, get_current_user_context
from app.core.nova.router import require_nova_access
from app.core.nova.service import NovaCoreService
from app.core.nova.signup.service import customer_access
from app.core.nova.work_revenue import service
from app.core.nova.work_revenue import submission
from app.core.nova.work_revenue.flags import engine_guardrails, live_discovery_enabled
from app.core.nova.work_revenue.config import capabilities_surface
from app.core.nova.work_revenue.lifecycle import LIFECYCLE_STAGES
from app.core.nova.work_revenue import ops
from app.core.nova.work_revenue import managed
from app.core.nova.work_revenue import autonomous_executor
from app.core.nova.work_revenue import work_inputs
from app.core.nova.work_revenue import owner_completion
from app.core.nova.work_revenue.schemas import (
    ApplicationCreate,
    ApplicationDecision,
    ApplicationOut,
    ApplicationStatusUpdate,
    AuditEventOut,
    BusinessFactUpdate,
    CapabilityOut,
    DashboardOut,
    DeliverableConfirm,
    DeliverableCreate,
    DeliverableOut,
    DeliverableUpdate,
    DisclosureAcknowledge,
    DisclosurePolicyCreate,
    EngagementCreate,
    EngagementUpdate,
    EmailSubmissionConfirm,
    ExternalSubmissionRecord,
    InvoiceSupportCreate,
    InvoiceSupportDecision,
    MaterialRevise,
    OpportunityCreate,
    OpportunityDetailOut,
    OpportunityOut,
    OpportunityUpdate,
    ArchiveSimulatedOut,
    OwnerActionCreate,
    OwnerActionOut,
    OwnerActionUpdate,
    OwnerCompletionRequest,
    OwnerInvoicePrepRequest,
    VoidInvoiceSupportRequest,
    RestoreInvoiceSupportRequest,
    PlatformPolicyCreate,
    ProviderOut,
    QualificationOut,
    RecurringComplete,
    RecurringSeriesCreate,
    RevenueConfirm,
    RevenueEntryCreate,
    RevenueEntryOut,
    TaskCreate,
    TaskUpdate,
    TodaySummaryOut,
    TrackerOut,
    WeeklyReportCreate,
    WeeklyReportDecision,
)
from app.db.session import get_db

def _work_revenue_owner_emails() -> set[str]:
    configured = str(os.getenv("NOVA_V3_OWNER_EMAILS") or "").strip()
    if configured:
        return {item.strip().lower() for item in configured.split(",") if item.strip()}
    owners = {
        str(grant.get("email") or "").strip().lower()
        for grant in OPERATOR_ACCOUNT_GRANTS
        if str(grant.get("email") or "").strip()
    }
    if os.getenv("PYTEST_CURRENT_TEST"):
        owners.update({
            "admin@amicor.local",
            "dispatcher@amicor.local",
            "staff@amicor.local",
            "driver@amicor.local",
        })
    return owners


def require_work_revenue_owner(
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
) -> UserContext:
    email = str(user.email or "").strip().lower()
    owner_emails = _work_revenue_owner_emails()

    # Internal owner access must win over SaaS tenant classification. The owner
    # can legitimately test/sign up for Nova SaaS products inside the same
    # organization; that must not lock the owner out of Work & Revenue.
    if email in owner_emails:
        return user

    access = customer_access(
        db,
        organization_id=user.organization_id,
        user_id=user.user_id,
    )
    if access.get("nova_saas_customer"):
        raise HTTPException(status_code=403, detail="Work & Revenue is owner-only.")
    raise HTTPException(status_code=403, detail="Work & Revenue is restricted to the AMICOR owner.")


router = APIRouter(
    prefix="/api/nova/work",
    tags=["nova-work-revenue"],
    dependencies=[Depends(require_nova_access), Depends(require_work_revenue_owner)],
)


def _resolve_org(user: UserContext, requested: str | None) -> str:
    try:
        return NovaCoreService.resolve_organization_scope(user, requested)
    except ValueError as exc:
        message = str(exc)
        status = 403 if "Cross-tenant" in message else 400
        raise HTTPException(status_code=status, detail=message) from exc


def _raise(exc: Exception) -> None:
    if isinstance(exc, service.NovaWorkError):
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    raise exc


@router.get("/dashboard", response_model=DashboardOut)
def work_dashboard(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return service.dashboard(db, organization_id=_resolve_org(user, organization_id), user=user)


@router.get("/today-summary", response_model=TodaySummaryOut)
def work_today_summary(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return service.today_summary(db, organization_id=_resolve_org(user, organization_id), user=user)


@router.get("/commerce-growth-summary")
def commerce_growth_summary(
    user: UserContext = Depends(get_current_user_context),
):
    """Owner-only staging summary; never initializes storage or dispatches jobs."""
    if (os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED") != "true"
            or os.getenv("APP_ENV") != "staging"
            or os.getenv("AMICOR_ENVIRONMENT") != "staging"):
        raise HTTPException(status_code=404, detail="Commerce Growth summary unavailable")
    allowed_org = os.getenv("NOVA_COMMERCE_GROWTH_OWNER_ORG", "").strip()
    allowed_owner = os.getenv("NOVA_COMMERCE_GROWTH_OWNER_EMAIL", "").strip().lower()
    if (not allowed_org or not allowed_owner
            or str(user.organization_id) != allowed_org
            or str(user.email or "").strip().lower() != allowed_owner):
        raise HTTPException(status_code=403, detail="Commerce Growth access denied")
    from datetime import timezone
    import sqlite3
    from app.core.nova.commerce_growth_readonly import ReadOnlyLedger, owner_scope
    from app.core.nova.commerce_growth_central import central_growth_summary
    try:
        storage = os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_STORAGE", "sqlite")
        if storage == "postgres":
            # Separate reader credentials: never fall back to the worker DSN.
            if str(user.user_id) != os.getenv("NOVA_COMMERCE_GROWTH_OWNER_USER_ID", "").strip():
                raise HTTPException(status_code=403, detail="Commerce Growth access denied")
            from app.core.nova.commerce_growth_postgres_runtime import runtime_connection_factory
            from app.core.nova.commerce_growth_postgres_ledger import PostgresExecutionLedger
            reader_env = {
                "APP_ENV": os.getenv("APP_ENV", ""),
                "AMICOR_ENVIRONMENT": os.getenv("AMICOR_ENVIRONMENT", ""),
                "NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED": os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_CONFIRMED", ""),
            }
            for key in ("HOST", "DATABASE", "USER", "DSN"):
                reader_env["NOVA_COMMERCE_GROWTH_POSTGRES_" + key] = os.getenv(
                    "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_" + key, "")
            reader = runtime_connection_factory(reader_env)
            ledger = PostgresExecutionLedger(reader, staging_confirmed=True)
        elif storage == "sqlite":
            ledger = ReadOnlyLedger(os.getenv("NOVA_COMMERCE_GROWTH_LEDGER", ""))
        else:
            raise ValueError("Unknown summary storage")
        summary = central_growth_summary(
            ledger, authorized_scope=owner_scope(user.organization_id, user.user_id),
            now=datetime.now(timezone.utc),
        )
    except HTTPException:
        raise
    except Exception:
        # Do not expose driver diagnostics, connection parameters or credentials.
        raise HTTPException(status_code=503, detail="Commerce Growth storage unavailable") from None
    return {**summary, "owner_authentication_performed": True}


@router.get("/commerce-procurement-inbox")
def commerce_procurement_inbox(
    user: UserContext = Depends(get_current_user_context),
):
    """Read-only raw federal notices; never qualifies or submits opportunities."""
    if (os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED") != "true"
            or os.getenv("NOVA_COMMERCE_GROWTH_PROCUREMENT_SUMMARY_ENABLED") != "true"
            or os.getenv("APP_ENV") != "staging"
            or os.getenv("AMICOR_ENVIRONMENT") != "staging"):
        raise HTTPException(status_code=404, detail="Procurement inbox unavailable")
    allowed_org = os.getenv("NOVA_COMMERCE_GROWTH_OWNER_ORG", "").strip()
    allowed_owner = os.getenv("NOVA_COMMERCE_GROWTH_OWNER_EMAIL", "").strip().lower()
    allowed_uid = os.getenv("NOVA_COMMERCE_GROWTH_OWNER_USER_ID", "").strip()
    if (not allowed_org or not allowed_owner or not allowed_uid
            or str(user.organization_id) != allowed_org
            or str(user.email or "").strip().lower() != allowed_owner
            or str(user.user_id) != allowed_uid):
        raise HTTPException(status_code=403, detail="Procurement inbox access denied")
    from datetime import timezone
    from app.core.nova.commerce_growth_readonly import owner_scope
    from app.core.nova.commerce_growth_postgres_runtime import runtime_connection_factory
    from app.core.nova.commerce_growth_postgres_sam import PostgresSamInbox
    from app.core.nova.commerce_growth_procurement_summary import procurement_inbox_summary
    try:
        if os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_STORAGE") != "postgres":
            raise ValueError("Dedicated PostgreSQL reader required")
        reader_env = {
            "APP_ENV": os.getenv("APP_ENV", ""),
            "AMICOR_ENVIRONMENT": os.getenv("AMICOR_ENVIRONMENT", ""),
            "NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED": os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_CONFIRMED", ""),
        }
        for key in ("HOST", "DATABASE", "USER", "DSN"):
            reader_env["NOVA_COMMERCE_GROWTH_POSTGRES_" + key] = os.getenv(
                "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_" + key, "")
        reader = runtime_connection_factory(reader_env)
        inbox = PostgresSamInbox(reader, staging_confirmed=True)
        summary = procurement_inbox_summary(
            inbox, authorized_scope=owner_scope(user.organization_id, user.user_id),
            now=datetime.now(timezone.utc),
        )
    except Exception:
        raise HTTPException(status_code=503, detail="Procurement inbox storage unavailable") from None
    return {**summary, "owner_authentication_performed": True}


def _central_owner_gate(user: UserContext, *, require_user_id: bool = True) -> None:
    if (os.getenv("NOVA_CENTRAL_OWNER_OPS_ENABLED", os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED")) != "true"
            or os.getenv("APP_ENV") != "staging"
            or os.getenv("AMICOR_ENVIRONMENT") != "staging"):
        raise HTTPException(status_code=404, detail="Central owner APIs unavailable")
    allowed_org = (os.getenv("NOVA_CENTRAL_OWNER_ORG") or os.getenv("NOVA_COMMERCE_GROWTH_OWNER_ORG", "")).strip()
    allowed_owner = (os.getenv("NOVA_CENTRAL_OWNER_EMAIL") or os.getenv("NOVA_COMMERCE_GROWTH_OWNER_EMAIL", "")).strip().lower()
    allowed_uid = (os.getenv("NOVA_CENTRAL_OWNER_USER_ID") or os.getenv("NOVA_COMMERCE_GROWTH_OWNER_USER_ID", "")).strip()
    if (not allowed_org or not allowed_owner
            or str(user.organization_id) != allowed_org
            or str(user.email or "").strip().lower() != allowed_owner
            or (require_user_id and (not allowed_uid or str(user.user_id) != allowed_uid))):
        raise HTTPException(status_code=403, detail="Central owner access denied")


def _owner_ops_store():
    from app.core.nova.central_owner_ops import OwnerOpsStore
    path = os.getenv("NOVA_CENTRAL_OWNER_OPS_DATABASE", "").strip()
    if not path:
        raise ValueError("Owner ops database required")
    return OwnerOpsStore(path)


def _raise_owner_ops_unavailable(exc: Exception):
    """Return credential-free 503 diagnostics for owner-ops storage failures."""
    from app.core.nova.central_owner_ops import sanitize_owner_ops_error
    raise HTTPException(status_code=503, detail=sanitize_owner_ops_error(exc)) from None


def _owner_ops_execution_rows(user: UserContext):
    """Read-only Work & Revenue / Commerce Growth execution evidence for scheduler display.

    Never creates storage, never dispatches workers, and never invents heartbeats.
    """
    if (os.getenv("NOVA_CENTRAL_OWNER_OPS_EXECUTION_EVIDENCE") != "true"
            or os.getenv("APP_ENV") != "staging"
            or os.getenv("AMICOR_ENVIRONMENT") != "staging"):
        return []
    try:
        from app.core.nova.commerce_growth_readonly import ReadOnlyLedger, owner_scope
        storage = os.getenv("NOVA_COMMERCE_GROWTH_SUMMARY_STORAGE", "sqlite")
        scope = owner_scope(user.organization_id, user.user_id)
        if storage == "postgres":
            from app.core.nova.commerce_growth_postgres_runtime import runtime_connection_factory
            from app.core.nova.commerce_growth_postgres_ledger import PostgresExecutionLedger
            reader_env = {
                "APP_ENV": os.getenv("APP_ENV", ""),
                "AMICOR_ENVIRONMENT": os.getenv("AMICOR_ENVIRONMENT", ""),
                "NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED": os.getenv(
                    "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_CONFIRMED", ""),
            }
            for key in ("HOST", "DATABASE", "USER", "DSN"):
                reader_env["NOVA_COMMERCE_GROWTH_POSTGRES_" + key] = os.getenv(
                    "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_" + key, "")
            reader = runtime_connection_factory(reader_env)
            ledger = PostgresExecutionLedger(reader, staging_confirmed=True)
            return ledger.recent(scope=scope, limit=20)
        if storage == "sqlite":
            ledger = ReadOnlyLedger(os.getenv("NOVA_COMMERCE_GROWTH_LEDGER", ""))
            rows = ledger.recent(scope=scope, limit=20)
            # SQLite reader omits run_id/period; keep evidence honest with available fields.
            return [{
                "job": row.get("job"),
                "period": row.get("period"),
                "run_id": row.get("run_id"),
                "status": row.get("status"),
                "started_at": row.get("started_at"),
                "finished_at": row.get("finished_at"),
                "summary": row.get("summary"),
            } for row in rows]
    except Exception:
        return []
    return []


@router.get("/central-product-directory")
def central_product_directory(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user, require_user_id=False)
    from app.core.nova.central_product_catalog import build_product_directory
    enable = os.getenv("NOVA_CENTRAL_PRODUCT_HEALTH_CHECKS") == "true"
    payload = build_product_directory(enable_health_checks=enable)
    return {
        **payload,
        "owner_authentication_performed": True,
        "health_checks_enabled": enable is True,
        "commercial_status_independent_of_connection_health": True,
        "voiceledger_offline_financial_privacy": True,
    }


@router.get("/central-stripe-snapshot")
def central_stripe_snapshot(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    from app.core.nova.central_stripe_snapshot import build_stripe_snapshot
    allow_live = os.getenv("NOVA_CENTRAL_STRIPE_ALLOW_LIVE_READ") == "true"
    expected_live = os.getenv("NOVA_CENTRAL_STRIPE_MODE", "test").strip().lower() == "live"
    key = os.getenv("NOVA_CENTRAL_STRIPE_RESTRICTED_KEY", "").strip()
    def _ids(name: str):
        raw = os.getenv(name, "")
        return [part.strip() for part in raw.split(",") if part.strip()]
    return build_stripe_snapshot(
        enabled=os.getenv("NOVA_CENTRAL_STRIPE_SNAPSHOT_ENABLED") == "true",
        key=key,
        expected_livemode=expected_live,
        allow_live_read=allow_live,
        charge_ids=_ids("NOVA_CENTRAL_STRIPE_CHARGE_IDS"),
        subscription_ids=_ids("NOVA_CENTRAL_STRIPE_SUBSCRIPTION_IDS"),
        refund_ids=_ids("NOVA_CENTRAL_STRIPE_REFUND_IDS"),
        customer_ids=_ids("NOVA_CENTRAL_STRIPE_CUSTOMER_IDS"),
    )


@router.get("/owner-ops/summary")
def owner_ops_summary(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
        execution_rows = _owner_ops_execution_rows(user)
        payload = store.summary(
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
            execution_rows=execution_rows,
        )
        return {**payload, "owner_authentication_performed": True}
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.post("/owner-ops/scheduler-heartbeat")
def owner_ops_scheduler_heartbeat(user: UserContext = Depends(get_current_user_context)):
    """Legacy owner endpoint: read scheduler evidence, never manufacture worker heartbeats."""
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
        execution_rows = _owner_ops_execution_rows(user)
        payload = store.summary(
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
            execution_rows=execution_rows,
        )
        state = payload["scheduler"]
        return {
            "schema_version": 1,
            **state,
            "dispatch_authorized": False,
            "owner_refresh_is_not_worker_heartbeat": True,
        }
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.get("/owner-ops/comments")
def owner_ops_list_comments(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
        return {"schema_version": 1, "comments": store.list_comments(
            organization_id=str(user.organization_id), owner_user_id=str(user.user_id))}
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.post("/owner-ops/comments")
def owner_ops_create_comment(payload: dict, user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)
    try:
        comment = store.create_comment(
            organization_id=str(user.organization_id), owner_user_id=str(user.user_id),
            product_id=payload.get("product_id"), body=payload.get("body"),
            idempotency_key=payload.get("idempotency_key"), parent_id=payload.get("parent_id"),
        )
        return {"schema_version": 1, "comment": comment}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.get("/owner-ops/assignments")
def owner_ops_list_assignments(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
        return {"schema_version": 1, "assignments": store.list_assignments(
            organization_id=str(user.organization_id), owner_user_id=str(user.user_id))}
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.post("/owner-ops/assignments")
def owner_ops_create_assignment(payload: dict, user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)
    try:
        assignment = store.create_assignment(
            organization_id=str(user.organization_id), owner_user_id=str(user.user_id),
            product_id=payload.get("product_id"), title=payload.get("title"),
            idempotency_key=payload.get("idempotency_key"),
            priority=payload.get("priority") or "normal", due_date=payload.get("due_date"),
            objective_id=payload.get("objective_id"),
            division=payload.get("division"),
            task_scope=payload.get("task_scope"),
            authorization_required=bool(payload.get("authorization_required")),
            authorization_status=payload.get("authorization_status"),
            spending_limit_cents=payload.get("spending_limit_cents"),
            max_retries=int(payload.get("max_retries") or 0),
            responsible_agent=payload.get("responsible_agent"),
        )
        return {"schema_version": 1, "assignment": assignment, "execution_claimed": False}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.patch("/owner-ops/assignments/{assignment_id}")
def owner_ops_patch_assignment(assignment_id: str, payload: dict, user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)
    try:
        assignment = store.update_assignment(
            organization_id=str(user.organization_id), owner_user_id=str(user.user_id),
            assignment_id=assignment_id, status=payload.get("status"), priority=payload.get("priority"),
            due_date=payload.get("due_date"), agent_status=payload.get("agent_status"),
            progress_pct=payload.get("progress_pct"), evidence_refs=payload.get("evidence_refs"),
            authorization_status=payload.get("authorization_status"),
            failure_reason=payload.get("failure_reason"),
            result_evidence=payload.get("result_evidence"),
        )
        return {"schema_version": 1, "assignment": assignment, "execution_claimed": False}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.get("/owner-ops/audit")
def owner_ops_audit(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
        return {"schema_version": 1, "events": store.list_audit(organization_id=str(user.organization_id))}
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.post("/owner-ops/scheduler-control")
def owner_ops_scheduler_control(payload: dict, user: UserContext = Depends(get_current_user_context)):
    """Record pause/resume only. Never dispatches workers unless explicit env enables cycle."""
    _central_owner_gate(user)
    if payload.get("dispatch") is True and os.getenv("NOVA_CENTRAL_DISPATCH_ENABLED") != "true":
        raise HTTPException(status_code=400, detail="Dispatch is not authorized")
    try:
        store = _owner_ops_store()
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)
    try:
        state = store.set_scheduler(
            organization_id=str(user.organization_id), actor_user_id=str(user.user_id),
            paused=bool(payload.get("paused")), next_run_at=payload.get("next_run_at"),
        )
        return {
            "schema_version": 1,
            **state,
            "dispatch_authorized": os.getenv("NOVA_CENTRAL_DISPATCH_ENABLED") == "true",
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception as exc:
        _raise_owner_ops_unavailable(exc)


@router.get("/enterprise/agent-registry")
def enterprise_agent_registry(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user, require_user_id=False)
    from app.core.nova.central_agent_registry import build_agent_connection_report
    return {**build_agent_connection_report(), "owner_authentication_performed": True}


@router.get("/enterprise/objectives")
def enterprise_list_objectives(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        store = _owner_ops_store()
        return {
            "schema_version": 1,
            "objectives": store.list_objectives(
                organization_id=str(user.organization_id), owner_user_id=str(user.user_id),
            ),
        }
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.post("/enterprise/objectives/ensure-primary")
def enterprise_ensure_primary_objective(user: UserContext = Depends(get_current_user_context)):
    """Persist Dec 31 paying-customer objective and materialize both divisions."""
    _central_owner_gate(user)
    try:
        from app.core.nova.central_customer_acquisition import ensure_pipeline, pipeline_report
        from app.core.nova.central_executive_engine import (
            build_operational_plan,
            ensure_primary_objective,
            materialize_division_assignments,
            objective_progress_from_evidence,
        )
        store = _owner_ops_store()
        org = str(user.organization_id)
        uid = str(user.user_id)
        objective = ensure_primary_objective(store, organization_id=org, owner_user_id=uid)
        created = materialize_division_assignments(
            store, organization_id=org, owner_user_id=uid, objective_id=objective["id"],
        )
        pipeline = ensure_pipeline(
            store, organization_id=org, owner_user_id=uid, objective_id=objective["id"],
        )
        assignments = store.list_assignments(organization_id=org, owner_user_id=uid, limit=100)
        return {
            "schema_version": 1,
            "objective": objective,
            "plan": build_operational_plan(),
            "assignments_created": created,
            "acquisition": pipeline_report(pipeline, payments_verified=None),
            "progress": objective_progress_from_evidence(
                verified_paying_customers=None, assignments=assignments,
            ),
            "creating_assignment_is_not_execution": True,
            "dispatch_authorized": os.getenv("NOVA_CENTRAL_DISPATCH_ENABLED") == "true",
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.get("/enterprise/acquisition")
def enterprise_acquisition(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        from app.core.nova.central_customer_acquisition import pipeline_report
        from app.core.nova.central_executive_engine import PRIMARY_OBJECTIVE_KEY
        store = _owner_ops_store()
        objective = store.get_objective_by_key(
            organization_id=str(user.organization_id),
            idempotency_key=PRIMARY_OBJECTIVE_KEY,
        )
        pipeline = None
        if objective:
            pipeline = store.get_acquisition_pipeline(
                organization_id=str(user.organization_id),
                objective_id=objective["id"],
            )
        return {
            "schema_version": 1,
            "objective": objective,
            "acquisition": pipeline_report(pipeline, payments_verified=None),
            "fabricated": False,
        }
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.post("/enterprise/acquisition/advance")
def enterprise_acquisition_advance(payload: dict, user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        from app.core.nova.central_customer_acquisition import advance_pipeline, pipeline_report
        store = _owner_ops_store()
        pipeline = advance_pipeline(
            store,
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
            pipeline_id=payload.get("pipeline_id"),
            to_stage=int(payload.get("to_stage")),
            evidence=payload.get("evidence"),
            prospect_ref=payload.get("prospect_ref"),
            product_id=payload.get("product_id"),
            require_owner_authorization=bool(payload.get("require_owner_authorization")),
            authorization_granted=bool(payload.get("authorization_granted")),
        )
        return {
            "schema_version": 1,
            "pipeline": pipeline,
            "acquisition": pipeline_report(pipeline, payments_verified=None),
            "fabricated": False,
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.get("/enterprise/marketing")
def enterprise_marketing(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        from app.core.nova.central_marketing_command import marketing_report
        store = _owner_ops_store()
        return {
            **marketing_report(
                store,
                organization_id=str(user.organization_id),
                owner_user_id=str(user.user_id),
            ),
            "owner_authentication_performed": True,
        }
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.post("/enterprise/marketing/propose")
def enterprise_marketing_propose(payload: dict, user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user)
    try:
        from app.core.nova.central_marketing_command import propose_campaign
        store = _owner_ops_store()
        campaign = propose_campaign(
            store,
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
            channel=payload.get("channel"),
            title=payload.get("title"),
            budget_cents=int(payload.get("budget_cents") or 0),
            conversion_goal=payload.get("conversion_goal") or "Qualified inquiry",
            idempotency_key=payload.get("idempotency_key"),
        )
        return {"schema_version": 1, "campaign": campaign, "paid_activation_performed": False}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.post("/enterprise/assignments/{assignment_id}/acknowledge")
def enterprise_acknowledge_assignment(
    assignment_id: str, payload: dict, user: UserContext = Depends(get_current_user_context),
):
    _central_owner_gate(user)
    try:
        from app.core.nova.central_assignment_dispatch import acknowledge_assignment
        store = _owner_ops_store()
        result = acknowledge_assignment(
            store,
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
            assignment_id=assignment_id,
            agent_id=payload.get("agent_id"),
        )
        return {"schema_version": 1, **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.post("/enterprise/assignments/{assignment_id}/execute")
def enterprise_execute_assignment(
    assignment_id: str, payload: dict | None = None, user: UserContext = Depends(get_current_user_context),
):
    _central_owner_gate(user)
    try:
        from app.core.nova.central_assignment_dispatch import execute_assignment
        store = _owner_ops_store()
        # Optional owner authorization stamp before execute.
        if payload and payload.get("authorization_status") == "approved":
            store.update_assignment(
                organization_id=str(user.organization_id),
                owner_user_id=str(user.user_id),
                assignment_id=assignment_id,
                authorization_status="approved",
            )
        result = execute_assignment(
            store,
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
            assignment_id=assignment_id,
        )
        return {"schema_version": 1, **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.post("/enterprise/ops-cycle")
def enterprise_ops_cycle(user: UserContext = Depends(get_current_user_context)):
    """One headquarters operations tick; reuses existing durable store and scheduler gates."""
    _central_owner_gate(user)
    try:
        from app.core.nova.central_ops_cycle import run_ops_cycle
        store = _owner_ops_store()
        result = run_ops_cycle(
            store,
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
        )
        return {"schema_version": 1, **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.post("/enterprise/unified-command")
def enterprise_unified_command(payload: dict, user: UserContext = Depends(get_current_user_context)):
    """Single authorized owner command → durable plan + optional ops-cycle.

    Does not enable spending, outreach, live payments or external submissions.
    """
    _central_owner_gate(user)
    if payload.get("dispatch") is True and os.getenv("NOVA_CENTRAL_DISPATCH_ENABLED") != "true":
        raise HTTPException(status_code=400, detail="Dispatch is not authorized")
    if payload.get("spending") is True:
        raise HTTPException(status_code=400, detail="Spending is not authorized by this command")
    try:
        from app.core.nova.central_unified_command import execute_unified_owner_command
        store = _owner_ops_store()
        result = execute_unified_owner_command(
            store,
            organization_id=str(user.organization_id),
            owner_user_id=str(user.user_id),
            command=str(payload.get("command") or ""),
            run_cycle=payload.get("run_cycle") is not False,
        )
        return {**result, "owner_authentication_performed": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.get("/enterprise/headquarters")
def enterprise_headquarters(user: UserContext = Depends(get_current_user_context)):
    """Owner command-center rollup from genuine stored evidence only."""
    _central_owner_gate(user)
    try:
        from app.core.nova.central_agent_registry import build_agent_connection_report
        from app.core.nova.central_customer_acquisition import pipeline_report
        from app.core.nova.central_executive_engine import (
            PRIMARY_OBJECTIVE_KEY,
            objective_progress_from_evidence,
        )
        from app.core.nova.central_marketing_command import marketing_report
        from app.core.nova.central_revenue_channels import revenue_division_connections
        store = _owner_ops_store()
        org = str(user.organization_id)
        uid = str(user.user_id)
        summary = store.summary(
            organization_id=org,
            owner_user_id=uid,
            execution_rows=_owner_ops_execution_rows(user),
        )
        objective = store.get_objective_by_key(
            organization_id=org, idempotency_key=PRIMARY_OBJECTIVE_KEY,
        )
        pipeline = None
        if objective:
            pipeline = store.get_acquisition_pipeline(
                organization_id=org, objective_id=objective["id"],
            )
        return {
            "schema_version": 1,
            "enterprise_engine_version": 2,
            "mode": "enterprise_headquarters",
            "objective": objective,
            "progress": objective_progress_from_evidence(
                verified_paying_customers=None,
                assignments=summary.get("assignments") or [],
            ),
            "acquisition": pipeline_report(pipeline, payments_verified=None),
            "marketing": marketing_report(store, organization_id=org, owner_user_id=uid),
            "revenue_division": revenue_division_connections(),
            "agents": build_agent_connection_report(),
            "owner_ops": summary,
            "genuine_customers_acquired": None,
            "verified_payments": None,
            "verified_revenue": None,
            "fabricated": False,
            "owner_authentication_performed": True,
        }
    except Exception:
        raise HTTPException(status_code=503, detail="Owner ops storage unavailable") from None


@router.get("/enterprise/revenue-division")
def enterprise_revenue_division(user: UserContext = Depends(get_current_user_context)):
    _central_owner_gate(user, require_user_id=False)
    from app.core.nova.central_revenue_channels import revenue_division_connections
    return {
        **revenue_division_connections(),
        "owner_authentication_performed": True,
    }


@router.get("/agent-handoff-rehearsal")
def agent_handoff_rehearsal(
    user: UserContext = Depends(get_current_user_context),
):
    """Read-only, deterministic synthetic demonstration; never dispatches."""
    if (os.getenv("NOVA_AGENT_HANDOFF_REHEARSAL_ENABLED") != "true"
            or os.getenv("APP_ENV") != "staging"
            or os.getenv("AMICOR_ENVIRONMENT") != "staging"):
        raise HTTPException(status_code=404, detail="Rehearsal unavailable")
    allowed_org = os.getenv("NOVA_AGENT_HANDOFF_REHEARSAL_ORG", "").strip()
    allowed_owner = os.getenv("NOVA_AGENT_HANDOFF_REHEARSAL_OWNER", "").strip().lower()
    if (not allowed_org or not allowed_owner
            or str(user.organization_id) != allowed_org
            or str(user.email or "").strip().lower() != allowed_owner):
        raise HTTPException(status_code=403, detail="Rehearsal access denied")

    from datetime import timezone
    from app.core.nova.agent_events import (
        Agent, AgentEvent, EventType, SCHEMA_VERSION, SyntheticHandoff,
        DurableSyntheticHandoff,
    )

    database_path = os.getenv("NOVA_AGENT_HANDOFF_REHEARSAL_DATABASE", "").strip()
    if database_path:
        from pathlib import Path
        import sqlite3
        try:
            path = Path(database_path)
            if not path.is_absolute() or not path.is_file():
                raise ValueError("Dedicated rehearsal database required")
            controller = DurableSyntheticHandoff(
                path, "syn-org", "syn-journey", lead_id="syn-lead",
                consent_reference="syn-consent", opportunity_id="syn-opportunity",
                task_id="syn-task", approval_reference="syn-approval", read_only=True,
            )
            status = controller.status()
        except (ValueError, OSError, sqlite3.Error, TypeError, KeyError):
            raise HTTPException(status_code=503, detail="Rehearsal storage unavailable") from None
        return {
            **status, "mode": "read_only_persisted_rehearsal",
            "live_dispatch": False, "persistent_storage_connected": True,
            "real_approval_verified": False,
        }

    controller = SyntheticHandoff(
        "syn-org", "syn-journey", lead_id="syn-lead",
        consent_reference="syn-consent", opportunity_id="syn-opportunity",
        task_id="syn-task", approval_reference="syn-approval",
    )
    steps = (
        (Agent.GROWTH, Agent.WORK_REVENUE, EventType.LEAD_QUALIFIED,
         "lead", "syn-lead", "syn-consent", None),
        (Agent.WORK_REVENUE, Agent.OWNER, EventType.OPPORTUNITY_REVIEW,
         "opportunity", "syn-opportunity", None, None),
        (Agent.OWNER, Agent.OPERATIONS, EventType.TASK_APPROVED,
         "task", "syn-task", None, "syn-approval"),
        (Agent.OPERATIONS, Agent.OWNER, EventType.TASK_COMPLETED,
         "task", "syn-task", None, None),
    )
    for index, (source, target, kind, subject_kind, subject, consent, approval) in enumerate(steps):
        controller.advance(AgentEvent(
            schema_version=SCHEMA_VERSION, event_id=f"syn-event-{index}",
            correlation_id="syn-journey", organization_id="syn-org",
            source_agent=source, target_agent=target, event_type=kind,
            subject_kind=subject_kind, subject_id=subject, synthetic=True,
            occurred_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
            idempotency_key=f"syn-key-{index}", payload_reference=f"syn-payload-{index}",
            consent_reference=consent, approval_reference=approval,
        ))
    return {
        "synthetic": True, "mode": "read_only_in_memory_demo",
        "accepted_count": controller.accepted_count,
        "completed": controller.completed,
        "live_dispatch": False, "persistent_storage_connected": False,
        "real_approval_verified": False,
    }


@router.get("/capabilities", response_model=list[CapabilityOut])
def work_capabilities(user: UserContext = Depends(get_current_user_context)):
    return service.capabilities()


@router.get("/providers", response_model=list[ProviderOut])
def work_providers(user: UserContext = Depends(get_current_user_context)):
    return service.providers()


@router.get("/guardrails")
def work_guardrails(user: UserContext = Depends(get_current_user_context)):
    surface = capabilities_surface()
    flags = engine_guardrails()
    return {
        **flags,
        "capabilities": surface["capabilities"],
        "runtime_environment": surface["runtime_environment"],
        "live_execution_implemented": False,
        "secrets_exposed": False,
        "missing_env_means_off": True,
        "background_worker": False,
        "live_connectors": False,
        "core_readiness": surface.get("core_readiness"),
        "live_disabled": surface.get("live_disabled"),
    }


@router.get("/profile")
def work_profile(
    applicant_party: str = "AMICOR",
    user: UserContext = Depends(get_current_user_context),
):
    return service.verified_profile(applicant_party=applicant_party)


@router.get("/opportunities", response_model=list[OpportunityOut])
def list_opportunities(
    organization_id: str | None = None,
    view_filter: str | None = None,
    source: str | None = None,
    priority: str | None = None,
    sort: str = "updated_at",
    order: str = "desc",
    limit: int | None = None,
    offset: int = 0,
    owner_action_required: bool | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    return service.list_opportunity_outs(
        db,
        organization_id=org_id,
        user=user,
        view_filter=view_filter,
        source=source,
        priority=priority,
        sort=sort,
        order=order,
        limit=limit,
        offset=offset,
        owner_action_required=owner_action_required,
    )


@router.post("/opportunities", response_model=OpportunityOut)
def create_opportunity(
    payload: OpportunityCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, payload.organization_id)
    try:
        return service.opportunity_out(service.create_opportunity(db, payload, organization_id=org_id, user=user))
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/opportunities/archive-simulated", response_model=ArchiveSimulatedOut)
def archive_simulated_opportunities(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Owner-only bulk archive of explicitly simulated/test opportunities. No deletes."""
    org_id = _resolve_org(user, organization_id)
    try:
        return service.archive_simulated_opportunities(db, organization_id=org_id, user=user)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/opportunities/{opportunity_id}", response_model=OpportunityOut)
def get_opportunity(
    opportunity_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        return service.opportunity_out(service.get_opportunity(db, opportunity_id, organization_id=org_id, user=user))
    except service.NovaWorkError as exc:
        _raise(exc)


@router.patch("/opportunities/{opportunity_id}", response_model=OpportunityOut)
def update_opportunity(
    opportunity_id: str,
    payload: OpportunityUpdate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, payload.organization_id)
    try:
        return service.opportunity_out(
            service.update_opportunity(db, opportunity_id, payload, organization_id=org_id, user=user)
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/opportunities/{opportunity_id}/qualify", response_model=QualificationOut)
def qualify_opportunity(
    opportunity_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        _row, result = service.qualify(db, opportunity_id, organization_id=org_id, user=user)
        return service.qualification_out(opportunity_id, result)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/opportunities/{opportunity_id}/tracker", response_model=TrackerOut)
def opportunity_tracker(
    opportunity_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        return service.tracker(db, opportunity_id, organization_id=org_id, user=user)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/opportunities/{opportunity_id}/detail", response_model=OpportunityDetailOut)
def opportunity_detail(
    opportunity_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        return service.opportunity_detail(db, opportunity_id, organization_id=org_id, user=user)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/ingest/simulated", response_model=list[OpportunityOut])
def ingest_simulated(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        rows = service.ingest_simulated(db, organization_id=org_id, user=user)
        return [service.opportunity_out(row) for row in rows]
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/applications", response_model=list[ApplicationOut])
def list_applications(
    organization_id: str | None = None,
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    return [
        service.application_out(db, row)
        for row in service.list_applications(db, organization_id=org_id, user=user, limit=limit)
    ]


@router.post("/applications", response_model=ApplicationOut)
def create_application(
    payload: ApplicationCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, payload.organization_id)
    try:
        row = service.create_application(db, payload, organization_id=org_id, user=user)
        return service.application_out(db, row)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/applications/{application_id}", response_model=ApplicationOut)
def get_application(
    application_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        row = service.get_application(db, application_id, organization_id=org_id, user=user)
        return service.application_out(db, row)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/applications/{application_id}/package-review")
def application_package_review(
    application_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Read-only pre-owner-review quality report. Takes no external action."""
    org_id = _resolve_org(user, organization_id)
    try:
        return service.get_application_package_review(
            db,
            application_id,
            organization_id=org_id,
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/applications/{application_id}/ready-for-review", response_model=ApplicationOut)
def ready_for_review(
    application_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        row = service.mark_ready_for_review(db, application_id, organization_id=org_id, user=user)
        return service.application_out(db, row)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/applications/{application_id}/decision", response_model=ApplicationOut)
def decide_application(
    application_id: str,
    payload: ApplicationDecision,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, payload.organization_id)
    try:
        row = service.decide_application(db, application_id, payload, organization_id=org_id, user=user)
        return service.application_out(db, row)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/applications/{application_id}/submit")
def submit_application(
    application_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Submit through a verified provider adapter, or return a truthful narrow handoff.

    Approval is preserved when no external send occurs.
    """
    org_id = _resolve_org(user, organization_id)
    try:
        return submission.submit_or_handoff(
            db,
            application_id,
            organization_id=org_id,
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/applications/{application_id}/submit-email")
def submit_application_email(
    application_id: str,
    payload: EmailSubmissionConfirm,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Owner-confirmed real email submission for listings that explicitly accept email applications."""
    org_id = _resolve_org(user, payload.organization_id)
    if payload.confirm_send is not True or payload.confirm_listing_accepts_email is not True:
        raise HTTPException(
            status_code=400,
            detail="Owner must confirm the send and that the listing explicitly accepts email applications.",
        )
    try:
        return submission.submit_via_confirmed_email(
            db,
            application_id,
            to_email=payload.to_email,
            organization_id=org_id,
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/applications/{application_id}/record-manual-submission", response_model=ApplicationOut)
def record_manual_submission(
    application_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    try:
        row = service.record_manual_submission(db, application_id, organization_id=org_id, user=user)
        return service.application_out(db, row)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/applications/record-external-submission", response_model=ApplicationOut)
def record_external_submission(
    payload: ExternalSubmissionRecord,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Record an already-completed external application in the Work & Revenue ledger.

    This endpoint is bookkeeping only. It never sends, posts, signs, or pays.
    """
    org_id = _resolve_org(user, payload.organization_id)
    try:
        row = service.record_external_submission(
            db,
            payload,
            organization_id=org_id,
            user=user,
        )
        return service.application_out(db, row)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.patch("/applications/{application_id}/status", response_model=OpportunityOut)
def update_application_status(
    application_id: str,
    payload: ApplicationStatusUpdate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, payload.organization_id)
    try:
        return service.opportunity_out(
            service.update_application_status(db, application_id, payload, organization_id=org_id, user=user)
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/owner-actions", response_model=list[OwnerActionOut])
def list_owner_actions(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    return [service.owner_action_out(row) for row in service.list_owner_actions(db, organization_id=org_id, user=user)]


@router.get("/audit", response_model=list[AuditEventOut])
def list_audit(
    organization_id: str | None = None,
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, organization_id)
    return [
        AuditEventOut(
            event_id=row.event_id,
            event_type=row.event_type,
            summary=row.summary,
            ref_id=row.ref_id,
            created_at=row.created_at,
            actor_category=getattr(row, "actor_category", None) or "NOVA",
            entity_type=getattr(row, "entity_type", None),
            previous_state=getattr(row, "previous_state", None),
            new_state=getattr(row, "new_state", None),
        )
        for row in service.list_audit(db, organization_id=org_id, user=user, limit=limit)
    ]


@router.post("/opportunities/{opportunity_id}/autonomous-start")
def start_autonomous_internal_work(
    opportunity_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Owner-triggered creation of internal-only Nova autonomous work."""
    try:
        return service.start_autonomous_internal_work(
            db,
            opportunity_id,
            organization_id=_resolve_org(user, organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/engagements/{engagement_id}/inputs/upload", status_code=201)
async def upload_work_input(
    engagement_id: str,
    file: UploadFile = File(...),
    notes: str | None = Form(None),
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        content = await file.read()
        return work_inputs.create_work_input(
            db,
            engagement_id,
            organization_id=_resolve_org(user, organization_id),
            user=user,
            filename=file.filename or "source-data",
            content_type=file.content_type or "application/octet-stream",
            content=content,
            notes=notes,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/engagements/{engagement_id}/inputs")
def list_work_inputs(
    engagement_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return work_inputs.list_work_inputs(
            db,
            engagement_id,
            organization_id=_resolve_org(user, organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/engagements/{engagement_id}/inputs/{input_id}/file")
def get_work_input_file(
    engagement_id: str,
    input_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        row = work_inputs.get_work_input(
            db,
            engagement_id,
            input_id,
            organization_id=_resolve_org(user, organization_id),
            user=user,
        )
        stored = work_inputs.input_file_path(row)
        if stored is None:
            raise HTTPException(status_code=404, detail="Work input file is not stored")
        return FileResponse(
            path=str(stored),
            media_type=row.content_type or "application/octet-stream",
            filename=row.original_filename,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/engagements/{engagement_id}/autonomous-run")
def run_autonomous_engagement(
    engagement_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Run only controlled internal Nova work for one autonomous engagement."""
    try:
        return autonomous_executor.run_autonomous_engagement(
            db,
            engagement_id,
            organization_id=_resolve_org(user, organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/engagements/{engagement_id}/owner-complete")
def owner_complete_engagement(
    engagement_id: str,
    payload: OwnerCompletionRequest,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return owner_completion.approve_internal_work(
            db,
            engagement_id,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
            payload=payload,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/engagements/{engagement_id}/prepare-invoice-support")
def prepare_owner_invoice_support(
    engagement_id: str,
    payload: OwnerInvoicePrepRequest,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return owner_completion.prepare_invoice_support(
            db,
            engagement_id,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
            payload=payload,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/engagements")
def list_engagements(
    organization_id: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    source: str | None = None,
    client: str | None = None,
    owner_action: bool | None = None,
    sort: str = "updated_at",
    order: str = "desc",
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.list_work_queue(
            db,
            organization_id=_resolve_org(user, organization_id),
            user=user,
            status=status,
            priority=priority,
            source=source,
            client=client,
            owner_action=owner_action,
            sort=sort,
            order=order,
            limit=limit,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/engagements")
def create_engagement(
    payload: EngagementCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, payload.organization_id)
    try:
        return service.create_engagement(db, payload, organization_id=org_id, user=user)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/engagements/{engagement_id}")
def get_engagement(
    engagement_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return service.get_engagement(
            db, engagement_id, organization_id=_resolve_org(user, organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/engagements/{engagement_id}/tasks")
def create_task(
    engagement_id: str,
    payload: TaskCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    org_id = _resolve_org(user, payload.organization_id)
    try:
        return service.create_task(db, engagement_id, payload, organization_id=org_id, user=user)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/owner-facts")
def owner_facts(
    applicant_party: str = "AMICOR",
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return managed.owner_fact_catalog(
        db,
        organization_id=_resolve_org(user, organization_id),
        user=user,
        applicant_party=applicant_party,
    )


@router.post("/owner-facts/apply-owner-approved")
def apply_owner_approved_facts(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    """Persist owner-approved safe Master Work Profile facts for MISSING keys only."""
    catalog = managed.apply_owner_approved_profile(
        db,
        organization_id=_resolve_org(user, organization_id),
        user=user,
        applicant_party="AMICOR",
    )
    catalog["executes_externally"] = False
    catalog["approved_application"] = False
    catalog["submitted_application"] = False
    catalog["payment_recorded"] = False
    return catalog


@router.get("/lifecycle")
def work_lifecycle(user: UserContext = Depends(get_current_user_context)):
    return {
        "stages": list(LIFECYCLE_STAGES),
        "approved_equals_submitted": False,
        "external_submission_enabled": False,
        "live_discovery_enabled": live_discovery_enabled(),
        "financial_actions_enabled": False,
    }


@router.get("/recurring-templates")
def recurring_templates(user: UserContext = Depends(get_current_user_context)):
    return ops.recurring_catalog()


@router.get("/analytics")
def work_analytics(
    organization_id: str | None = None,
    period: str = "all",
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.analytics(db, organization_id=_resolve_org(user, organization_id), user=user, period=period)
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/tasks")
def list_tasks(
    organization_id: str | None = None,
    engagement_id: str | None = None,
    status: str | None = None,
    nova_capable: bool | None = None,
    limit: int | None = None,
    offset: int = 0,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return ops.list_tasks(
        db,
        organization_id=_resolve_org(user, organization_id),
        user=user,
        engagement_id=engagement_id,
        status=status,
        nova_capable=nova_capable,
        limit=limit,
        offset=offset,
    )


@router.patch("/tasks/{task_id}")
def update_task(
    task_id: str,
    payload: TaskUpdate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.update_task(
            db, task_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/deliverables", response_model=list[DeliverableOut])
def list_deliverables(
    organization_id: str | None = None,
    engagement_id: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return ops.list_deliverables(
        db,
        organization_id=_resolve_org(user, organization_id),
        user=user,
        engagement_id=engagement_id,
        limit=limit,
        offset=offset,
    )


@router.post("/deliverables", response_model=DeliverableOut)
def create_deliverable(
    payload: DeliverableCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.create_deliverable(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/deliverables/{deliverable_id}", response_model=DeliverableOut)
def get_deliverable(
    deliverable_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.deliverable_out(
            ops.get_deliverable(
                db, deliverable_id, organization_id=_resolve_org(user, organization_id), user=user
            )
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.patch("/deliverables/{deliverable_id}", response_model=DeliverableOut)
def update_deliverable(
    deliverable_id: str,
    payload: DeliverableUpdate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.update_deliverable(
            db, deliverable_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/deliverables/{deliverable_id}/confirm", response_model=DeliverableOut)
def confirm_deliverable(
    deliverable_id: str,
    payload: DeliverableConfirm,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.confirm_deliverable(
            db, deliverable_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/revenue-entries", response_model=list[RevenueEntryOut])
def list_revenue_entries(
    organization_id: str | None = None,
    engagement_id: str | None = None,
    stage: str | None = None,
    limit: int | None = None,
    offset: int = 0,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return ops.list_revenue_entries(
        db,
        organization_id=_resolve_org(user, organization_id),
        user=user,
        engagement_id=engagement_id,
        stage=stage,
        limit=limit,
        offset=offset,
    )


@router.post("/revenue-entries", response_model=RevenueEntryOut)
def create_revenue_entry(
    payload: RevenueEntryCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.create_revenue_entry(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as ext:
        _raise(ext)


@router.post("/revenue-entries/{entry_id}/stage", response_model=RevenueEntryOut)
def update_revenue_stage(
    entry_id: str,
    stage: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.update_revenue_stage(
            db, entry_id, stage, organization_id=_resolve_org(user, organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/revenue-entries/{entry_id}/confirm", response_model=RevenueEntryOut)
def confirm_revenue(
    entry_id: str,
    payload: RevenueConfirm,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.confirm_revenue_received(
            db, entry_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/applications/{application_id}/materials/{material_id}/revise")
def revise_material(
    application_id: str,
    material_id: str,
    payload: MaterialRevise,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.revise_material(
            db,
            application_id,
            material_id,
            payload,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.patch("/owner-actions/{action_id}")
def update_owner_action(
    action_id: str,
    payload: OwnerActionUpdate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return ops.update_owner_action(
            db, action_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.patch("/engagements/{engagement_id}")
def update_engagement(
    engagement_id: str,
    payload: EngagementUpdate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.update_engagement(
            db, engagement_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/queue")
def work_queue(
    organization_id: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    source: str | None = None,
    client: str | None = None,
    owner_action: bool | None = None,
    due_before: datetime | None = None,
    attention: str | None = None,
    sort: str = "updated_at",
    order: str = "desc",
    limit: int | None = None,
    offset: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.operator_work_queue(
            db,
            organization_id=_resolve_org(user, organization_id),
            user=user,
            status=status,
            priority=priority,
            source=source,
            client=client,
            owner_action=owner_action,
            due_before=due_before,
            attention=attention,
            sort=sort,
            order=order,
            limit=limit,
            offset=offset,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/recurring")
def create_recurring(
    payload: RecurringSeriesCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.create_recurring_series(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/recurring")
def list_recurring(
    organization_id: str | None = None,
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return managed.list_recurring_series(
        db, organization_id=_resolve_org(user, organization_id), user=user, limit=limit
    )


@router.post("/recurring/{series_id}/generate")
def generate_recurring(
    series_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.generate_recurring_occurrence(
            db, series_id, organization_id=_resolve_org(user, organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/recurring/{series_id}/pause")
def pause_recurring(
    series_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.set_recurring_status(
            db, series_id, "PAUSED", organization_id=_resolve_org(user, organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/recurring/{series_id}/resume")
def resume_recurring(
    series_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.set_recurring_status(
            db, series_id, "ACTIVE", organization_id=_resolve_org(user, organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/recurring/{series_id}/archive")
def archive_recurring(
    series_id: str,
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.set_recurring_status(
            db, series_id, "ARCHIVED", organization_id=_resolve_org(user, organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/recurring/{series_id}/complete")
def complete_recurring(
    series_id: str,
    payload: RecurringComplete,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.complete_recurring_occurrence(
            db, series_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/reports/weekly")
def create_weekly_report(
    payload: WeeklyReportCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.generate_weekly_report(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/reports")
def list_reports(
    organization_id: str | None = None,
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return managed.list_weekly_reports(
        db, organization_id=_resolve_org(user, organization_id), user=user, limit=limit
    )


@router.post("/reports/{report_id}/review")
def review_report(
    report_id: str,
    payload: WeeklyReportDecision,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.transition_weekly_report(
            db,
            report_id,
            "READY_FOR_OWNER_REVIEW",
            payload,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/reports/{report_id}/approve")
def approve_report(
    report_id: str,
    payload: WeeklyReportDecision,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.transition_weekly_report(
            db,
            report_id,
            "APPROVED_FOR_MANUAL_USE",
            payload,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/reports/{report_id}/archive")
def archive_report(
    report_id: str,
    payload: WeeklyReportDecision,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.transition_weekly_report(
            db,
            report_id,
            "ARCHIVED",
            payload,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/reports/{report_id}/send")
def refuse_report_send(report_id: str, user: UserContext = Depends(get_current_user_context)):
    try:
        managed.refuse_report_send()
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/invoice-support")
def create_invoice_support(
    payload: InvoiceSupportCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.create_invoice_support(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/invoice-support")
def list_invoice_support(
    organization_id: str | None = None,
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return managed.list_invoice_supports(
        db, organization_id=_resolve_org(user, organization_id), user=user, limit=limit
    )


@router.post("/invoice-support/{invoice_support_id}/review")
def review_invoice_support(
    invoice_support_id: str,
    payload: InvoiceSupportDecision,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.transition_invoice_support(
            db,
            invoice_support_id,
            "READY_FOR_OWNER_REVIEW",
            payload,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/invoice-support/{invoice_support_id}/approve")
def approve_invoice_support(
    invoice_support_id: str,
    payload: InvoiceSupportDecision,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.transition_invoice_support(
            db,
            invoice_support_id,
            "APPROVED",
            payload,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/invoice-support/{invoice_support_id}/archive")
def archive_invoice_support(
    invoice_support_id: str,
    payload: InvoiceSupportDecision,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.transition_invoice_support(
            db,
            invoice_support_id,
            "ARCHIVED",
            payload,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/invoice-support/{invoice_support_id}/void")
def void_invoice_support_draft(
    invoice_support_id: str,
    payload: VoidInvoiceSupportRequest,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return owner_completion.void_invoice_support(
            db,
            invoice_support_id,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
            payload=payload,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/invoice-support/{invoice_support_id}/restore")
def restore_invoice_support_draft(
    invoice_support_id: str,
    payload: RestoreInvoiceSupportRequest,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return owner_completion.restore_invoice_support(
            db,
            invoice_support_id,
            organization_id=_resolve_org(user, payload.organization_id),
            user=user,
            payload=payload,
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/invoice-support/{invoice_support_id}/send")
def refuse_invoice_send(invoice_support_id: str, user: UserContext = Depends(get_current_user_context)):
    try:
        managed.refuse_invoice_send()
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/reconciliation")
def revenue_reconciliation(
    organization_id: str | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return managed.reconciliation(db, organization_id=_resolve_org(user, organization_id), user=user)


@router.post("/owner-actions")
def create_owner_action(
    payload: OwnerActionCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.create_owner_action(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.put("/owner-facts/{fact_key}")
def update_owner_fact(
    fact_key: str,
    payload: BusinessFactUpdate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.update_business_fact(
            db, fact_key, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.post("/disclosure-policies")
def create_disclosure_policy(
    payload: DisclosurePolicyCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.create_disclosure_policy(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/disclosure-policies")
def list_disclosure_policies(
    organization_id: str | None = None,
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return managed.list_disclosure_policies(
        db, organization_id=_resolve_org(user, organization_id), user=user, limit=limit
    )


@router.post("/disclosure-policies/{policy_id}/acknowledge")
def acknowledge_disclosure(
    policy_id: str,
    payload: DisclosureAcknowledge,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.acknowledge_disclosure(
            db, policy_id, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/platform-policies/catalog")
def platform_policy_catalog(user: UserContext = Depends(get_current_user_context)):
    return managed.platform_policy_catalog()


@router.post("/platform-policies")
def create_platform_policy(
    payload: PlatformPolicyCreate,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    try:
        return managed.create_platform_policy(
            db, payload, organization_id=_resolve_org(user, payload.organization_id), user=user
        )
    except service.NovaWorkError as exc:
        _raise(exc)


@router.get("/platform-policies")
def list_platform_policies(
    organization_id: str | None = None,
    limit: int | None = None,
    user: UserContext = Depends(get_current_user_context),
    db: Session = Depends(get_db),
):
    return managed.list_platform_policies(
        db, organization_id=_resolve_org(user, organization_id), user=user, limit=limit
    )


from app.core.nova.work_revenue.v2_router import router as nova_work_v2_router

router.include_router(nova_work_v2_router)
