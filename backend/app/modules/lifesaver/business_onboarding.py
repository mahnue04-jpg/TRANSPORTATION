"""Fictional business onboarding workflow. No persistence, payment or outreach."""
from dataclasses import dataclass, replace

SEGMENTS = frozenset({"clinic", "dental", "hospital", "home_care", "senior_living", "laboratory", "maternal_care"})
SERVICES = frozenset({"receptionist", "appointments", "recovery", "patient_engagement"})
TRANSITIONS = {
    ("REGISTERED", "assess"): "ASSESSED",
    ("ASSESSED", "demonstrate"): "DEMONSTRATED",
    ("DEMONSTRATED", "prepare_proposal"): "PROPOSAL_REVIEW",
    ("PROPOSAL_REVIEW", "request_owner_review"): "OWNER_REVIEW",
}

@dataclass(frozen=True)
class Pilot:
    organization_id: str
    pilot_id: str
    segment: str
    services: tuple[str, ...]
    state: str = "REGISTERED"

def register_fictional(organization_id, pilot_id, segment, services):
    if not organization_id or not pilot_id or segment not in SEGMENTS:
        raise ValueError("Invalid fictional organization")
    if not services or any(s not in SERVICES for s in services):
        raise ValueError("Unsupported pilot service")
    return Pilot(organization_id, pilot_id, segment, tuple(sorted(set(services))))

def advance(pilot, event, *, organization_id):
    if pilot.organization_id != organization_id:
        raise PermissionError("Organization mismatch")
    target = TRANSITIONS.get((pilot.state, event))
    if target is None:
        raise ValueError("Unsupported transition; activation remains blocked")
    return replace(pilot, state=target)

def fictional_business_preview():
    pilot = register_fictional("fictional-business", "demo-001", "clinic", ("receptionist", "appointments"))
    stages = [pilot.state]
    for event in ("assess", "demonstrate", "prepare_proposal", "request_owner_review"):
        pilot = advance(pilot, event, organization_id="fictional-business")
        stages.append(pilot.state)
    return {"simulation": True, "release_stop": True, "stages": stages,
            "segment": pilot.segment, "services": list(pilot.services),
            "proposed_pilot_cents": 29900, "pricing_approved": False,
            "customer_registered": False, "customer_activated": False,
            "payment_enabled": False, "actual_revenue_cents": 0,
            "outreach_enabled": False}
