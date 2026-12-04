"""Pure, read-only Commerce/Growth foundation. No network, messaging or payments."""
from dataclasses import dataclass
from urllib.parse import urlsplit
from datetime import datetime
from typing import Iterable

@dataclass(frozen=True)
class Prospect:
    organization: str
    source_url: str
    observed_at: datetime
    demand_evidence: str
    service_fit: int
    buyer_intent: int
    delivery_fit: int
    opted_out: bool = False

def qualify(p: Prospect) -> dict:
    url = urlsplit(p.source_url)
    if p.opted_out:
        return {"status": "DO_NOT_CONTACT", "score": 0}
    if not p.organization.strip() or not p.demand_evidence.strip() or url.scheme != "https" or not url.hostname or p.observed_at.utcoffset() is None:
        return {"status": "EVIDENCE_REQUIRED", "score": 0}
    values = (p.service_fit, p.buyer_intent, p.delivery_fit)
    if any(type(v) is not int or not 0 <= v <= 10 for v in values):
        raise ValueError("Scores must be integers between zero and ten")
    score = (4 * values[0] + 4 * values[1] + 2 * values[2]) / 10
    return {"status": "OWNER_REVIEW" if score >= 8.5 and min(values) >= 7 else "LOW_FIT", "score": score, "source_url": p.source_url, "external_action": False}

@dataclass(frozen=True)
class PageObservation:
    status_code: int
    title: str
    description: str
    canonical_url: str
    purchase_link_present: bool

def audit_page(page: PageObservation) -> tuple[str, ...]:
    issues = []
    if not 200 <= page.status_code < 300:
        issues.append("HTTP_STATUS")
    if not page.title.strip():
        issues.append("MISSING_TITLE")
    if not page.description.strip():
        issues.append("MISSING_DESCRIPTION")
    url = urlsplit(page.canonical_url)
    if url.scheme != "https" or not url.hostname:
        issues.append("INVALID_CANONICAL")
    if not page.purchase_link_present:
        issues.append("PURCHASE_LINK_NOT_OBSERVED")
    return tuple(issues)

@dataclass(frozen=True)
class PaymentObservation:
    payment_id: str
    amount_minor: int
    currency: str
    campaign_id: str | None
    verified: bool
    live: bool
    settled: bool
    refunded_minor: int = 0

def attributed_revenue(rows: Iterable[PaymentObservation]) -> dict:
    """Summarize trusted upstream snapshots; does not authenticate payment events."""
    seen = {}
    totals = {}
    for row in rows:
        if not row.verified or not row.live or not row.settled:
            continue
        if not row.payment_id or not row.currency or type(row.amount_minor) is not int or type(row.refunded_minor) is not int or not 0 <= row.refunded_minor <= row.amount_minor:
            raise ValueError("Invalid payment observation")
        if row.payment_id in seen:
            if seen[row.payment_id] != row:
                raise ValueError("Conflicting payment snapshots")
            continue
        seen[row.payment_id] = row
        key = (row.currency.upper(), row.campaign_id)
        totals[key] = totals.get(key, 0) + row.amount_minor - row.refunded_minor
    return totals
