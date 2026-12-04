"""Aggregate retention and commercial advisory; supplied data only."""
from dataclasses import dataclass
from datetime import timedelta
from .commerce_growth_experiments import review_experiment
from .commerce_growth_launch_review import review_launch

@dataclass(frozen=True)
class RetentionWindow:
    starting_customers:int
    lost_customers:int
    starting_mrr_minor:int
    lost_mrr_minor:int
    contraction_minor:int
    expansion_minor:int

def review_retention(window, *, currency, started_at, ended_at, now):
    if any(t.utcoffset() is None for t in (started_at,ended_at,now)) or not started_at<ended_at<=now or now-ended_at>timedelta(days=30):
        raise ValueError("Invalid observation window")
    if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha():
        raise ValueError("Invalid currency")
    w=window
    amounts=(w.starting_customers,w.lost_customers,w.starting_mrr_minor,w.lost_mrr_minor,w.contraction_minor,w.expansion_minor)
    if any(type(v) is not int or v<0 for v in amounts) or w.lost_customers>w.starting_customers or w.lost_mrr_minor+w.contraction_minor>w.starting_mrr_minor:
        raise ValueError("Invalid cohort totals")
    churn=w.lost_customers*10000//w.starting_customers if w.starting_customers else None
    gross=(w.starting_mrr_minor-w.lost_mrr_minor-w.contraction_minor)*10000//w.starting_mrr_minor if w.starting_mrr_minor else None
    net=(w.starting_mrr_minor-w.lost_mrr_minor-w.contraction_minor+w.expansion_minor)*10000//w.starting_mrr_minor if w.starting_mrr_minor else None
    reasons=[]
    if w.starting_customers<20 or not w.starting_mrr_minor:reasons.append("INSUFFICIENT_COHORT")
    if ended_at-started_at!=timedelta(days=30):reasons.append("REQUIRE_30_DAY_WINDOW")
    risk=bool((churn is not None and churn>=500) or (gross is not None and gross<9500))
    return {"status":"INSUFFICIENT_EVIDENCE" if reasons else "OWNER_REVIEW","reasons":reasons,
            "currency":currency.upper(),"customer_churn_bps":churn,"gross_revenue_retention_bps":gross,
            "net_revenue_retention_bps":net,"risk_signal":risk if not reasons else None,
            "billing_authentication_performed":False,"customer_contact_authorized":False,"discount_authorized":False}

def commercial_advisory(*, launch_inputs, experiment_inputs, retention_inputs):
    launch=review_launch(**launch_inputs)
    experiment=review_experiment(**experiment_inputs)
    retention=review_retention(**retention_inputs)
    if len({launch["economics"]["currency"],experiment["currency"],retention["currency"]})!=1:
        raise ValueError("Cross-currency advisory not supported")
    actions=[]
    if retention["status"]!="OWNER_REVIEW":actions.append("COMPLETE_RETENTION_EVIDENCE")
    elif retention["risk_signal"]:actions.append("REVIEW_CUSTOMER_RETENTION_RISK")
    if launch["status"]!="OWNER_REVIEW":actions.append("RESOLVE_PRODUCT_LAUNCH_GAPS")
    if experiment["status"]!="OWNER_REVIEW":actions.append("CONTINUE_CONTROLLED_EXPERIMENT")
    if not actions:actions.append("PREPARE_OWNER_REVIEWED_COMMERCIAL_PLAN")
    return {"status":"OWNER_REVIEW" if actions==["PREPARE_OWNER_REVIEWED_COMMERCIAL_PLAN"] else "HOLD",
            "prioritized_actions":actions,"launch":launch,"experiment":experiment,"retention":retention,
            "source_authentication_performed":False,"revenue_verified":False,"external_action_authorized":False,
            "spending_authorized":False,"customer_contact_authorized":False,"production_ready":False}
