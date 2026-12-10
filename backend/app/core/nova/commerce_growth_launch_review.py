"""Coordinated product launch review. All inputs supplied, no external actions."""
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit
from .commerce_growth_workflow import ProductCandidate, evaluate_product, campaign_brief
from .commerce_growth_market import compare_market
from .commerce_growth_economics import OpportunityEconomics, assess_economics

@dataclass(frozen=True)
class SupplierEvidence:
    supplier: str
    source_url: str
    observed_at: object
    currency: str
    landed_minor: int
    minimum_order: int
    lead_days: int
    identity_reviewed: bool = False
    sample_reviewed: bool = False
    terms_reviewed: bool = False
    compliance_reviewed: bool = False

def review_supplier(s, *, now, currency, maximum_order, maximum_lead_days):
    if now.utcoffset() is None:
        raise ValueError("Aware clock required")
    if any(type(v) is not int or v<0 for v in (s.landed_minor,s.minimum_order,s.lead_days,maximum_order,maximum_lead_days)) or s.minimum_order==0:
        raise ValueError("Invalid supplier quantities")
    url=urlsplit(s.source_url)
    reasons=[]
    if not s.supplier.strip() or url.scheme!="https" or not url.hostname or url.username or url.password:
        reasons.append("SOURCE_REQUIRED")
    if s.observed_at.utcoffset() is None or not now-timedelta(days=30)<=s.observed_at<=now:
        reasons.append("STALE_OR_FUTURE_EVIDENCE")
    if s.currency.upper()!=currency.upper():
        reasons.append("CURRENCY_MISMATCH")
    if not all(v is True for v in (s.identity_reviewed,s.sample_reviewed,s.terms_reviewed,s.compliance_reviewed)):
        reasons.append("SUPPLIER_DUE_DILIGENCE_REQUIRED")
    if s.minimum_order>maximum_order: reasons.append("ORDER_LIMIT_EXCEEDED")
    if s.lead_days>maximum_lead_days: reasons.append("LEAD_TIME_EXCEEDED")
    return {"status":"HOLD" if reasons else "OWNER_REVIEW","reasons":reasons,
            "minimum_order_commitment_minor":s.minimum_order*s.landed_minor,
            "supplier_authentication_performed":False,"purchase_authorized":False}

def review_launch(*, product_id, product, observations, supplier, economics, now,
                  maximum_order, maximum_lead_days, minimum_margin_bps=2000):
    if not isinstance(product,ProductCandidate) or not isinstance(economics,OpportunityEconomics):
        raise ValueError("Typed product and economics required")
    market=compare_market(observations,product_id=product_id,currency=product.currency,
                          now=now,proposed_price_minor=product.sale_minor)
    supplier_review=review_supplier(supplier,now=now,currency=product.currency,
                                     maximum_order=maximum_order,maximum_lead_days=maximum_lead_days)
    product_review=evaluate_product(product)
    financial=assess_economics(economics,minimum_margin_bps=minimum_margin_bps)
    reasons=[]
    for label,result in (("MARKET",market),("SUPPLIER",supplier_review),("PRODUCT",product_review),("FINANCIAL",financial)):
        if result["status"]!="OWNER_REVIEW":reasons.append(label+"_REVIEW_REQUIRED")
    if supplier.landed_minor!=product.landed_minor or economics.currency.upper()!=product.currency.upper() or economics.expected_revenue_minor!=product.sale_minor or economics.direct_cost_minor!=product.landed_minor or economics.platform_fee_minor!=product.fee_minor or economics.refund_reserve_minor!=product.reserve_minor:
        reasons.append("COST_INPUT_MISMATCH")
    if supplier_review["minimum_order_commitment_minor"]>economics.approved_budget_remaining_minor:
        reasons.append("MINIMUM_ORDER_BUDGET_EXCEEDED")
    if market["price_max_minor"] is not None and product.sale_minor>market["price_max_minor"]:
        reasons.append("ABOVE_OBSERVED_MARKET_RANGE")
    return {"status":"HOLD" if reasons else "OWNER_REVIEW","reasons":reasons,
            "market":market,"supplier":supplier_review,"product":product_review,"economics":financial,
            "recommended_action":"Resolve evidence and economics gaps" if reasons else "Prepare owner-reviewed organic launch experiment",
            "source_authentication_performed":False,"purchase_authorized":False,
            "external_send_authorized":False,"spending_authorized":False,"price_change_authorized":False}
