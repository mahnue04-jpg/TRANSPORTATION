"""Single-owner-command entry for Central Intelligence headquarters.

Interprets an authorized business activation instruction into durable objectives,
assignments and one ops-cycle tick. Never claims unattended authority beyond
existing fail-closed flags. Never invents customers, payments or outreach.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .central_customer_acquisition import ensure_pipeline, pipeline_report
from .central_executive_engine import (
    build_operational_plan,
    ensure_primary_objective,
    materialize_division_assignments,
    objective_progress_from_evidence,
)
from .central_ops_cycle import run_ops_cycle


ACTIVATION_COMMANDS = frozenset({
    "activate_enterprise_operations",
    "activate_amicor_nova_enterprise",
    "run_authorized_business_operations",
})


def interpret_owner_command(command: str) -> str:
    raw = (command or "").strip().lower().replace(" ", "_").replace("-", "_")
    if raw in ACTIVATION_COMMANDS:
        return "activate_enterprise_operations"
    if "activate" in raw and "enterprise" in raw:
        return "activate_enterprise_operations"
    if "paying" in raw and "customer" in raw:
        return "activate_enterprise_operations"
    raise ValueError("Unsupported owner command")


def execute_unified_owner_command(
    store,
    *,
    organization_id: str,
    owner_user_id: str,
    command: str,
    run_cycle: bool = True,
    env=None,
) -> dict:
    """Materialize primary objective/plan, then optionally run one ops-cycle tick."""
    kind = interpret_owner_command(command)
    clock = datetime.now(timezone.utc).isoformat()
    objective = ensure_primary_objective(
        store, organization_id=organization_id, owner_user_id=owner_user_id,
    )
    created = materialize_division_assignments(
        store,
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        objective_id=objective["id"],
    )
    pipeline = ensure_pipeline(
        store,
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        objective_id=objective["id"],
    )
    assignments = store.list_assignments(
        organization_id=organization_id, owner_user_id=owner_user_id, limit=100,
    )
    cycle = None
    if run_cycle:
        cycle = run_ops_cycle(
            store,
            organization_id=organization_id,
            owner_user_id=owner_user_id,
            env=env,
        )
    return {
        "schema_version": 1,
        "command_kind": kind,
        "generated_at": clock,
        "depends_on_chatgpt_or_cursor_open": False,
        "creating_assignment_counted_as_execution": False,
        "external_submission_authorized": False,
        "payment_write_authorized": False,
        "objective": objective,
        "plan": build_operational_plan(),
        "assignments_created": created,
        "assignment_count": len(assignments),
        "acquisition": pipeline_report(pipeline, payments_verified=None),
        "progress": objective_progress_from_evidence(
            verified_paying_customers=None, assignments=assignments,
        ),
        "ops_cycle": cycle,
        "verified_paying_customer": False,
        "simulated_results_as_live": False,
        "creating_assignment_is_not_execution": True,
    }
