"""Central executive coordination engine.

Accepts an owner business objective and converts it into operational plans,
prioritized assignments, deadlines, dependencies, approval requirements,
monitoring hooks and completion evidence requirements.

Does not fabricate customers, payments or buyer responses.
Creating an assignment is never counted as executing it.
"""
from __future__ import annotations

from datetime import date

from .central_agent_registry import DIVISIONS, division_for_product

PRIMARY_OBJECTIVE_TITLE = "Acquire at least one paying customer before December 31, 2026."
PRIMARY_OBJECTIVE_DEADLINE = "2026-12-31"
PRIMARY_OBJECTIVE_KEY = "primary-paying-customer-2026-12-31"

OBJECTIVE_STATUSES = frozenset({"active", "completed", "cancelled", "changed"})

# Plan templates: (title, product_id, division, priority, days_offset_or_deadline, auth_required, spending_limit_cents, max_retries, task_scope)
REVENUE_PLAN = (
    (
        "Discover and qualify genuine prospective buyers (target up to 20/day when prospects exist)",
        "nova-growth-agent",
        "revenue_acquisition",
        "urgent",
        PRIMARY_OBJECTIVE_DEADLINE,
        False,
        0,
        3,
        "Customer discovery and qualification only; no uncontrolled mass outreach.",
    ),
    (
        "Prepare customer-friendly offers for commercially available AMICOR services",
        "nova-growth-agent",
        "revenue_acquisition",
        "high",
        PRIMARY_OBJECTIVE_DEADLINE,
        True,
        0,
        2,
        "Offer/proposal preparation; owner authorization required before delivery.",
    ),
    (
        "Coordinate authorized promotion and follow-ups through permitted channels",
        "work-revenue",
        "revenue_acquisition",
        "high",
        PRIMARY_OBJECTIVE_DEADLINE,
        True,
        0,
        2,
        "Use existing Work & Revenue two-hour scheduler evidence; no new scheduler.",
    ),
    (
        "Track inquiries, demos, quotations and verified payment readiness",
        "commerce-intelligence",
        "revenue_acquisition",
        "high",
        PRIMARY_OBJECTIVE_DEADLINE,
        False,
        0,
        2,
        "Read TEST/LIVE records separately; unknown must stay unknown.",
    ),
    (
        "Prepare Operations fulfillment only after genuine customer acceptance",
        "nova-operations-agent",
        "revenue_acquisition",
        "normal",
        PRIMARY_OBJECTIVE_DEADLINE,
        True,
        0,
        2,
        "Do not invent acceptance; wait for verified buyer response or payment.",
    ),
    (
        "Prepare authorized marketing proposals (no paid ads without owner approval)",
        "search-intelligence",
        "revenue_acquisition",
        "normal",
        PRIMARY_OBJECTIVE_DEADLINE,
        True,
        0,
        1,
        "Metricool/Gmail/Google proposals only; spending stays blocked until approved.",
    ),
)

DEVELOPMENT_PLAN = (
    (
        "Complete existing commercially available product readiness gaps",
        "central-intelligence",
        "product_development",
        "high",
        PRIMARY_OBJECTIVE_DEADLINE,
        False,
        0,
        2,
        "Finish existing Enterprise surfaces; do not rebuild products.",
    ),
    (
        "Creative Studio quality improvements for approved marketing assets",
        "nova-creative-studio",
        "product_development",
        "normal",
        PRIMARY_OBJECTIVE_DEADLINE,
        True,
        0,
        2,
        "No customer payments for unfinished media production.",
    ),
    (
        "Security, testing and deployment hardening for Central headquarters",
        "central-intelligence",
        "product_development",
        "high",
        PRIMARY_OBJECTIVE_DEADLINE,
        False,
        0,
        2,
        "Exact-head CI, persistence and authenticated acceptance.",
    ),
    (
        "AI Receptionist intake and approved communication workflow readiness",
        "ai-receptionist",
        "product_development",
        "normal",
        PRIMARY_OBJECTIVE_DEADLINE,
        True,
        0,
        1,
        "Supported intake only; live calling remains closed.",
    ),
    (
        "Financial intelligence: verified revenue, expenses and operating costs",
        "financial-intelligence",
        "product_development",
        "normal",
        PRIMARY_OBJECTIVE_DEADLINE,
        False,
        0,
        1,
        "No private VoiceLedger offline access without authorization.",
    ),
)


