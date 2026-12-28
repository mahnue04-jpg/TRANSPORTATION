"""Review-only scheduling contract. No calls, network, or real bookings."""
from dataclasses import dataclass
from datetime import datetime, timezone

@dataclass(frozen=True)
class Slot:
    organization_id: str
    slot_id: str
    starts_at_utc: str
    available: bool

def available_slots(slots, organization_id, *, now):
    if not organization_id or now.tzinfo is None:
        raise ValueError("Tenant and aware clock required")
    accepted = {}
    duplicates = set()
    for slot in slots:
        if slot.organization_id != organization_id or not slot.slot_id:
            continue
        if slot.slot_id in accepted:
            duplicates.add(slot.slot_id)
        accepted[slot.slot_id] = slot
    result = []
    for key, slot in accepted.items():
        if key in duplicates or slot.available is not True:
            continue
        try:
            start = datetime.fromisoformat(slot.starts_at_utc.replace("Z", "+00:00"))
            if start.tzinfo is None or start <= now:
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        result.append((start.astimezone(timezone.utc), slot))
    return tuple(slot for _, slot in sorted(result, key=lambda pair: pair[0]))

def synthetic_booking_request(slots, organization_id, slot_id, *, now):
    if not any(s.slot_id == slot_id for s in available_slots(slots, organization_id, now=now)):
        raise ValueError("Slot unavailable")
    return {"simulation": True, "status": "REQUESTED", "appointment_confirmed": False,
            "external_connected": False, "call_placed": False}

# Before wiring: verified patient identity, consent, provider authorization,
# authoritative availability, atomic booking and idempotency, cancellation,
# confirmation receipt, audit and emergency/human escalation.
