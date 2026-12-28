"""Offline recovery coordination preview; no clinical decisions or delivery."""
from dataclasses import dataclass

RESOURCE_TYPES = frozenset({"medication", "reminder", "appointment", "wellness",
    "health_reading", "transport_request", "care_task", "handoff", "lab_report",
    "telehealth_request"})

@dataclass(frozen=True)
class RecoveryPlan:
    organization_id: str
    profile_id: str
    plan_id: str
    revision: int

@dataclass(frozen=True)
class RecoveryTask:
    organization_id: str
    profile_id: str
    plan_id: str
    revision: int
    resource_type: str
    resource_id: str
    state: str

def preview_recovery(plan, tasks, *, organization_id, profile_id, synthetic_consent):
    expected = (plan.organization_id, plan.profile_id)
    if any(not isinstance(x, str) or not x.strip() for x in (*expected, plan.plan_id)):
        raise ValueError("Missing identifiers")
    if expected != (organization_id, profile_id) or synthetic_consent is not True:
        raise PermissionError("Scope or consent rejected")
    if type(plan.revision) is not int or plan.revision < 1:
        raise ValueError("Invalid plan revision")
    counts = {"PENDING": 0, "REPORTED_COMPLETE": 0, "REVIEW_REQUESTED": 0}
    seen = set()
    for task in tasks:
        if (task.organization_id, task.profile_id, task.plan_id, task.revision) != (*expected, plan.plan_id, plan.revision):
            raise PermissionError("Task scope mismatch")
        if task.resource_type not in RESOURCE_TYPES or not isinstance(task.resource_id, str) or not task.resource_id.strip() or task.state not in counts:
            raise ValueError("Invalid recovery task")
        key = (task.resource_type, task.resource_id)
        if key in seen:
            raise ValueError("Duplicate recovery task")
        seen.add(key)
        counts[task.state] += 1
    return {"simulation": True, "task_counts": counts, "clinical_clearance": False,
            "clinician_notified": False, "emergency_services_contacted": False,
            "message": "Task completion does not establish clinical recovery."}

# Production requires verified clinician-authored plans, resource ownership
# checks against storage, consent, medication reconciliation, durable audit,
# staffed escalation and downtime procedures. No autonomous discharge decisions.
