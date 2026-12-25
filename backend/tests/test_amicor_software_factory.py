"""AMICOR Software Factory registry, gates, recovery, and internal demo."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.nova.software_factory.engine import (
    FactoryError,
    create_work_order,
    execute_work_order,
    load_registry,
    require_owner_decision,
    retry_work_order,
    route_model,
    run_internal_demo,
    set_emergency_stop,
)
from app.core.nova.software_factory.inventory import inventory_existing_systems
from app.core.nova.software_factory.schema_ensure import ensure_nova_software_factory_schema
from app.db.session import Base


@pytest.fixture()
def db(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'factory.db'}")
    Base.metadata.create_all(bind=engine)
    ensure_nova_software_factory_schema(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    try:
        yield session
    finally:
        session.close()


def test_registry_stores_complete_assignment_specs():
    registry = load_registry()
    ids = {row["mission_id"] for row in registry["missions"]}
    assert "factory-internal-inventory" in ids
    assert all(row["spec_present"] for row in registry["missions"])
    assert registry["cost_ceiling_cents"] == 0
    assert registry["deploy_authorized"] is False


def test_inventory_and_interfaces_hide_secrets():
    inventory = inventory_existing_systems()
    assert inventory["secrets_returned"] is False
    assert inventory["growth_origin_deploy_target"] is False
    assert inventory["agent_present_count"] >= 4
    assert any(row["product_id"] == "software_factory" for row in inventory["interfaces"])
    assert "sk_live" not in str(inventory)


def test_cost_and_owner_gates():
    routed = route_model(task_kind="inventory")
    assert routed["additional_spend_cents"] == 0
    assert routed["paid_model_call"] is False
    assert routed["model_execution"] is True
    assert routed["executor"] == "authorized_local_included"
    assert routed["live_api_used"] is False
    with pytest.raises(FactoryError) as spend:
        route_model(task_kind="inventory", requested_spend_cents=1)
    assert spend.value.code == "spend_blocked"
    decision = require_owner_decision("deploy")
    assert decision["authorized"] is False
    assert decision["escalated_to"] == ["Saye", "Sherita"]


def test_dependency_duplicate_review_and_recovery(db):
    builder = create_work_order(
        db,
        "org-factory",
        mission_id="factory-internal-inventory",
        idempotency_key="builder-1",
        title="Inventory",
        role="builder",
    )
    replay = create_work_order(
        db,
        "org-factory",
        mission_id="factory-internal-inventory",
        idempotency_key="builder-1",
        title="Inventory",
        role="builder",
    )
    reviewer = create_work_order(
        db,
        "org-factory",
        mission_id="factory-internal-inventory",
        idempotency_key="reviewer-1",
        title="Review",
        role="reviewer",
        depends_on=builder["id"],
    )
    with pytest.raises(FactoryError) as blocked:
        execute_work_order(db, "org-factory", reviewer["id"])
    built = execute_work_order(db, "org-factory", builder["id"])
    reviewed = execute_work_order(db, "org-factory", reviewer["id"])
    again = execute_work_order(db, "org-factory", builder["id"])
    recovered = retry_work_order(db, "org-factory", builder["id"])
    assert replay["duplicate"] is True
    assert blocked.value.code == "dependency_blocked"
    assert built["status"] == "completed"
    assert reviewed["result"]["independent"] is True
    assert built["execution_identity"] == "factory-builder"
    assert reviewed["execution_identity"] == "factory-reviewer"
    assert built["execution_identity"] != reviewed["execution_identity"]
    assert reviewed["result"]["code_changes_reviewed"]
    assert reviewed["result"]["test_evidence"]
    assert again["duplicate"] is True
    assert recovered["status"] == "completed"


def test_cross_mission_emergency_stop_and_retry_limit(db):
    builder = create_work_order(
        db,
        "org-factory",
        mission_id="factory-internal-inventory",
        idempotency_key="builder-cross",
        title="Inventory",
        role="builder",
    )
    execute_work_order(db, "org-factory", builder["id"])
    foreign = create_work_order(
        db,
        "org-factory",
        mission_id="tax-ai-foundation",
        idempotency_key="reviewer-cross",
        title="Review",
        role="reviewer",
        depends_on=builder["id"],
    )
    with pytest.raises(FactoryError) as crossed:
        execute_work_order(db, "org-factory", foreign["id"])
    set_emergency_stop(db, "org-factory", stopped=True)
    held = create_work_order(
        db,
        "org-factory",
        mission_id="factory-internal-inventory",
        idempotency_key="builder-stop",
        title="Inventory",
        role="builder",
    )
    with pytest.raises(FactoryError) as stopped:
        execute_work_order(db, "org-factory", held["id"])
    set_emergency_stop(db, "org-factory", stopped=False)
    failing = create_work_order(
        db,
        "org-factory",
        mission_id="factory-internal-inventory",
        idempotency_key="reviewer-missing-parent",
        title="Review",
        role="reviewer",
        depends_on="missing-parent",
    )
    for _ in range(3):
        with pytest.raises(FactoryError):
            execute_work_order(db, "org-factory", failing["id"], recover=True)
    with pytest.raises(FactoryError) as exhausted:
        retry_work_order(db, "org-factory", failing["id"])
    assert crossed.value.code == "cross_mission_dependency"
    assert stopped.value.code == "emergency_stop"
    assert exhausted.value.code == "retry_exhausted"


def test_active_lease_cannot_be_claimed_twice(db):
    from datetime import datetime, timedelta, timezone

    from app.core.nova.software_factory.db_models import NovaFactoryWorkOrder

    created = create_work_order(
        db,
        "org-factory",
        mission_id="factory-internal-inventory",
        idempotency_key="builder-lease",
        title="Inventory",
        role="builder",
    )
    row = db.query(NovaFactoryWorkOrder).filter(NovaFactoryWorkOrder.id == created["id"]).one()
    row.status = "running"
    row.claimed_by = "factory-builder"
    row.lease_expires_at = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    db.commit()
    with pytest.raises(FactoryError) as claimed:
        execute_work_order(db, "org-factory", created["id"])
    assert claimed.value.code == "already_claimed"


def test_internal_demo_holds_release(db):
    demo = run_internal_demo(db, "org-factory")
    assert demo["genuine_internal_task"] is True
    assert demo["builder"]["status"] == "completed"
    assert demo["builder"]["result"]["code_change"]["syntax_valid"] is True
    assert demo["reviewer"]["result"]["review_passed"] is True
    assert demo["reviewer"]["result"]["independent"] is True
    assert demo["testing"]["result"]["testing_passed"] is True
    assert demo["release"]["status"] == "owner_hold"
    assert demo["release"]["result"]["deploy_authorized"] is False
    assert demo["duplicate_builder"] is True
    assert demo["deploy_performed"] is False
