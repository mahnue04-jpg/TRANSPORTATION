"""Owner-supplied commercial reviews with persistent aggregate execution evidence."""
from .commerce_growth_advisory import commercial_advisory
from .commerce_growth_dispatch import dispatch

def run_commercial_review(ledger, *, scope, now, supplied_reviews, enabled=False):
    if enabled is not True:
        return {"status":"DISABLED"}
    if not isinstance(supplied_reviews,(tuple,list)) or not 1<=len(supplied_reviews)<=100:
        return {"status":"CONFIGURATION_REQUIRED"}
    reports=[]
    def handler():
        for review in supplied_reviews:
            if not isinstance(review,dict) or set(review)!={"launch_inputs","experiment_inputs","retention_inputs"}:
                raise ValueError("Invalid commercial review")
            inputs={key:{**value,"now":now} for key,value in review.items()}
            reports.append(commercial_advisory(**inputs))
        return {"observed":len(reports),"qualified":0,"held":len(reports),"errors":0}
    result=dispatch(ledger,scope=scope,job="product_review",now=now,handler=handler)
    return {**result,"reports":reports if result["status"]=="SUCCEEDED" else [],
            "source_mode":"owner_supplied_unverified","source_authentication_performed":False,
            "external_action_authorized":False,"spending_authorized":False}
