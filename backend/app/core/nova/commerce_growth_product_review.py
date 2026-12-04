"""Prepare-only product screening using supplied evidence, never live purchases."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from .commerce_growth_economics import OpportunityEconomics, assess_economics

@dataclass(frozen=True)
class ProductCandidate:
    name: str
    demand_url: str
    supplier_url: str
    observed_at: datetime
    scores: tuple[int, ...]
    supplier_verified: bool
    safety_reviewed: bool
    economics: OpportunityEconomics

def review_product(candidate: ProductCandidate, *, now: datetime) -> dict:
    if now.utcoffset() is None or candidate.observed_at.utcoffset() is None:
        raise ValueError("Timezone-aware evidence required")
    if len(candidate.scores) != 7 or any(type(v) is not int or not 0 <= v <= 10 for v in candidate.scores):
        raise ValueError("Seven integer scores between zero and ten required")
    reasons = []
    if not candidate.name.strip():
        reasons.append("PRODUCT_NAME_REQUIRED")
    for source in (candidate.demand_url, candidate.supplier_url):
        url = urlsplit(source)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            reasons.append("INVALID_EVIDENCE_URL")
    if candidate.observed_at > now or now - candidate.observed_at > timedelta(days=30):
        reasons.append("STALE_OR_FUTURE_EVIDENCE")
    if candidate.supplier_verified is not True:
        reasons.append("SUPPLIER_REVIEW_REQUIRED")
    if candidate.safety_reviewed is not True:
        reasons.append("SAFETY_REVIEW_REQUIRED")
    score = sum(w * s for w, s in zip((25,25,15,10,10,10,5), candidate.scores))
    if score < 850:
        reasons.append("LOW_FIT")
    economics = assess_economics(candidate.economics)
    reasons.extend(economics["reasons"])
    return {"status": "HOLD" if reasons else "OWNER_REVIEW",
            "score": score / 100, "reasons": reasons, "economics": economics,
            "source_mode": "supplied_evidence", "source_verified_by_system": False,
            "spending_authorized": False, "publication_authorized": False,
            "actual_revenue_verified": False}