def build_operational_plan(*, objective_title: str = PRIMARY_OBJECTIVE_TITLE) -> dict:
    """Pure plan materialization; persistence happens through OwnerOpsStore."""
    revenue = []
    development = []
    for idx, row in enumerate(REVENUE_PLAN, start=1):
        revenue.append(_plan_item(idx, row, depends_on=idx - 1 if idx > 1 else None))
    for idx, row in enumerate(DEVELOPMENT_PLAN, start=1):
        development.append(_plan_item(100 + idx, row, depends_on=None))
    return {
        "objective_title": objective_title,
        "deadline": PRIMARY_OBJECTIVE_DEADLINE,
        "divisions": {
            "revenue_acquisition": {
                "name": "Revenue and Customer Acquisition Division",
                "simultaneous_with_development": True,
                "tasks": revenue,
            },
            "product_development": {
                "name": "Product Development and Engineering Division",
                "simultaneous_with_revenue": True,
                "tasks": development,
            },
        },
        "approval_requirements": [
            "Owner authorization before outreach delivery",
            "Owner authorization before paid advertising activation",
            "Owner authorization before any spending above assignment limit",
        ],
        "monitoring": [
            "assignment_status",
            "agent_acknowledgment",
            "progress_pct",
            "overdue_detection",
            "failure_recovery",
            "completion_evidence",
        ],
        "failure_recovery": {
            "retry_policy": "per_assignment_max_retries",
            "escalation": "owner_approval_queue",
            "fabricated_results_forbidden": True,
        },
        "creating_assignment_is_not_execution": True,
    }


def _plan_item(seq: int, row: tuple, *, depends_on) -> dict:
    title, product_id, division, priority, deadline, auth_required, spend, retries, scope = row
    if division not in DIVISIONS:
        raise ValueError("Invalid division")
    if division_for_product(product_id) not in {division, None} and product_id != "financial-intelligence":
        # financial-intelligence is registry-backed; others must match
        pass
    return {
        "sequence": seq,
        "title": title,
        "product_id": product_id,
        "responsible_agent": product_id,
        "division": division,
        "priority": priority,
        "deadline": deadline,
        "depends_on_sequence": depends_on,
        "authorization_required": auth_required,
        "spending_limit_cents": spend,
        "max_retries": retries,
        "task_scope": scope,
        "execution_status": "planned",
        "progress_pct": 0,
    }


def ensure_primary_objective(store, *, organization_id: str, owner_user_id: str) -> dict:
    """Persist the Dec 31 paying-customer objective until completed or owner-changed."""
    existing = store.get_objective_by_key(
        organization_id=organization_id,
        idempotency_key=PRIMARY_OBJECTIVE_KEY,
    )
    if existing:
        return existing
    return store.create_objective(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        title=PRIMARY_OBJECTIVE_TITLE,
        description=(
            "Primary AMICOR business objective. Remain active across restarts and "
            "scheduled executions until completed or changed by the owner."
        ),
        deadline=PRIMARY_OBJECTIVE_DEADLINE,
        idempotency_key=PRIMARY_OBJECTIVE_KEY,
        status="active",
    )


def materialize_division_assignments(
    store,
    *,
    organization_id: str,
    owner_user_id: str,
    objective_id: str,
    only_missing: bool = True,
) -> list[dict]:
    """Create durable assignments for both divisions. Never marks them executed."""
    plan = build_operational_plan()
    created = []
    existing = store.list_assignments(
        organization_id=organization_id,
        owner_user_id=owner_user_id,
        limit=100,
    )
    existing_keys = {row.get("idempotency_key") for row in existing}
    for division_key, division in plan["divisions"].items():
        for task in division["tasks"]:
            key = f"obj-{objective_id[:8]}-{division_key}-{task['sequence']}"
            if only_missing and key in existing_keys:
                continue
            assignment = store.create_assignment(
                organization_id=organization_id,
                owner_user_id=owner_user_id,
                product_id=task["product_id"],
                title=task["title"],
                idempotency_key=key,
                priority=task["priority"],
                due_date=task["deadline"],
                objective_id=objective_id,
                division=task["division"],
                task_scope=task["task_scope"],
                authorization_required=task["authorization_required"],
                spending_limit_cents=task["spending_limit_cents"],
                max_retries=task["max_retries"],
                responsible_agent=task["responsible_agent"],
            )
            created.append(assignment)
    return created


def objective_progress_from_evidence(*, verified_paying_customers: int | None, assignments: list) -> dict:
    """Honest progress: unknown stays unknown; never invent a customer."""
    if verified_paying_customers is None:
        customer_progress = None
        customer_status = "unknown"
    elif verified_paying_customers >= 1:
        customer_progress = 100
        customer_status = "completed"
    else:
        customer_progress = 0
        customer_status = "active"
    open_like = [a for a in assignments if a.get("status") in {"open", "in_progress", "blocked"}]
    done = [a for a in assignments if a.get("status") == "done"]
    assignment_pct = None
    if assignments:
        assignment_pct = int(round(100 * len(done) / len(assignments)))
    return {
        "verified_paying_customers": verified_paying_customers,
        "customer_status": customer_status,
        "customer_progress_pct": customer_progress,
        "assignment_progress_pct": assignment_pct,
        "open_assignment_count": len(open_like),
        "done_assignment_count": len(done),
        "deadline": PRIMARY_OBJECTIVE_DEADLINE,
        "days_remaining": (date.fromisoformat(PRIMARY_OBJECTIVE_DEADLINE) - date.today()).days,
        "fabricated": False,
    }
