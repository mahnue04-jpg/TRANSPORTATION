"""Offline synthetic consultation workflow; no video, voice or external booking."""
from dataclasses import dataclass, replace

@dataclass(frozen=True)
class Consultation:
    organization_id: str
    profile_id: str
    appointment_id: str
    state: str = "REQUESTED"

_TRANSITIONS = {
    ("REQUESTED", "simulate_booking"): "SIMULATED_BOOKED",
    ("SIMULATED_BOOKED", "simulate_join"): "SIMULATED_IN_SESSION",
    ("SIMULATED_IN_SESSION", "simulate_end"): "SIMULATED_ENDED",
    ("SIMULATED_ENDED", "request_followup"): "FOLLOWUP_REQUESTED",
    ("REQUESTED", "cancel"): "CANCELLED",
    ("SIMULATED_BOOKED", "cancel"): "CANCELLED",
}

def advance(case: Consultation, event: str, *, organization_id: str,
            profile_id: str, appointment_id: str, synthetic_consent: bool = False):
    expected = (case.organization_id, case.profile_id, case.appointment_id)
    if any(not isinstance(x, str) or not x.strip() for x in expected):
        raise ValueError("Missing identifiers")
    if expected != (organization_id, profile_id, appointment_id):
        raise ValueError("Consultation correlation failed")
    if event != "cancel" and synthetic_consent is not True:
        raise PermissionError("Synthetic consent required")
    target = _TRANSITIONS.get((case.state, event))
    if target is None:
        raise ValueError("Invalid consultation transition")
    return replace(case, state=target)

def status(case: Consultation):
    return {"simulation": True, "state": case.state, "real_booking": False,
            "video_connected": False, "voice_connected": False,
            "clinician_connected": False, "recording_enabled": False}

# Real use requires authenticated subject and clinician, verified scheduling,
# jurisdiction/licensure, current consent, authorized media transport, access
# tokens, audit, accessible human fallback and emergency instructions.
