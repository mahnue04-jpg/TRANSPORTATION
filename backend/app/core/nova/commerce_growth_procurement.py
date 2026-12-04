"""Normalize procurement records for verification, never for automatic applications."""
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

@dataclass(frozen=True)
class ProcurementRecord:
    issuer: str
    identifier: str
    title: str
    source_url: str
    deadline: datetime | None
    fee_status: str
    eligibility_status: str
    availability_status: str
    capability_score: float
    route_status: str
    compensation_text: str | None = None

def screen_procurement(record, *, now):
    if now.utcoffset() is None:
        raise ValueError("Timezone-aware clock required")
    if not all(isinstance(x,str) and x.strip() for x in (record.issuer,record.identifier,record.title)):
        raise ValueError("Issuer, identifier and title required")
    url = urlsplit(record.source_url)
    if url.scheme != "https" or not url.hostname or url.username or url.password:
        raise ValueError("HTTPS source required")
    if type(record.capability_score) not in (int,float) or not 0 <= record.capability_score <= 10:
        raise ValueError("Invalid score")
    if record.deadline is not None and record.deadline.utcoffset() is None:
        raise ValueError("Timezone-aware deadline required")
    states = (record.fee_status,record.eligibility_status,record.availability_status,record.route_status)
    if any(x not in {"verified","unknown","disqualified"} for x in states):
        raise ValueError("Invalid verification state")
    reasons = []
    if record.deadline is not None and record.deadline <= now:
        reasons.append("CLOSED")
    if "disqualified" in states:
        reasons.append("MANDATORY_GATE_FAILED")
    if record.capability_score < 8.5:
        reasons.append("BELOW_FIT_THRESHOLD")
    if reasons:
        status = "SKIP"
    else:
        status = "VERIFY_BEFORE_PURSUING"
        for name,state in zip(("FEE_FREE","ELIGIBILITY","AVAILABILITY","PERMITTED_ROUTE"),states):
            if state != "verified":
                reasons.append(name+"_UNRESOLVED")
        if record.deadline is None:
            reasons.append("DEADLINE_UNRESOLVED")
        if not reasons:
            reasons.append("INDEPENDENT_SOURCE_VERIFICATION_REQUIRED")
    return {"identifier":record.identifier,"issuer":record.issuer,"title":record.title,
            "source_url":record.source_url,"status":status,"reasons":reasons,
            "supplied_fit_score":record.capability_score,
            "compensation_text":record.compensation_text,
            "source_authentication_performed":False,"submission_authorized":False,
            "spending_authorized":False}
