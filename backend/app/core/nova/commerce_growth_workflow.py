"""Prepare-only commerce and marketing workflow; no external side effects."""
from dataclasses import dataclass
from urllib.parse import urlsplit
from datetime import datetime
from collections import Counter
from .commerce_growth_foundation import qualify, audit_page, attributed_revenue

@dataclass(frozen=True)
class ProductCandidate:
    name: str
    source_url: str
    demand_evidence: str
    currency: str
    sale_minor: int
    landed_minor: int
    fee_minor: int
    reserve_minor: int
    supplier_reviewed: bool = False

def evaluate_product(p: ProductCandidate):
    url = urlsplit(p.source_url)
    if not p.name.strip() or not p.demand_evidence.strip() or url.scheme != "https" or not url.hostname:
        return {"status": "EVIDENCE_REQUIRED"}
    amounts = (p.sale_minor, p.landed_minor, p.fee_minor, p.reserve_minor)
    if any(type(x) is not int or x < 0 for x in amounts) or not p.sale_minor:
        raise ValueError("Invalid monetary inputs")
    if len(p.currency) != 3 or not p.currency.isascii() or not p.currency.isalpha():
        raise ValueError("Invalid currency")
    contribution = p.sale_minor - sum(amounts[1:])
    return {"status": "OWNER_REVIEW" if p.supplier_reviewed and contribution > 0 else "HOLD",
            "currency": p.currency.upper(), "estimated_contribution_minor": contribution,
            "estimated_margin": contribution / p.sale_minor, "purchase_authorized": False}

def campaign_brief(plan, audience, evidence):
    catalog = {"starter": 999, "task": 4900, "launch": 9900, "business": 29900}
    if plan not in catalog or not audience.strip() or not evidence.strip():
        raise ValueError("Approved plan, audience and evidence required")
    return {"status": "DRAFT", "plan": plan, "reference_price_minor": catalog[plan],
            "currency": "USD", "audience": audience, "evidence": evidence,
            "requires_current_catalog_verification": True,
            "external_send_authorized": False}

def prepare_report(*, observed_at, prospects, pages, payments, products, input_mode):
    if not isinstance(observed_at, datetime) or observed_at.utcoffset() is None:
        raise ValueError("Timezone-aware observation required")
    if input_mode not in {"synthetic", "trusted_snapshot"}:
        raise ValueError("Unknown input mode")
    leads = [qualify(p) for p in prospects]
    audits = [audit_page(p) for p in pages]
    candidates = [evaluate_product(p) for p in products]
    revenue = attributed_revenue(payments) if input_mode == "trusted_snapshot" else {}
    return {"observed_at": observed_at.isoformat(), "input_mode": input_mode,
            "lead_status_counts": dict(Counter(x["status"] for x in leads)),
            "website_issue_counts": dict(Counter(i for a in audits for i in a)),
            "product_status_counts": dict(Counter(x["status"] for x in candidates)),
            "revenue_minor": [{"currency": k[0], "campaign_id": k[1], "amount": v}
                              for k, v in revenue.items()],
            "payment_authentication_performed": False,
            "scheduled_execution_proven": False, "external_action": False}
