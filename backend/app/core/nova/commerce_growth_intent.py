"""Evidence-based buyer prioritization; no external contact or discovery."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from .commerce_growth_foundation import Prospect, qualify

@dataclass(frozen=True)
class BuyerSignal:
    prospect: Prospect
    opportunity_id: str
    signal_kind: str
    deadline: datetime | None = None
    mandatory_requirements_met: bool = False
    application_fee_minor: int = 0

DIRECT_SIGNALS = frozenset({"published_rfp", "request_for_quote", "direct_inquiry", "published_paid_pilot"})

def prioritize(signals, *, now, limit=20):
    if now.utcoffset() is None or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid review parameters")
    groups = {}
    for signal in signals:
        key = signal.opportunity_id.strip().casefold()
        if not key:
            raise ValueError("Opportunity identifier required")
        groups.setdefault(key, []).append(signal)
    results = []
    for key, rows in groups.items():
        if any(r.prospect.opted_out for r in rows):
            continue
        # Conflicting observations require upstream reconciliation.
        if any(r != rows[0] for r in rows):
            continue
        row = rows[0]
        p = row.prospect
        if p.observed_at.utcoffset() is None or not now - timedelta(days=30) <= p.observed_at <= now:
            continue
        if row.deadline is not None and (row.deadline.utcoffset() is None or row.deadline <= now):
            continue
        if row.signal_kind not in DIRECT_SIGNALS or row.mandatory_requirements_met is not True:
            continue
        if type(row.application_fee_minor) is not int or row.application_fee_minor != 0:
            continue
        result = qualify(p)
        if result["status"] != "OWNER_REVIEW":
            continue
        results.append({"opportunity_id": key, "organization": p.organization,
                        "source_url": p.source_url, "evidence": p.demand_evidence,
                        "score": result["score"], "signal_kind": row.signal_kind,
                        "status": "OWNER_REVIEW", "external_action": False,
                        "source_authentication_performed": False})
    return sorted(results, key=lambda r: (-r["score"], r["opportunity_id"]))[:limit]
