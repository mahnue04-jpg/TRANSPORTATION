"""Offline unified demonstration; not an authenticated portal or clinical service."""
from datetime import datetime, timezone
from .connected_health.lab_exchange import LabOrder, LabResult, validate_synthetic_result
from .connected_health.clinical_review import ReviewCase, advance_synthetic, status as review_status
from .receptionist_scheduling import Slot, synthetic_booking_request
from .telehealth_workflow import Consultation, advance, status as consultation_status
from .recovery_workflow import RecoveryPlan, RecoveryTask, preview_recovery

def fictional_preview():
    org, profile = "fictional-clinic", "fictional-patient"
    order = LabOrder(org, profile, "order-1", "specimen-1", "fictional-lab")
    result = LabResult(org, profile, "order-1", "specimen-1", "fictional-lab", "report-1", 1, "final")
    matched = validate_synthetic_result(order, result)
    case = ReviewCase(org, profile, result.report_id, result.revision)
    for event in ("request_review", "simulate_clinician_ack", "simulate_clinician_review", "simulate_release", "request_followup"):
        case = advance_synthetic(case, event, organization_id=org, profile_id=profile,
                                 report_id=result.report_id, revision=result.revision)
    clock = datetime(2030, 1, 1, tzinfo=timezone.utc)
    booking = synthetic_booking_request([Slot(org, "slot-1", "2030-01-02T12:00:00Z", True)],
                                        org, "slot-1", now=clock)
    visit = Consultation(org, profile, "fictional-appointment")
    for event in ("simulate_booking", "simulate_join", "simulate_end", "request_followup"):
        visit = advance(visit, event, organization_id=org, profile_id=profile,
                        appointment_id=visit.appointment_id, synthetic_consent=True)
    plan = RecoveryPlan(org, profile, "plan-1", 1)
    tasks = [RecoveryTask(org, profile, plan.plan_id, 1, "lab_report", result.report_id, "REVIEW_REQUESTED"),
             RecoveryTask(org, profile, plan.plan_id, 1, "telehealth_request", visit.appointment_id, "PENDING")]
    recovery = preview_recovery(plan, tasks, organization_id=org, profile_id=profile, synthetic_consent=True)
    return {"simulation": True, "release_stop": True, "laboratory": matched,
            "review": review_status(case), "booking": booking,
            "consultation": consultation_status(visit), "recovery": recovery,
            "enterprise_preview": {"simulation": True, "release_stop": True,
                                   "external_connected": False, "actual_revenue_cents": 0,
                                   "outreach_enabled": False, "fictional_workflows": 1}}

# No route, persistence, real data, or Enterprise network connection.
