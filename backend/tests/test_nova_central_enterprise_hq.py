"""Central Intelligence Enterprise headquarters: objectives, divisions, dispatch, acquisition."""
from pathlib import Path

import pytest

from app.core.nova.central_agent_registry import build_agent_connection_report
from app.core.nova.central_assignment_dispatch import acknowledge_assignment, execute_assignment
from app.core.nova.central_customer_acquisition import ensure_pipeline, pipeline_report
from app.core.nova.central_executive_engine import (
    PRIMARY_OBJECTIVE_KEY,
    PRIMARY_OBJECTIVE_TITLE,
    build_operational_plan,
    ensure_primary_objective,
    materialize_division_assignments,
    objective_progress_from_evidence,
)
from app.core.nova.central_marketing_command import marketing_report, propose_campaign
from app.core.nova.central_ops_cycle import run_ops_cycle
from app.core.nova.central_owner_ops import OwnerOpsStore


@pytest.fixture()
def store(tmp_path: Path):
    return OwnerOpsStore(tmp_path / "enterprise-hq.sqlite")


def test_primary_objective_persists_and_materializes_both_divisions(store: OwnerOpsStore, tmp_path: Path):
    objective = ensure_primary_objective(store, organization_id="org-a", owner_user_id="user-a")
    assert objective["title"] == PRIMARY_OBJECTIVE_TITLE
    assert objective["deadline"] == "2026-12-31"
    assert objective["status"] == "active"
    assert objective["idempotency_key"] == PRIMARY_OBJECTIVE_KEY
    created = materialize_division_assignments(
        store, organization_id="org-a", owner_user_id="user-a", objective_id=objective["id"],
    )
    assert len(created) >= 8
    again = materialize_division_assignments(
        store, organization_id="org-a", owner_user_id="user-a", objective_id=objective["id"],
    )
    assert again == []
    reopened = OwnerOpsStore(tmp_path / "enterprise-hq.sqlite")
    objectives = reopened.list_objectives(organization_id="org-a", owner_user_id="user-a")
    assert len(objectives) == 1
    assignments = reopened.list_assignments(organization_id="org-a", owner_user_id="user-a", limit=100)
    divisions = {row["division"] for row in assignments}
    assert divisions == {"revenue_acquisition", "product_development"}
    assert all(row["execution_claimed"] is False for row in assignments)
    summary = reopened.summary(organization_id="org-a", owner_user_id="user-a")
    assert summary["enterprise_engine_version"] == 2
    assert summary["creating_assignment_is_not_execution"] is True
    assert summary["divisions"]["revenue_acquisition"]["assignment_count"] >= 1
    assert summary["divisions"]["product_development"]["assignment_count"] >= 1


def test_creating_assignment_is_not_execution(store: OwnerOpsStore):
    assignment = store.create_assignment(
        organization_id="org-a", owner_user_id="user-a", product_id="nova-growth-agent",
        title="Qualify buyers", idempotency_key="grow-1", priority="urgent",
        due_date="2026-12-31", division="revenue_acquisition",
        authorization_required=True, max_retries=2,
    )
    assert assignment["status"] == "open"
    assert assignment["agent_status"] == "unassigned"
    assert assignment["execution_claimed"] is False
    assert assignment["authorization_status"] == "pending"


def test_acknowledge_and_execute_require_gates(store: OwnerOpsStore, monkeypatch):
    objective = ensure_primary_objective(store, organization_id="org-a", owner_user_id="user-a")
    assignment = store.create_assignment(
        organization_id="org-a", owner_user_id="user-a", product_id="work-revenue",
        title="Scheduler evidence bridge", idempotency_key="wr-1",
        objective_id=objective["id"], division="revenue_acquisition",
        authorization_required=False, responsible_agent="work-revenue",
    )
    ack = acknowledge_assignment(
        store, organization_id="org-a", owner_user_id="user-a",
        assignment_id=assignment["id"], agent_id="work-revenue",
    )
    assert ack["acknowledged"] is True
    assert ack["executed"] is False
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.delenv("NOVA_CENTRAL_DISPATCH_ENABLED", raising=False)
    blocked = execute_assignment(
        store, organization_id="org-a", owner_user_id="user-a", assignment_id=assignment["id"],
    )
    assert blocked["executed"] is False
    assert blocked["dispatch_authorized"] is False
    monkeypatch.setenv("NOVA_CENTRAL_DISPATCH_ENABLED", "true")
    ran = execute_assignment(
        store, organization_id="org-a", owner_user_id="user-a", assignment_id=assignment["id"],
    )
    assert ran["executed"] is True
    assert ran["creating_assignment_counted_as_execution"] is False
    assert ran["external_submission_performed"] is False
    assert ran["cursor_control_claimed"] is False
    assert ran["assignment"]["agent_status"] == "running"
    assert ran["assignment"]["acknowledged_at"]


