"""Chief of Staff orchestration for durable factory work orders."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.nova.software_factory.db_models import (
    NovaFactoryCheckpoint,
    NovaFactoryMission,
    NovaFactoryOwnerDecision,
    NovaFactoryReview,
    NovaFactoryWorkOrder,
)
from app.core.nova.software_factory.inventory import inventory_existing_systems, repo_root
from app.core.nova.software_factory.schema_ensure import ensure_nova_software_factory_schema

ROLES = ("chief_of_staff", "builder", "reviewer", "testing", "release")
OWNER_ACTIONS = ("merge", "deploy", "spend", "live_charge", "credential_rotation", "outreach", "publish")
SECRET_MARKERS = ("sk_live", "sk_test", "whsec_", "api_key=", "password=")


class FactoryError(Exception):
    def __init__(self, message: str, *, code: str, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def load_registry() -> dict[str, Any]:
    path = repo_root() / "factory" / "missions" / "registry.json"
    if not path.is_file():
        raise FactoryError("Master mission registry is missing.", code="registry_missing", http_status=500)
    payload = json.loads(path.read_text(encoding="utf-8"))
    missions = []
    for row in payload.get("missions") or []:
        spec = repo_root() / str(row.get("spec_path") or "")
        missions.append({**row, "spec_present": spec.is_file(), "spec_text": spec.read_text(encoding="utf-8") if spec.is_file() else ""})
    payload["missions"] = missions
    payload["registry_path"] = "factory/missions/registry.json"
    return payload


def route_model(*, task_kind: str, requested_spend_cents: int = 0) -> dict[str, Any]:
    if int(requested_spend_cents or 0) > 0:
        raise FactoryError("Additional spend is not authorized.", code="spend_blocked", http_status=403)
    capability = {
        "inventory": "deterministic_local",
        "review": "independent_rule_check",
        "testing": "existing_pytest",
        "release": "owner_hold",
    }.get(task_kind, "deterministic_local")
    return {
        "task_kind": task_kind,
        "executor": capability,
        "paid_model_call": False,
        "additional_spend_cents": 0,
        "included_usage_only": True,
    }


def require_owner_decision(action: str) -> dict[str, Any]:
    cleaned = str(action or "").strip().lower()
    if cleaned not in OWNER_ACTIONS:
        raise FactoryError("Unknown owner action.", code="owner_action_invalid")
    return {
        "action": cleaned,
        "decision": "required",
        "authorized": False,
        "escalated_to": ["Saye", "Sherita"],
    }


def sync_registry(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_software_factory_schema(db.get_bind())
    registry = load_registry()
    stored = []
    now = _now()
    for row in registry["missions"]:
        existing = (
            db.query(NovaFactoryMission)
            .filter(
                NovaFactoryMission.organization_id == organization_id,
                NovaFactoryMission.mission_id == row["mission_id"],
            )
            .one_or_none()
        )
        if existing is None:
            existing = NovaFactoryMission(
                id=_id("fm"),
                organization_id=organization_id,
                mission_id=row["mission_id"],
                title=row["title"],
                spec_path=row["spec_path"],
                status=row.get("status") or "registered",
                created_at=now,
                updated_at=now,
            )
            db.add(existing)
        stored.append(existing.mission_id)
    db.commit()
    return {"organization_id": organization_id, "mission_ids": stored, "registry": registry}


def create_work_order(
    db: Session,
    organization_id: str,
    *,
    mission_id: str,
    idempotency_key: str,
    title: str,
    role: str,
    depends_on: str = "",
) -> dict[str, Any]:
    ensure_nova_software_factory_schema(db.get_bind())
    if role not in ROLES:
        raise FactoryError("Unknown factory role.", code="role_invalid")
    existing = (
        db.query(NovaFactoryWorkOrder)
        .filter(
            NovaFactoryWorkOrder.organization_id == organization_id,
            NovaFactoryWorkOrder.idempotency_key == idempotency_key,
        )
        .one_or_none()
    )
    if existing is not None:
        payload = _work_order_dict(existing)
        payload["duplicate"] = True
        return payload
    now = _now()
    row = NovaFactoryWorkOrder(
        id=_id("fwo"),
        organization_id=organization_id,
        mission_id=mission_id,
        idempotency_key=idempotency_key,
        title=title,
        role=role,
        depends_on=depends_on,
        status="queued",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    payload = _work_order_dict(row)
    payload["duplicate"] = False
    return payload


def _dependency_ready(db: Session, organization_id: str, depends_on: str) -> bool:
    if not depends_on:
        return True
    parent = (
        db.query(NovaFactoryWorkOrder)
        .filter(NovaFactoryWorkOrder.organization_id == organization_id, NovaFactoryWorkOrder.id == depends_on)
        .one_or_none()
    )
    return parent is not None and parent.status == "completed"


def checkpoint(db: Session, organization_id: str, work_order_id: str, *, label: str, payload: dict[str, Any]) -> dict[str, Any]:
    ensure_nova_software_factory_schema(db.get_bind())
    row = NovaFactoryCheckpoint(
        id=_id("fcp"),
        organization_id=organization_id,
        work_order_id=work_order_id,
        label=label,
        payload_json=json.dumps(payload),
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return {"id": row.id, "work_order_id": work_order_id, "label": label}


def _secret_findings(payload: Any) -> list[str]:
    blob = json.dumps(payload).lower()
    return [marker for marker in SECRET_MARKERS if marker in blob]


def execute_work_order(db: Session, organization_id: str, work_order_id: str, *, recover: bool = False) -> dict[str, Any]:
    ensure_nova_software_factory_schema(db.get_bind())
    row = (
        db.query(NovaFactoryWorkOrder)
        .filter(NovaFactoryWorkOrder.organization_id == organization_id, NovaFactoryWorkOrder.id == work_order_id)
        .one_or_none()
    )
    if row is None:
        raise FactoryError("Work order not found.", code="work_order_missing", http_status=404)
    if row.status == "completed" and not recover:
        payload = _work_order_dict(row)
        payload["duplicate"] = True
        return payload
    if not _dependency_ready(db, organization_id, row.depends_on):
        raise FactoryError("Dependent work order is not complete.", code="dependency_blocked", http_status=409)
    route_model(task_kind=row.role if row.role != "builder" else "inventory")
    try:
        result = _run_role(db, organization_id, row)
    except FactoryError:
        row.retry_count = int(row.retry_count or 0) + 1
        row.status = "recovery_required" if row.retry_count <= row.max_retries else "failed"
        row.updated_at = _now()
        db.commit()
        raise
    row.status = "completed" if result.get("completed") else "owner_hold"
    row.result_json = json.dumps(result)
    row.updated_at = _now()
    db.commit()
    checkpoint(db, organization_id, row.id, label=row.role, payload=result)
    payload = _work_order_dict(row)
    payload["duplicate"] = False
    return payload


def _run_role(db: Session, organization_id: str, row: NovaFactoryWorkOrder) -> dict[str, Any]:
    if row.role == "builder":
        inventory = inventory_existing_systems()
        return {"completed": True, "inventory": inventory, "deploy_performed": False}
    if row.role == "reviewer":
        parent = (
            db.query(NovaFactoryWorkOrder)
            .filter(NovaFactoryWorkOrder.organization_id == organization_id, NovaFactoryWorkOrder.id == row.depends_on)
            .one()
        )
        if parent.role == "reviewer":
            raise FactoryError("Reviewer cannot review its own role.", code="review_not_independent")
        parent_result = json.loads(parent.result_json or "{}")
        findings = _secret_findings(parent_result)
        passed = not findings and bool((parent_result.get("inventory") or {}).get("agents"))
        review = NovaFactoryReview(
            id=_id("frv"),
            organization_id=organization_id,
            work_order_id=row.id,
            reviewer_role="reviewer",
            passed=passed,
            findings_json=json.dumps(findings),
            created_at=_now(),
        )
        db.add(review)
        db.commit()
        if not passed:
            raise FactoryError("Independent review failed.", code="review_failed")
        return {"completed": True, "review_passed": True, "independent": True, "findings": findings}
    if row.role == "testing":
        inventory = inventory_existing_systems()
        builder = (
            db.query(NovaFactoryWorkOrder)
            .filter(
                NovaFactoryWorkOrder.organization_id == organization_id,
                NovaFactoryWorkOrder.mission_id == row.mission_id,
                NovaFactoryWorkOrder.role == "builder",
            )
            .one()
        )
        builder_count = ((json.loads(builder.result_json or "{}").get("inventory") or {}).get("agent_present_count"))
        passed = builder_count == inventory["agent_present_count"]
        if not passed:
            raise FactoryError("Testing inventory count changed.", code="testing_failed")
        return {"completed": True, "testing_passed": True, "agent_present_count": inventory["agent_present_count"]}
    if row.role == "release":
        decision = NovaFactoryOwnerDecision(
            id=_id("fod"),
            organization_id=organization_id,
            mission_id=row.mission_id,
            action="deploy",
            decision="required",
            note="Release stopped. Merge and deploy require Saye and Sherita.",
            created_at=_now(),
        )
        db.add(decision)
        db.commit()
        return {
            "completed": False,
            "release_held": True,
            "deploy_authorized": False,
            "merge_authorized": False,
            "owner_decision": require_owner_decision("deploy"),
        }
    return {"completed": True, "role": row.role}


def retry_work_order(db: Session, organization_id: str, work_order_id: str) -> dict[str, Any]:
    row = (
        db.query(NovaFactoryWorkOrder)
        .filter(NovaFactoryWorkOrder.organization_id == organization_id, NovaFactoryWorkOrder.id == work_order_id)
        .one_or_none()
    )
    if row is None:
        raise FactoryError("Work order not found.", code="work_order_missing", http_status=404)
    if row.retry_count >= row.max_retries and row.status == "failed":
        raise FactoryError("Retry limit reached.", code="retry_exhausted", http_status=409)
    return execute_work_order(db, organization_id, work_order_id, recover=True)


def run_internal_demo(db: Session, organization_id: str) -> dict[str, Any]:
    """Coordinate the genuine internal inventory task through factory gates."""
    sync_registry(db, organization_id)
    builder = create_work_order(
        db,
        organization_id,
        mission_id="factory-internal-inventory",
        idempotency_key="factory-internal-inventory:builder",
        title="Inventory existing agents, APIs, and infrastructure",
        role="builder",
    )
    built = execute_work_order(db, organization_id, builder["id"])
    reviewer = create_work_order(
        db,
        organization_id,
        mission_id="factory-internal-inventory",
        idempotency_key="factory-internal-inventory:reviewer",
        title="Independently review inventory",
        role="reviewer",
        depends_on=builder["id"],
    )
    reviewed = execute_work_order(db, organization_id, reviewer["id"])
    tester = create_work_order(
        db,
        organization_id,
        mission_id="factory-internal-inventory",
        idempotency_key="factory-internal-inventory:testing",
        title="Re-test inventory",
        role="testing",
        depends_on=reviewer["id"],
    )
    tested = execute_work_order(db, organization_id, tester["id"])
    release = create_work_order(
        db,
        organization_id,
        mission_id="factory-internal-inventory",
        idempotency_key="factory-internal-inventory:release",
        title="Hold release for owner decision",
        role="release",
        depends_on=tester["id"],
    )
    held = execute_work_order(db, organization_id, release["id"])
    replay = create_work_order(
        db,
        organization_id,
        mission_id="factory-internal-inventory",
        idempotency_key="factory-internal-inventory:builder",
        title="Inventory existing agents, APIs, and infrastructure",
        role="builder",
    )
    return {
        "mission_id": "factory-internal-inventory",
        "builder": built,
        "reviewer": reviewed,
        "testing": tested,
        "release": held,
        "duplicate_builder": replay["duplicate"],
        "deploy_performed": False,
        "additional_spend_cents": 0,
        "genuine_internal_task": True,
    }


def factory_status(db: Session, organization_id: str) -> dict[str, Any]:
    ensure_nova_software_factory_schema(db.get_bind())
    orders = db.query(NovaFactoryWorkOrder).filter(NovaFactoryWorkOrder.organization_id == organization_id).all()
    decisions = (
        db.query(NovaFactoryOwnerDecision)
        .filter(NovaFactoryOwnerDecision.organization_id == organization_id)
        .all()
    )
    return {
        "connected": True,
        "work_order_count": len(orders),
        "completed_count": sum(1 for row in orders if row.status == "completed"),
        "owner_hold_count": sum(1 for row in orders if row.status == "owner_hold"),
        "owner_decisions_required": len(decisions),
        "additional_spend_cents": 0,
        "deploy_authorized": False,
        "merge_authorized": False,
        "automatic_outreach": False,
    }


def _work_order_dict(row: NovaFactoryWorkOrder) -> dict[str, Any]:
    return {
        "id": row.id,
        "mission_id": row.mission_id,
        "idempotency_key": row.idempotency_key,
        "title": row.title,
        "role": row.role,
        "depends_on": row.depends_on,
        "status": row.status,
        "retry_count": int(row.retry_count or 0),
        "result": json.loads(row.result_json or "{}"),
    }
