"""Growth → Work & Revenue → Operations fulfillment via shared opportunity IDs.

Owner-approved, synthetic-isolated path. Creates advisory Operations tasks and
handoffs without customer charges, live email, or production migrations.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.auth import ROLE_ADMIN, ROLE_SUPERVISOR, UserContext
from app.core.nova.central_intelligence.flags import synthetic_fulfillment_enabled
from app.core.nova.central_intelligence.security import claim_ops_fulfillment_lock
from app.core.nova.growth_agent.engine import GrowthEngine, WorkRevenueDirectory
from app.core.nova.growth_agent.engine_central_intelligence import (
    prepare_coordination,
    shared_opportunity_id,
)
from app.core.nova.growth_agent.engine_operations import prepare_fulfillment
from app.core.nova.growth_agent.models import GaEngineProposal, GaEngineProspect
from app.core.nova.operations_orchestration_service import OperationsOrchestrationService


OPS_TABLES = (
    "platform_operations_tasks",
    "platform_operations_assignment_events",
    "platform_operations_acknowledgement_events",
    "platform_operations_handoff_events",
    "platform_operations_notification_events",
    "platform_operations_resolution_events",
    "platform_operations_closure_approval_events",
)


def ops_tables_ready(db: Session) -> bool:
    present = set(inspect(db.get_bind()).get_table_names())
    return set(OPS_TABLES).issubset(present)


def _actor(user_id: str, organization_id: str, role: str = ROLE_ADMIN) -> UserContext:
    return UserContext(
        user_id=user_id,
        email="ci-synthetic@amicor.local",
        role=role,
        organization_id=organization_id,
    )


def revenue_reconciliation(*, is_synthetic: bool) -> dict[str, Any]:
    """Synthetic records reconcile at $0. Production charges stay untouched."""
    return {
        "expected_charge_usd": 0,
        "actual_charge_usd": 0,
        "delta_usd": 0,
        "reconciled": True,
        "stripe_live": False,
        "customer_charged": False,
        "is_synthetic": is_synthetic,
        "note": "Synthetic fulfillment never bills customers",
    }


def find_existing_ops_task(
    db: Session,
    *,
    organization_id: str,
    opportunity_id: str,
) -> Any | None:
    """Restart-safe lookup of an existing synthetic Ops task for a shared opportunity ID."""
    if not ops_tables_ready(db):
        return None
    from app.db.models import OperationsTask

    marker = f"shared_opportunity_id={opportunity_id}"
    rows = (
        db.query(OperationsTask)
        .filter(OperationsTask.organization_id == organization_id)
        .order_by(OperationsTask.created_at.desc())
        .limit(200)
        .all()
    )
    for row in rows:
        if marker in (row.description or ""):
            return row
    return None


def persistent_opportunity_state(
    db: Session,
    *,
    organization_id: str,
    company_name: str,
    opportunity_title: str,
    source_url: str,
) -> dict[str, Any]:
    """Verify shared opportunity IDs persist across Growth prospect + WR fingerprint."""
    opportunity_id = shared_opportunity_id(
        organization_id=organization_id,
        company_name=company_name,
        opportunity_title=opportunity_title,
        source_url=source_url,
    )
    prospect = None
    if inspect(db.get_bind()).has_table("nova_ga_engine_prospects"):
        prospect = (
            db.query(GaEngineProspect)
            .filter_by(organization_id=organization_id, fingerprint=opportunity_id)
            .one_or_none()
        )
    existing_task = find_existing_ops_task(
        db, organization_id=organization_id, opportunity_id=opportunity_id
    )
    return {
        "opportunity_id": opportunity_id,
        "fingerprint": opportunity_id,
        "prospect_id": prospect.id if prospect else None,
        "prospect_fingerprint_matches": bool(prospect and prospect.fingerprint == opportunity_id),
        "ops_task_id": existing_task.task_id if existing_task else None,
        "restart_recoverable": bool(prospect is not None or existing_task is not None),
    }


def connect_owner_approved_fulfillment(
    db: Session,
    *,
    organization_id: str,
    prospect_id: str,
    actor_user_id: str,
    owner_approved: bool,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Complete Growth ↔ WR ↔ Ops connection for an owner-approved prospect.

    Requires isolated synthetic prospect records. Duplicate Work & Revenue
    fingerprints are blocked. Creates an advisory Operations task and walks
    acceptance → handoff → resolution without executing paid work.
    """
    moment = now or datetime.now(timezone.utc)
    engine = GrowthEngine(db)
    settings = engine.settings_for(organization_id)
    if settings.emergency_paused:
        return {
            "status": "paused",
            "operations_connected": False,
            "charge": False,
            "live_email": False,
            "is_synthetic": True,
        }
    if not owner_approved:
        return {
            "status": "owner_approval_required",
            "operations_connected": False,
            "charge": False,
            "live_email": False,
            "is_synthetic": True,
        }
    if not synthetic_fulfillment_enabled():
        return {
            "status": "synthetic_fulfillment_disabled",
            "operations_connected": False,
            "charge": False,
            "live_email": False,
            "is_synthetic": True,
        }

    prospect = (
        db.query(GaEngineProspect)
        .filter_by(organization_id=organization_id, id=prospect_id)
        .one_or_none()
    )
    if prospect is None:
        return {
            "status": "prospect_missing",
            "operations_connected": False,
            "charge": False,
            "live_email": False,
            "is_synthetic": True,
        }
    if not prospect.is_synthetic:
        return {
            "status": "production_record_blocked",
            "detail": "Only isolated synthetic prospects may enter CI Ops fulfillment",
            "operations_connected": False,
            "charge": False,
            "live_email": False,
            "is_synthetic": False,
        }

    opportunity_id = shared_opportunity_id(
        organization_id=organization_id,
        company_name=prospect.company_name,
        opportunity_title=prospect.title,
        source_url=prospect.source_url or "",
    )
    directory = WorkRevenueDirectory(db)
    wr = directory.lookup_detail(
        organization_id=organization_id,
        company=prospect.company_name,
        title=prospect.title,
        source_url=prospect.source_url or "",
    )
    if wr["result"] == "duplicate":
        return {
            "status": "duplicate_work_revenue",
            "opportunity_id": opportunity_id,
            "work_opportunity_id": wr.get("opportunity_id"),
            "operations_connected": False,
            "charge": False,
            "live_email": False,
            "is_synthetic": True,
            "duplicate_prevented": True,
        }

    prepared = prepare_fulfillment(
        engine,
        organization_id,
        prospect_id=prospect.id,
        now=moment,
        actor_user_id=actor_user_id,
        owner_approved=True,
    )
    if prepared.get("status") != "prepared":
        return {**prepared, "is_synthetic": True, "duplicate_prevented": False}

    if not ops_tables_ready(db):
        return {
            **prepared,
            "status": "operations_storage_unavailable",
            "operations_task_created": False,
            "is_synthetic": True,
            "charge": False,
            "live_email": False,
        }

    existing = find_existing_ops_task(
        db, organization_id=organization_id, opportunity_id=opportunity_id
    )
    lock = claim_ops_fulfillment_lock(
        db,
        organization_id=organization_id,
        opportunity_id=opportunity_id,
        prospect_id=prospect.id,
    )
    if existing is not None or not lock.get("acquired"):
        recovered = existing or find_existing_ops_task(
            db, organization_id=organization_id, opportunity_id=opportunity_id
        )
        engine.svc.audit(
            organization_id,
            action="central_intelligence.fulfillment_restart_recovered",
            entity_type="engine_prospect",
            entity_id=prospect.id,
            actor_user_id=actor_user_id,
            summary="Duplicate Ops task prevented; recovered existing synthetic fulfillment",
            payload={
                "opportunity_id": opportunity_id,
                "task_id": getattr(recovered, "task_id", None) if recovered else None,
                "correlation_id": getattr(recovered, "correlation_id", None) if recovered else None,
                "duplicate_ops_prevented": True,
                "restart_recovered": True,
                "concurrency_lock": lock,
                "is_synthetic": True,
                "charge": False,
            },
        )
        db.commit()
        return {
            "status": "restart_recovered",
            "issue": "542",
            "prospect_id": prospect.id,
            "opportunity_id": opportunity_id,
            "fingerprint": opportunity_id,
            "shared_opportunity_id": opportunity_id,
            "work_revenue": wr,
            "duplicate_prevented": True,
            "duplicate_ops_prevented": True,
            "restart_recovered": True,
            "concurrency_safe": True,
            "handoff_ref": prepared.get("handoff_ref"),
            "correlation_id": getattr(recovered, "correlation_id", None) if recovered else None,
            "operations_connected": bool(recovered),
            "operations_task_created": False,
            "task_id": getattr(recovered, "task_id", None) if recovered else None,
            "delivery_status": {
                "task_id": getattr(recovered, "task_id", None) if recovered else None,
                "accepted": bool(recovered),
                "restart_recovered": True,
                "advisory_only": True,
                "execution_disabled": True,
            },
            "deliverable_evidence": {
                "artifact_type": "synthetic_ops_recovery_packet",
                "opportunity_id": opportunity_id,
                "task_id": getattr(recovered, "task_id", None) if recovered else None,
                "is_synthetic": True,
                "actual_customer_delivery": False,
            },
            "revenue_reconciliation": revenue_reconciliation(is_synthetic=True),
            "operations_agent": "nova_operations_agent",
            "surfaces": ["growth_engine", "work_revenue", "operations_agent"],
            "is_synthetic": True,
            "autonomous_execution": False,
            "live_email": False,
            "messages_sent": False,
            "charge": False,
            "enterprise_issue_593": "deferred",
        }

    coordination = prepare_coordination(
        organization_id=organization_id,
        prospect_id=prospect.id,
        company_name=prospect.company_name,
        opportunity_title=prospect.title,
        source_url=prospect.source_url or "",
        stage="operations_task_accepted",
    )
    correlation_id = coordination["correlation_id"]
    actor = _actor(actor_user_id, organization_id, ROLE_ADMIN)
    title = f"[SYNTHETIC] Fulfill {prospect.company_name}: {prospect.title}"[:256]
    description = (
        f"Central Intelligence synthetic fulfillment. "
        f"shared_opportunity_id={opportunity_id} "
        f"prospect_id={prospect.id} handoff_ref={prepared.get('handoff_ref')} "
        f"No customer charge. Advisory Operations Agent path only."
    )
    created = OperationsOrchestrationService.create_task(
        db,
        organization_id=organization_id,
        actor=actor,
        payload={
            "title": title,
            "description": description,
            "category": "fulfillment",
            "priority": "normal",
        },
        correlation_id=correlation_id,
    )
    task_id = created["task_id"]
    assigned = OperationsOrchestrationService.assign_task(
        db,
        organization_id=organization_id,
        actor=actor,
        payload={
            "task_id": task_id,
            "assigned_to": actor_user_id,
            "assigned_to_role": ROLE_SUPERVISOR,
            "reason": "Owner-approved synthetic CI fulfillment",
        },
        correlation_id=correlation_id,
    )
    accepted = OperationsOrchestrationService.acknowledge_task(
        db,
        organization_id=organization_id,
        actor=_actor(actor_user_id, organization_id, ROLE_SUPERVISOR),
        payload={
            "task_id": task_id,
            "note": "Operations Agent accepted synthetic fulfillment task",
            "acknowledgement_type": "task_acknowledged",
        },
        correlation_id=correlation_id,
    )
    # Walk handoff stages in order for auditable delivery tracking.
    handoff_stages = []
    for stage, note in (
        ("queued", "Queued for supervised fulfillment"),
        ("assigned", "Assigned to Operations supervisor"),
        ("acknowledged", "Acknowledged by Operations Agent"),
        ("handoff_pending", "Awaiting fulfillment handoff complete"),
        ("handoff_complete", "Synthetic fulfillment handoff complete"),
    ):
        handoff_stages.append(
            OperationsOrchestrationService.handoff_task(
                db,
                organization_id=organization_id,
                actor=actor,
                payload={
                    "task_id": task_id,
                    "to_user_id": actor_user_id,
                    "to_role": ROLE_SUPERVISOR,
                    "stage": stage,
                    "note": note,
                    "from_user_id": actor_user_id,
                    "from_role": ROLE_ADMIN,
                },
                correlation_id=correlation_id,
            )
        )

    resolution = OperationsOrchestrationService.request_resolution(
        db,
        organization_id=organization_id,
        actor=actor,
        payload={
            "task_id": task_id,
            "reason": "Synthetic delivery complete; revenue remains zero",
        },
        correlation_id=correlation_id,
    )
    # Dual-control closure: two distinct synthetic actors (never customer billing).
    first_approval = OperationsOrchestrationService.approve_resolution(
        db,
        organization_id=organization_id,
        actor=_actor(f"{actor_user_id}-ci-a", organization_id, ROLE_ADMIN),
        payload={
            "task_id": task_id,
            "reason": "First synthetic owner approval for closure",
        },
        correlation_id=correlation_id,
    )
    closure = OperationsOrchestrationService.approve_resolution(
        db,
        organization_id=organization_id,
        actor=_actor(f"{actor_user_id}-ci-b", organization_id, ROLE_SUPERVISOR),
        payload={
            "task_id": task_id,
            "reason": "Supervisor synthetic approval completes dual control",
        },
        correlation_id=correlation_id,
    )
    delivery_approvals = {
        "first_approval_event_id": first_approval.get("approval_event_id"),
        "closure_approval_event_id": closure.get("approval_event_id"),
        "dual_approval_satisfied": bool(closure.get("dual_approval_satisfied")),
    }

    delivery_status = {
        "task_id": task_id,
        "accepted": True,
        "acknowledgement_event_id": accepted.get("ack_event_id"),
        "assignment_event_id": assigned.get("assignment_event_id"),
        "handoff_final_stage": handoff_stages[-1].get("stage") if handoff_stages else None,
        "resolution_state": resolution.get("resolution_state"),
        "closure_achieved": bool(closure.get("closure_achieved")),
        "approvals": delivery_approvals,
        "advisory_only": True,
        "execution_disabled": True,
    }
    deliverable_evidence = {
        "artifact_type": "synthetic_ops_closure_packet",
        "opportunity_id": opportunity_id,
        "prospect_id": prospect.id,
        "task_id": task_id,
        "correlation_id": correlation_id,
        "handoff_stages": [stage.get("stage") for stage in handoff_stages],
        "quality_review": {
            "dual_approval_satisfied": bool(closure.get("dual_approval_satisfied")),
            "first_approval_event_id": delivery_approvals.get("first_approval_event_id"),
            "closure_approval_event_id": delivery_approvals.get("closure_approval_event_id"),
        },
        "customer_delivery": {
            "mode": "advisory_synthetic_only",
            "actual_customer_delivery": False,
            "external_communications": False,
        },
        "test_deliverable": {
            "title": title,
            "description_contains_shared_id": opportunity_id in description,
            "is_synthetic": True,
        },
        "is_synthetic": True,
        "charge": False,
        "live_email": False,
    }
    revenue = revenue_reconciliation(is_synthetic=True)

    proposals = (
        db.query(GaEngineProposal)
        .filter_by(organization_id=organization_id, prospect_id=prospect.id)
        .all()
    )
    for proposal in proposals:
        proposal.handoff_status = "operations_handoff_complete"
    prospect.status = "operations_fulfilled_synthetic"
    prospect.updated_at = moment.replace(tzinfo=None) if moment.tzinfo else moment

    engine.svc.audit(
        organization_id,
        action="central_intelligence.fulfillment_connected",
        entity_type="engine_prospect",
        entity_id=prospect.id,
        actor_user_id=actor_user_id,
        summary="Synthetic Ops fulfillment connected via Central Intelligence",
        payload={
            "opportunity_id": opportunity_id,
            "task_id": task_id,
            "correlation_id": correlation_id,
            "delivery_status": delivery_status,
            "deliverable_evidence": deliverable_evidence,
            "revenue": revenue,
            "is_synthetic": True,
            "charge": False,
            "live_email": False,
            "work_revenue": wr,
        },
    )
    db.commit()
    return {
        "status": "connected",
        "issue": "542",
        "prospect_id": prospect.id,
        "opportunity_id": opportunity_id,
        "fingerprint": opportunity_id,
        "shared_opportunity_id": opportunity_id,
        "work_revenue": wr,
        "duplicate_prevented": False,
        "duplicate_ops_prevented": False,
        "concurrency_safe": True,
        "handoff_ref": prepared.get("handoff_ref"),
        "correlation_id": correlation_id,
        "operations_connected": True,
        "operations_task_created": True,
        "task_id": task_id,
        "delivery_status": delivery_status,
        "deliverable_evidence": deliverable_evidence,
        "revenue_reconciliation": revenue,
        "operations_agent": "nova_operations_agent",
        "surfaces": ["growth_engine", "work_revenue", "operations_agent"],
        "is_synthetic": True,
        "autonomous_execution": False,
        "live_email": False,
        "messages_sent": False,
        "charge": False,
        "enterprise_issue_593": "deferred",
    }


def rehearsal_synthetic_record(
    *,
    organization_id: str,
    company_name: str = "Synthetic Harbor Clinics",
    opportunity_title: str = "CRM support solicitation rehearsal",
    source_url: str = "https://osp.admin.mn.gov/notice/synthetic-ci-harbor",
) -> dict[str, Any]:
    """Build a labeled synthetic opportunity package for dashboard/tests."""
    opportunity_id = shared_opportunity_id(
        organization_id=organization_id,
        company_name=company_name,
        opportunity_title=opportunity_title,
        source_url=source_url,
    )
    return {
        "record_kind": "simulated",
        "is_synthetic": True,
        "organization_id": organization_id,
        "company_name": company_name,
        "opportunity_title": opportunity_title,
        "source_url": source_url,
        "opportunity_id": opportunity_id,
        "fingerprint": opportunity_id,
        "privacy": "synthetic_only_no_customer_pii",
        "charge": False,
        "correlation_seed": f"ci-synth-{uuid4().hex[:8]}",
    }
