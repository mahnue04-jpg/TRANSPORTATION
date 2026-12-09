"""Shared hard stops for discovery and saved application workflows."""
from datetime import datetime, timezone
import re

_REGULATED_TITLE = re.compile(
    r"\b(?:veterinarians?|veterinary surgeon|physician|surgeon|registered nurse|licensed practical nurse|dentist|pharmacist)\b",
    re.I,
)

def regulated_role(title):
    return bool(_REGULATED_TITLE.search(str(title or "")))

def expired(value, *, at=None):
    if not isinstance(value, datetime):
        return False
    current = at or datetime.now(timezone.utc)
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)) <= current

def target_blocker(opportunity, *, at=None):
    if getattr(opportunity, "archived", False):
        return "Archived opportunity"
    if getattr(opportunity, "status", None) in {"NOT_QUALIFIED", "CLOSED", "REJECTED"}:
        return "Closed or not-qualified opportunity"
    if expired(getattr(opportunity, "application_deadline", None), at=at):
        return "Opportunity deadline has passed"
    if regulated_role(getattr(opportunity, "opportunity_title", None)):
        return "Regulated role requires unsupported credentials"
    return None