def test_acquisition_pipeline_honest_empty_state(store: OwnerOpsStore):
    objective = ensure_primary_objective(store, organization_id="org-a", owner_user_id="user-a")
    pipeline = ensure_pipeline(
        store, organization_id="org-a", owner_user_id="user-a", objective_id=objective["id"],
    )
    report = pipeline_report(pipeline, payments_verified=None)
    assert report["current_stage"] == 1
    assert report["genuine_customers_acquired"] is None
    assert report["mass_outreach_authorized"] is False
    assert report["fabricated"] is False
    progress = objective_progress_from_evidence(verified_paying_customers=None, assignments=[])
    assert progress["verified_paying_customers"] is None
    assert progress["customer_status"] == "unknown"


def test_marketing_paid_ads_blocked_without_approval(store: OwnerOpsStore):
    campaign = propose_campaign(
        store, organization_id="org-a", owner_user_id="user-a",
        channel="linkedin", title="AMICOR Growth starter",
        budget_cents=5000, conversion_goal="One qualified demo",
        idempotency_key="mkt-1",
    )
    assert campaign["status"] == "blocked_unapproved_spend"
    assert campaign["paid_activation_performed"] is False
    report = marketing_report(store, organization_id="org-a", owner_user_id="user-a")
    assert report["mass_outreach_authorized"] is False
    assert report["fabricated"] is False
    assert len(report["channels"]) >= 10


def test_ops_cycle_disabled_by_default_and_runs_when_enabled(store: OwnerOpsStore, monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("AMICOR_ENVIRONMENT", "staging")
    monkeypatch.delenv("NOVA_CENTRAL_OPS_CYCLE_ENABLED", raising=False)
    disabled = run_ops_cycle(store, organization_id="org-a", owner_user_id="user-a")
    assert disabled["status"] == "DISABLED"
    assert disabled["depends_on_chatgpt_or_cursor_open"] is False
    monkeypatch.setenv("NOVA_CENTRAL_OPS_CYCLE_ENABLED", "true")
    monkeypatch.setenv("NOVA_CENTRAL_OWNER_OPS_ENABLED", "true")
    monkeypatch.setenv("NOVA_CENTRAL_DISPATCH_ENABLED", "true")
    result = run_ops_cycle(store, organization_id="org-a", owner_user_id="user-a")
    assert result["status"] == "SUCCEEDED"
    assert result["new_scheduler_created"] is False
    assert result["new_database_created"] is False
    assert result["objective"]["idempotency_key"] == PRIMARY_OBJECTIVE_KEY
    assert len(result["assignments_created"]) >= 1
    history = store.list_execution_history(organization_id="org-a")
    assert any(row["action"] == "ops_cycle" for row in history)


def test_agent_registry_never_claims_cursor_control():
    report = build_agent_connection_report()
    assert report["cursor_control_claimed"] is False
    assert report["external_agent_control_claimed"] is False
    assert report["connected_count"] >= 5
    names = {row["agent_id"] for row in report["connected_agents"]}
    assert "nova-growth-agent" in names
    assert "work-revenue" in names
    assert "commerce-intelligence" in names


def test_operational_plan_keeps_divisions_simultaneous():
    plan = build_operational_plan()
    assert plan["divisions"]["revenue_acquisition"]["simultaneous_with_development"] is True
    assert plan["divisions"]["product_development"]["simultaneous_with_revenue"] is True
    assert plan["creating_assignment_is_not_execution"] is True


def test_revenue_division_connections_preserve_safety_and_scheduler(monkeypatch):
    from app.core.nova.central_revenue_channels import revenue_division_connections

    monkeypatch.delenv("NOVA_CENTRAL_PAID_ADS_ACTIVATION", raising=False)
    report = revenue_division_connections(env={
        "NOVA_WORK_REVENUE_CRON_ID": "crn-dca5uqek1f9s738t13p0",
        "NOVA_WORK_REVENUE_STAGING_DB": "dpg-dca5ubuk1f9s738svo2g-a",
        "NOVA_CENTRAL_METRICOOL_CONFIGURED": "true",
        "NOVA_CENTRAL_GMAIL_CONFIGURED": "false",
    })
    assert report["division"] == "revenue_acquisition"
    assert report["simultaneous_with_development"] is True
    assert report["uncontrolled_outreach_authorized"] is False
    assert report["unapproved_advertising_authorized"] is False
    assert report["production_external_submission_authorized"] is False
    assert report["creative_studio_live_payments_authorized"] is False
    assert report["channels"]["metricool"]["configured"] is True
    assert report["channels"]["metricool"]["paid_activation_authorized"] is False
    assert report["channels"]["gmail"]["mass_outreach_authorized"] is False
    assert report["work_revenue_scheduler"]["cron_id"] == "crn-dca5uqek1f9s738t13p0"
    assert report["work_revenue_scheduler"]["new_scheduler_created"] is False
    assert report["work_revenue_scheduler"]["new_database_created"] is False
    agent_ids = {row["agent_id"] for row in report["agents"]}
    assert "nova-growth-agent" in agent_ids
    assert "work-revenue" in agent_ids
    assert "nova-operations-agent" in agent_ids
    assert "customer_acquisition" in report["priorities"]
