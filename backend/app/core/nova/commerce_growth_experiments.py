"""Prepare-only marketing experiment review with explicit evidence and cost boundaries."""
from dataclasses import dataclass
from datetime import datetime,timedelta

@dataclass(frozen=True)
class ExperimentArm:
    name:str
    visitors:int
    conversions:int
    revenue_minor:int
    cost_minor:int

def review_experiment(control,variant,*,currency,started_at,ended_at,now,minimum_visitors=200):
    if any(t.utcoffset() is None for t in (started_at,ended_at,now)):
        raise ValueError("Aware timestamps required")
    if not started_at<ended_at<=now or now-ended_at>timedelta(days=30):
        raise ValueError("Invalid observation window")
    if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha():
        raise ValueError("Invalid currency")
    if type(minimum_visitors) is not int or minimum_visitors<200:
        raise ValueError("Minimum sample floor is 200")
    if control.name.strip().casefold()==variant.name.strip().casefold():
        raise ValueError("Distinct experiment arms required")
    def metrics(a):
        if not a.name.strip() or any(type(v) is not int or v<0 for v in (a.visitors,a.conversions,a.revenue_minor,a.cost_minor)) or a.conversions>a.visitors:
            raise ValueError("Invalid arm observations")
        return {"visitors":a.visitors,"conversions":a.conversions,
                "conversion_bps":a.conversions*10000//a.visitors if a.visitors else None,
                "contribution_minor":a.revenue_minor-a.cost_minor,
                "contribution_per_visitor_minor":(a.revenue_minor-a.cost_minor)//a.visitors if a.visitors else None}
    c,v=metrics(control),metrics(variant)
    reasons=[]
    if min(control.visitors,variant.visitors)<minimum_visitors:reasons.append("INSUFFICIENT_SAMPLE")
    if min(control.conversions,variant.conversions)<10:reasons.append("INSUFFICIENT_CONVERSIONS")
    if ended_at-started_at<timedelta(days=7):reasons.append("SHORT_OBSERVATION_WINDOW")
    if variant.revenue_minor<=variant.cost_minor:reasons.append("NONPOSITIVE_VARIANT_CONTRIBUTION")
    improved=(variant.visitors>0 and control.visitors>0 and
              variant.conversions*control.visitors>control.conversions*variant.visitors and
              (variant.revenue_minor-variant.cost_minor)*control.visitors>
              (control.revenue_minor-control.cost_minor)*variant.visitors)
    if not improved:reasons.append("NO_JOINT_CONVERSION_AND_CONTRIBUTION_IMPROVEMENT")
    return {"status":"HOLD" if reasons else "OWNER_REVIEW","reasons":reasons,
            "currency":currency.upper(),"control":c,"variant":v,
            "recommendation":"Continue evidence review" if reasons else "Review variant for further controlled testing",
            "statistical_significance_established":False,"randomization_verified":False,
            "revenue_authentication_performed":False,"rollout_authorized":False,
            "marketing_spend_authorized":False}
